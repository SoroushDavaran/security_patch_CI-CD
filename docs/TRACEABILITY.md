# TRACEABILITY — requirements R1–R31

One row per requirement: component that satisfies it, how it is verified, the test, the evidence
file, and status. Status mirrors `PROGRESS.md` (pending until run with saved evidence).

| Req | What it requires (short) | Component | Verified by | Test | Evidence | Status |
|---|---|---|---|---|---|---|
| R1 | C/C++ ELF targets; input via file/argv/stdin | `targets/*/target.yaml`, `run.py` | targets build to ELF; delivery modes exercised | e2e | docs/evidence | pending |
| R2 | Dynamic execution mandatory | `run.py` | all verdicts come from runs | all | docs/evidence | pending |
| R3 | Generality: new target = config only | `config.py`, `target.yaml` | no target identifiers in `src/` | grep test | — | pending |
| R4 | Functional criterion defined before eval, independent | `ORACLE.md`, config tests | oracle_source cited per test | review | ORACLE.md | pending |
| R5 | Take base, patched, diff; compare | `cli.py`, `build.py`, `correlate.py` | validate run | e2e | docs/evidence | pending |
| R6 | Relate each finding to patch changes | `correlate.py` | stack/diff matching; unknown when weak | unit+e2e | — | pending |
| R7 | Classify Fixed/Incomplete/New/Regression/Inconclusive | `verdict.py` | status rules | unit | — | pending |
| R8 | Run every trigger on both versions | `cli.py` | both versions, both builds | e2e | docs/evidence | pending |
| R9 | Regression = base ok (ref) & patched violates | `verdict.py` | oracle on both | e2e | docs/evidence | pending |
| R10 | Functional + boundary + invalid tests | `target.yaml`, `run.py` | test sets run | e2e | docs/evidence | pending |
| R11 | Per error: type / mechanism / termination | `classify.py` | sanitizer+signal parse | unit | — | pending |
| R12 | Release vs sanitized kept separate | `build.py`, `report.py` | two builds, no mixing | unit+e2e | — | pending |
| R13 | Documented test sets, same settings both versions | `target.yaml`, `run.py` | identical limits | e2e | docs/evidence | pending |
| R14 | Reproducer bundle (input, hashes, env, cmd); 3 replays, flaky | `repro.py` | bundle contents; replay | e2e | docs/evidence | pending |
| R15 | Auto minimization; "same signature" predicate | `minimize.py` | ddmin; not nonzero-exit | unit+e2e | docs/evidence | pending |
| R16 | Minimized → regression corpus, checked later | `repro.py`, `cli.py` | 2nd run picks up corpus | e2e | docs/evidence | pending |
| R17 | NX/PIE/RELRO/canary on release build, evidence | `hardening.py` | pyelftools; readelf cross-check | unit | docs/evidence | pending |
| R18 | Warn on unintended protection change | `hardening.py` | base vs patched compare | unit+e2e | — | pending |
| R19 | No ASLR/all-functions claims | `report.py` | fixed caveat text | review | report | pending |
| R20 | CLI; readable summary + structured JSON | `cli.py`, `report.py` | both outputs produced | e2e | examples/reports | pending |
| R21 | Exit codes 0/10/20/30/40 per table | `verdict.py`, `cli.py` | mapping | unit | — | pending |
| R22 | Priority 30>10>20>40>0; all findings kept in JSON | `verdict.py` | 16 flag combos | unit | — | pending |
| R23 | Pipeline file runs the tool | `.github/workflows/pvt.yml` | CI config | CI | — | pending |
| R24 | Two programs, ≥1 real; approvals noted | `targets/` | A=jq (CVE), B=? | review | VERSIONS.md | pending |
| R25 | Four versions each (base/correct/incomplete/regression) | `targets/*/patches` | e2e exit 0/10/20 | e2e | docs/evidence | pending |
| R26 | Defense: unseen patches, name-independent | step 5 artifacts | renamed-run test | e2e | docs/evidence | pending |
| R27 | Isolated env, limits, authorized only | `run.py`, `Dockerfile` | container + rlimits | e2e | — | pending |
| R28 | Validation logic no LLM; deterministic | whole `src/` | repeat-run equality | e2e | docs/evidence | pending |
| R29 | Deliverables complete | repo | file presence | audit | FINAL_AUDIT | pending |
| R30 | Modular, independently runnable | `src/pvt/` | module unit tests | unit | — | pending |
| R31 | Per-member small-change demonstrations | `docs/DEFENSE.md` | each change + test cmd | review | DEFENSE | pending |
