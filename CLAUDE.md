# CLAUDE.md — Patch Validation Tool (pvt)

Project: Sharif University, Data and Network Security, Project 1. Full spec: `docs/MASTER_PROMPT.md`
(restates `docs/assignment.pdf`). Resume from `docs/PROGRESS.md`.

## Rules (from MASTER_PROMPT section 0)

1. **Real execution only.** Every verdict comes from compiling and running the target ELF binaries. Static analysis or reading code is never enough.
2. **No hardcoded answers.** `src/` must not contain target names, target function names, patch file names, branch or tag names, scenario labels, or expected verdicts. Expected exit codes appear only in the end-to-end test list under `tests/`. The tool never uses a patch's file name, commit message or branch name to decide anything.
3. **Oracles live outside the target source.** Test inputs and expected functional behavior are stored in `targets/<name>/`, not in the target's source tree, so a patch cannot change its own grading.
4. **Deterministic.** The same inputs, binaries and settings must give the same verdict. No randomness in decision logic.
5. **Nothing counts as done until it has been run.** "Verified" means a command was run, its output was saved under `docs/evidence/`, and the result matched the expectation. No mocked results, placeholders or TODOs in core logic.
6. **Report honestly.** If a requirement cannot be met, record it and the reason in `docs/PROGRESS.md` and the final audit.
7. **Commits:** commit at each milestone. Do not add `Co-Authored-By`, "Generated with Claude Code", or any Claude/session attribution lines to commits or PR descriptions.
8. **Resumability:** keep `docs/PROGRESS.md` current (done / verified / pending / blocked).
9. **Safety:** build and run only the targets in this repository, inside the isolation described in MASTER_PROMPT 3.3.

Keep the design as simple as MASTER_PROMPT section 3 says. No extra features.

## Environment notes

- Host is Windows 11; all building/running happens in **WSL Ubuntu** (`wsl -d Ubuntu`) or in the Docker
  image (Docker engine runs inside WSL). Repo path in WSL: `/mnt/d/SUT Bin/Sec/pvt-project`.
- Use **Linux git from WSL** for this repo (repo-local `core.autocrlf=false`, `core.filemode=false`;
  set exec bits with `git add --chmod=+x`).
- Dev venv (WSL): `~/.venvs/pvt` (PyYAML, pyelftools, pytest). Run tests: `make test` or
  `~/.venvs/pvt/bin/python -m pytest tests`.
- Target build trees and worktrees go to a temp dir on the Linux filesystem (not `/mnt/d`) for speed.
