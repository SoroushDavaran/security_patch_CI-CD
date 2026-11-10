# VERSIONS — jq target (four versions, R25)

Base is **jq 1.5** (source in `src-base/`, from the official `jq-1.5.tar.gz`, tarball SHA-256
`c4d2bfec6436341113419debf479d833692cc5cdab7eb0326b5a4d4fbe9f493c`). The other three versions are
the patch files in `patches/`, each a real code change to `src/jv_parse.c`. The repo builder
(`scripts/build_target_repo.sh`) makes a git repo with one commit per version so the tool can be run
with `--base/--patched` or with `--patch FILE`.

The vulnerability is **CVE-2015-8863**: an off-by-one in the JSON token buffer. `tokenadd()` grows
the buffer only when `tokenpos == tokenlen`, but `check_literal()` later writes a NUL at
`tokenbuf[tokenpos]`; when a numeric token exactly fills the buffer (length 256, then 768, …) that
write lands one byte past the heap allocation. Fixed upstream in commit `8eb1367`.

| Version | File | What it changes | Expected tool result |
|---|---|---|---|
| **Vulnerable base** | — | jq 1.5 as shipped. The 256- and 768-digit number triggers both overflow (ASan heap-buffer-overflow, `check_literal` @ `jv_parse.c:488`). | Base error reproduced (prerequisite for any verdict) |
| **Correct patch** | `patches/correct.patch` | The upstream fix: grow in `tokenadd` when `tokenpos >= tokenlen-1`, reserving room for the NUL. | **exit 0** — both triggers clean under ASan; all functional/boundary tests still pass |
| **Incomplete patch** | `patches/incomplete.patch` | In `check_literal`, reserve one extra byte only when `tokenlen <= 256`. Blocks the 256 trigger but the 768 trigger still overflows. | **exit 10** — vulnerability remains on the alternative trigger `sec_alt_768` |
| **Regression patch** | `patches/regression.patch` | In `check_literal`, reject any numeric token with `tokenpos >= 255` ("Number too long"). No overflow in the tests, but a **valid** long number (`bd_num300`) that base accepts is now rejected. | **exit 20** — functional regression on `bd_num300`; no confirmed security error remains |

## Measured behavior matrix (pre-tool gate)
See `docs/evidence/jq_version_matrix.md`. Summary (SAN = sanitized/clang, REL = release/gcc):

| version | SAN 256-digit | SAN 768-digit | REL 300-digit (valid) |
|---|---|---|---|
| base | ASan OOB (134) | ASan OOB (134) | `1.1111111111111112e+299` (0) |
| correct | clean (0) | clean (0) | `1.1111111111111112e+299` (0) |
| incomplete | clean (0) | ASan OOB (134) | `1.1111111111111112e+299` (0) |
| regression | parse err (4) | parse err (4) | parse error "Number too long" (4) |

## Notes
- The alternative trigger (768-digit) is designed by us and recorded in `tests/security/` and the
  regression corpus the tool grows, as required for the incomplete-patch scenario (R25.3).
- Release builds do **not** crash on the 256 trigger (a 1-byte heap overflow is silent there); the
  error is only observed under the sanitized build. This is exactly why release and sanitized results
  are reported separately (R12).
