# MASTER PROMPT: Security Patch Validation & Regression Testing Tool

You are a senior engineer in application security and C/C++ memory safety. Implement, test and verify a university project (Sharif University, Data and Network Security, Project 1, Dr. Solmaz Salimi). The original assignment is the Persian PDF in `docs/assignment.pdf`; its text extracts badly, so the requirements below are restated from it and are the source of truth.

**Guiding principle: implement exactly what the assignment asks, correctly and verifiably, in the simplest design that satisfies it.** Do not add frameworks, plugin systems, web UIs, databases, extra subcommands, LLM integration, fuzzers, coverage tooling or features the assignment does not require. When in doubt, choose the smaller solution and note the decision in `docs/DESIGN.md`.

---

## Context and intent
This is a defensive, educational security project for a university course:
patch validation and regression testing. Targets use public, already-patched
CVEs (e.g. CVE-2015-8863 in jq 1.5). The goal is to detect memory-safety
errors under sanitizers and confirm that patches fix them. There is no
exploitation, shellcode, or weaponization. Reproducing a known overflow
under ASan is a normal, benign step; proceed with it.

## 0. Rules (copy into `CLAUDE.md` at the start)

1. **Real execution only.** Every verdict comes from compiling and running the target ELF binaries. Static analysis or reading code is never enough.
2. **No hardcoded answers.** `src/` must not contain target names, target function names, patch file names, branch or tag names, scenario labels, or expected verdicts. Expected exit codes appear only in the end-to-end test list under `tests/`. The tool never uses a patch's file name, commit message or branch name to decide anything.
3. **Oracles live outside the target source.** Test inputs and expected functional behavior are stored in `targets/<name>/`, not in the target's source tree, so a patch cannot change its own grading.
4. **Deterministic.** The same inputs, binaries and settings must give the same verdict. No randomness in decision logic.
5. **Nothing counts as done until it has been run.** "Verified" means a command was run, its output was saved under `docs/evidence/`, and the result matched the expectation. No mocked results, placeholders or TODOs in core logic.
6. **Report honestly.** If a requirement cannot be met, record it and the reason in `docs/PROGRESS.md` and the final audit.
7. **Commits:** commit at each milestone. Do not add `Co-Authored-By`, "Generated with Claude Code", or any Claude/session attribution lines to commits or PR descriptions.
8. **Resumability:** keep `docs/PROGRESS.md` current (done / verified / pending / blocked) so a new session can continue from `CLAUDE.md` and `docs/PROGRESS.md`.
9. **Safety:** build and run only the targets in this repository, inside the isolation described in 3.3.

---

## 1. What the tool does

A command-line tool for CI/CD that takes a vulnerable base version, a patched version and the git diff between them, and answers by actually running the program:

1. Does the security error previously reproduced on the base version still occur on the patched version, within the defined tests?
2. Does the patch preserve correct expected behavior on valid inputs?

It must link the observed failures to the code changes in the diff and produce reproducible evidence. Not observing an error does not prove there is no vulnerability; reports say "not observed within the tested scope".

---

## 2. Requirements from the PDF

### 2.1 Scope (PDF §2)
- R1. Targets: C or C++ programs compiled as ELF for Linux x86_64, taking input from a file, command-line arguments or stdin. Source for both versions available and buildable. Python scripts, web apps and interpreted code are not allowed as targets (the tool itself may be Python).
- R2. Dynamic execution and testing of the target is mandatory.
- R3. Generality: the tool must not depend on one program's function names or structure. Adding a program must need only a configuration file (build command, binary path, how input is delivered, test set).
- R4. The functional correctness criterion is defined before evaluation from the program's documentation or independent reference tests, and approved by the instructor. It covers behavior on valid and invalid inputs, expected output and expected exit code. The patched version's output or a language model's opinion is not a valid reference on its own.

### 2.2 Patch validation and patch-to-finding correlation (PDF §3.1, 25 points, core of the project)
- R5. Take the pre-patch version, the post-patch version and the git diff, and compare them.
- R6. Show how each fixed, remaining or newly observed error relates to the patch changes. Evidence: matching the stack trace or execution path against the changed file, function or region, and comparing runs of the two versions. The error location is not necessarily a changed line (e.g., changing a length check in a caller can affect an error in another function). Mere apparent proximity of a static warning to a change is not enough; if evidence is insufficient, report the relation as unknown.
- R7. Classify findings as: Fixed (within the tests), Incomplete or remaining fix, New issue, Functional regression, and Inconclusive when evidence is insufficient. A newly observed error does not by itself prove the patch caused it.
- R8. Run every error-triggering input on both versions with corresponding settings.
- R9. A functional regression must show that the base version had the expected behavior of the independent reference and the patched version violated it.

### 2.3 Dynamic testing and precise error reporting (PDF §3.2, 25 points)
- R10. Test the patched version with functional tests (valid inputs) and with boundary tests and invalid inputs.
- R11. For each error or crash, record separately:
  - **Error type**: e.g., stack or heap buffer overflow, use-after-free, null pointer dereference, division by zero. This classification is not root-cause analysis.
  - **Detection mechanism**: OS signal, binary protection such as the canary check and `__stack_chk_fail`, or sanitizers such as ASan/UBSan.
  - **Termination**: exit code, signal (e.g., SIGSEGV, SIGABRT), stdout and stderr. Timeouts and resource-limit hits are reported separately. Not every program stop is an exploitable vulnerability.
- R12. Release build and instrumented (sanitized) build results must not be mixed. Run and report both separately, to show how the error appears in the final binary and what detail the instrumented build gives. Before/after comparison is done between corresponding builds.
- R13. The group designs and documents valid, boundary and invalid test sets. They are run on both versions, in corresponding builds, with identical settings and limits.

### 2.4 Reproducibility, minimization, regression tests (PDF §3.3, 15 points)
- R14. Reproducer bundle per confirmed error: the triggering input file, exact commit hash, binary hash, build settings, effective environment variables, full execution command, so re-running repeats the same error. Record the results of at least three replays and identify unstable (flaky) cases.
- R15. Automatic minimization of the triggering input (gradual byte removal or a delta-debugging-like method) such that the minimized input still causes the same error type at the relevant location. Save both original and minimized inputs. A nonzero exit code is not a valid criterion for "same error".
- R16. Minimized inputs are automatically added to the project's regression test set and checked in later pipeline runs. The test must expose the expected error on the base version, and check the absence of that error and the expected behavior on the patched version.

### 2.5 Binary hardening (PDF §3.4, 5 points)
- R17. Check NX, PIE, RELRO and Stack Canary of the ELF, with evidence, on the normal (release) build. Report RELRO as none, partial or full.
- R18. Warn if a protection changed unintentionally in the new version (e.g., disabled by a build-script change).
- R19. PIE does not prove ASLR is enabled at runtime, and canary evidence does not mean every function is protected; the report must not claim either.

### 2.6 CI/CD and exit codes (PDF §3.5, 10 points)
- R20. Runnable from the command line; produces a readable summary report for developers and a structured JSON output.
- R21. Exit codes:

| Code | Label | Condition (from the PDF) |
|---|---|---|
| 0 | PASS | Target error reproduced on base; not observed on patched within the tests; no other confirmed security error; all functional tests and mandatory checks succeeded and completed. |
| 10 | VULN_REMAINS or NEW_ISSUE | The previous error still occurs, or another memory/security error is confirmed with valid evidence. An unclassified crash alone is not enough. |
| 20 | FUNC_REGRESSION | At least one valid functional test that passed on base fails on patched. Recorded independently of whether the security error was fixed. |
| 30 | BUILD_OR_CONFIG_ERROR | Target does not compile, config is incomplete, or the environment or the tool itself has an error. Never treated as finding a vulnerability or approving a patch. |
| 40 | INCONCLUSIVE | A mandatory check did not complete or evidence is insufficient, e.g., base error not reproduced, unstable finding, or unclassified crash. |

- R22. **When several conditions hold, priority is 30, then 10, then 20, then 40, then 0.** All findings and the independent security, functional and analysis-completeness states, with evidence, versions and run settings, remain in the JSON.
- R23. A pipeline file that runs the tool.

### 2.7 Evaluation scenarios (PDF §4, 15 points)
- R24. Two independent C/C++ programs, at least one a real, non-toy project or library. A publicly known vulnerability and patch may be used; finding a new one is not required. Code origin, patches, reference tests and expected results are approved by the instructor at the design stage.
- R25. For each program, four versions in the repository:
  1. Vulnerable Base: at least one reproducible memory error.
  2. Correct Patch: error not observed within the tests, functional tests pass. Expected: exit 0.
  3. Incomplete Patch: blocks only the original triggering input; the vulnerability still occurs with a different input that the group designs and records in the test set. Expected: exit 10.
  4. Regression Patch: prevents the target error in the tests but breaks normal behavior on some valid inputs. Expected (if no other confirmed security error): exit 20.
- R26. At the defense, unseen patches on these programs or a sibling program (same scope, agreed input interface) are given to the tool live. The result must not depend on file names or known patch IDs.

### 2.8 Rules and delivery (PDF §5, §6)
- R27. All tests run in an isolated environment, such as a container with resource limits, on authorized programs only.
- R28. LLMs may help write the tool or do preliminary analysis, but the validation logic in the pipeline relies on real execution and objective evidence and gives the same result on the same evidence. The tool itself uses no LLM.
- R29. Deliverables: tool code, configuration and exact versions of the targets, tests, reproducer bundles, generated reports, pipeline file, and a standalone run guide.
- R30. Documentation and modular design that allow independent execution (5 points).
- R31. Each of the 4 members is individually examined: explain the architecture and the logic of their part, analyze a finding and explain how the evidence led to the tool's decision, and make a small change in code or configuration and verify it by running tests. Keep the code readable and the modules small enough that such changes are quick.

---

## 3. Design (keep it this simple)

**Language and tools:** Python 3 standard library plus `PyYAML`, `pyelftools` and `pytest`. External: `git`, `gcc` and/or `clang` with ASan/UBSan, `llvm-symbolizer` (for symbolized stacks), `readelf` (only for cross-checking in tests), Docker.

**Layout:**
```
src/pvt/
  cli.py        # `validate` and `replay` commands; any unhandled exception -> exit 30
  config.py     # load and check target.yaml; argv templates; paths stay inside the repo
  build.py      # git worktrees, apply patch file, build release + sanitized, binary SHA-256
  run.py        # isolated execution with limits; input via file/argv/stdin
  classify.py   # parse ASan/UBSan reports, error type, detection mechanism, termination, signature
  correlate.py  # changed functions/lines from the diff, link findings to the patch
  verdict.py    # finding statuses and exit-code aggregation
  minimize.py   # ddmin over input bytes
  repro.py      # reproducer bundles and the regression corpus
  hardening.py  # NX / PIE / RELRO / canary with evidence, base vs patched comparison
  report.py     # JSON + Markdown report
targets/<name>/target.yaml, ORACLE.md, VERSIONS.md, tests/...
regression/<name>/...        # automatically grown corpus
tests/                        # unit, integration (small C fixtures), e2e (scenarios + expected exit codes)
Dockerfile, .github/workflows/pvt.yml, Makefile, README.md, docs/
```

### 3.1 CLI
```
pvt validate --target targets/X/target.yaml --repo PATH --base REV (--patched REV | --patch FILE) --out DIR
pvt replay BUNDLE_DIR
```
`--patch FILE` applies a diff file to the base revision with `git apply` in a temporary worktree and commits it, so unseen patches can be given either as commits or as diff files. Record the resulting commit hash and the patch file's SHA-256. Config problems and build failures produce exit 30.

### 3.2 Target configuration
`target.yaml` contains: build commands as argv lists (no shell strings, no `eval`), the binary path, how flags are passed (e.g., `CC`, `CFLAGS`, `LDFLAGS`), timeout and limits, and test lists:
- `functional`, `boundary`, `invalid`: input, delivery (`file`, `argv` or `stdin`), arguments, expected stdout (exact or regex), expected exit code, and `oracle_source` (which documentation section or reference test it comes from).
- `security`: triggering inputs only (the original trigger, the group's alternative trigger, boundary variants). No expected verdicts; the tool decides by running them.

### 3.3 Builds and execution
- Two builds per version, identical for base and patched: **release** with the project's own flags (hardening is checked on this build) and **sanitized** with `-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer -g -O1`. Each version is built in its own git worktree. Record commands, flags, compiler version, environment and binary SHA-256.
- The whole pipeline runs in the provided Docker image (`--network none`, non-root user, memory and pids limits). Each target run additionally gets: a fresh temporary working directory, a wall-clock timeout that kills the process group, `RLIMIT_CPU`, `RLIMIT_FSIZE` and `RLIMIT_CORE=0`, and a fixed minimal environment (`PATH`, `LANG=C`, `TZ=UTC`, `HOME=<tmp>`, sanitizer options). Do not use `RLIMIT_AS` on sanitized runs (ASan reserves large virtual memory); limit their memory through the container and `ASAN_OPTIONS=hard_rss_limit_mb`. Sanitized runs get a longer timeout by a fixed documented factor.
- Sanitizer settings: `ASAN_OPTIONS=abort_on_error=1:halt_on_error=1:symbolize=1:detect_leaks=0:log_path=<rundir>/asan` and `UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=1:log_path=<rundir>/ubsan`, so sanitizer output is kept separate from the program's stderr.
- Every test runs on base and patched, in both builds, with the same settings and limits. Results stay separated by build in the report.

### 3.4 Classification
- Termination: exit code, signal, timeout, or resource limit (each recorded separately), with stdout and stderr.
- Detection mechanism: ASan report, UBSan report, stack protector message (`*** stack smashing detected ***`, i.e., `__stack_chk_fail`), glibc heap check message, or a plain OS signal.
- Error type: from the sanitizer report (heap-buffer-overflow, stack-buffer-overflow, heap-use-after-free, double-free, SEGV near address 0 as null dereference, division by zero, and so on).
- **Confirmed security error** = classified by a sanitizer or a binary protection into a memory-safety error type, and reproduced with the same signature in all 3 replays. Anything else that stops the program (unclassified signal, crash only in release with nothing in the sanitized build, flaky result) is not confirmed and leads to INCONCLUSIVE, not 10. A normal nonzero exit such as an error message plus `exit(1)` is never a vulnerability. Leaks are not counted.
- **Signature** (what "the same error" means): error type plus the top stack frame inside the program's own code (function and file). Use it for replays, for cross-version matching and for minimization.

### 3.5 Correlation with the diff
From the diff, extract changed files, changed line ranges and the functions that contain them. Use the function name in the git hunk header and confirm it against the source; document the method and its limits. For each finding, record which of these evidence items hold:
- the crash frame is in a changed function or on a changed line;
- a changed function appears elsewhere in the stack trace (covers the "length check in the caller" case);
- the same input behaves differently on base and patched in the corresponding build.

If the third item holds together with either of the first two, report the relation as **linked to the patch**, with the evidence listed. Otherwise report it as **unknown**. The status of a finding (below) is decided by execution results; the relation is reported alongside it and never changes the exit code.

### 3.6 Statuses and exit code
- Base findings = confirmed errors on base from the security inputs (and the regression corpus). If there are none, the base error was not reproduced: INCONCLUSIVE.
- A base finding whose signature is confirmed again on patched with any input is **INCOMPLETE_FIX** (incomplete or remaining).
- A base finding whose triggering inputs all run cleanly on patched in both builds (no sanitizer report, no signal, no timeout) is **FIXED**.
- A confirmed error on patched whose signature does not match any base finding is **NEW_ISSUE**.
- A valid test (functional or boundary) that passes the oracle on base and fails it on patched, in all 3 replays, is **FUNCTIONAL_REGRESSION**. If a test already fails on base, report it and do not count it as a regression.
- Everything uncertain (flaky, unclassified crash, timeout where base crashed) is **INCONCLUSIVE**.
- Exit code: compute the four independent flags (build/config error, security failure, functional regression, inconclusive) and apply the priority 30 > 10 > 20 > 40 > 0. Test all 16 flag combinations.

### 3.7 Reproducer bundle, minimization, regression corpus
- Bundle directory per confirmed error: original input, minimized input, commit hash, binary SHA-256, build settings, environment variables, the exact command, the observed result, the three replay results with a flaky flag, and a `replay.sh` that runs `pvt replay`.
- Minimization: ddmin over the input bytes on the sanitized build of the version that fails. The test predicate is "same signature" (error type plus crash function and file), never "nonzero exit". Stop after a fixed maximum number of runs and keep the smallest valid input found. Re-check the minimized input with three replays.
- Corpus: each minimized input is saved to `regression/<target>/<id>/` with what is expected on the base (the signature) and on the patch (no such error and, if the oracle defines it, the expected output and exit code). Skip duplicates. Every later `validate` run includes the corpus inputs automatically.

### 3.8 Hardening
Using pyelftools, on the release builds:
- PIE: `ET_DYN` executable with an interpreter (`PT_INTERP`) or `DF_1_PIE`.
- NX: `PT_GNU_STACK` present and not executable.
- RELRO: none (no `PT_GNU_RELRO`), partial (`PT_GNU_RELRO` only), full (`PT_GNU_RELRO` plus `BIND_NOW`).
- Canary: `__stack_chk_fail` in the symbols or relocations.

Report the evidence for each property (the header field, segment or symbol). Compare base and patched; if a protection got weaker, add a warning to the report and JSON, listing any build files changed in the diff. A warning does not change the exit code. Failing to complete the check makes the run incomplete (40). State in the report that PIE does not prove runtime ASLR and that the canary symbol does not mean every function is protected.

### 3.9 Reports
- JSON with: tool version, inputs (repo, revisions, commit hashes, patch hash), environment, builds, all test runs separated by version and build, findings (status, error type, mechanism, termination, signature, replays, minimized input, bundle path, relation and its evidence), functional results, hardening with evidence and warnings, the four flags, the exit code and the reasons. Document the fields in the README and test that a report contains them.
- A short Markdown report: verdict and reason first, then findings, functional results and hardening.

---

## 4. Targets and versions

- **Target A (real-world):** a real open-source C project with a public CVE, a known upstream fix and a reproducer that ASan detects, with input from file, argv or stdin and a build that works offline. Candidates (check everything against the actual source; do not trust memory): jq 1.5 with CVE-2015-8863 (heap overflow in `tokenadd`), giflib's `gif2rgb`, libxml2's `xmllint`. Choose one you can actually reproduce, and include the exact version in the repo.
- **Target B:** a second independent C/C++ program (another real project, or a non-trivial self-written one).
- For each, create the four versions as real code changes (R25). The incomplete patch's alternative trigger goes in `tests/security`. The regression patch must break valid inputs that the oracle covers.
- Store each target as its base source plus three patch files, and add a small script that creates a git repo under `work/<target>/` with one commit per version, so the tool can be run with `--base`/`--patched` or with `--patch`.
- Write `ORACLE.md` (where each expected behavior comes from) and `VERSIONS.md` (what each version changes and its expected result) for the instructor's approval before running the tool on the patches.

---

## 5. Work plan

1. **Inspect** the repository and environment (OS, compilers, sanitizers, `llvm-symbolizer`, Docker, Python, network). Don't overwrite existing work without understanding it. Create `CLAUDE.md`, `docs/PROGRESS.md`, and `docs/TRACEABILITY.md` with one row per requirement R1–R31 (component, how it is verified, test, evidence, status).
2. **Targets and oracles.** Prepare both targets, their four versions, tests and oracle docs. Gate: the base vulnerability reproduces with ASan on both targets, and all functional tests pass on base in both builds. Then stop and note in PROGRESS.md that the targets, patches and oracles need instructor approval; continue unless the user says otherwise.
3. **Implement** the modules in section 3, each with its unit tests, and commit as you go.
4. **Tests.**
   - Unit: sanitizer parsing, classification, signature matching, diff function extraction, the 16 exit-code combinations, ddmin, config validation.
   - Integration with small C programs in `tests/fixtures/`: heap overflow, stack overflow, use-after-free, double free, null dereference, division by zero, infinite loop (timeout), a program that exits 1 with an error message (must not be a vulnerability), a crash that happens only sometimes (must be flaky, exit 40), and a crash in a callee whose fix is a check in the caller. Hardening checks on binaries built with `-no-pie`/`-pie`, `-z execstack`, `-z norelro`/partial/full RELRO, and with and without stack protector, cross-checked with `readelf`.
   - End-to-end: both targets × four versions through the real CLI, checking the exit codes (0 / 10 / 20), that base shows the vulnerability, the JSON contents, bundles with three replays, the minimized input, and a second run that picks up the regression corpus.
5. **Unseen-patch check.** Write down the expected result first, then write and run a few new patches: a comment-only patch (10), a fix placed in the caller instead of the crash site (0, relation linked through the stack), a patch that introduces a different memory error (10, NEW_ISSUE), a patch that breaks the build (30), and a patch that removes a protection in the build file (hardening warning). Also re-run all scenarios with the patches renamed to random names and check the results don't change. Add a test that greps `src/` for target names, function names and scenario labels and fails on any match. Fix whatever these reveal and re-run the affected tests.
6. **Validate from scratch.** Clone the repo fresh and follow only the README. Run every scenario twice and check the results are identical (ignoring timestamps). Save outputs to `docs/evidence/` and the generated reports to `examples/reports/`.
7. **Final audit.** Use a fresh subagent that has not seen the implementation work to re-run the README instructions and check every requirement R1–R31, trying to find claims that don't hold. Write `docs/FINAL_AUDIT.md`: requirement, where it is implemented, the command run, the result, the evidence file, any limitation. Mark a requirement complete only if its evidence came from this final run.

---

## 6. Documentation

- `README.md`: prerequisites, setup, how to run each scenario and an unseen patch (as a commit or a diff file), how to add a new target, exit codes with their priority, JSON fields. This is the standalone run guide.
- `docs/DESIGN.md`: architecture, the decision rules from sections 3.4 to 3.6, main design decisions with short reasons, and limitations (dynamic testing only covers the paths the tests execute; ASan does not catch every bug class, e.g., uninitialized reads; correlation is evidence, not proof; how isolation works without Docker).
- `docs/DEFENSE.md`: for each module, what it does and its key decision logic, plus three or four small example changes (e.g., change the replay count, add an error type, add a functional test, change a timeout) with the file to edit and the test command that proves it.
- `docs/TRACEABILITY.md`, `docs/PROGRESS.md`, `docs/FINAL_AUDIT.md`, `docs/evidence/`, `examples/reports/`.
- `.github/workflows/pvt.yml`: build the image, run the tests and the scenarios, check the expected exit codes, upload reports and bundles.

---

## 7. Done means

- From a fresh clone, the README steps build and run everything offline.
- On both targets: base shows the vulnerability, correct patch gives 0, incomplete gives 10, regression gives 20, the same on repeated and renamed runs.
- Every confirmed error has a bundle with three replays, original and minimized inputs, and a corpus entry that a later run executes.
- Hardening is reported with evidence, and a build-flag change produces a warning.
- The JSON keeps every finding and flag whatever the exit code; the exit-code priority matches R22.
- The hardcoding test passes, and every requirement in `docs/FINAL_AUDIT.md` is marked verified with evidence, or not verified with the reason.

Start with step 1, keep `docs/PROGRESS.md` updated, and continue through all steps without waiting for confirmation unless a blocker makes a requirement impossible in this environment.
