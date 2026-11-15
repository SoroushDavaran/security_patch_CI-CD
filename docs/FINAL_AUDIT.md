# FINAL AUDIT (R1–R31)

This document records an earlier run from before the verdict and reporting corrections.
The captures under `docs/evidence/audit/` demonstrate the scenarios exercised in that run.
Later review identified gaps in mandatory-check handling, oracle coverage, and reporting
for patched-only findings. The archived scenario results apply to the revision tested there.

## Problems found
### Follow-up cross-check against the original assignment text (added later)
The original Persian assignment is now available as text (`docs/code_artifact.txt`) and was
cross-checked directly (`docs/ASSIGNMENT_CROSSCHECK_FA.md`). The restatement in MASTER_PROMPT.md
matched the original. **Two deliverables were effectively missing from the repository and are now
fixed** (so an earlier "pass" on them was overstated — corrected here):
1. **CI pipeline file not committed.** A `.*` rule in `.gitignore` was ignoring the whole `.github/`
   directory, so `.github/workflows/pvt.yml` (R23, a required deliverable) was never tracked. The
   `.gitignore` rule was fixed and the file committed.
2. **No sample reproducer bundle committed.** Bundles were only produced at runtime. A self-contained
   sample per target is now committed under `examples/bundles/` and verified with `pvt replay`
   (REPRODUCED).

### Test/behavior regressions
**None this run.** Nothing regressed: the `discover` command and the rebuilt `ui/` did not break a
test, change an exit code, or make the anti-hardcoding grep fail.
- `make test` (unit + integration): **67 passed** (`docs/evidence/audit/make_test.txt`).
- Whole suite `pytest tests` (incl. slow e2e: real jq/recsum validate, discover flow, UI job):
  **83 passed** (`docs/evidence/audit/pytest_full.txt`).
- `scripts/run_scenarios.sh`: jq and recsum each **correct→0, incomplete→10, regression→20**, plus
  recsum corpus pickup (`docs/evidence/audit/scenarios_run.txt`).
- `scripts/run_unseen.sh`: comment_only→10, caller_fix→0 (relation **linked**), new_issue→10
  (**NEW_ISSUE**), build_break→30, harden_weaken→0 (**hardening warning**)
  (`docs/evidence/audit/unseen_run.txt`).
- Anti-hardcoding grep over `src/`: **clean / no matches** (`docs/evidence/audit/hardcoding_grep.txt`).
- `src/pvt/` imports `ui/`: **none** (`docs/evidence/audit/no_ui_import.txt`).
- Ran with `DEEPSEEK_API_KEY` **unset**; validation path makes no network calls
  (`docs/evidence/audit/offline_no_llm.txt`).

> Note on the assignment text: `docs/assignment.pdf` is not text-extractable in this environment, but
> the original Persian text is now available at `docs/code_artifact.txt` and was cross-checked bund-by-
> bund in `docs/ASSIGNMENT_CROSSCHECK_FA.md`. MASTER_PROMPT.md (the restatement these R-numbers follow)
> matched the original.

## Specific confirmations (requested)
- Both targets: correct→0, incomplete→10, regression→20 — `scenarios_run.txt`.
- Base demonstrates the vulnerability — every validate run reports a confirmed base finding before any
  verdict (`examples/reports/*/report.json` → `findings`, `scenarios_run.txt`).
- Exit-code priority 30 > 10 > 20 > 40 > 0 — `tests/unit/test_verdict.py` (16 combinations) in
  `pytest_full.txt`, and build_break→30 dominating in `unseen_run.txt`.
- All findings/flags stay in the JSON regardless of exit — `examples/reports/jq_incomplete/report.json`
  keeps all 13 keys incl. `findings` (4) and `flags` while exit=10 (`offline_no_llm.txt` capture).
- Anti-hardcoding grep over `src/` clean; `src/pvt/` does not import `ui/`; runs with no network and no
  LLM key — see Problems-found bullets above.

## Table

| Req | Text (one line) | Implemented (file:function) | Command run this run | Result | Evidence | Limitation |
|---|---|---|---|---|---|---|
| R1 | C/C++ ELF targets; input file/argv/stdin | `targets/*/target.yaml`, `run.py:run_once` | run_scenarios.sh | pass | audit/scenarios_run.txt | jq=stdin, recsum=file delivery |
| R2 | Dynamic execution mandatory | `run.py`, `cli.py:cmd_validate` | run_scenarios.sh | pass | audit/scenarios_run.txt | — |
| R3 | Generality; no target knowledge in src | `config.py`; `tests/unit/test_no_hardcoding.py` | grep src/ ; pytest | pass | audit/hardcoding_grep.txt | — |
| R4 | Oracle defined independently | `targets/*/ORACLE.md`; `config.py` (oracle_source required) | pytest tests/unit/test_config.py | pass | audit/make_test.txt | — |
| R5 | Take base, patched, diff | `cli.py:cmd_validate`, `build.py` | run_scenarios.sh | pass | audit/scenarios_run.txt | — |
| R6 | Relate finding to patch | `correlate.py:correlate` | run_unseen.sh (caller_fix) | pass | audit/unseen_run.txt | hunk+brace scan, not full C parser |
| R7 | Classify Fixed/Incomplete/New/Regression/Inconclusive | `verdict.py:compute_verdict` | pytest test_verdict; run_unseen.sh | pass | audit/pytest_full.txt, unseen_run.txt | — |
| R8 | Run triggers on both versions | `cli.py:cmd_validate` | inspect report test_runs | pass | examples/reports/*/report.json | — |
| R9 | Regression = base ok, patched violates | `verdict.py` | run_scenarios.sh (regression→20) | pass | audit/scenarios_run.txt | — |
| R10 | Functional + boundary + invalid tests | `target.yaml`; report `functional` | run_scenarios.sh | pass | examples/reports/*/report.json | — |
| R11 | Per error: type/mechanism/termination | `classify.py:classify` | pytest tests/integration | pass | audit/make_test.txt | 8 crash classes covered |
| R12 | Release vs sanitized separated | `build.py`, `report.py` | run_scenarios.sh | pass | examples/reports (builds, canary vs ASan) | — |
| R13 | Documented test sets, identical settings | `target.yaml`, `ORACLE.md`, `config.RunLimits` | run_scenarios.sh | pass | audit/scenarios_run.txt | — |
| R14 | Reproducer bundle, 3 replays, flaky | `repro.py` | pvt replay examples/bundles/recsum/... | pass | examples/bundles/ (REPRODUCED); audit/pytest_full.txt | — |
| R15 | Auto minimization, same-signature | `minimize.py:ddmin` | pytest test_minimize | pass | audit/make_test.txt; report original→minimized | bounded ddmin |
| R16 | Corpus grown, used by later runs | `repro.py`; `cli.py` | run_scenarios.sh (corpus pickup) | pass | audit/scenarios_run.txt; regression/ | — |
| R17 | NX/PIE/RELRO/canary on release | `hardening.py:analyze` | run_scenarios.sh; inspect report | pass | examples/reports/*/report.json (hardening) | cross-checked vs readelf at bring-up |
| R18 | Warn on weakened protection | `hardening.py:compare` | run_unseen.sh (harden_weaken) | pass | audit/unseen_run.txt | — |
| R19 | No ASLR/all-functions claims | `report.py` (caveats) | pytest test_report | pass | audit/make_test.txt; report.md | — |
| R20 | CLI + JSON + Markdown | `cli.py`, `report.py` | run_scenarios.sh | pass | examples/reports/*/report.{json,md} | — |
| R21 | Exit codes 0/10/20/30/40 | `verdict.py` | scenarios (0/10/20), unseen (30), test_verdict (40) | pass | audit/scenarios_run.txt, unseen_run.txt, pytest_full.txt | — |
| R22 | Priority 30>10>20>40>0 | `verdict.py:exit_code_from_flags` | pytest test_verdict (16 combos) | pass | audit/pytest_full.txt | — |
| R23 | Pipeline file runs the tool | `.github/workflows/pvt.yml` (now committed; was git-ignored) | ran its commands locally (make test + scenarios) | pass | .github/workflows/pvt.yml; audit/make_test.txt, scenarios_run.txt | was previously ignored by `.gitignore`; fixed. GitHub CI not executed this session |
| R24 | Two programs, ≥1 real | `targets/jq` (CVE-2015-8863), `targets/recsum` | run_scenarios.sh | pass | targets/*/VERSIONS.md; scenarios_run.txt | — |
| R25 | Four versions each → 0/10/20 | `targets/*/patches/` | run_scenarios.sh | pass | audit/scenarios_run.txt | — |
| R26 | Name-independence (commit or .diff) | `build.py:resolve_commit`; `cli.py` | run_unseen.sh (renamed), pytest test_renamed | pass | audit/unseen_run.txt, pytest_full.txt | — |
| R27 | Isolated env, limits | `run.py` (rlimits, fixed env, pgroup); `Dockerfile` | every run this session | pass | audit/offline_no_llm.txt; run.py | Docker image present; not rebuilt/run this session |
| R28 | No LLM in logic; deterministic | whole `src/pvt`; `discover.py` (llm off) | ran with key unset; repeat runs identical | pass | audit/offline_no_llm.txt | — |
| R29 | Deliverables complete | repo tree | ls; builds/reports produced | pass | repo; examples/reports; docs/ | — |
| R30 | Modular, independently runnable | `src/pvt/*` + unit tests | pytest | pass | audit/make_test.txt | — |
| R31 | Per-member small-change demos | `docs/DEFENSE.md` | review | pass | docs/DEFENSE.md | — |

## Reproduce this audit
```
make test PVT_PY=<venv python>            # 67 passed
PYTHONPATH=src python -m pytest tests     # 83 passed (incl. slow e2e)
scripts/run_scenarios.sh                  # jq & recsum: 0 / 10 / 20 ; corpus pickup
scripts/run_unseen.sh                     # 10 / 0(linked) / 10(NEW_ISSUE) / 30 / 0(+hardening warning)
grep -rniE "jq|recsum|tokenadd|..." src/  # clean
```
