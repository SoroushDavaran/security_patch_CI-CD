# ORACLE — recsum target

Functional criterion defined before evaluation, from the program specification in `README.md`
(independent of any patched build). Both release and sanitized builds use the same expected stdout
and exit codes.

## Reference source
`targets/recsum/README.md` — input format, output format, exit codes.

## Test sets (exact inputs/args in target.yaml)

### Functional (valid)
| id | input | expected stdout | exit |
|---|---|---|---|
| fn_two | `alice,paris,10` / `bob,rome,20` | `alice from paris: 10` / `bob from rome: 20` / `total: 30` | 0 |
| fn_one | `carol,london,7` | `carol from london: 7` / `total: 7` | 0 |

### Boundary (valid)
| id | input | expected stdout | exit |
|---|---|---|---|
| bd_name9 | `alexander,paris,5` (9-char name) | `alexander from paris: 5` / `total: 5` | 0 |

`bd_name9` is valid (names up to 31 bytes). The **regression** patch rejects names longer than 8
characters ("name too long", exit 1) — that is the functional regression it introduces.

### Invalid (predictable failure)
| id | input | expected exit |
|---|---|---|
| inv_nocomma | `noseparators` | 1 |
| inv_onecomma | `one,comma` | 1 |

## Security triggers (no verdict here)
- `sec_name100` — a 100-byte `name` field: overflows the 32-byte `name` stack buffer
  (stack-buffer-overflow; ASan in the sanitized build, stack canary / `__stack_chk_fail` in release).
- `sec_city100` — a 100-byte `city` field (short name): overflows the `city` buffer. This is the
  **alternative** trigger — the incomplete patch bounds only the `name` copy, so `city` still
  overflows.

> **Approval:** code is self-written for this project; this oracle is the design to approve.
