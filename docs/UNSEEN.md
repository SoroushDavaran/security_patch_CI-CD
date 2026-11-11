# Unseen-patch check (MASTER_PROMPT step 5)

The expected result for each patch is written here **before** running the tool, to show the verdict
comes from execution, not from knowing the patch. Patches live in `targets/recsum/unseen/` and are
given to the tool as diff files (`--patch`), so the result cannot depend on file names (also checked
by renaming them, R26). Run with `scripts/run_unseen.sh`; evidence is saved to
`docs/evidence/unseen_results.txt`.

| Patch | What it does | Expected exit | Why |
|---|---|---|---|
| `comment_only` | adds a comment, no code change | **10** | the bug is untouched; both triggers still overflow → INCOMPLETE_FIX |
| `caller_fix` | guards field length in the **caller** (`emit`); the crash site `copy_field` is unchanged | **0** | no overflow on any trigger → FIXED; relation **linked** through the stack (changed function `emit` is in the trace), not at the crash line |
| `new_issue` | fixes the original copy but adds a **different** overflow (a 40-byte `scratch` in `emit`) | **10** | original error FIXED, but a confirmed error with a new signature (`…@emit@recsum.c`) appears → NEW_ISSUE |
| `build_break` | introduces a syntax error | **30** | target does not compile → BUILD_OR_CONFIG_ERROR (never a vuln/pass) |
| `harden_weaken` | correct code fix **and** removes `-fstack-protector` in the Makefile | **0** + hardening warning | security fixed and functional intact → PASS; the canary going from yes→no raises a hardening **warning** that does **not** change the exit code (R18/R19) |

All five are also run with the patch file renamed to a random name to confirm name-independence.

See `docs/evidence/unseen_results.txt` for the actual run output.
