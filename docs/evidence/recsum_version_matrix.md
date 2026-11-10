# recsum target — manual behavior matrix (pre-tool gate, MASTER_PROMPT step 2)

SAN = clang `-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer -g -O1`.
REL = gcc `-O2 -g -fstack-protector-strong`. Inputs: name100 / city100 = a 100-byte name/city field;
bd_name9 = valid 9-char name; fn_two = two valid records.

| version | SAN name100 | SAN city100 | REL bd_name9 (valid) | REL fn_two |
|---|---|---|---|---|
| base | ASan stack-buffer-overflow, rc 134 | ASan, rc 134 | `alexander from paris: 5` (0) | ok (0) |
| correct | clean/truncated (0) | clean/truncated (0) | `alexander from paris: 5` (0) | ok (0) |
| incomplete | clean (0) | ASan, rc 134 | `alexander from paris: 5` (0) | ok (0) |
| regression | rejected "name too long", rc 1 | clean (0) | "name too long", rc 1 | ok (0) |

Release base on name100: `*** stack smashing detected ***`, SIGABRT (rc 134) — stack canary.
Sanitized base: ASan `stack-buffer-overflow WRITE size 101`, top frame `emit` (recsum.c:26) via strcpy
(see `recsum_base_asan_name100.txt`). Intended tool verdicts: base=reproduced, correct=0,
incomplete=10 (sec_city100), regression=20 (bd_name9).
