# PROGRESS

Status legend: **done** (implemented) · **verified** (ran, evidence saved) · **pending** · **blocked**.
Resume point for a new session is the first non-done item.

## Milestone 1 — Inspect & scaffold (MASTER_PROMPT step 1)
- **verified** Environment: Windows 11 host; build/run in WSL Ubuntu 26.04 (`wsl -d Ubuntu`),
  repo at `/mnt/d/SUT Bin/Sec/pvt-project`. Tools present: gcc 15.2, clang 21, llvm-symbolizer,
  readelf, Docker 29 (engine in WSL; `hello-world` ran), network up. Python 3.14 + venv
  `~/.venvs/pvt` with PyYAML 6, pyelftools, pytest 9.
- **done** `CLAUDE.md` with section-0 rules + environment notes.
- **done** `docs/PROGRESS.md`, `docs/TRACEABILITY.md`, `.gitignore`, repo layout dirs.
- **verified** Target A base vulnerability (jq 1.5, CVE-2015-8863) reproduces under ASan.
  Evidence: `docs/evidence/jq_base_asan_256.txt`. Trigger = a bare JSON number of exactly 256
  (or 768) digits on stdin → `heap-buffer-overflow WRITE size 1` in `check_literal`
  (`jv_parse.c:488`), SIGABRT (rc 134). Matches upstream fix 8eb1367 (off-by-one NUL write).
  Release build and a valid filter (`[1,2]|map(.+1)`→`[2,3]`) also run clean.

### Hard-won build note (do not lose)
jq's autotools build leaves `CFLAGS` empty unless passed at `./configure` time, and the
sanitizer flags contain spaces. Passing them through nested `wsl … bash -lc '…'` word-splits
the value and silently drops it (libasan still links via `LDFLAGS`, but **no object is
instrumented**, so nothing is caught). Always: (a) build via a script file piped to
`bash -s`, not a long inline string; (b) verify with `nm jv_parse.o | grep -c asan` > 0.
The tool itself avoids this by passing build commands as **argv lists** (no shell).

## Milestone 2 — Targets, versions, oracles (step 2) — DONE (verified)
- **verified** jq (CVE-2015-8863 heap overflow): base source in `targets/jq/src-base`; four
  versions via `patches/{correct,incomplete,regression}.patch`; `target.yaml`, `ORACLE.md`,
  `VERSIONS.md`, functional/boundary/invalid/security test sets; alt trigger `sec_num768`.
- **verified** recsum (self-written, stack overflow): base `targets/recsum/src-base/recsum.c`;
  four versions; README spec + ORACLE + VERSIONS; alt trigger `sec_city100`. Release canary AND
  sanitized ASan both confirmed (two distinct detection mechanisms).
- **verified** Gate: base vuln reproduces on BOTH targets (evidence in docs/evidence/*matrix.md and
  ASan logs); functional tests pass on base; full behavior matrix matches intended verdicts
  (base→vuln, correct→0, incomplete→10, regression→20).
- **verified** `scripts/build_target_repo.sh` builds a per-version git repo (base + 3 branches).
- **NOTE (approval gate):** per the assignment, targets/patches/oracles/expected-results are to be
  approved by the instructor at the design stage. `ORACLE.md`/`VERSIONS.md` are that design.
  Continuing with implementation as instructed (the user said to proceed without waiting).

## Milestone 3 — Implement modules (step 3)  — IN PROGRESS
- **verified** config.py, run.py, classify.py — unit tests pass; validated against real recsum runs.
- **verified** build.py — worktrees + --patch, both profiles, sha/compiler metadata (smoke-tested on recsum).
- **verified** verdict.py — statuses + 16 exit-code combos (unit tests).
- **verified** correlate.py — diff parse + linkage incl. caller-fix case (unit tests).
- **verified** hardening.py — NX/PIE/RELRO/canary; cross-checked vs readelf on varied-flag binaries.
- **pending** minimize.py (ddmin, "same signature" predicate), repro.py (bundles + regression corpus),
  report.py (JSON + Markdown), cli.py (`validate`/`replay`, exception->exit 30).
- 27 unit tests passing (`PYTHONPATH=src python -m pytest tests/unit`). Run in WSL venv ~/.venvs/pvt.

NOTE: remaining to wire the above into cli.py so an end-to-end `pvt validate` runs; then step 4
(integration/e2e tests), step 5 (unseen patches), step 6 (fresh-clone validate), step 7 (final audit),
plus Dockerfile, CI workflow, README/DESIGN/DEFENSE docs.

## Milestone 3 — Implement modules (step 3) — DONE
All 11 modules implemented: config, run, classify, build, correlate, verdict, minimize, repro,
hardening, report, cli. `pvt validate`/`replay` run end-to-end.

## Milestone 4 — Tests (step 4) — DONE (58 tests passing)
- Unit: classify, config, verdict (16 exit-code combos), correlate, minimize (ddmin), report keys,
  anti-hardcoding grep (R2).
- Integration (C fixtures): heap/stack overflow, UAF, double-free, null-deref, div-by-zero, timeout,
  exit1 (not a vuln), caller-fix callee.
- E2E through the CLI: recsum 0/10/20, corpus pickup on 2nd run, renamed-patch independence (R26),
  build-break→30, bundle replay; jq real-CVE incomplete→10.
Command: `make test` (unit+integration) and `make e2e`. All build/run in WSL on the native fs
(`/tmp`); running on `/mnt/d` is correct but slow (9p overhead) — use native fs for scenario runs.

## Milestone 5 — Unseen-patch check (step 5) — DONE (verified)
All five run as predicted (evidence `docs/evidence/unseen_results.txt`):
comment_only→10, caller_fix→0 (relation linked), new_issue→10 (NEW_ISSUE), build_break→30,
harden_weaken→0 (hardening warning). Each also run under a random file name → same verdict (R26).

## Milestone 6 — Validate from scratch (step 6) — DONE (verified)
Scenario sweep run in the FOREGROUND on a disk-backed ext4 scratch (not tmpfs): jq and recsum each
0/10/20 + recsum corpus pickup. `examples/reports/` (7 reports) and `regression/` (4 corpus entries)
populated. Independent fresh clone reproduced it (`docs/evidence/fresh_clone_validation.txt`).
- **Bug found & fixed (exit-4 incident):** the first attempt ran on tmpfs `/tmp` (3.8 GB RAM); jq's
  ASan worktrees exhausted RAM → OOM killer aborted the shell (exit 4, not a tool code). Fix:
  `run_scenarios.sh` builds on ext4 scratch and refuses tmpfs.
- **Portability bug found by the fresh-clone audit & fixed:** jq `configure`/helper scripts were
  tracked as mode 644 (imported on DrvFs with filemode=false) → `./configure` PermissionError →
  exit 30 on a real clone. Fixed by setting the exec bit in git (commit 33cf909); re-verified.

## Milestone 7 — Final audit (step 7) — DONE
`docs/FINAL_AUDIT.md` written from the fresh-clone run: every requirement R1–R31 verified with the
command, result and evidence file. Deliverables complete.

## Deliverables status — COMPLETE
Tool code (11 modules), both targets (4 versions each) + configs + oracles, 58 unit/integration tests
+ e2e, reproducer bundles, regression corpus, Dockerfile, Makefile, CI workflow, README + DESIGN +
DEFENSE + UNSEEN + FINAL_AUDIT, scripts, generated reports. All scenario exit codes verified from a
fresh clone.

## Milestone 4 — Tests (step 4) — pending
unit · integration (C fixtures) · e2e (targets × versions, exit codes).

## Milestone 5 — Unseen-patch check (step 5) — pending
## Milestone 6 — Validate from scratch (step 6) — pending
## Milestone 7 — Final audit (step 7) — pending

## Blockers / notes
- None. Docker available; isolation layer will support a no-Docker fallback (documented) for
  dev speed, but CI/evidence runs use the image.

---

## Follow-up (docs/04_NEXT_PROMPT.md)

### Part 1 — walkthrough — DONE
`docs/HOW_IT_WORKS.md` written from real runs; linked from README. 58 tests still pass. (commit be33aa0)

### Part 2 — `pvt discover` (advisory) — DONE (verified)
- `src/pvt/discover.py` + `pvt discover` command; `pvt validate --with-discovered DIR` opt-in.
- Rule-based patch hypothesis (changed functions + constants), boundary-value seeds around constants
  from the target's non-security inputs, standard-fuzzer probe with honest fallback, keep only
  classifier-confirmed (3 replays), differential base-vs-patched check, minimized candidates.
- Optional `--llm` (DeepSeek), off by default; works with no key/network.
- Verified: on jq, discover confirms a 256-byte input through `check_literal`; `validate
  --with-discovered` reproduces `heap-buffer-overflow@check_literal@jv_parse.c` → exit 10.
  Evidence: `docs/evidence/discover/`.
- Advisory only: never sets a verdict; group-authored tests remain primary. Stated in DESIGN.
- Tests: `tests/unit/test_discover.py` (8) + `tests/e2e/test_discover.py` (slow). Full suite now 67
  unit+integration passing; existing e2e scenarios (plain validate) unchanged (7 passed).

### Part 3 — local web UI — pending

### Part 3 — local web UI — DONE (verified)
- `ui/server.py` (standard-library HTTP + job runner) + `ui/static/{index.html,styles.css,app.js}`
  (no build, offline, sky→mint palette, light/dark, exit/status badges, keyboard nav).
- Only calls the existing CLI and reads JSON; `src/pvt` has no `ui` imports; localhost-only; no shell;
  path-escape rejected; state under `ui/data/` (gitignored). `make ui` start command; `ui/README.md`.
- Verified live: started the server, loaded the two projects, ran a real validation (recsum
  incomplete → exit 10, 2 findings, hardening canary=yes) and a discover from the UI backend, saved a
  note, and confirmed HTTP path-escape is rejected (400). Evidence: `docs/evidence/ui/`.
- Tests: `tests/ui/test_server.py` (path-escape, project listing/sorting, report parsing, notes, and
  a slow job running recsum through the real CLI). Full suite 71 passing (not-slow); original 58 intact.
