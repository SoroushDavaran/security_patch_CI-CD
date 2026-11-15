"""Report rendering: a structured JSON (the source of truth) and a short Markdown summary (3.9, R20).

The JSON keeps every finding and flag regardless of the exit code; the Markdown leads with the
verdict and reason, then findings, functional results and hardening. The required top-level JSON keys
are listed here and asserted by a test so the contract is documented and checked (R20).
"""
from __future__ import annotations

import json

TOOL_VERSION = "1.0.0"

REQUIRED_TOP_KEYS = [
    "tool_version", "target", "inputs", "environment", "builds", "test_runs",
    "findings", "functional", "hardening", "flags", "exit_code", "exit_label", "reasons",
]

# Caveats that must always appear (R19).
HARDENING_CAVEATS = [
    "PIE does not prove ASLR is enabled at runtime.",
    "A stack-canary symbol does not mean every function is protected.",
]


def dump_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=False)


def _fmt_flags(flags: dict) -> str:
    on = [k for k, v in flags.items() if v]
    return ", ".join(on) if on else "none"


def render_markdown(report: dict) -> str:
    L: list[str] = []
    ex = report["exit_code"]
    label = report.get("exit_label", "")
    L.append(f"# Patch validation report — {report['target']}")
    L.append("")
    L.append(f"**Verdict: exit {ex} ({label})**")
    reasons = report.get("reasons") or []
    if reasons:
        L.append("")
        L.append("Reasons:")
        for r in reasons:
            L.append(f"- {r}")
    L.append("")
    L.append(f"Flags raised: {_fmt_flags(report['flags'])}. "
             f"Exit-code priority is 30 > 10 > 20 > 40 > 0.")

    # Inputs / versions
    inp = report.get("inputs", {})
    L.append("")
    L.append("## Versions")
    L.append(f"- repo: `{inp.get('repo','')}`")
    base_commit = (inp.get("base_commit") or "")[:12]
    L.append(f"- base: `{inp.get('base_rev','')}` → commit `{base_commit}`")
    patched_desc = inp.get("patched_rev") or inp.get("patch_file") or ""
    patched_commit = (inp.get("patched_commit") or "")[:12]
    L.append(f"- patched: `{patched_desc}` → commit `{patched_commit}`")
    if inp.get("patch_sha256"):
        L.append(f"- patch file SHA-256: `{inp['patch_sha256']}`")

    # Findings
    L.append("")
    L.append("## Findings")
    findings = report.get("findings") or []
    if not findings:
        L.append("_No confirmed security findings._")
    for f in findings:
        rel = f.get("relation", {})
        L.append(f"- **{f.get('status')}** — `{f.get('signature')}` "
                 f"(type {f.get('error_type')}, via {f.get('mechanism')}, input {f.get('input_id')})")
        L.append(f"  - relation to patch: **{rel.get('relation','unknown')}**"
                 + (f" — {'; '.join(rel.get('evidence', []))}" if rel.get("evidence") else ""))
        if f.get("minimized_len") is not None:
            L.append(f"  - minimized input: {f['original_len']} → {f['minimized_len']} bytes; "
                     f"bundle `{f.get('bundle','')}`")
        if f.get("replays"):
            rp = f["replays"]
            L.append(f"  - replays: {'FLAKY' if rp.get('flaky') else 'stable'} "
                     f"({len(rp.get('replays', []))} runs)")

    # Functional
    L.append("")
    L.append("## Functional / boundary / invalid tests")
    for fr in report.get("functional") or []:
        verdict = "regression" if fr.get("is_regression") else (
            "ok" if fr.get("base_pass") and fr.get("patched_pass") else "inconclusive")
        L.append(f"- `{fr['id']}` ({fr.get('kind')}): base={'pass' if fr.get('base_pass') else 'fail'}, "
                 f"patched={'pass' if fr.get('patched_pass') else 'fail'} → {verdict}")
        for profile, result in fr.get("profiles", {}).items():
            base = "pass" if result["base_pass"] else "fail"
            patched = "pass" if result["patched_pass"] else "fail"
            outcome = " (incomplete)" if not result["complete"] else ""
            L.append(f"  - {profile}: base={base}, patched={patched}{outcome}")

    # Hardening
    L.append("")
    L.append("## Hardening (release build)")
    hd = report.get("hardening", {})
    for ver in ("base", "patched"):
        rep = hd.get(ver)
        if not rep:
            continue
        props = rep.get("properties", {})
        cells = ", ".join(f"{k}={v['value']}" for k, v in props.items())
        L.append(f"- {ver}: {cells}" + (f"  _(error: {rep['error']})_" if rep.get("error") else ""))
    if hd.get("warnings"):
        L.append("")
        L.append("**Hardening warnings:**")
        for w in hd["warnings"]:
            L.append(f"- {w}")
    L.append("")
    for c in HARDENING_CAVEATS:
        L.append(f"> {c}")
    L.append("")
    return "\n".join(L)
