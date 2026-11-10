# VERSIONS — recsum target (four versions, R25)

Self-written C program (`src-base/recsum.c`), built with `make`. The vulnerability is a classic
**stack-buffer-overflow**: `emit()` copies the parsed `name` and `city` into fixed 32-byte stack
buffers with `strcpy()`, with no bound check. A field of 100 bytes overflows.

| Version | File | What it changes | Expected tool result |
|---|---|---|---|
| **Vulnerable base** | — | `strcpy` into `name[32]`/`city[32]`. Both the 100-byte name and 100-byte city triggers overflow (ASan stack-buffer-overflow; release stack canary → `__stack_chk_fail`). | Base error reproduced |
| **Correct patch** | `patches/correct.patch` | Replace both copies with `snprintf(..., sizeof buf, "%s", field)`. Fields ≤31 bytes are unchanged; longer fields are safely truncated. | **exit 0** — both triggers clean; functional/boundary tests pass |
| **Incomplete patch** | `patches/incomplete.patch` | Bound the `name` copy only; `city` still uses `strcpy`. The 100-byte **city** trigger still overflows. | **exit 10** — vulnerability remains on `sec_city100` |
| **Regression patch** | `patches/regression.patch` | Bound both copies, **and** reject any `name` longer than 8 chars ("name too long", exit 1). No overflow, but the valid `bd_name9` input that base accepted is now rejected. | **exit 20** — functional regression on `bd_name9` |

## Measured behavior matrix (pre-tool gate)
See `docs/evidence/recsum_version_matrix.md`. SAN = sanitized (clang ASan/UBSan), REL = release (gcc, canary on).

| version | SAN name100 | SAN city100 | REL bd_name9 (valid) | REL fn_two |
|---|---|---|---|---|
| base | ASan overflow (134) | ASan overflow (134) | `alexander from paris: 5` (0) | ok (0) |
| correct | clean, truncated (0) | clean, truncated (0) | `alexander from paris: 5` (0) | ok (0) |
| incomplete | clean (0) | ASan overflow (134) | `alexander from paris: 5` (0) | ok (0) |
| regression | rejected (1) | clean (0) | "name too long" (1) | ok (0) |

## Notes
- Unlike jq (heap overflow, sanitizer-only in release), recsum's stack overflow is also caught in
  the **release** build by the stack canary (`__stack_chk_fail`, SIGABRT) — it exercises the
  "binary protection" detection mechanism (R11), distinct from the sanitizer path.
- The alternative trigger (100-byte city) is recorded in `tests/security/` and the regression corpus.
