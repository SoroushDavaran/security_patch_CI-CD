#!/usr/bin/env bash
# Build each target's version repo and run `pvt validate` for every scenario, checking the exit
# codes (base->correct=0, base->incomplete=10, base->regression=20). Clean reports are copied into
# examples/reports/ and the regression corpus grows under regression/. Used by `make scenarios`/CI.
#
# IMPORTANT: build worktrees and per-run output go on a DISK-BACKED filesystem, never tmpfs. On this
# project's WSL host /tmp is a small RAM-backed tmpfs; putting jq's ASan worktrees there exhausts RAM
# and the OOM killer takes down the run. Use an ext4 scratch (default ~/pvt-scratch). Override with
# PVT_SCRATCH. TARGETS (default "jq recsum") limits which targets run, so a foreground invocation can
# stay under a timeout cap.
set -u

HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
PY="${PVT_PYTHON:-python3}"
export PYTHONPATH="$HERE/src"

SCRATCH="${PVT_SCRATCH:-$HOME/pvt-scratch}"
WORK="$SCRATCH/work"
OUT="$SCRATCH/out"
REG="${REG:-$HERE/regression}"            # committed corpus (small files)
REPORTS="${PVT_REPORTS:-$HERE/examples/reports}"
TARGETS="${TARGETS:-jq recsum}"
rm -rf "$WORK" "$OUT"
mkdir -p "$WORK" "$OUT" "$REPORTS"

# Guard: refuse to use a tmpfs scratch (that is exactly the failure this script avoids).
if [ "$(stat -f -c %T "$SCRATCH" 2>/dev/null || echo unknown)" = "tmpfs" ]; then
  echo "ERROR: scratch $SCRATCH is on tmpfs (RAM-backed); set PVT_SCRATCH to a disk-backed path" >&2
  exit 2
fi

fail=0
copy_report() {   # $1=scenario name
  local name="$1"
  mkdir -p "$REPORTS/$name"
  cp -f "$OUT/$name/report.json" "$OUT/$name/report.md" "$REPORTS/$name/"
}

run() {   # target, repo, version, expected
  local target="$1" repo="$2" version="$3" expected="$4"
  local name="${target}_${version}"
  "$PY" -m pvt validate --target "targets/$target/target.yaml" --repo "$repo" \
      --base base --patched "$version" --out "$OUT/$name" --regression "$REG" >"$OUT/$name.log" 2>&1
  local rc=$?
  local report_ok=0
  copy_report "$name" || report_ok=1
  if [ "$rc" -eq "$expected" ] && [ "$report_ok" -eq 0 ]; then
    echo "PASS  $target base->$version : exit $rc"
  else
    echo "FAIL  $target base->$version : exit $rc (expected $expected), report_ok=$report_ok [see $OUT/$name.log]"
    tail -n 80 "$OUT/$name.log"
    fail=1
  fi
}

for target in $TARGETS; do
  repo="$WORK/$target"
  bash scripts/build_target_repo.sh "targets/$target" "$WORK" >/dev/null || { echo "repo build failed: $target"; exit 2; }
  run "$target" "$repo" correct    0
  run "$target" "$repo" incomplete 10
  run "$target" "$repo" regression 20
done

# Demonstrate corpus pickup (recsum, fast): a second correct run must still pass and read the corpus.
if echo " $TARGETS " | grep -q " recsum "; then
  bash scripts/build_target_repo.sh targets/recsum "$WORK" >/dev/null || { echo "repo build failed: recsum rerun"; exit 2; }
  "$PY" -m pvt validate --target targets/recsum/target.yaml --repo "$WORK/recsum" \
      --base base --patched correct --out "$OUT/recsum_correct_rerun" --regression "$REG" >"$OUT/recsum_correct_rerun.log" 2>&1
  rerun_rc=$?
  rerun_report_ok=0
  copy_report "recsum_correct_rerun" || rerun_report_ok=1
  if [ "$rerun_rc" -eq 0 ] && [ "$rerun_report_ok" -eq 0 ] && \
      grep -q '"source": "corpus"' "$OUT/recsum_correct_rerun/report.json"; then
    echo "PASS  recsum corpus pickup on re-run"
  else
    echo "FAIL  recsum corpus re-run: exit $rerun_rc or corpus not picked up [see $OUT/recsum_correct_rerun.log]"
    tail -n 80 "$OUT/recsum_correct_rerun.log"
    fail=1
  fi
fi

echo "scenarios complete (fail=$fail); reports in $REPORTS, corpus in $REG"
exit $fail
