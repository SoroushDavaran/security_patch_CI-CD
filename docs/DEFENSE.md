# DEFENSE — per-module tour and small worked changes

This document supports the individual examination (R31): what each module does, its key decision
logic, and small changes any member can make and verify by running a test. The modules are small on
purpose so such changes are quick.

## Modules at a glance

| Module | Responsibility | Key decision logic |
|---|---|---|
| `config.py` | Load/validate `target.yaml` | path-safety (inputs stay inside the target dir); non-security tests must cite an `oracle_source`; build commands must be argv lists |
| `run.py` | Isolated single execution | own process group + `RLIMIT_CPU/FSIZE/CORE`; fixed env; sanitizer `log_path`; `RLIMIT_AS` only on release; timeout kills the group |
| `classify.py` | Error type / mechanism / signature | sanitizer detected by report **content**; confirmed only for a classified memory-safety type; signature = type + top in-program frame (func+file) |
| `build.py` | Versions + dual builds | worktree per (version, profile); `--patch` → apply+commit→hash; sanitizer flags owned by the tool; binary SHA-256 |
| `correlate.py` | Finding ↔ diff | linked iff "differs between versions" and (crash-in-changed OR changed-func-in-stack) |
| `verdict.py` | Statuses + exit code | INCOMPLETE/FIXED/NEW/REGRESSION/INCONCLUSIVE; pure priority 30>10>20>40>0 |
| `minimize.py` | Shrink a trigger | ddmin with a "same signature" predicate (never "nonzero exit") |
| `repro.py` | Bundles + corpus | 3 replays decide flaky/stable; corpus keyed by signature with dedup |
| `hardening.py` | NX/PIE/RELRO/canary | pyelftools on the release build; weakening comparison; R19 caveats |
| `report.py` | JSON + Markdown | JSON keeps everything; Markdown leads with verdict/reason |
| `discover.py` | Advisory candidate-input finding | hypothesis from the diff; boundary seeds around constants; keep only classifier-confirmed; never sets a verdict |
| `cli.py` | Orchestration | builds, runs, classifies, correlates, minimizes, grows corpus, verdict; any exception → exit 30 |

## Analyzing a finding (worked example)

For the jq target, `base→incomplete`: the base run of `sec_orig_256` (a 256-byte JSON number)
produces, on the sanitized build, an ASan `heap-buffer-overflow` whose top in-program frame is
`check_literal` in `jv_parse.c` → signature `heap-buffer-overflow@check_literal@jv_parse.c`,
confirmed over 3 replays. On the patched (incomplete) build the same input runs clean, but the
alternative trigger `sec_alt_768` reproduces the **same** signature → `INCOMPLETE_FIX` → security
flag → exit 10. The relation for `sec_orig_256` is **linked** (behaves differently between versions,
and `tokenadd`/`check_literal` are in the changed region); for `sec_alt_768` it is reported
according to the evidence. All of this is in `report.json` under `findings[*]` and `test_runs[*]`.

## Four small changes to demonstrate (each with its test command)

Run tests with `PYTHONPATH=src python3 -m pytest …` (or `make test`). Use the venv Python.

### 1. Change the replay count (3 → 5)
- **File:** `src/pvt/repro.py`, function `run_replays`, parameter `n: int = 3` → `n: int = 5`.
- **Why it matters:** R14 requires at least three replays; raising it strengthens the flaky check.
- **Verify:** `PYTHONPATH=src python3 -m pytest tests/integration/test_fixtures.py -q` still passes;
  run a scenario and confirm `report.json` findings now list 5 replays:
  `python3 -m pvt validate --target targets/recsum/target.yaml --repo work/recsum --base base
  --patched incomplete --out out/x --regression out/reg` then
  `python3 -c "import json;print(len(json.load(open('out/x/report.json'))['findings'][0]['replays']['replays']))"`.

### 2. Add a new recognized error type
- **File:** `src/pvt/classify.py`, add e.g. `"vla-bound-not-positive"` to `MEMORY_SAFETY_TYPES`, and,
  if UBSan phrases it, a branch in `_ubsan_type`.
- **Why:** lets the tool confirm another UBSan class instead of marking it inconclusive.
- **Verify:** add a case to `tests/unit/test_classify.py` feeding a synthetic report, then
  `PYTHONPATH=src python3 -m pytest tests/unit/test_classify.py -q`.

### 3. Add a functional test to a target
- **File:** `targets/recsum/target.yaml`, under `tests.functional`, add
  `{id: fn_three, delivery: file, input_inline: "a,b,1\nc,d,2\ne,f,3\n", args: ["{INPUT}"],
  expect_stdout: "a from b: 1\nc from d: 2\ne from f: 3\ntotal: 6\n", expect_exit: 0,
  oracle_source: "recsum README"}`.
- **Why:** widens the valid-input oracle (R10/R13).
- **Verify:** `PYTHONPATH=src python3 -m pytest tests/unit/test_config.py -q` (config still loads);
  run `base→correct` and confirm `fn_three` appears in `report.json["functional"]` with
  `base_pass=true, patched_pass=true`.

### 4. Change a timeout
- **File:** `targets/recsum/target.yaml`, `run.timeout_sec` (e.g. `10` → `3`), or
  `sanitized_timeout_factor`.
- **Why:** R13 requires identical limits for base and patched; this shows limits are config-driven.
- **Verify:** re-run a scenario; the exit code is unchanged for these fast targets, and the per-run
  durations in `report.json["test_runs"]`/bundle manifests respect the new limit. (A deliberately
  slow fixture would now be reported as a timeout rather than a crash.)

## Where the evidence lives

- Generated reports: `examples/reports/<target>_<version>/report.{json,md}`.
- Reproducer bundles: `…/bundles/<target>_<test>/` (input, minimized, binary, manifest, replay.sh).
- Regression corpus: `regression/<target>/<id>/` (minimized input + expectations).
- Manual pre-tool evidence and ASan reports: `docs/evidence/`.

## Local web UI (`ui/`, developer aid — not graded)
A standard-library HTTP server (`ui/server.py`) plus a no-build single-page frontend
(`ui/static/`). It only calls the existing CLI (`validate`/`replay`/`discover`) and reads their JSON;
`src/pvt/` never imports from `ui/`, the UI never changes a verdict, it binds to 127.0.0.1 only, uses
no shell, and refuses paths escaping the repo or `ui/data/`. Features: project/version browser, run
with a live log, patch detail (findings, functional, hardening, exit-code explanation, diff), compare,
notes, and an Explore panel (labeled "does not affect verdicts") that routes pasted inputs through the
normal `validate --with-discovered` path. Start: `make ui`. Tests: `tests/ui/test_server.py`.
