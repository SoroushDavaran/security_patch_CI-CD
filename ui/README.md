# pvt workbench (local web UI)

A calm, card-based viewer and workbench for `pvt`: browse projects, expand a patch to read its
status, findings, hardening and exit-code explanation, run the four per-patch actions, compare runs,
and keep notes. It is a **developer aid, not part of the graded tool**.

## Start

```sh
make ui            # or:  PYTHONPATH=src python3 ui/server.py --port 8765
```

Open <http://127.0.0.1:8765> (binds to 127.0.0.1 only).

## Layout (three levels, accordion)
1. **Projects** — one section per target (read from `targets/`), with a one-line description and a
   summary (patch count, how many failing). A status-tag legend sits in the header.
2. **Patch cards** — base + correct/incomplete/regression (and any added patch) as cards showing the
   status tag from the last run, finding count and last-run time. Sort/filter by status. Click to
   expand in place.
3. **Expanded patch** — four action buttons with a live log, then labeled blocks: **Findings** (each
   expands to crash location with the changed function highlighted, relation evidence, the 3 replays
   + flaky flag, and original-vs-minimized input), **Functional/boundary/invalid**, **Hardening**
   (base-vs-patched + the always-on caveats), and the **Exit-code explanation** (the four flags and
   which priority rule won).

## The four actions
- **Run validation** — `pvt validate` for this patch; updates the card and findings.
- **Discover / fuzz** — `pvt discover`; shows the hypothesis and confirmed candidates. Labeled
  *advisory — does not change the verdict*; a candidate has a "save candidate" button
  (writes only to `ui/data/candidates/`).
- **Test an input** — run one pasted input on base and patched; shows the classification. Labeled
  *exploration only*.
- **View diff & bugs** — the base-vs-patched diff (changed functions marked) beside the findings.

Plus **Compare** (two runs side by side), **Notes** (searchable, export to Markdown), **Add patch**
(point at a `.diff`), and **Add project** (draft a `target.yaml`, validated by the tool's own config
check before saving under `ui/data/projects/`).

## How it stays safe / honest
- It only calls the existing CLI (`validate`, `discover`, `replay`) and reads their JSON; it never
  runs a target binary directly and never uses a shell. `src/pvt/` never imports from `ui/`; nothing
  in the UI changes a verdict (Explore routes inputs through the normal `validate` pipeline).
- Binds 127.0.0.1 only; refuses any path escaping the repo or `ui/data/`. UI state lives under
  `ui/data/` (git-ignored): `runs/`, `candidates/`, `patches/`, `projects/`, `notes.json`, `state.json`.
- Builds run on a space-free, disk-backed scratch (`~/.pvt-ui`, override `PVT_UI_SCRATCH`) and only
  the small artifacts (report, bundle inputs, discovered candidates) are copied back into `ui/data/`.
  This keeps sanitizer signatures clean even though the repo path contains a space.

## Keyboard / theme
The ◐ button toggles light/dark. Click project and card headers to expand/collapse.

## Intentionally not supported
- No authentication, no remote access (localhost only), no multi-user state.
- Running jq is slow (full ASan rebuild); recsum is fast.
- **Add project is not zero-config:** an external C/C++ project still needs a working build and a
  functional oracle; the form only drafts and config-validates a `target.yaml`.
- The full ASan stack trace is not embedded in the report, so a finding shows its crash *frame*
  (from the signature) and the relation evidence rather than every frame.
