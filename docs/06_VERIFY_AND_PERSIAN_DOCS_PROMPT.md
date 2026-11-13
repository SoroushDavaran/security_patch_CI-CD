# PROMPT: final cross-check against the assignment, then a Persian guide

Two tasks, in order, each its own commit. All `CLAUDE.md` rules still apply (real execution, evidence under `docs/evidence/`, no Claude/co-author lines in commits). Do not change `src/pvt/` behavior, the tests, or the verdict logic while doing this.

---

## Task 1: Cross-check the whole project against the assignment and confirm it is correct

Re-read `docs/assignment.pdf` (the Persian original) and `docs/MASTER_PROMPT.md`. Then go requirement by requirement through R1–R31 and **prove** each one from the current repository, not from memory. For every requirement, actually run the command that demonstrates it and capture the output.

Do this as a fresh check: run `make test` and `make scenarios` (and `run_unseen.sh`) now, from the current state, and point each requirement at the real evidence it produces.

Produce (or refresh) `docs/FINAL_AUDIT.md` as a table with, per requirement:
- requirement id and one-line text,
- where it is implemented (file:function),
- the exact command run to check it,
- the result (pass / partial / not met),
- the evidence file under `docs/evidence/`,
- any limitation.

Rules for honesty:
- Mark a requirement **pass only if** you ran something and saw the expected result this time. If a check was not run now, mark it "not re-verified".
- If anything regressed since the last audit (for example the new `discover` command or the rebuilt `ui/` broke a test, changed an exit code, or made the anti-hardcoding grep fail), say so plainly at the top under a "Problems found" heading, fix it, re-run, and only then mark it pass.
- Confirm specifically: the two targets each give correct→0, incomplete→10, regression→20; base demonstrates the vulnerability; the exit-code priority is 30>10>20>40>0; all findings/flags stay in the JSON; the anti-hardcoding grep over `src/` is clean; `src/pvt/` does not import `ui/`; the tool runs with no network and no LLM key.

End Task 1 with a short verdict at the top of `docs/FINAL_AUDIT.md`: either "All R1–R31 verified from this run" or a clear list of what is not met. Do not claim done unless the evidence files exist.

---

## Task 2: Persian guide to the project and the UI

Write `docs/RAHNAMA_FA.md` in **Persian**, for the team (it is read by people, so it can be informal but precise). It must be understandable by someone who did not write the code. Keep it plain, no marketing tone. Cover:

1. **پروژه چه می‌کند** — in a few sentences: it validates a security patch by actually building and running the program, and answers whether the bug is fixed, remains, a new one appeared, or behavior broke. The five exit codes and what each means.
2. **دو هدف (jq و recsum)** — what each program is, what the bug is, and the four versions (base / correct / incomplete / regression) with their expected exit code.
3. **چطور اجرا کنیم** — the real commands: setup, `make test`, running a scenario, `pvt validate` with a commit and with a `.diff`, `pvt replay`, `pvt discover`, and `make ui`.
4. **بخش‌های UI و کار هرکدام** — the most important part for the user. Walk through the rebuilt interface section by section:
   - the project list and the status-tag legend (which color means which exit code),
   - the patch cards and what the tags mean,
   - the expanded patch card: findings, functional results, hardening, exit-code explanation,
   - the four buttons on each patch and exactly what each one does, and which ones are advisory and do not change the verdict (discover/fuzz and test-an-input),
   - compare, notes, and adding a new patch/project.
   Describe what the user sees and does, not the server code.
5. **چیزهایی که باید حواسمان باشد** — the honest limitations (dynamic testing only covers executed paths; discovery and fuzzing are advisory; per-finding status is by signature; builds must be on a disk-backed filesystem, not tmpfs), in plain Persian.

Keep it readable in about 15 minutes. This document is a guide, not a second copy of the English docs; it should help the team understand and demo the project, and especially understand the UI they are looking at.

After both tasks: report at the top of your reply whether Task 1 found any problems, and list them if so.
