# How pvt works — a walkthrough

A plain-language tour of this repository for the team. Everything here was run in a real session;
the commands are the ones that actually produced the files cited. Read time ≈ 20 minutes.

`pvt` answers one question by **building and running** real ELF binaries: given a vulnerable base
version, a patched version and the diff, did the patch fix the memory-safety bug (within the tests),
leave it, introduce a new one, or break valid behavior? It emits a CI exit code and a JSON report.

---

## 1. Map of the repository

Top level:
- `src/pvt/` — the tool (Python, standard library + PyYAML + pyelftools).
- `targets/<name>/` — each target: base source, patch files, `target.yaml`, oracle and version docs, tests.
- `tests/` — `unit/`, `integration/` (small C fixtures), `e2e/` (scenarios through the CLI).
- `regression/<name>/` — the auto-grown corpus (minimized inputs + expectations).
- `examples/reports/` — generated reports (one folder per scenario).
- `docs/` — this file, MASTER_PROMPT, DESIGN, DEFENSE, UNSEEN, PROGRESS, TRACEABILITY, FINAL_AUDIT, `evidence/`.
- `scripts/` — `build_target_repo.sh`, `run_scenarios.sh`, `run_unseen.sh`.
- `Dockerfile`, `Makefile`, `.github/workflows/pvt.yml`, `README.md`.

Modules in `src/pvt/` (one line each):
- `config.py` — load and validate `target.yaml`; keep paths inside the target; the `TestCase` model.
- `run.py` — run the binary once, isolated (own process group, rlimits, fixed env, sanitizer logs); record exactly how it ended.
- `classify.py` — turn a run into an error type + detection mechanism + a cross-version **signature**.
- `build.py` — git worktree per (version, profile); apply a `--patch`; inject sanitizer flags; hash the binary.
- `correlate.py` — parse the diff (changed files/lines/functions) and link a finding to the patch.
- `verdict.py` — finding statuses + the four flags + the exit-code priority (a pure function).
- `minimize.py` — shrink a triggering input with ddmin, keeping the *same signature*.
- `repro.py` — write reproducer bundles and grow the regression corpus.
- `hardening.py` — NX / PIE / RELRO / canary from the ELF, and the base-vs-patched weakening check.
- `report.py` — the JSON report (source of truth) and a short Markdown summary.
- `cli.py` — `pvt validate` and `pvt replay`; glue; any unhandled error → exit 30.

---

## 2. How to run things

All building/running is on Linux (WSL here). Setup and tests:

```sh
make venv            # .venv with PyYAML, pyelftools, pytest
make test            # unit + integration  -> 58 passed
```

Build a target's version repo (one commit per version), then validate one scenario:

```sh
bash scripts/build_target_repo.sh targets/jq work      # work/jq, branches: base, correct, incomplete, regression
PYTHONPATH=src python3 -m pvt validate \
    --target targets/jq/target.yaml --repo work/jq \
    --base base --patched incomplete --out out/jq_incomplete
echo $?        # 10
```

The patched side may instead be a diff file (name-independent):

```sh
PYTHONPATH=src python3 -m pvt validate --target targets/jq/target.yaml \
    --repo work/jq --base base --patch targets/jq/patches/incomplete.patch --out out/jq_patch
```

Replay a reproducer bundle:

```sh
PYTHONPATH=src python3 -m pvt replay out/jq_incomplete/bundles/jq_sec_alt_768
```

Run every scenario and check the exit codes, or the unseen patches:

```sh
make scenarios                 # jq & recsum each -> 0 / 10 / 20 ; writes examples/reports/, regression/
bash scripts/run_unseen.sh     # 10 / 0(linked) / 10(NEW_ISSUE) / 30 / 0(+hardening warning)
```

**Important:** build worktrees go on a disk-backed filesystem, never the host's tmpfs `/tmp`
(`run_scenarios.sh` uses `$HOME/pvt-scratch` and refuses tmpfs). Outputs: reports and the per-run
`work/` worktrees land under `--out`; `make scenarios` copies the clean `report.{json,md}` into
`examples/reports/<target>_<version>/` and grows `regression/<target>/`.

---

## 3. The two targets and their four versions

### jq 1.5 — CVE-2015-8863 (heap buffer overflow)
`tokenadd()` grows the JSON token buffer only when `tokenpos == tokenlen`, but `check_literal()`
writes a NUL at `tokenbuf[tokenpos]`; a numeric token that exactly fills the buffer (length 256, then
768) overflows by one byte. Oracle and security inputs: `targets/jq/ORACLE.md`,
`targets/jq/tests/`. Versions (`targets/jq/VERSIONS.md`):
- **base** — vulnerable; **correct** (upstream fix, exit 0); **incomplete** (fixes the 256 trigger
  only; the 768 trigger remains → exit 10); **regression** (rejects long numbers → a valid
  300-digit number that base accepted now errors → exit 20).

### recsum — self-written (stack buffer overflow)
`emit()` copies `name`/`city` into 32-byte stack buffers with an unbounded loop. Spec and oracle:
`targets/recsum/README.md`, `targets/recsum/ORACLE.md`. Versions: base; correct (bounded copy);
incomplete (bounds `name` only → a 100-byte `city` still overflows → 10); regression (bounds both but
rejects names > 8 chars → a valid 9-char name errors → 20). recsum's stack overflow is also caught in
the **release** build by the stack canary, distinct from the sanitizer path.

Security inputs live outside the target source, under `targets/<name>/tests/security/`, so a patch
cannot change its own grading.

---

## 4. One worked example, end to end: `jq base → incomplete`

Command: `pvt validate --target targets/jq/target.yaml --repo work/jq --base base --patched incomplete --out out/jq_incomplete`. Exit code **10**. Walking the real `report.json`:

1. **Build** (`build.py`). Each (version, profile) is built in its own git worktree. `report.json`
   → `builds.base.binaries` has `release` and `sanitized`, each with `sha256`, `compiler`,
   `compiler_version`, `cflags`, `ldflags`. Release uses jq's own flags; sanitized uses
   `clang -fsanitize=address,undefined …`.
2. **Run** (`run.py`). Every security input runs on both versions in both builds. `report.json` →
   `test_runs[*]` has `base`/`patched`, each with `sanitized`/`release` termination and a
   `classification`.
3. **Classify** (`classify.py`). The base run of `sec_orig_256` aborts (SIGABRT) with an ASan report;
   it is classified `heap-buffer-overflow`, mechanism `asan`, signature
   `heap-buffer-overflow@check_literal@jv_parse.c` (error type + top in-program frame; **no line**).
4. **Replays** (`repro.py`). The finding is re-run 3 times; identical signature → not flaky →
   confirmed. (`findings[*].replays.flaky = false`, 3 entries.)
5. **Correlate** (`correlate.py`). For `sec_orig_256`, `report.json` →
   `findings[0].relation.relation = "linked"`, evidence `["crash frame check_literal is a changed
   function", "same input behaves differently on base vs patched (corresponding build)"]`.
6. **Minimize + bundle + corpus**. The trigger is minimized (ddmin) and written to a bundle under
   `out/jq_incomplete/bundles/jq_sec_orig_256/` (files: `binary`, `input.bin`, `minimized.bin`,
   `manifest.json`, `replay.sh`) and to `regression/jq/sec_orig_256/`.
7. **Status + exit** (`verdict.py`). The base signature reappears on patched (via the `sec_alt_768`
   trigger, which the incomplete patch does not fix) → **INCOMPLETE_FIX** → the `security_failure`
   flag → exit **10**. `report.json` → `flags = {security_failure: true, …}`, `exit_code: 10`,
   `exit_label: "VULN_REMAINS_OR_NEW_ISSUE"`.

A real corpus entry (`regression/jq/sec_orig_256/meta.json`) records `signature`, `delivery`, `args`,
`expect_on_base.signature` and `expect_on_patch.no_such_error`. A real bundle manifest (from a recsum
run) lists `binary_sha256`, `compiler`, `signature` (`stack-buffer-overflow@copy_field@recsum.c`),
`observed` (`signal SIGABRT(6)`) and the 3 replays with `flaky: false`.

---

## 5. Where each decision is made

- **Exit-code priority (30 > 10 > 20 > 40 > 0):** `verdict.py` → `exit_code_from_flags` (line ~102).
- **Confirmed-error rule:** `classify.py` → `confirmed = etype in MEMORY_SAFETY_TYPES and sig is not
  None` (line ~121), plus the 3-replay stability check in `cli.py`/`repro.run_replays`.
- **Signature (error type + function + file, no line):** `classify.py` → `class Signature` (line ~52).
- **Correlation relation (linked / unknown):** `correlate.py` → `correlate` (line ~153).
- **Hardening weakening warning:** `hardening.py` → `compare` (line ~153).
- **Status derivation (FIXED/INCOMPLETE_FIX/NEW_ISSUE/FUNCTIONAL_REGRESSION/INCONCLUSIVE):**
  `verdict.py` → `compute_verdict`.

---

## 6. What is unclear, fragile, or unverified (honest list)

- **Per-row finding status is by signature, not by input.** In `jq incomplete`, every `findings[*]`
  row that shares the signature shows `INCOMPLETE_FIX`, including `sec_orig_256` whose *own* input is
  fixed on patched (its `relation` correctly shows it behaves differently). The exit code is right
  (the signature remains via `sec_alt_768`); the per-row label can read as if each input still
  crashes. Judge findings together with their `relation`, not in isolation.
- **Correlation uses hunk headers + a shallow brace scan**, not a full C parser. If function
  extraction is incomplete the relation is reported `unknown` rather than guessed — but a macro-heavy
  diff could under-report changed functions.
- **Dynamic only.** "Not observed" ≠ "no vulnerability"; ASan/UBSan miss some classes (e.g.
  uninitialized reads). Correlation is evidence, not proof.
- **Hardening caveats** (always printed): PIE ≠ runtime ASLR; a canary symbol ≠ every function
  protected.
- **Environment sensitivity:** builds must be on a disk-backed FS (tmpfs exhausts RAM on jq's ASan
  worktrees); the jq source's `configure`/helpers must keep their git exec bit or a fresh clone fails
  to build. Both are handled now (see `docs/FINAL_AUDIT.md`), but they are environment-dependent.
- **Minimization** is a bounded ddmin: it returns the smallest input found within the run budget, not
  a provably global minimum.
