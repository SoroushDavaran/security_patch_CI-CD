# pvt workbench (local web UI)

A local viewer and debugger for `pvt`: browse the targets and their versions, run `validate` and
`discover`, read the findings/hardening/exit-code explanation instead of raw JSON, compare runs, keep
notes, and try inputs in an Explore panel. It is a **developer aid, not part of the graded tool**.

## Start

```sh
make ui            # or:  PYTHONPATH=src python3 ui/server.py --port 8765
```

Then open <http://127.0.0.1:8765>. The server binds to `127.0.0.1` only.

## How it stays safe / honest
- It only calls the existing CLI (`validate`, `replay`, `discover`) and reads their JSON; it never
  runs a target binary directly and never uses a shell.
- `src/pvt/` does not import from `ui/`; nothing in the UI changes a verdict (the Explore panel is
  labeled "does not affect verdicts" and routes inputs through the normal `validate` pipeline).
- It refuses any path that escapes the repo or `ui/data/`. All UI state lives under `ui/data/`
  (git-ignored): `runs/` (run outputs), `candidates/` (Explore inputs), `notes.json`.

## Folders
- `ui/server.py` — standard-library HTTP server + a small JSON API and a job runner.
- `ui/static/` — single-page frontend (`index.html`, `styles.css`, `app.js`), no build step.
- `ui/data/` — local state (ignored by git).

## Keyboard
`1`/`2`/`3`/`4` switch Projects / Compare / Notes / Explore; the ◐ button toggles light/dark.

## Intentionally not supported
- No authentication, no remote access (localhost only), no multi-user state.
- Running jq is slow (full ASan rebuild); recsum is fast. Large external projects still need a working
  build and a functional oracle — the UI cannot make a target zero-config.
