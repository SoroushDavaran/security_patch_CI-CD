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

## Milestone 3 — Implement modules (step 3)  — (continued) pending
minimize, repro, report, cli.

## Milestone 4 — Tests (step 4) — pending
unit · integration (C fixtures) · e2e (targets × versions, exit codes).

## Milestone 5 — Unseen-patch check (step 5) — pending
## Milestone 6 — Validate from scratch (step 6) — pending
## Milestone 7 — Final audit (step 7) — pending

## Blockers / notes
- None. Docker available; isolation layer will support a no-Docker fallback (documented) for
  dev speed, but CI/evidence runs use the image.
