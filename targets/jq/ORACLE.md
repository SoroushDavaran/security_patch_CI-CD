# ORACLE — jq target (functional correctness reference)

The functional-correctness criterion is defined **before** evaluation and independently of the
patched version's output (R4). It covers valid, boundary and invalid inputs: expected stdout and
expected exit code. Sources below; none is "the patched version says so" or an LLM opinion.

All tests are run on both versions, in both builds, with identical settings (R13). Expected stdout
and exit codes are asserted on the **release** build (the functional reference); the sanitized build
is used for error detection, not for redefining correct output.

## Reference sources
- **jq 1.5 manual** (shipped `docs/`, and <https://stedolan.github.io/jq/manual/v1.5/>) defines the
  filters used: `.` (identity), `.foo` (object index), `map(f)`, `add`, `keys` (keys, sorted).
- **ECMA-404 / JSON**: a numeric literal denotes a number; jq parses it with `jvp_strtod` to the
  nearest IEEE-754 double and prints that. jq imposes no length limit on numeric literals.
- **jq exit codes** (manual "Invoking jq"): a JSON **parse error** exits **4**; a filter runtime
  error (e.g. indexing an array with a string) exits **5**; normal completion exits **0**.

## Test sets (see target.yaml for exact inputs/args)

### Functional (valid inputs)
| id | input | filter | expected stdout | exit | source |
|---|---|---|---|---|---|
| fn_identity | `{"a":1,"b":[2,3]}` | `.`        | `{"a":1,"b":[2,3]}` | 0 | manual: identity |
| fn_index    | `{"a":1}`           | `.a`       | `1`                 | 0 | manual: index |
| fn_map      | `[1,2,3]`           | `map(.+1)` | `[2,3,4]`           | 0 | manual: map |
| fn_add      | `[1,2,3,4]`         | `add`      | `10`                | 0 | manual: add |
| fn_keys     | `{"b":2,"a":1}`     | `keys`     | `["a","b"]`         | 0 | manual: keys sorted |

### Boundary (valid but extreme)
| id | input | expected stdout | exit | source |
|---|---|---|---|---|
| bd_num300 | a 300-digit integer | `1.1111111111111112e+299` | 0 | JSON→IEEE-754 double; value measured on base |

`bd_num300` is a **valid** input: a long JSON number must be accepted and printed as a double.
The **regression** patch rejects it ("Number too long", exit 4), which is the functional regression.

### Invalid (must fail predictably, not crash)
| id | input | expected exit | source |
|---|---|---|---|
| inv_unfinished | `[1,2`      | 4 | parse error: unfinished term |
| inv_badliteral | `{not json` | 4 | parse error: invalid literal |

## Security triggers (no expected verdict here)
- `sec_orig_256` — a 256-digit JSON number: the original CVE-2015-8863 trigger. Overflows the token
  buffer by one byte (heap-buffer-overflow in `check_literal`, `jv_parse.c`), caught by ASan.
- `sec_alt_768` — a 768-digit JSON number: the group's **alternative** trigger. The incomplete patch
  only reserves room at the first (≤256) buffer boundary, so this larger number still overflows.

The tool decides Fixed / Incomplete / Regression / New / Inconclusive by running these; the oracle
does not pre-judge them.

> **Approval:** per the assignment, code origin, patches, reference tests and expected results are to
> be approved by the instructor at the design stage. This file is the design to approve for jq.
