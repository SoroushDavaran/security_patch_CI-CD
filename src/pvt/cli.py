"""Command-line entry point: `pvt validate` and `pvt replay`.

validate builds the base and patched versions (release + sanitized, each in its own worktree), runs
every security trigger and every functional/boundary/invalid test on both versions in both builds,
classifies and correlates the findings, minimizes confirmed errors into reproducer bundles and the
regression corpus, checks hardening, and emits a JSON + Markdown report plus an exit code
(priority 30 > 10 > 20 > 40 > 0). Any unhandled exception is treated as a tool/environment error and
mapped to exit 30, never to a vulnerability verdict or a passing patch.
"""
from __future__ import annotations

import argparse
import re
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path

from . import report as report_mod
from .build import Builder, BuildError
from .classify import MECH_NONE, Classification, classify
from .config import load_target, ConfigError, RunLimits
from .correlate import parse_diff, correlate
from .hardening import analyze as hardening_analyze, compare as hardening_compare, CAVEATS
from .minimize import minimize
from .repro import (run_replays, write_bundle, add_to_corpus, load_corpus, load_manifest)
from .run import run_once, RunError, RunResult
from .verdict import (compute_verdict, Finding, FunctionalResult, EXIT_BUILD_CONFIG, EXIT_INCONCLUSIVE)


# ---- a uniform "input to run" (security test cases and corpus entries) ------
@dataclass
class InputSpec:
    id: str
    delivery: str
    args: list[str]
    input_bytes: bytes
    source: str            # "config" or "corpus"
    corpus_signature: str | None = None
    expect_stdout: str | None = None
    expect_exit: int | None = None
    expect_stdout_regex: str | None = None


def _sanitized_timeout(limits: RunLimits) -> float:
    return limits.timeout_sec * limits.sanitized_timeout_factor


def _run(binary, spec, profile, limits):
    t = _sanitized_timeout(limits) if profile == "sanitized" else limits.timeout_sec
    r = run_once(binary, spec.args, delivery=spec.delivery, input_bytes=spec.input_bytes,
                 profile=profile, timeout_sec=t, cpu_sec=limits.cpu_sec,
                 fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb, input_desc=spec.id)
    return r, classify(r)


def _oracle_pass(run_result, tc) -> bool:
    """Decide whether a run meets the oracle for a functional/boundary/invalid test."""
    if tc.expect_exit is not None and run_result.exit_code != tc.expect_exit:
        return False
    out = run_result.stdout.decode(errors="replace")
    # Normalize a single kind of trailing newline difference: most CLIs emit a trailing "\n" that an
    # oracle need not encode. Internal newlines (e.g. between records) are preserved.
    if tc.expect_stdout is not None and out.rstrip("\n") != tc.expect_stdout.rstrip("\n"):
        return False
    if tc.expect_stdout_regex is not None and not re.search(tc.expect_stdout_regex, out):
        return False
    return True


def _run_issue(run: RunResult, classification: Classification, *,
               corroborated: bool = False) -> str | None:
    if run.timed_out or run.rlimit_hit:
        return f"run did not complete ({run.summary()})"
    if classification.confirmed:
        if classification.signature is None and not corroborated:
            return "confirmed error has no comparable signature"
    elif run.terminated_by_signal or classification.mechanism != MECH_NONE:
        return classification.detail or run.summary()
    return None


def _profile_report(sanitized: tuple[RunResult, Classification],
                    release: tuple[RunResult, Classification]) -> dict:
    san_run, san_classification = sanitized
    rel_run, rel_classification = release
    return {
        "sanitized": san_run.summary(),
        "release": rel_run.summary(),
        "classification": san_classification.as_dict(),
        "profiles": {
            "sanitized": {**san_run.as_dict(), "classification": san_classification.as_dict()},
            "release": {**rel_run.as_dict(), "classification": rel_classification.as_dict()},
        },
    }


def _security_run_issue(sanitized: tuple[RunResult, Classification],
                        release: tuple[RunResult, Classification]) -> str | None:
    san_run, san_classification = sanitized
    rel_run, rel_classification = release
    issue = _run_issue(san_run, san_classification)
    if issue:
        return f"sanitized: {issue}"
    corroborated = (san_classification.confirmed
                    and san_classification.error_type == rel_classification.error_type)
    issue = _run_issue(rel_run, rel_classification, corroborated=corroborated)
    return f"release: {issue}" if issue else None


def _oracle_run(binary, spec, profile, limits, tc):
    run, classification = _run(binary, spec, profile, limits)
    issue = _run_issue(run, classification)
    if not issue and classification.confirmed:
        issue = f"runtime checker reported {classification.error_type}"
    passed = not issue and _oracle_pass(run, tc)
    return passed, issue, {**run.as_dict(), "classification": classification.as_dict()}


def _diff_text(builder: Builder, base_commit: str, patched_commit: str) -> str:
    from .build import _git
    return _git(["diff", "--no-color", base_commit, patched_commit], builder.repo)


def cmd_validate(args) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    bundles_dir = out_dir / "bundles"
    work_dir = out_dir / "work"
    regression_root = Path(args.regression).resolve() if args.regression else \
        (Path(args.target).resolve().parents[1] / "regression")

    # --- config & build (failures here are exit 30) ---
    try:
        cfg = load_target(args.target)
    except ConfigError as e:
        return _fail_build(out_dir, cfg_name=str(args.target), msg=f"config error: {e}")

    builder = Builder(Path(args.repo), args.base, work_dir)
    try:
        base_commit, _ = builder.resolve_commit(rev=args.base)
        if args.patch:
            patched_commit, patch_sha = builder.resolve_commit(patch_file=args.patch)
        else:
            patched_commit, patch_sha = builder.resolve_commit(rev=args.patched)
        base_build = builder.build_version("base", base_commit, None, cfg)
        patched_build = builder.build_version("patched", patched_commit, patch_sha, cfg)
    except (BuildError, RunError) as e:
        builder.cleanup()
        return _fail_build(out_dir, cfg_name=cfg.name, msg=f"build error: {e}",
                           extra={"base_commit": locals().get("base_commit")})

    try:
        diff_text = _diff_text(builder, base_commit, patched_commit)
    except BuildError:
        diff_text = ""
    diff = parse_diff(diff_text, source_root=patched_build.binaries["sanitized"].worktree)

    limits = cfg.limits
    base_san = base_build.binaries["sanitized"].path
    base_rel = base_build.binaries["release"].path
    patched_san = patched_build.binaries["sanitized"].path
    patched_rel = patched_build.binaries["release"].path

    # --- assemble the inputs to run: config security tests + regression corpus ---
    specs: list[InputSpec] = []
    for tc in cfg.security_tests():
        specs.append(InputSpec(tc.id, tc.delivery, tc.args, tc.input_bytes, "config"))
    for ce in load_corpus(regression_root, cfg.name):
        specs.append(InputSpec(f"corpus:{ce.id}", ce.delivery, ce.args, ce.input_bytes,
                               "corpus", ce.signature, expect_stdout=ce.expect_patch_stdout,
                               expect_exit=ce.expect_patch_exit))
    # Optional: advisory inputs from `pvt discover` (only when the user opts in). They run through the
    # exact same pipeline as any other security input; nothing about discover bypasses the verdict.
    if getattr(args, "with_discovered", None):
        for dspec in _load_discovered(Path(args.with_discovered)):
            specs.append(dspec)

    base_findings: list[Finding] = []
    patched_findings: list[Finding] = []
    report_findings: list[dict] = []
    test_runs: list[dict] = []
    incomplete_checks: list[str] = []

    for spec in specs:
        b_r, b_c = _run(base_san, spec, "sanitized", limits)
        br_r, br_c = _run(base_rel, spec, "release", limits)
        p_r, p_c = _run(patched_san, spec, "sanitized", limits)
        pr_r, pr_c = _run(patched_rel, spec, "release", limits)
        test_runs.append({
            "input_id": spec.id, "source": spec.source,
            "base": _profile_report((b_r, b_c), (br_r, br_c)),
            "patched": _profile_report((p_r, p_c), (pr_r, pr_c)),
        })
        base_issue = _security_run_issue((b_r, b_c), (br_r, br_c))
        patched_issue = _security_run_issue((p_r, p_c), (pr_r, pr_c))
        for issue, findings in ((base_issue, base_findings), (patched_issue, patched_findings)):
            if issue:
                findings.append(Finding("", "", "", spec.id, confirmed=False, detail=issue))

        base_sig = b_c.signature.key() if b_c.confirmed and b_c.signature else None
        patched_sig = p_c.signature.key() if p_c.confirmed and p_c.signature else None
        base_replays = None
        if base_sig:
            base_replays = run_replays(
                base_san, _spec_tc(spec), timeout_sec=_sanitized_timeout(limits),
                cpu_sec=limits.cpu_sec, fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb)
            if base_replays.stable_signature != base_sig:
                base_findings.append(Finding(base_sig, b_c.error_type or "", b_c.mechanism,
                                             spec.id, confirmed=False, detail="flaky base error"))
                base_replays = None

        if spec.corpus_signature and (not base_replays or base_sig != spec.corpus_signature):
            incomplete_checks.append(f"{spec.id} did not reproduce its expected base signature")
        if (spec.expect_stdout is not None or spec.expect_exit is not None) and not _oracle_pass(pr_r, spec):
            incomplete_checks.append(f"{spec.id} did not meet its patched release expectation")

        if base_replays:
            sig = base_sig
            differs = not patched_issue and patched_sig != sig
            rel = correlate(diff, b_r.asan_log + "\n" + b_r.ubsan_log, differs)

            # Minimize on the base sanitized build, then replay the minimized input.
            mres = minimize(base_san, _spec_tc(spec), sig, spec.input_bytes,
                            timeout_sec=_sanitized_timeout(limits), cpu_sec=limits.cpu_sec,
                            fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb)
            min_replays = run_replays(base_san, _spec_tc(spec), input_bytes=mres.minimized,
                                      timeout_sec=_sanitized_timeout(limits), cpu_sec=limits.cpu_sec,
                                      fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb)
            bundle = bundles_dir / f"{cfg.name}_{_safe(spec.id)}"
            write_bundle(bundle, target_name=cfg.name, test_id=spec.id, version_label="base",
                         commit=base_commit, binary_info=base_build.binaries["sanitized"],
                         delivery=spec.delivery, args=spec.args, env=b_r.env,
                         classification=b_c, run_result=b_r,
                         original_input=spec.input_bytes, minimized_input=mres.minimized,
                         replays=base_replays)
            # Grow the regression corpus (skip duplicates).
            add_to_corpus(regression_root, cfg.name, _safe(spec.id),
                          minimized_input=mres.minimized, signature=sig,
                          error_type=b_c.error_type or "", delivery=spec.delivery, args=spec.args)

            base_findings.append(Finding(sig, b_c.error_type or "", b_c.mechanism, spec.id, True))
            report_findings.append({
                "input_id": spec.id, "signature": sig, "error_type": b_c.error_type,
                "version": "base",
                "mechanism": b_c.mechanism, "termination": b_r.summary(),
                "relation": rel.as_dict(),
                "original_len": len(spec.input_bytes), "minimized_len": len(mres.minimized),
                "bundle": str(bundle), "replays": base_replays.as_dict(),
                "minimized_replays": min_replays.as_dict(),
                "status": None,   # filled after verdict
            })

        # Patched finding: confirmed error on patched (for NEW_ISSUE / INCOMPLETE).
        if patched_sig and (not base_sig or base_replays):
            p_replays = run_replays(patched_san, _spec_tc(spec), timeout_sec=_sanitized_timeout(limits),
                                    cpu_sec=limits.cpu_sec, fsize_mb=limits.fsize_mb, rss_mb=limits.rss_mb)
            if p_replays.stable_signature != patched_sig:
                patched_findings.append(Finding(patched_sig, p_c.error_type or "",
                                                p_c.mechanism, spec.id, confirmed=False,
                                                detail="flaky patched error"))
            else:
                patched_findings.append(Finding(patched_sig, p_c.error_type or "",
                                                p_c.mechanism, spec.id, confirmed=True))
                if not base_replays or base_sig != patched_sig:
                    relation = correlate(diff, p_r.asan_log + "\n" + p_r.ubsan_log,
                                         not base_issue and base_sig != patched_sig)
                    report_findings.append({
                        "input_id": spec.id, "version": "patched", "signature": patched_sig,
                        "error_type": p_c.error_type, "mechanism": p_c.mechanism,
                        "termination": p_r.summary(), "relation": relation.as_dict(),
                        "replays": p_replays.as_dict(),
                    })

    # --- functional / boundary / invalid oracle on corresponding builds ---
    functional_results: list[FunctionalResult] = []
    functional_report: list[dict] = []
    for tc in cfg.oracle_tests():
        spec = _tc_spec(tc)
        profiles = {}
        for profile, base_binary, patched_binary in (
            ("release", base_rel, patched_rel), ("sanitized", base_san, patched_san),
        ):
            base_pass, base_issue, base_result = _oracle_run(base_binary, spec, profile, limits, tc)
            patched_pass, patched_issue, patched_result = _oracle_run(
                patched_binary, spec, profile, limits, tc)
            checks = {"base": [base_result], "patched": [patched_result]}
            issues = [issue for issue in (base_issue, patched_issue) if issue]
            if profile == "release" and tc.kind in {"functional", "boundary"} and (
                base_pass and not patched_pass and not issues
            ):
                # Keep the confirmation runs for release behavior regressions.
                base_rechecks = [_oracle_run(base_binary, spec, profile, limits, tc) for _ in range(3)]
                patch_rechecks = [_oracle_run(patched_binary, spec, profile, limits, tc) for _ in range(3)]
                checks["base"].extend(result for _, _, result in base_rechecks)
                checks["patched"].extend(result for _, _, result in patch_rechecks)
                base_pass = all(passed for passed, _, _ in base_rechecks)
                patched_pass = any(passed for passed, _, _ in patch_rechecks)
                issues.extend(issue for _, issue, _ in base_rechecks + patch_rechecks if issue)
                if patched_pass or not base_pass:
                    issues.append("oracle outcomes differed across runs")
            detail = f"{tc.id} ({profile}): {', '.join(issues)}" if issues else ""
            fr = FunctionalResult(tc.id, tc.kind, base_pass, patched_pass, detail,
                                  profile=profile, complete=not issues)
            functional_results.append(fr)
            profiles[profile] = {"base_pass": base_pass, "patched_pass": patched_pass,
                                 "is_regression": fr.is_regression, "complete": fr.complete,
                                 "runs": checks}
        functional_report.append({
            "id": tc.id, "kind": tc.kind, "profiles": profiles,
            "base_pass": all(result["base_pass"] for result in profiles.values()),
            "patched_pass": all(result["patched_pass"] for result in profiles.values()),
            "is_regression": any(result["is_regression"] for result in profiles.values()),
        })

    # --- hardening on release builds ---
    hard_base = hardening_analyze(base_rel)
    hard_patched = hardening_analyze(patched_rel)
    hard_warnings = hardening_compare(hard_base, hard_patched)
    if hard_warnings and diff:
        build_files = [f for f in diff.files if f.endswith((".mk", "Makefile", ".am", "configure", ".sh"))]
        if build_files:
            hard_warnings = [w + f" (build files changed: {', '.join(build_files)})" for w in hard_warnings]
    if hard_base.error or hard_patched.error:
        incomplete_checks.append("hardening check did not complete on one build")

    # --- verdict ---
    v = compute_verdict(base_findings=base_findings, patched_findings=patched_findings,
                        functional=functional_results,
                        inconclusive_reasons=incomplete_checks)
    # Attach statuses back to report findings by signature.
    status_by_sig = {s.signature: s.status.value for s in v.statuses if s.signature}
    for rf in report_findings:
        rf["status"] = status_by_sig.get(rf["signature"], "INCONCLUSIVE")

    report = {
        "tool_version": report_mod.TOOL_VERSION,
        "target": cfg.name,
        "inputs": {
            "repo": str(Path(args.repo).resolve()), "base_rev": args.base,
            "patched_rev": args.patched, "patch_file": args.patch,
            "base_commit": base_commit, "patched_commit": patched_commit, "patch_sha256": patch_sha,
        },
        "environment": {"tool": "pvt", "isolation": "process group + rlimits + fixed env"
                        + (" (run inside container for full isolation)")},
        "builds": {
            "base": _build_meta(base_build), "patched": _build_meta(patched_build),
        },
        "test_runs": test_runs,
        "findings": report_findings,
        "statuses": v.as_dict()["statuses"],
        "functional": functional_report,
        "hardening": {"base": hard_base.as_dict(), "patched": hard_patched.as_dict(),
                      "warnings": hard_warnings, "caveats": CAVEATS},
        "flags": v.flags.as_dict(),
        "exit_code": v.exit_code,
        "exit_label": v.label,
        "reasons": v.reasons,
    }

    (out_dir / "report.json").write_text(report_mod.dump_json(report), encoding="utf-8")
    md = report_mod.render_markdown(report)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    builder.cleanup()
    print(md)
    print(f"\n[pvt] report written to {out_dir/'report.json'} and {out_dir/'report.md'}")
    return v.exit_code


# ---- small adapters so InputSpec and TestCase share the run helpers ----
class _TCView:
    def __init__(self, spec: InputSpec):
        self.id = spec.id; self.delivery = spec.delivery; self.args = spec.args
        self.input_bytes = spec.input_bytes


def _spec_tc(spec: InputSpec):
    return _TCView(spec)


def _tc_spec(tc):
    return InputSpec(tc.id, tc.delivery, tc.args, tc.input_bytes, "config")


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)


def _load_discovered(ddir: Path) -> list[InputSpec]:
    """Load advisory candidate inputs produced by `pvt discover` (its --out directory)."""
    specs: list[InputSpec] = []
    meta = ddir / "discovered.json"
    delivery, cargs = "stdin", []
    if meta.is_file():
        d = __import__("json").loads(meta.read_text())
        delivery = d.get("delivery", "stdin")
        cargs = d.get("args", [])
    cdir = ddir / "candidates"
    if cdir.is_dir():
        for p in sorted(cdir.glob("cand*.bin")):
            if p.name.endswith(".min.bin"):
                continue
            specs.append(InputSpec(f"discovered:{p.stem}", delivery, cargs,
                                   p.read_bytes(), "discovered"))
    return specs


def _build_meta(vb) -> dict:
    return {
        "commit": vb.commit, "patch_sha256": vb.patch_sha256,
        "binaries": {prof: {"sha256": bi.sha256, "compiler": bi.compiler,
                            "compiler_version": bi.compiler_version,
                            "cflags": bi.cflags, "ldflags": bi.ldflags}
                     for prof, bi in vb.binaries.items()},
    }


def _fail_build(out_dir: Path, *, cfg_name: str, msg: str, extra: dict | None = None) -> int:
    rep = {
        "tool_version": report_mod.TOOL_VERSION, "target": cfg_name,
        "inputs": extra or {}, "environment": {}, "builds": {}, "test_runs": [],
        "findings": [], "statuses": [], "functional": [], "hardening": {},
        "flags": {"build_config_error": True, "security_failure": False,
                  "functional_regression": False, "inconclusive": False},
        "exit_code": EXIT_BUILD_CONFIG, "exit_label": "BUILD_OR_CONFIG_ERROR", "reasons": [msg],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(report_mod.dump_json(rep), encoding="utf-8")
    (out_dir / "report.md").write_text(report_mod.render_markdown(rep), encoding="utf-8")
    print(f"[pvt] BUILD_OR_CONFIG_ERROR (exit 30): {msg}", file=sys.stderr)
    return EXIT_BUILD_CONFIG


def cmd_replay(args) -> int:
    bundle = Path(args.bundle).resolve()
    manifest = load_manifest(bundle)
    binary = bundle / "binary"
    data = (bundle / "input.bin").read_bytes()
    spec = InputSpec(manifest["test_id"], manifest["delivery"], manifest["args"], data, "bundle")
    target_sig = manifest.get("signature")
    print(f"[pvt replay] {manifest['target']}/{manifest['test_id']} expecting {target_sig}")
    ok = True
    for i in range(3):
        r = run_once(binary, spec.args, delivery=spec.delivery, input_bytes=data, profile="sanitized",
                     timeout_sec=30, cpu_sec=30, fsize_mb=64, rss_mb=2048)
        c = classify(r)
        sig = c.signature.key() if (c.confirmed and c.signature) else None
        match = sig == target_sig
        ok = ok and match
        print(f"  replay {i+1}: {r.summary()} sig={sig} {'OK' if match else 'MISMATCH'}")
    print("[pvt replay] REPRODUCED" if ok else "[pvt replay] NOT reproduced")
    return 0 if ok else 1


def cmd_discover(args) -> int:
    from . import discover as discover_mod
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = load_target(args.target)
    builder = Builder(Path(args.repo), args.base, out_dir / "work")
    try:
        base_commit, _ = builder.resolve_commit(rev=args.base)
        if args.patch:
            patched_commit, _ = builder.resolve_commit(patch_file=args.patch)
        else:
            patched_commit, _ = builder.resolve_commit(rev=args.patched)
        base_bin = builder.build("base", base_commit, "sanitized", cfg)
        patched_bin = builder.build("patched", patched_commit, "sanitized", cfg)
    except (BuildError, RunError) as e:
        builder.cleanup()
        print(f"[pvt discover] build error: {e}", file=sys.stderr)
        return EXIT_BUILD_CONFIG
    try:
        diff_text = _diff_text(builder, base_commit, patched_commit)
    except BuildError:
        diff_text = ""

    # Seeds: the target's own non-security inputs (valid/boundary/invalid). Delivery/args: the
    # interface the target's security triggers use (not their contents).
    seeds = [tc.input_bytes for tc in cfg.oracle_tests() if tc.input_bytes]
    sec = cfg.security_tests()[0]
    input_desc = f"delivery={sec.delivery}; args={sec.args}"

    res = discover_mod.discover(
        base_sanitized=base_bin.path, patched_sanitized=patched_bin.path,
        diff_text=diff_text, source_root=patched_bin.worktree, seeds=seeds,
        delivery=sec.delivery, args=sec.args, limits=cfg.limits, out_dir=out_dir,
        budget=args.budget, seed=args.seed, use_llm=args.llm, input_desc=input_desc)
    builder.cleanup()

    print(f"[pvt discover] hypothesis: {res.hypothesis.text}")
    print(f"[pvt discover] fuzzer: {res.fuzzer or 'none'} ({res.fuzzer_note})")
    print(f"[pvt discover] confirmed candidates: {len(res.candidates)} "
          f"(budget used {res.budget_used})")
    for c in res.candidates:
        print(f"  {c.id}: {c.signature} len={c.length}"
              + (f"->{c.minimized_len}" if c.minimized_len is not None else "")
              + f" base={c.base_outcome} patched={c.patched_outcome} "
              f"through_changed_func={c.through_changed_func}")
    print(f"[pvt discover] advisory only — see {out_dir/'discovered.json'} and "
          f"{out_dir/'hypothesis.md'}; promote by copying into the target's tests/security and "
          f"re-running validate (optionally: validate --with-discovered {out_dir}).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pvt", description="Security patch validation & regression testing")
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="validate a patch against a target")
    v.add_argument("--target", required=True, help="path to target.yaml")
    v.add_argument("--repo", required=True, help="git repo containing the versions")
    v.add_argument("--base", required=True, help="base revision")
    g = v.add_mutually_exclusive_group(required=True)
    g.add_argument("--patched", help="patched revision")
    g.add_argument("--patch", help="patch/diff file applied to base")
    v.add_argument("--out", required=True, help="output directory for the report and bundles")
    v.add_argument("--regression", help="regression corpus root (default: <target>/../regression)")
    v.add_argument("--with-discovered", dest="with_discovered",
                   help="also run advisory candidate inputs from a `pvt discover` --out directory")
    v.set_defaults(func=cmd_validate)

    r = sub.add_parser("replay", help="replay a reproducer bundle")
    r.add_argument("bundle", help="bundle directory")
    r.set_defaults(func=cmd_replay)

    d = sub.add_parser("discover", help="advisory: propose candidate triggering inputs from the patch")
    d.add_argument("--target", required=True, help="path to target.yaml")
    d.add_argument("--repo", required=True, help="git repo containing the versions")
    d.add_argument("--base", required=True, help="base revision")
    dg = d.add_mutually_exclusive_group(required=True)
    dg.add_argument("--patched", help="patched revision")
    dg.add_argument("--patch", help="patch/diff file applied to base")
    d.add_argument("--out", required=True, help="output directory for candidates and the hypothesis")
    d.add_argument("--budget", type=int, default=200, help="max number of runs (default 200)")
    d.add_argument("--seed", type=int, default=0, help="deterministic seed (default 0)")
    d.add_argument("--llm", action="store_true", help="use DEEPSEEK_API_KEY for hypothesis help (off by default)")
    d.set_defaults(func=cmd_discover)
    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as error:
        traceback.print_exc()
        if args.func is cmd_validate:
            try:
                return _fail_build(Path(args.out), cfg_name=str(args.target), msg=str(error))
            except OSError:
                traceback.print_exc()
        print("[pvt] unhandled error -> BUILD_OR_CONFIG_ERROR (exit 30)", file=sys.stderr)
        return EXIT_BUILD_CONFIG


if __name__ == "__main__":
    sys.exit(main())
