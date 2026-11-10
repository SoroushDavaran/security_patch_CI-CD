# jq target — manual behavior matrix (pre-tool gate, MASTER_PROMPT step 2)

Built in WSL Ubuntu. Sanitized = clang `-fsanitize=address,undefined -fno-sanitize-recover=undefined
-fno-omit-frame-pointer -g -O1`. Release = gcc default (`-O2`). Inputs: nK = a bare JSON number of
K `1` digits on stdin, filter `-c .`. n300 = a valid 300-digit number (functional/boundary input).

| version     | SAN n256        | SAN n768        | REL n300 (valid)              | REL map(.+1) |
|-------------|-----------------|-----------------|-------------------------------|--------------|
| base        | ASan OOB, rc 134| ASan OOB, rc 134| `1.1111111111111112e+299` (0) | `[2,3,4]`    |
| correct     | clean, rc 0     | clean, rc 0     | `1.1111111111111112e+299` (0) | `[2,3,4]`    |
| incomplete  | clean, rc 0     | ASan OOB, rc 134| `1.1111111111111112e+299` (0) | `[2,3,4]`    |
| regression  | parse err, rc 4 | parse err, rc 4 | parse error "Number too long" (4) | `[2,3,4]`|

Intended tool verdict: base=vuln reproduces; correct→exit 0; incomplete→exit 10 (alt trigger n768
still overflows); regression→exit 20 (valid n300 passed on base, errors on patched). ASan top frame:
`check_literal jv_parse.c:488` (heap-buffer-overflow WRITE size 1), matching upstream fix 8eb1367.
