# PROMPT: rebuild the local web UI (`ui/`) — clean, labeled, card-based

The current `ui/` is cluttered and hard to read. Replace it with a clean, well-labeled interface. This touches **only `ui/`**. Do not change `src/pvt/`, the tests, the targets, or any verdict logic. All `CLAUDE.md` rules still apply, including no Claude/co-author lines in commits. The anti-hardcoding test on `src/` must still pass, and the original 58 tests must still pass. Commit this as its own change.

This is a full redesign: the old UI is thrown away and replaced. Keep the same backend contract (the server only calls the existing CLI — `validate`, `discover`, `replay` — and reads their JSON; it never changes a verdict and `src/pvt/` never imports from `ui/`). Rewrite the frontend and reshape the server endpoints as needed to support the layout below.

## What the user did not like
The old UI put everything on one crowded page and was hard to follow. The redesign must feel calm, organized and labeled, so a non-author can open it and immediately understand which project, which patch, what its status is, and what each button does.

## Design language
- Simple and elegant. Palette: sky blue to mint green. Light and dark theme toggle. Generous whitespace, clear hierarchy, readable type, minimal text per element, subtle motion only. Good at desktop width and usable at narrow width.
- Consistent **status tags** used everywhere a patch or finding appears, with a fixed color and label each:
  - exit 0 → green tag "PASS / fixed"
  - exit 10 → red tag "vuln remains / new issue"
  - exit 20 → amber tag "functional regression"
  - exit 30 → grey tag "build/config error"
  - exit 40 → slate tag "inconclusive"
  - not yet run → outline tag "not run"
- A short legend of these tags visible on the projects screen so the colors are self-explanatory.

## Layout: expandable cards (accordion)
One screen, three clear levels, nothing hidden in a wall of JSON.

1. **Project level.** Each project (jq, recsum, and any added later) is a section with its name, a one-line description, and a small summary (how many patches, how many currently failing). Reading the project list from the repo, not hardcoded. An "Add project / add patch" affordance sits here (see below).

2. **Patch level (cards inside a project).** Under each project, list its versions/patches as cards, each showing: patch name, its status tag (from the last run, or "not run"), finding count, and last-run time. The four built-in versions (base, correct, incomplete, regression) appear as four cards; any patch added later appears as another card in the same list. Cards are sortable/filterable by status. Clicking a card expands it in place (accordion) — it does not jump to a different cluttered page.

3. **Expanded patch (inside the card).** When expanded, the card shows, in clearly separated labeled blocks:
   - A row of four action buttons (below).
   - **Findings**: each bug as its own labeled item (status tag, error type, detection mechanism, signature, relation-to-patch with its evidence). Each finding expands to show its stack trace (frames in changed functions highlighted), the 3 replays + flaky flag, and original vs minimized input.
   - **Functional/boundary/invalid results**: pass/fail with the oracle source.
   - **Hardening**: base-vs-patched table with evidence and the always-on caveats (PIE ≠ ASLR; canary ≠ every function).
   - **Exit-code explanation**: the four flags and which priority rule produced the final code.

## The four per-patch action buttons
Each with a clear label and a short tooltip, each streaming a live log in a panel inside the card (never a blank screen; show a clear error on failure):
1. **Run validation** — runs `pvt validate` for this patch; updates the card's status tag and findings.
2. **Discover / fuzz** — runs `pvt discover` for this patch; shows the patch-hypothesis and the confirmed candidate inputs it found. Label it clearly "advisory — does not change the verdict". A found candidate has a "save candidate" button that writes only to `ui/data/candidates/`.
3. **Test an input** — a field/upload to give one input; runs it on base and patched, release and sanitized, and shows the classification side by side. Clearly labeled "exploration only".
4. **View diff & bugs** — side-by-side base-vs-patched diff with changed functions marked and the findings list beside it, so you can read the code change and the bug it relates to together.

## Compare and notes (keep, but tidy)
- A "Compare" action to put two patches side by side (status, flags, hardening, differing tests, diffs).
- Notes on a patch or a finding, saved under `ui/data/`, searchable, exportable as one Markdown file.

## Adding projects and patches
- "Add patch" on a project: point at a commit or a `.diff` file; it becomes a new card in that project's patch list.
- "Add project": point at another C/C++ project (local path, or a Git URL cloned once inside the Docker isolation with no network after clone); the form drafts a `target.yaml`, validated with the tool's own config check before saving. State plainly in the UI that an external project still needs a working build and a functional oracle and cannot be zero-config.

## Rules
- `ui/` only. `127.0.0.1` binding, no `shell=True`, reject paths escaping the repo or `ui/data/`, run the tool exactly as the README does (same isolation), `ui/data/` gitignored, no CDN/build step/external fonts, works offline. New Python deps (if any) in `ui/requirements.txt`. One start command (`make ui`), documented in `ui/README.md`.
- pytest for the server (report parsing, sorting/filtering, path-escape rejection, a job running a tiny fixture through the real CLI, notes saving). Run with the existing suite; confirm the original 58 still pass.
- Do not mark this done until you have started the server, loaded jq and recsum, expanded a patch card with real data, and clicked each of the four buttons at least once against a real run. Save screenshots/output under `docs/evidence/ui/`. In `ui/README.md`, note what is intentionally not supported.
- Report which parts are fully working and which are partial.
