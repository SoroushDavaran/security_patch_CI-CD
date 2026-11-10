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

## Milestone 2 — Targets, versions, oracles (step 2)
- **done** jq base source imported to `targets/jq/src-base` (jq 1.5, sha256 of tarball
  `c4d2bfec…f493c`; clean, offline-buildable — shipped parser.c/lexer.c).
- **pending** jq four versions as patch files (correct / incomplete / regression) + alt trigger.
- **pending** jq `target.yaml`, `ORACLE.md`, `VERSIONS.md`, test sets.
- **pending** Target B (second C program) with four versions + oracle.
- **pending** Gate: base vuln reproduces (A ✔ pre-tool; B pending) and functional tests pass on base.
- **pending** Note in PROGRESS that targets/patches/oracles await instructor approval (continue meanwhile).

## Milestone 3 — Implement modules (step 3)  — pending
config, build, run, classify, correlate, verdict, minimize, repro, hardening, report, cli.

## Milestone 4 — Tests (step 4) — pending
unit · integration (C fixtures) · e2e (targets × versions, exit codes).

## Milestone 5 — Unseen-patch check (step 5) — pending
## Milestone 6 — Validate from scratch (step 6) — pending
## Milestone 7 — Final audit (step 7) — pending

## Blockers / notes
- None. Docker available; isolation layer will support a no-Docker fallback (documented) for
  dev speed, but CI/evidence runs use the image.
