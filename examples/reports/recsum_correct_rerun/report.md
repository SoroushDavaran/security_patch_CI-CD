# Patch validation report — recsum

**Verdict: exit 0 (PASS)**

Flags raised: none. Exit-code priority is 30 > 10 > 20 > 40 > 0.

## Versions
- repo: `/home/asus/pvt-scratch/work/recsum`
- base: `base` → commit `e740571f239e`
- patched: `correct` → commit `74cf973c08a5`

## Findings
- **FIXED** — `stack-buffer-overflow@copy_field@recsum.c` (type stack-buffer-overflow, via asan, input sec_name100)
  - relation to patch: **unknown** — same input behaves differently on base vs patched (corresponding build)
  - minimized input: 109 → 35 bytes; bundle `/home/asus/pvt-scratch/out/recsum_correct_rerun/bundles/recsum_sec_name100`
  - replays: stable (3 runs)
- **FIXED** — `stack-buffer-overflow@copy_field@recsum.c` (type stack-buffer-overflow, via asan, input sec_city100)
  - relation to patch: **unknown** — same input behaves differently on base vs patched (corresponding build)
  - minimized input: 107 → 35 bytes; bundle `/home/asus/pvt-scratch/out/recsum_correct_rerun/bundles/recsum_sec_city100`
  - replays: stable (3 runs)
- **FIXED** — `stack-buffer-overflow@copy_field@recsum.c` (type stack-buffer-overflow, via asan, input corpus:sec_city100)
  - relation to patch: **unknown** — same input behaves differently on base vs patched (corresponding build)
  - minimized input: 35 → 35 bytes; bundle `/home/asus/pvt-scratch/out/recsum_correct_rerun/bundles/recsum_corpus_sec_city100`
  - replays: stable (3 runs)
- **FIXED** — `stack-buffer-overflow@copy_field@recsum.c` (type stack-buffer-overflow, via asan, input corpus:sec_name100)
  - relation to patch: **unknown** — same input behaves differently on base vs patched (corresponding build)
  - minimized input: 35 → 35 bytes; bundle `/home/asus/pvt-scratch/out/recsum_correct_rerun/bundles/recsum_corpus_sec_name100`
  - replays: stable (3 runs)

## Functional / boundary / invalid tests
- `fn_two` (functional): base=pass, patched=pass → ok
- `fn_one` (functional): base=pass, patched=pass → ok
- `bd_name9` (boundary): base=pass, patched=pass → ok
- `inv_nocomma` (invalid): base=pass, patched=pass → ok
- `inv_onecomma` (invalid): base=pass, patched=pass → ok

## Hardening (release build)
- base: pie=yes, nx=yes, relro=full, canary=yes
- patched: pie=yes, nx=yes, relro=full, canary=yes

> PIE does not prove ASLR is enabled at runtime.
> A stack-canary symbol does not mean every function is protected.
