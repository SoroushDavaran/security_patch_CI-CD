# Sample reproducer bundles

One self-contained reproducer bundle per target, as a committed example of the deliverable the tool
produces at runtime (`pvt validate` writes one bundle per confirmed finding under `<out>/bundles/`).
Each bundle here is the **alternative trigger** that still crashes on the *incomplete* patch:

- `jq/jq_sec_alt_768/` — a 768-digit JSON number (CVE-2015-8863 heap overflow in `check_literal`).
- `recsum/recsum_sec_city100/` — a 100-byte `city` field (stack overflow in `copy_field`).

## Contents of a bundle (matches the assignment §3.3)
- `input.bin` — the triggering input; `minimized.bin` — the ddmin-minimized input (same signature).
- `manifest.json` — commit hash, binary SHA-256, compiler + build flags (CFLAGS/LDFLAGS), the effective
  environment, the delivery/args, the signature, the observed termination, and the 3 replays + flaky flag.
- `binary` — the exact sanitized ELF, so replay needs no rebuild.
- `replay.sh` — re-runs the bundle via `pvt replay`.

## Replay
```sh
PYTHONPATH=src python3 -m pvt replay examples/bundles/recsum/recsum_sec_city100
# -> 3 replays, each 'OK', then: [pvt replay] REPRODUCED
```
If the committed `binary` does not run in your environment (different ASan runtime), rebuild at the
recorded `commit` with the recorded flags from `manifest.json`, or just run `pvt validate`, which
regenerates a fresh bundle with a matching binary.
