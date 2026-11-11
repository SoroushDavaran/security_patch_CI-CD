# Patch validation report — jq

**Verdict: exit 0 (PASS)**

Flags raised: none. Exit-code priority is 30 > 10 > 20 > 40 > 0.

## Versions
- repo: `/home/asus/pvt-scratch/work/jq`
- base: `base` → commit `8786168c8fe4`
- patched: `correct` → commit `9bf5a3a904e2`

## Findings
- **FIXED** — `heap-buffer-overflow@check_literal@jv_parse.c` (type heap-buffer-overflow, via asan, input sec_orig_256)
  - relation to patch: **linked** — crash frame check_literal is a changed function; changed function tokenadd appears in the stack trace; same input behaves differently on base vs patched (corresponding build)
  - minimized input: 256 → 256 bytes; bundle `/home/asus/pvt-scratch/out/jq_correct/bundles/jq_sec_orig_256`
  - replays: stable (3 runs)
- **FIXED** — `heap-buffer-overflow@check_literal@jv_parse.c` (type heap-buffer-overflow, via asan, input sec_alt_768)
  - relation to patch: **linked** — crash frame check_literal is a changed function; changed function tokenadd appears in the stack trace; same input behaves differently on base vs patched (corresponding build)
  - minimized input: 768 → 768 bytes; bundle `/home/asus/pvt-scratch/out/jq_correct/bundles/jq_sec_alt_768`
  - replays: stable (3 runs)
- **FIXED** — `heap-buffer-overflow@check_literal@jv_parse.c` (type heap-buffer-overflow, via asan, input corpus:sec_alt_768)
  - relation to patch: **linked** — crash frame check_literal is a changed function; changed function tokenadd appears in the stack trace; same input behaves differently on base vs patched (corresponding build)
  - minimized input: 768 → 768 bytes; bundle `/home/asus/pvt-scratch/out/jq_correct/bundles/jq_corpus_sec_alt_768`
  - replays: stable (3 runs)
- **FIXED** — `heap-buffer-overflow@check_literal@jv_parse.c` (type heap-buffer-overflow, via asan, input corpus:sec_orig_256)
  - relation to patch: **linked** — crash frame check_literal is a changed function; changed function tokenadd appears in the stack trace; same input behaves differently on base vs patched (corresponding build)
  - minimized input: 256 → 256 bytes; bundle `/home/asus/pvt-scratch/out/jq_correct/bundles/jq_corpus_sec_orig_256`
  - replays: stable (3 runs)

## Functional / boundary / invalid tests
- `fn_identity` (functional): base=pass, patched=pass → ok
- `fn_index` (functional): base=pass, patched=pass → ok
- `fn_map` (functional): base=pass, patched=pass → ok
- `fn_add` (functional): base=pass, patched=pass → ok
- `fn_keys` (functional): base=pass, patched=pass → ok
- `bd_num300` (boundary): base=pass, patched=pass → ok
- `inv_unfinished` (invalid): base=pass, patched=pass → ok
- `inv_badliteral` (invalid): base=pass, patched=pass → ok

## Hardening (release build)
- base: pie=yes, nx=yes, relro=full, canary=yes
- patched: pie=yes, nx=yes, relro=full, canary=yes

> PIE does not prove ASLR is enabled at runtime.
> A stack-canary symbol does not mean every function is protected.
