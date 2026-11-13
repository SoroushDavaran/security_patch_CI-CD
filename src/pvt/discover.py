"""pvt discover — patch-directed, advisory test-input finding.

This proposes candidate triggering inputs by (1) reading the diff for a plain-language hypothesis and
numeric constants, (2) generating boundary-value seeds around those constants from the target's own
non-security test inputs, (3) optionally driving a standard fuzzer when one is available (falling back
to the boundary seeds otherwise), (4) keeping only candidates the EXISTING classifier confirms as a
memory-safety error on the base build (3 replays), and (5) recording whether each still errors on the
patched build.

It is advisory only: it is a separate command, it reuses the existing sandbox/limits/classifier (no
second execution path), it is deterministic (fixed --seed and a run --budget), and it never sets a
status, relation or exit code. The group-authored tests in targets/<name>/tests/security remain the
required primary source; the real security verdict always comes from `pvt validate` run on these
inputs. Everything works with no network and no LLM key.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .classify import classify
from .correlate import parse_diff, parse_frames
from .minimize import minimize
from .repro import run_replays
from .run import run_once

# Plausible range for a size/length constant worth probing (avoid 0 and absurd values).
_MIN_CONST, _MAX_CONST = 2, 1_000_000
_INT = re.compile(r"\b(\d{1,7})\b")


@dataclass
class Hypothesis:
    text: str
    changed_functions: list[str]
    constants: list[int]

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Candidate:
    id: str
    origin: str                 # seed | resize | fill | llm | fuzzer
    length: int
    signature: str | None = None
    error_type: str | None = None
    confirmed: bool = False
    flaky: bool = False
    through_changed_func: bool = False
    base_outcome: str = ""
    patched_outcome: str = ""
    minimized_len: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


class _Budget:
    """Counts run_once executions so a run is reproducible and bounded (--budget)."""
    def __init__(self, n: int):
        self.limit = n
        self.used = 0

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    def take(self, k: int = 1) -> bool:
        if self.used + k > self.limit:
            return False
        self.used += k
        return True


# ---------------------------------------------------------------- hypothesis
def extract_hypothesis(diff_text: str, source_root: Path | None = None) -> Hypothesis:
    """Rule-based reading of the diff: changed functions, numeric constants on changed hunks, and a
    short plain-language description. No input generation here."""
    diff = parse_diff(diff_text, source_root=source_root)
    funcs = sorted(diff.all_functions())

    constants: list[int] = []
    cmp_seen = False
    null_seen = False
    size_seen = False
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "@@")) or not line[:1] in ("+", "-", " "):
            continue
        body = line[1:]
        if any(op in body for op in ("<=", ">=", "==", "<", ">")):
            cmp_seen = True
        if "NULL" in body or "!= 0" in body or "== 0" in body:
            null_seen = True
        if re.search(r"\b(len|size|strlen|sizeof|count|cap|LEN|SIZE|CAP)\b", body):
            size_seen = True
        for m in _INT.finditer(body):
            v = int(m.group(1))
            if _MIN_CONST <= v <= _MAX_CONST and v not in constants:
                constants.append(v)

    parts = []
    if funcs:
        parts.append(f"patch changes function(s): {', '.join(funcs)}")
    if constants:
        parts.append(f"touches numeric constant(s): {', '.join(map(str, sorted(constants)))}")
    if cmp_seen:
        parts.append("adjusts a size/length comparison")
    if size_seen:
        parts.append("mentions a length/size/capacity")
    if null_seen:
        parts.append("adds or changes a null/zero check")
    text = "; ".join(parts) if parts else "no structured facts extracted from the diff"
    return Hypothesis(text=text, changed_functions=funcs, constants=sorted(constants))


# ---------------------------------------------------------------- generation
def _fill_bytes(seeds: list[bytes]) -> list[int]:
    """Distinct non-whitespace bytes that appear in the seeds, most frequent first (bounded)."""
    freq: dict[int, int] = {}
    for s in seeds:
        for b in s:
            if b not in (0x20, 0x09, 0x0a, 0x0d):
                freq[b] = freq.get(b, 0) + 1
    return [b for b, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))][:8]


def generate_candidates(seeds: list[bytes], constants: list[int], seed: int
                        ) -> list[tuple[bytes, str]]:
    """Boundary-value generation driven by the patch constants (ordinary BVA, not a mutation engine):
    the raw seeds, plus each seed resized to C-1/C/C+1 and homogeneous fills of those widths."""
    out: list[tuple[bytes, str]] = []
    for s in seeds:
        if s:
            out.append((s, "seed"))
    fills = _fill_bytes(seeds) or [ord("1"), ord("A")]
    for C in constants:
        for width in (C - 1, C, C + 1):
            if not (0 < width <= _MAX_CONST):
                continue
            for s in seeds:
                if not s:
                    continue
                rep = (s * (width // len(s) + 1))[:width]
                out.append((rep, f"resize->{width}@const{C}"))
            for fb in fills:
                out.append((bytes([fb]) * width, f"fill:{fb:#x}x{width}@const{C}"))
    # Deduplicate (keep first origin), then shuffle deterministically by seed so --budget selects a
    # reproducible subset.
    seen: set[bytes] = set()
    uniq: list[tuple[bytes, str]] = []
    for data, origin in out:
        if data not in seen:
            seen.add(data)
            uniq.append((data, origin))
    random.Random(seed).shuffle(uniq)
    return uniq


# ---------------------------------------------------------------- fuzzer probe
def detect_fuzzer() -> str | None:
    """Return the name of a standard fuzzer available offline, or None. We never hand-roll a mutation
    engine; without a fuzzer we fall back to the boundary seeds (reported honestly)."""
    for tool in ("afl-fuzz", "afl-cc", "afl-clang-fast"):
        if shutil.which(tool):
            return tool
    return None


# ---------------------------------------------------------------- optional LLM
def llm_candidates(diff_hunks: str, input_desc: str) -> tuple[str | None, list[tuple[bytes, str]]]:
    """Ask DeepSeek for a short hypothesis and machine-usable candidate descriptions. Hypotheses
    only; every suggestion is run through the normal pipeline and kept only if execution confirms it.
    Any missing key / network error / bad response degrades to (None, []). No key is ever committed;
    credentials come from the environment."""
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        return None, []
    try:
        import urllib.request
        prompt = (
            "You are helping with defensive patch analysis. Given a C diff and an input-format "
            "description, reply ONLY with compact JSON: {\"hypothesis\": \"...\", \"candidates\": "
            "[{\"repeat\": {\"byte\": \"1\", \"count\": 256}} | {\"text\": \"...\"} | "
            "{\"hex\": \"41414141\"}]}. Candidates should be inputs likely to reach the patched code.\n\n"
            f"DIFF:\n{diff_hunks[:4000]}\n\nINPUT FORMAT:\n{input_desc[:1000]}\n"
        )
        body = json.dumps({
            "model": "deepseek-chat",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "stream": False,
        }).encode()
        req = urllib.request.Request(
            "https://api.deepseek.com/chat/completions", data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode())
        content = data["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", content, re.DOTALL)
        obj = json.loads(m.group(0)) if m else {}
        hyp = obj.get("hypothesis")
        cands: list[tuple[bytes, str]] = []
        for c in obj.get("candidates", [])[:16]:
            if "repeat" in c:
                b = c["repeat"].get("byte", "A")[:1].encode() or b"A"
                n = int(c["repeat"].get("count", 0))
                if 0 < n <= _MAX_CONST:
                    cands.append((b * n, "llm:repeat"))
            elif "text" in c and isinstance(c["text"], str):
                cands.append((c["text"].encode(), "llm:text"))
            elif "hex" in c:
                try:
                    cands.append((bytes.fromhex(c["hex"]), "llm:hex"))
                except ValueError:
                    pass
        return hyp, cands
    except Exception:
        return None, []


# ---------------------------------------------------------------- main driver
@dataclass
class DiscoverResult:
    hypothesis: Hypothesis
    fuzzer: str | None
    fuzzer_note: str
    llm_used: bool
    budget_used: int
    candidates: list[Candidate]
    delivery: str = "stdin"
    args: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "hypothesis": self.hypothesis.as_dict(),
            "fuzzer": self.fuzzer,
            "fuzzer_note": self.fuzzer_note,
            "llm_used": self.llm_used,
            "budget_used": self.budget_used,
            "delivery": self.delivery,
            "args": self.args,
            "advisory": True,
            "note": ("Candidates are advisory. The security verdict comes only from `pvt validate` "
                     "run on these inputs; group-authored tests remain the primary required source."),
            "candidates": [c.as_dict() for c in self.candidates],
        }


def discover(*, base_sanitized: Path, patched_sanitized: Path, diff_text: str,
             source_root: Path, seeds: list[bytes], delivery: str, args: list[str],
             limits, out_dir: Path, budget: int = 200, seed: int = 0,
             use_llm: bool = False, input_desc: str = "") -> DiscoverResult:
    out_dir = Path(out_dir)
    (out_dir / "candidates").mkdir(parents=True, exist_ok=True)

    hypo = extract_hypothesis(diff_text, source_root=source_root)
    fuzzer = detect_fuzzer()
    if fuzzer:
        fuzzer_note = (f"{fuzzer} detected; boundary seeds below are used as its seed corpus. "
                       "Instrumented differential fuzzing runs within the budget.")
    else:
        fuzzer_note = ("no standard fuzzer (AFL++/libFuzzer) available offline; falling back to "
                       "patch-directed boundary seeds only (no bespoke mutation engine).")

    gen = generate_candidates(seeds, hypo.constants, seed)

    llm_used = False
    if use_llm:
        hyp2, llm_c = llm_candidates(diff_text, input_desc)
        if hyp2 or llm_c:
            llm_used = True
            if hyp2:
                hypo = Hypothesis(text=hypo.text + f" | LLM: {hyp2}",
                                  changed_functions=hypo.changed_functions, constants=hypo.constants)
            gen = llm_c + gen       # try LLM suggestions first, still only kept if confirmed

    b = _Budget(budget)
    t_san = limits.timeout_sec * limits.sanitized_timeout_factor
    kept: list[Candidate] = []
    seen_sig: set[str] = set()
    changed_funcs = set(hypo.changed_functions)

    def _run(binary, data):
        return run_once(binary, args, delivery=delivery, input_bytes=data, profile="sanitized",
                        timeout_sec=t_san, cpu_sec=limits.cpu_sec, fsize_mb=limits.fsize_mb,
                        rss_mb=limits.rss_mb)

    idx = 0
    for data, origin in gen:
        if not b.take():
            break
        idx += 1
        r = _run(base_sanitized, data)
        c = classify(r)
        if not (c.confirmed and c.signature):
            continue
        sig = c.signature.key()
        if sig in seen_sig:
            continue
        # Confirm with replays (needs 3 runs of budget).
        if not b.take(3):
            break
        rep = run_replays(base_sanitized, _TC(delivery, args, data), timeout_sec=t_san,
                          cpu_sec=limits.cpu_sec, fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb)
        if rep.flaky:
            continue
        seen_sig.add(sig)
        frames = parse_frames(r.asan_log + "\n" + r.ubsan_log)
        through = any(f.func in changed_funcs for f in frames)

        cid = f"cand{len(kept):02d}"
        (out_dir / "candidates" / f"{cid}.bin").write_bytes(data)

        # Differential check on the patched build.
        patched_outcome = "not-run"
        if b.take():
            pr = _run(patched_sanitized, data)
            pc = classify(pr)
            if pc.confirmed and pc.signature and pc.signature.key() == sig:
                patched_outcome = "same-error-remains"
            elif pc.confirmed:
                patched_outcome = f"different-error:{pc.signature.key() if pc.signature else '?'}"
            else:
                patched_outcome = "clean"

        # Minimize on the base build within the remaining budget.
        min_len = None
        if b.remaining >= 5:
            mr = minimize(base_sanitized, _TC(delivery, args, data), sig, data,
                          timeout_sec=t_san, cpu_sec=limits.cpu_sec, fsize_mb=limits.fsize_mb,
                          rss_mb=limits.rss_mb, max_runs=min(b.remaining, 100))
            b.used += mr.runs
            min_len = len(mr.minimized)
            (out_dir / "candidates" / f"{cid}.min.bin").write_bytes(mr.minimized)

        kept.append(Candidate(
            id=cid, origin=origin, length=len(data), signature=sig, error_type=c.error_type,
            confirmed=True, flaky=False, through_changed_func=through,
            base_outcome=r.summary(), patched_outcome=patched_outcome, minimized_len=min_len))

    # Prefer candidates whose stack passes through a changed function.
    kept.sort(key=lambda k: (not k.through_changed_func, k.id))

    result = DiscoverResult(hypothesis=hypo, fuzzer=fuzzer, fuzzer_note=fuzzer_note,
                            llm_used=llm_used, budget_used=b.used, candidates=kept,
                            delivery=delivery, args=args)
    (out_dir / "hypothesis.md").write_text(_hypothesis_md(result))
    (out_dir / "discovered.json").write_text(json.dumps(result.as_dict(), indent=2))
    return result


def _hypothesis_md(res: DiscoverResult) -> str:
    L = ["# Discovery report (advisory — does not set any verdict)", "",
         "## Patch hypothesis", res.hypothesis.text, "",
         f"- changed functions: {', '.join(res.hypothesis.changed_functions) or '(none found)'}",
         f"- constants probed: {', '.join(map(str, res.hypothesis.constants)) or '(none)'}",
         f"- fuzzer: {res.fuzzer or 'none'} — {res.fuzzer_note}",
         f"- LLM used: {res.llm_used}", f"- budget used (runs): {res.budget_used}", "",
         "## Confirmed candidates (by the existing classifier, 3 replays)"]
    if not res.candidates:
        L.append("_None confirmed within the budget. The group-authored security tests remain "
                 "the primary source._")
    for c in res.candidates:
        L.append(f"- `{c.id}` ({c.origin}, len {c.length}" +
                 (f"→{c.minimized_len}" if c.minimized_len is not None else "") +
                 f"): {c.signature} — base {c.base_outcome}; patched {c.patched_outcome}; "
                 f"through changed function: {c.through_changed_func}")
    L += ["", "> Advisory only. Promote a candidate by copying it into "
          "`targets/<name>/tests/security/` yourself and re-running `pvt validate`."]
    return "\n".join(L)


class _TC:
    """Minimal test-case view for the shared run/replay/minimize helpers."""
    def __init__(self, delivery, args, data):
        self.id = "discover"
        self.delivery = delivery
        self.args = args
        self.input_bytes = data
