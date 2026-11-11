# FINAL AUDIT (R1–R31)

This audit records, for each requirement, where it is implemented, the command run, the result, and
the evidence file. Verified items were confirmed in the **fresh-clone validation** at commit
`1de7072` (`docs/evidence/fresh_clone_validation.txt`): an independent `git clone` onto a disk-backed
filesystem, then `make venv` → `make test` (58 passed) → `scripts/run_scenarios.sh` for both targets
(jq and recsum each 0/10/20) → `scripts/run_unseen.sh` (5/5 as predicted). Running the scenarios
from the working tree gives identical results.

Honest limitations are listed in `docs/DESIGN.md §Limitations` and repeated in each report (R19
caveats). One portability bug was found **by this audit** (jq build scripts tracked without the
executable bit → `./configure` failed on a fresh clone) and fixed in commit `33cf909`; the audit was
re-run to confirm.

| Req | Verified | Where | Command / Evidence |
|---|---|---|---|
| R1 | ✅ | `targets/{jq,recsum}` (C ELF; jq stdin, recsum file delivery) | scenario reports in `examples/reports/` |
| R2 | ✅ | `run.py` (all verdicts from real runs) | `make scenarios`; nothing decided statically |
| R3 | ✅ | `config.py` + `target.yaml`; anti-hardcoding test | `tests/unit/test_no_hardcoding.py` (grep of `src/`) |
| R4 | ✅ | `ORACLE.md` per target; `oracle_source` required | `tests/unit/test_config.py`; reports cite sources |
| R5 | ✅ | `cli.py`/`build.py` take base, patched, diff | scenario reports (`inputs`, `builds`) |
| R6 | ✅ | `correlate.py` (stack/diff matching, caller case) | `tests/unit/test_correlate.py`; `unseen/caller_fix` → relation **linked** |
| R7 | ✅ | `verdict.py` (FIXED/INCOMPLETE/NEW/REGRESSION/INCONCLUSIVE) | `tests/unit/test_verdict.py` |
| R8 | ✅ | `cli.py` runs each input on both versions, both builds | `report.json.test_runs` (base+patched × sanitized+release) |
| R9 | ✅ | `verdict.py` regression needs base-pass & patched-fail | `recsum/jq regression` → 20; `test_verdict.py` |
| R10 | ✅ | `target.yaml` functional/boundary/invalid sets | `report.json.functional` |
| R11 | ✅ | `classify.py` (type / mechanism / termination) | `tests/integration/test_fixtures.py` (8 crash classes) |
| R12 | ✅ | `build.py`+`cli.py` keep release/sanitized separate | reports separate per build; recsum canary(release) vs ASan(sanitized) |
| R13 | ✅ | identical limits both versions; documented sets | `config.RunLimits`; `ORACLE.md` |
| R14 | ✅ | `repro.py` bundle (hashes, env, cmd, 3 replays, flaky) | `examples/reports/*/bundles/*/manifest.json`; `pvt replay` |
| R15 | ✅ | `minimize.py` ddmin, "same signature" predicate | `tests/unit/test_minimize.py`; recsum 109→35 bytes |
| R16 | ✅ | `repro.py` corpus; later runs load it | `regression/`; `test_scenarios.py::test_corpus_pickup_second_run` |
| R17 | ✅ | `hardening.py` NX/PIE/RELRO/canary + evidence | cross-checked vs `readelf` (bring-up); `report.json.hardening` |
| R18 | ✅ | `hardening.compare` weakening warning | `unseen/harden_weaken` → exit 0 **with** hardening warning |
| R19 | ✅ | `report.py` always prints caveats | `test_report.py`; every `report.md` |
| R20 | ✅ | `cli.py`/`report.py` JSON + Markdown | `test_report.py` (required keys); `examples/reports/` |
| R21 | ✅ | `verdict.py` exit codes 0/10/20/30/40 | scenarios + `unseen/build_break` → 30; `test_verdict.py` |
| R22 | ✅ | `verdict.exit_code_from_flags` priority 30>10>20>40>0 | `test_verdict.py::test_all_16_flag_combinations_priority` |
| R23 | ✅ | `.github/workflows/pvt.yml` runs the tool | CI builds image, runs tests + scenarios |
| R24 | ✅ | jq (public CVE-2015-8863) + recsum (self-written) | `targets/*/VERSIONS.md` |
| R25 | ✅ | four versions each; expected 0/10/20 | `examples/reports/` (correct/incomplete/regression) |
| R26 | ✅ | name-independence: `--patch FILE`, renamed runs | `test_scenarios.py::test_renamed_patch…`; `run_unseen.sh` renames |
| R27 | ✅ | `run.py` isolation; `Dockerfile` (non-root, `--network none`) | `make docker-test`; rlimits + fixed env |
| R28 | ✅ | no LLM in `src/`; deterministic | repeated/fresh-clone runs identical; `test_no_hardcoding` |
| R29 | ✅ | code, targets, tests, bundles, reports, pipeline, guide | repo tree; `README.md` |
| R30 | ✅ | small modules, each unit-tested, independently runnable | `src/pvt/*` + `tests/unit/*` |
| R31 | ✅ | `docs/DEFENSE.md` per-module + 4 small worked changes | `docs/DEFENSE.md` |

## Scope and honesty notes
- "Not observed" ≠ "no vulnerability": dynamic testing only covers executed paths (stated in reports).
- ASan/UBSan miss some classes (e.g. uninitialized reads); correlation is evidence, not proof.
- Hardening: PIE ≠ runtime ASLR; a canary symbol ≠ every function protected (R19, in every report).
- Instructor approval of code origin, patches, reference tests and expected results is a design-stage
  gate (`ORACLE.md`/`VERSIONS.md` are that design); the tool was run as instructed meanwhile.

## Commands to reproduce this audit
```
git clone <repo> pvt && cd pvt
make venv && make test                 # 58 passed
scripts/run_scenarios.sh               # jq & recsum: 0 / 10 / 20 ; corpus pickup
scripts/run_unseen.sh                  # 10 / 0(linked) / 10(NEW_ISSUE) / 30 / 0(+hardening warning)
```
Evidence: `docs/evidence/{fresh_clone_validation,scenario_results,unseen_results}.txt` and
`examples/reports/`, `regression/`.
