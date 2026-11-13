# Discovery report (advisory — does not set any verdict)

## Patch hypothesis
patch changes function(s): check_literal; touches numeric constant(s): 256; adjusts a size/length comparison

- changed functions: check_literal
- constants probed: 256
- fuzzer: none — no standard fuzzer (AFL++/libFuzzer) available offline; falling back to patch-directed boundary seeds only (no bespoke mutation engine).
- LLM used: False
- budget used (runs): 150

## Confirmed candidates (by the existing classifier, 3 replays)
- `cand00` (fill:0x32x256@const256, len 256→256): heap-buffer-overflow@check_literal@jv_parse.c — base signal SIGABRT(6); patched clean; through changed function: True

> Advisory only. Promote a candidate by copying it into `targets/<name>/tests/security/` yourself and re-running `pvt validate`.