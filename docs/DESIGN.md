# DESIGN

The tool is a small Python package plus per-target configuration. It does only what the assignment
requires; there is no plugin system, web UI, database or LLM in the validation path.

## Architecture

```
cli.py        validate / replay; orchestrates everything; any unhandled exception -> exit 30
config.py     load + validate target.yaml; path safety; the TestCase model
build.py      git worktrees per (version, profile); --patch apply+commit; sanitizer flag profiles;
              placeholder substitution; binary SHA-256 + compiler metadata
run.py        isolated execution: own process group, RLIMIT_CPU/FSIZE/CORE, fixed minimal env,
              sanitizer log_path, stdin/file/argv delivery; precise termination capture
classify.py   ASan/UBSan/canary/glibc/signal -> error type, mechanism, signature (func+file)
correlate.py  diff -> changed files/lines/functions; link a finding to the patch (3 evidence items)
verdict.py    finding statuses + the four flags + exit-code priority (pure function)
minimize.py   ddmin over input bytes with a "same signature" predicate
repro.py      reproducer bundles (binary copy + manifest + replay.sh) and the regression corpus
hardening.py  NX/PIE/RELRO/canary via pyelftools; base-vs-patched weakening comparison
report.py     JSON (source of truth) + Markdown summary
```

Data flow for `validate`: `config` → `build` (base, patched) → for each security input and corpus
entry, `run` on both versions × both builds → `classify` → replays → `minimize` → `repro` (bundle +
corpus) and `correlate`; functional/boundary/invalid tests `run` on both release builds and are
checked against the oracle; `hardening` runs on both release builds; `verdict` aggregates; `report`
renders. Each version/profile is built in its own worktree so results never mix (R12).

## Target configuration schema (`target.yaml`)

```yaml
name: <target name>
source_dir: src-base                 # base source tree, relative to the config; stays inside it
build:
  release:   [ [argv…], … ]          # the project's own flags (hardening is checked on this build)
  sanitized: [ [argv…], … ]          # uses {CC}/{CFLAGS}/{LDFLAGS} where the tool injects ASan/UBSan
binary: <path to built binary, relative to the build dir>
run: { timeout_sec, sanitized_timeout_factor, cpu_sec, fsize_mb, rss_mb }
tests:
  functional: [ {id, delivery, input_inline|input_file, args, expect_stdout|expect_stdout_regex,
                 expect_exit, oracle_source} … ]
  boundary:   [ … ]                  # valid but extreme inputs
  invalid:    [ … ]                  # must fail predictably (usually only expect_exit)
  security:   [ {id, delivery, input_inline|input_file, args} … ]   # NO expected verdict
versions: { base: {patch: null}, <name>: {patch: patches/<file>} }   # for the repo builder only
```

`delivery` is `stdin` (bytes to stdin), `file` (bytes to a temp file; `{INPUT}` in args is replaced
by its path) or `argv` (`{INPUT}` replaced by the input string). Build placeholders: a token equal to
`{CFLAGS}` is spliced into several argv tokens (for a bare compiler call); a token containing it
(e.g. `CFLAGS={CFLAGS}`) gets the space-joined value (for autotools).

## Decision rules

### Classification (3.4)
- **Termination**: exit code, signal, timeout, or resource limit — each recorded separately, with
  stdout and stderr.
- **Detection mechanism**: ASan report, UBSan report, stack protector (`__stack_chk_fail`), glibc
  heap check, or a plain OS signal. Chosen by report **content**, since a combined ASan+UBSan runtime
  may route an ASan report into either log file.
- **Error type**: from the sanitizer report (heap/stack-buffer-overflow, use-after-free, double-free,
  SEGV-near-0 → null-pointer-dereference, UBSan division-by-zero, …).
- **Confirmed security error** = classified by a sanitizer or a binary protection into a
  memory-safety type **and** reproduced with the same signature in all 3 replays. A plain unclassified
  signal, a crash only in release with nothing in the sanitized build, or a flaky result is **not**
  confirmed → INCONCLUSIVE, not a security failure. A normal non-zero exit (error message + exit(1))
  is never a vulnerability. Leaks are not counted (`detect_leaks=0`).
- **Signature** = error type + the top stack frame inside the program's own code (function and file;
  **no line number**, which moves between versions). Used for replays, cross-version matching and
  minimization.

### Correlation (3.5)
From the diff: changed files, changed new-file line ranges, and functions (hunk-header name plus a
shallow brace scan of the changed file to find the enclosing function). For each finding record
whether (1) the crash frame is in a changed function or on a changed line; (2) a changed function
appears elsewhere in the stack (the "fix in the caller" case); (3) the same input behaves differently
between versions in the corresponding build. **Linked** iff (3) and (1 or 2); otherwise **unknown**.
The relation is reported alongside the finding and never changes the exit code. *Limitation:* function
extraction is not a full C parser; when it is incomplete the relation is reported as unknown rather
than guessed.

### Statuses and exit code (3.6)
- Base findings = confirmed errors on base from the security inputs and the regression corpus; none →
  base not reproduced → INCONCLUSIVE.
- A base signature confirmed again on patched (any input) → **INCOMPLETE_FIX** (flag: security).
- A base signature whose inputs all run clean on patched → **FIXED**.
- A confirmed patched signature not matching any base finding → **NEW_ISSUE** (flag: security).
- A valid test that passes on base and fails on patched (confirmed over 3 replays) →
  **FUNCTIONAL_REGRESSION** (flag: regression). A test already failing on base is reported, not a
  regression.
- Flaky / unclassified / incomplete checks → INCONCLUSIVE (flag: inconclusive).
- Exit code = priority **30 > 10 > 20 > 40 > 0** over the four independent flags
  (build_config_error, security_failure, functional_regression, inconclusive).

## Builds and isolation (3.3, R27)

Two builds per version, identical for base and patched. Release uses the project's flags; sanitized
uses `-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer -g -O1`
with `clang`. Each run gets a fresh temp working directory, a wall-clock timeout that kills the
process group, `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_CORE=0`, and a fixed minimal environment
(`PATH`, `LANG=C`, `TZ=UTC`, `HOME=<tmp>`). `RLIMIT_AS` is **not** applied to sanitized runs (ASan
reserves huge virtual memory); their memory is bounded by `ASAN_OPTIONS=hard_rss_limit_mb` and, in
CI, the container. Sanitized runs get a longer timeout by a fixed factor. Sanitizer output goes to
`log_path` files, separate from the program's stderr. The whole pipeline is meant to run inside the
Docker image with `--network none`, a non-root user and memory/pids limits; without Docker the
process-group + rlimit isolation still applies (documented degradation).

## Discovery (`pvt discover`, advisory)

`discover.py` proposes candidate triggering inputs; it is an **aid, not a verdict**. Plainly:
**discovery is advisory, the verdict is still execution-based and deterministic, and the
group-authored tests in `targets/<name>/tests/security` remain the primary required source.**

- It is a separate command and module. `pvt validate` ignores it unless the user passes
  `--with-discovered DIR`, and even then each candidate runs through the **same** pipeline
  (classifier, confirmed-error rule, 3 replays) as any security input — finding a crash in discover
  never sets an exit code on its own.
- Deterministic and bounded: a fixed `--seed` and a run `--budget` (count of `run_once` executions).
  It reuses the existing sandbox, limits, classifier and minimizer — no second execution path.
- Method: (1) read the diff for a plain-language hypothesis + numeric constants (rule-based);
  (2) generate boundary-value seeds around those constants from the target's own non-security inputs;
  (3) drive a standard fuzzer if one is available offline, else fall back to the boundary seeds
  (reported honestly — no bespoke mutation engine); (4) keep a candidate only if the classifier
  confirms a memory-safety error on the base build over 3 replays, deduplicated by signature and
  preferring stacks through a changed function; (5) run each kept candidate on the patched build and
  record whether it still errors. Outputs: `hypothesis.md`, `discovered.json`, and the candidate
  inputs (original + minimized) under `--out/candidates/`.
- Optional `--llm` (off by default): if `DEEPSEEK_API_KEY` is set, the diff hunks and input-format
  description are sent for a short natural-language hypothesis and a few candidate descriptions; each
  is materialized to a concrete input and kept only if execution confirms it. The LLM never sets a
  status, relation or exit code; credentials come from the environment only; no key / no network
  degrades to "LLM unavailable" with no effect. Everything works with no key and no network.

## Report

The JSON holds everything regardless of the exit code; the Markdown leads with the verdict and
reason. Required top-level JSON keys (asserted by `tests/unit/test_report.py`): `tool_version`,
`target`, `inputs`, `environment`, `builds`, `test_runs`, `findings`, `functional`, `hardening`,
`flags`, `exit_code`, `exit_label`, `reasons`. Each finding carries status, error type, mechanism,
termination, signature, the 3 replays with a flaky flag, original/minimized lengths, the bundle path,
and the relation with its evidence.

## Limitations

- Dynamic testing only covers the paths the tests execute; "not observed" ≠ "no vulnerability".
- ASan/UBSan do not catch every bug class (e.g. uninitialized reads without MSan); correlation is
  evidence, not proof.
- Hardening: PIE does not prove runtime ASLR; the canary symbol does not mean every function is
  instrumented (both stated in every report, R19).
- Minimization is a byte-level ddmin bounded by a run budget; it keeps the smallest input that still
  reproduces the signature, not a provably global minimum.

## Main design choices (short reasons)

- **argv build/run commands, never shell strings** — avoids quoting/word-splitting bugs (we hit
  exactly this by hand) and injection; the tool never evaluates a shell.
- **Signature = func + file, not line** — lines shift between versions; func+file is stable and still
  distinguishes error sites.
- **Content-based sanitizer detection** — a combined ASan+UBSan runtime may write an ASan report into
  the UBSan log file; keying on the report text is robust.
- **Corpus keyed by signature with dedup** — avoids unbounded growth while still catching the alt
  trigger for the incomplete-patch scenario.
