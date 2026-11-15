# pvt — Security Patch Validation & Regression Testing Tool

`pvt` decides, **by actually building and running ELF binaries**, whether a security patch for a
C/C++ program fixed a memory-safety bug, left it (incompletely) in place, introduced a new one, or
broke valid behavior — and reports a CI-friendly exit code with a structured JSON report and
reproducer bundles. It is the Project-1 deliverable for Sharif University, Data and Network Security
(the full assignment is restated in `docs/MASTER_PROMPT.md`).

Nothing is decided from file names, commit messages or static inspection: every verdict comes from a
real run, and the same inputs always give the same verdict.

## What it does

Given a **base** (vulnerable) revision, a **patched** revision (or a diff file) and the git diff
between them, the tool:

1. builds both versions in two profiles — **release** (the project's own flags) and **sanitized**
   (ASan + UBSan) — each in its own git worktree;
2. runs every **security trigger** and every **functional / boundary / invalid** test on both
   versions in both builds, with identical limits;
3. **classifies** each crash (error type, detection mechanism, termination) and computes a
   cross-version **signature** (error type + crash function + file);
4. **correlates** each finding with the diff (crash in a changed function/line, a changed function
   elsewhere in the stack, or different behavior between versions);
5. **minimizes** each confirmed trigger (ddmin, "same signature" predicate) into a **reproducer
   bundle** and grows a **regression corpus** that later runs replay automatically;
6. checks **binary hardening** (NX / PIE / RELRO / canary) on the release build and warns on
   weakening;
7. emits a **JSON** report, a short **Markdown** summary, and an **exit code**.

## Prerequisites

Linux x86-64 (native or WSL), or use the Docker image. Tools: `gcc`, `clang` (with ASan/UBSan) and
`llvm-symbolizer`, `git`, `make`, Python 3.10+ with `PyYAML`, `pyelftools`, `pytest`. For jq's
autotools build: `autoconf`/`automake`/`libtool` are only needed if you regenerate the build system
(the shipped source builds without them).

```sh
make venv            # creates .venv with the Python deps
# or: python3 -m pip install pyyaml pyelftools pytest
```

Everything also runs offline inside the container:

```sh
make docker-build
make docker-test     # runs the full suite + all scenarios with --network none
```

## Running a scenario

Build a target's version repo (one commit per version), then validate:

```sh
bash scripts/build_target_repo.sh targets/jq work      # creates work/jq (branches: base, correct, …)

PYTHONPATH=src python3 -m pvt validate \
    --target targets/jq/target.yaml \
    --repo work/jq --base base --patched correct \
    --out out/jq_correct
echo $?        # 0
```

Run them all and check the exit codes:

```sh
make scenarios       # writes reports to examples/reports/, corpus to regression/
```

Expected per target: `correct` → **0**, `incomplete` → **10**, `regression` → **20**.

### Giving an unseen patch

A patch may be a **commit** (`--patched REV`) or a **diff file** (`--patch FILE`, applied to base in
a throwaway worktree and committed). The result does not depend on the file's name:

```sh
PYTHONPATH=src python3 -m pvt validate --target targets/jq/target.yaml \
    --repo work/jq --base base --patch some_unseen.patch --out out/unseen
```

### Discovering candidate inputs (advisory)

`pvt discover` proposes triggering inputs by reasoning from the diff and boundary-testing the base
build. It is **advisory**: it never sets a verdict. Candidates reach a verdict only when you run them
through `validate`.

```sh
PYTHONPATH=src python3 -m pvt discover --target targets/jq/target.yaml \
    --repo work/jq --base base --patched incomplete --out out/jq_discover --budget 150 --seed 0
# then, optionally, feed them into the real pipeline:
PYTHONPATH=src python3 -m pvt validate --target targets/jq/target.yaml --repo work/jq \
    --base base --patched incomplete --out out/jq_val --with-discovered out/jq_discover
```

Deterministic (`--seed`, `--budget` = run count). Optional `--llm` uses `DEEPSEEK_API_KEY` for a
hypothesis only; everything works with no key and no network. Group-authored security tests remain the
primary required source. See `docs/DESIGN.md §Discovery`.

### Replaying a reproducer

```sh
PYTHONPATH=src python3 -m pvt replay out/jq_incomplete/bundles/jq_sec_alt_768
# or: PVT="python3 -m pvt" sh <bundle>/replay.sh
```

## Exit codes (priority 30 > 10 > 20 > 40 > 0)

| Code | Label | Meaning |
|---|---|---|
| 0 | PASS | base error reproduced, not observed on patched, no other confirmed security error, all functional/mandatory checks passed |
| 10 | VULN_REMAINS / NEW_ISSUE | the base error still occurs, or another memory-safety error is confirmed |
| 20 | FUNC_REGRESSION | a valid test that passed on base fails on patched |
| 30 | BUILD_OR_CONFIG_ERROR | target does not build, config is incomplete, or the tool/environment failed |
| 40 | INCONCLUSIVE | a mandatory check did not complete or evidence is insufficient (base error not reproduced, flaky, unclassified crash) |

When several conditions hold, the highest-priority code wins; **all** findings and flags remain in
the JSON regardless of the exit code.

## Adding a new target

Create `targets/<name>/` with:
- `src-base/` — the base source tree (buildable offline);
- `patches/*.patch` — the patched versions (human names only; the tool never reads them to decide);
- `target.yaml` — build commands (argv lists, with `{CC}`/`{CFLAGS}`/`{LDFLAGS}` for the sanitized
  profile), the binary path, run limits, and the `functional` / `boundary` / `invalid` / `security`
  test sets (security tests carry **no** expected verdict);
- `ORACLE.md`, `VERSIONS.md` — the functional reference and what each version changes.

See `targets/jq/` and `targets/recsum/` for worked examples, and `docs/DESIGN.md` for the schema.

## JSON report fields

Top-level keys (see `docs/DESIGN.md §Report` for the full description):
`tool_version`, `target`, `inputs` (repo, revisions, commit hashes, patch SHA-256),
`environment`, `builds` (per version/profile: commit, binary SHA-256, compiler, flags),
`test_runs` (security checks with termination, stdout, stderr, and classification per version and build),
`findings` (status, error type, mechanism,
termination, signature, replays, minimized length, bundle path, relation + evidence),
`functional` (oracle results and runtime observations for both profiles), `statuses`
(independent verdict items), `hardening` (per property value + evidence, warnings, caveats),
`flags` (the four independent flags), `exit_code`, `exit_label`, `reasons`.

## Repository layout

```
src/pvt/            the tool (config, run, classify, build, correlate, verdict, minimize, repro,
                    hardening, report, cli)
targets/<name>/     base source + patches + target.yaml + ORACLE.md + VERSIONS.md + tests
tests/              unit, integration (C fixtures), e2e (scenarios through the CLI)
regression/<name>/  auto-grown corpus (minimized inputs + expectations)
examples/reports/   generated reports
docs/               MASTER_PROMPT, DESIGN, DEFENSE, PROGRESS, TRACEABILITY, FINAL_AUDIT, evidence/
scripts/            build_target_repo.sh, run_scenarios.sh
Dockerfile, Makefile, .github/workflows/pvt.yml
```

### Local web UI (developer aid)

A localhost viewer/workbench to browse targets, run `validate`/`discover`, read findings, hardening
and the exit-code explanation, compare runs, keep notes, and try inputs in an Explore panel:

```sh
make ui        # http://127.0.0.1:8765
```

It only calls the existing CLI and reads its JSON; it never changes a verdict. See `ui/README.md`.

---

New to the repo? Read `docs/HOW_IT_WORKS.md` first — a ~20-minute plain-language walkthrough with one
worked example end to end. Then `docs/DESIGN.md` for architecture and decision rules, `docs/DEFENSE.md`
for a per-module tour and small worked changes, and `docs/FINAL_AUDIT.md` for the
requirement-by-requirement verification.
