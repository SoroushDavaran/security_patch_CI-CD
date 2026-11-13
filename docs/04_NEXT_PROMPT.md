# NEXT PROMPT: walkthrough, patch-directed discovery, and a local web UI

Context: this is a defensive security course assignment (Sharif University, Data and Network Security, Project 1). The tool `pvt` validates that security patches fix known memory-safety bugs and do not break behavior. It uses public, already-patched CVEs. There is no exploitation or weaponization anywhere in this work. The tool `pvt` is finished, tested (58 tests) and committed.

This prompt adds three things. Do them **in this order, each finished and verified before the next, each in its own commit(s)**:

1. Part 1: a walkthrough document so the team understands the repo.
2. Part 2: `pvt discover`, a patch-directed test-input finder that is advisory only.
3. Part 3: a local web UI to view, run, compare and annotate everything.

## Rules that still apply

- All `CLAUDE.md` rules: real execution only; nothing marked done without saved evidence under `docs/evidence/`; no hardcoded target names, function names or scenario labels in `src/`; deterministic verdicts; **no Claude, co-author or "Generated with" lines in commits**.
- Do not change existing behavior. The 58 tests, the e2e expected exit codes (0 / 10 / 20 on both targets), the exit-code priority (30 > 10 > 20 > 40 > 0) and the behavior of `pvt validate` with its current flags must stay identical. Run the full existing suite after each part and confirm it still passes.
- Keep it simple. Prefer the standard library and existing, well-known tools over new custom machinery. Keep each new module small enough that one team member can explain it at the defense.
- Update `docs/PROGRESS.md`, `README.md`, `docs/DESIGN.md` and `docs/DEFENSE.md` where the new parts belong.

---

## Part 1: Walkthrough document

Write `docs/HOW_IT_WORKS.md` from the real code and real runs, not from memory. Every command in it must be one you actually ran in this session.

Contents:
1. **Map of the repo**: each top-level folder and each module in `src/pvt/`, one line each.
2. **How to run things**: setup, `make test`, one scenario with `pvt validate` (both `--patched REV` and `--patch FILE`), `pvt replay`, the scenario script, the unseen-patch script, and where outputs land.
3. **The two targets and their four versions**: the bug, what each patch changes, the expected exit code, and where the oracle and security inputs live.
4. **One worked example end to end**: follow one real run (for example jq's incomplete patch) through build, test runs, classification, signature, replays, correlation evidence, status, exit code, bundle and corpus entry, showing the real files and JSON fields at each step.
5. **Where each decision is made**: file and function for the exit-code priority, the confirmed-error rule, the signature, the correlation relation and the hardening warning.
6. **What is unclear, fragile or unverified**, listed honestly.

Plain language, readable in about 20 minutes. Commit.

---

## Part 2: `pvt discover` (patch-directed test-input finding, advisory only)

### What and why
Today the group must hand-write the triggering inputs in `targets/<name>/tests/security`. This step lets the tool **propose** triggering inputs on its own, by reasoning from the diff and by differential testing of the base vs patched builds. It is an aid, not a replacement: the group-designed tests remain the required, primary source, exactly as the assignment states, and this step never changes a verdict by itself.

### Hard boundaries
- `pvt discover` is a **separate command** and a separate module `src/pvt/discover.py`. `pvt validate` does not call it unless the user passes `--with-discovered DIR`.
- Discovered inputs are only **candidate test inputs**. The final security verdict always comes from the existing `validate` pipeline run on those inputs (confirmed-error rule, 3 replays, same classifier). Finding a crash in discover never sets an exit code on its own.
- Deterministic and bounded: fixed `--seed`, and a fixed **execution budget** `--budget` (count of runs, not wall-clock), so results are reproducible. Reuse the existing sandbox, limits and classifier; do not add a second execution path.

### Approach (prefer a standard fuzzer over custom input-mangling)
```
pvt discover --target targets/X/target.yaml --repo PATH --base REV (--patched REV | --patch FILE)
             --out DIR [--budget N] [--seed S] [--llm]
```
1. **Patch hypothesis (rule-based, from the existing diff code):** read the changed functions and the simple facts on changed lines (numeric constants, size/length comparisons, null checks). Write a short plain-language hypothesis to the output, e.g. "patch tightens a length comparison against 256 in function F". No input generation here, just a description the team can read.
2. **Seed corpus:** the target's own existing valid/boundary test inputs become the seed corpus. Add, per extracted constant, seeds whose relevant length or numeric field equals that constant and the constant ±1. This is ordinary boundary-value testing driven by the patch.
3. **Differential fuzzing with a standard tool:** run a well-known fuzzer (AFL++ or libFuzzer via a tiny harness, whichever builds offline in the container) against the **base** build compiled with ASan, seeded from step 2, under the existing sandbox and limits, capped by `--budget` and `--seed`. This is standard practice for confirming a known class of bug is reachable. If neither fuzzer is available in the container, fall back to replaying the step-2 boundary seeds only, and say so in the report. Do not hand-roll a bespoke input-mutation engine; lean on the fuzzer.
4. **Keep only real, patch-relevant findings:** a candidate is kept only if the existing classifier confirms a memory-safety error on the base build (same rules as validate, 3 replays). Record whether its stack passes through a changed function; prefer those. Deduplicate by signature.
5. **Differential check:** run each kept candidate on the **patched** build too and record whether the same error still occurs there. Save candidates (original and, via the existing minimizer, minimized) under `--out`, each with its hypothesis link, signature, replays, and base-vs-patched outcome.

### Optional LLM help (`--llm`, off by default)
If `DEEPSEEK_API_KEY` is set and `--llm` is passed, send only the diff hunks and the input-format description, and ask for a short natural-language guess of what the patch fixes and a few candidate input descriptions. Every LLM suggestion is treated as a **hypothesis only**: it is turned into a concrete input, run through the normal pipeline, and kept only if execution confirms a real error. The LLM never sets a status, a relation or an exit code. Credentials come from the environment only, never committed; all network failures degrade to "LLM unavailable" with no effect on results. Everything in Part 2 must work fully with no key and no network.

### Tests and done-criteria
- Unit tests: hypothesis extraction from a known diff; budget and seed make runs reproducible; a discovered candidate is only kept when the classifier confirms it.
- Integration: on the jq base, `pvt discover` finds at least one input that the classifier confirms, and that same input run through `pvt validate --with-discovered` reproduces the known finding. Save evidence under `docs/evidence/discover/`.
- Confirm the original 58 tests still pass and plain `pvt validate` is unchanged.
- In `docs/DESIGN.md`, state plainly: discovery is advisory, the verdict is still execution-based and deterministic, and the group-authored tests remain the primary required source.

---

## Part 3: Local debugging web UI

A viewer and workbench to see, run, compare and annotate what the tool does, instead of reading JSON. Entirely inside `ui/`. It only calls the existing CLI (`validate`, `replay`, `discover`) and reads their JSON. It is a developer aid, not part of the graded tool: `src/pvt/` must not import from `ui/`, nothing in the UI may change a verdict, and the anti-hardcoding test on `src/` must still pass.

### Stack (small, offline)
- A small Python server in `ui/server.py` (FastAPI or standard library, whichever needs fewer new deps; put any in `ui/requirements.txt`), plus one single-page frontend in plain HTML, CSS and vanilla JS. No build step, no CDN, no external fonts; must work offline.
- Bind to `127.0.0.1` only. Never `shell=True`. Reject any path escaping the repo or `ui/data/`. Run the tool exactly as the README does (same isolation); never run targets directly from the server. Store UI state under `ui/data/` and gitignore it. One start command documented in `ui/README.md` (e.g. `make ui`).

### Design
Simple and elegant. Palette sky blue to mint green, light and dark themes, generous spacing, clear type, minimal text, keyboard navigation. Consistent colored badges for exit codes (0/10/20/30/40) and statuses (FIXED, INCOMPLETE_FIX, NEW_ISSUE, FUNCTIONAL_REGRESSION, INCONCLUSIVE). Check it visually at desktop and narrow widths before calling it done.

### Features
1. **Projects.** Default view shows the two built-in targets and their four versions each, discovered by reading `targets/` and the work repos/patch files (do not hardcode names in the server). An "Add project" form points at another C/C++ project (local path or a Git URL cloned once, built inside the Docker isolation with no network after clone) and drafts a `target.yaml`, validated with the tool's own config check before saving. The UI states clearly that an external project still needs a working build and a functional oracle and cannot be zero-config.
2. **Patch list.** Per project, base and each patch as cards: last exit code, statuses, finding count, last-run time. Sort and filter by exit code, status, name, date. Buttons: "Run validation", "Run all", "Discover inputs" (Part 2), with a live streamed log and a clear failure message instead of a blank page.
3. **Patch detail.** Side-by-side base-vs-patched diff with changed functions marked and per-line comments; findings table (status, error type, detection mechanism, termination, signature, relation + evidence); the three replays and flaky flag; original vs minimized input (text and hex) with sizes; sanitizer stack trace with changed-function frames highlighted; functional/boundary/invalid results with oracle source; hardening table base vs patched with evidence, warnings and the note that PIE does not prove ASLR; and an exit-code explanation showing the four flags and which priority rule won.
4. **Compare.** Pick two patches or two runs and see diffs, statuses, flags, hardening and differing tests side by side.
5. **Notes.** Free-text comments on a patch, finding or diff line, saved locally, searchable, exportable as one Markdown file.
6. **Explore panel (labeled "does not affect verdicts").** Run a pasted or uploaded input on base and patched, release and sanitized, and show the classification. Run the minimizer on an input and show its result. Launch `pvt discover` and show its hypothesis and the confirmed candidates; a "save as candidate" button writes only to `ui/data/candidates/`. Candidates reach `targets/*/tests/security` only when the user copies them by hand and re-runs `pvt validate`.

### Tests and done-criteria
- pytest for the server: report parsing, sorting, path-escape rejection, a job running a tiny fixture through the real CLI, notes saving. Run with the existing suite and confirm the original 58 still pass.
- Do not mark Part 3 done until you have started the server, loaded the default two projects, run at least one real validation and one discover from the UI backend, and viewed a patch detail page with real data. Save evidence under `docs/evidence/ui/`.
- `ui/README.md`: start command, folders, and what is intentionally not supported.
