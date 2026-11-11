#!/usr/bin/env bash
# Build both targets' version repos and run `pvt validate` for every scenario, checking the exit
# codes (base->correct=0, base->incomplete=10, base->regression=20). Writes reports under
# examples/reports/ and the regression corpus under regression/. Used by `make scenarios` and CI.
set -u

HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
PY="${PVT_PYTHON:-python3}"
export PYTHONPATH="$HERE/src"

WORK="${WORK:-$HERE/work}"
OUT="${OUT:-$HERE/examples/reports}"
REG="${REG:-$HERE/regression}"
mkdir -p "$OUT"

fail=0
run() {   # target yaml, repo, version, expected
  local target="$1" repo="$2" version="$3" expected="$4"
  local outdir="$OUT/${target}_${version}"
  "$PY" -m pvt validate --target "targets/$target/target.yaml" --repo "$repo" \
      --base base --patched "$version" --out "$outdir" --regression "$REG" >"$outdir.log" 2>&1
  local rc=$?
  if [ "$rc" -eq "$expected" ]; then
    echo "PASS  $target base->$version : exit $rc"
  else
    echo "FAIL  $target base->$version : exit $rc (expected $expected)  [see $outdir.log]"
    fail=1
  fi
}

for target in jq recsum; do
  repo="$WORK/$target"
  bash scripts/build_target_repo.sh "targets/$target" "$WORK" >/dev/null || { echo "repo build failed: $target"; exit 2; }
  run "$target" "$repo" correct    0
  run "$target" "$repo" incomplete 10
  run "$target" "$repo" regression 20
done

# Demonstrate corpus pickup: a second correct run must still pass (0) and read corpus inputs.
bash scripts/build_target_repo.sh targets/recsum "$WORK" >/dev/null
"$PY" -m pvt validate --target targets/recsum/target.yaml --repo "$WORK/recsum" \
    --base base --patched correct --out "$OUT/recsum_correct_rerun" --regression "$REG" >/dev/null 2>&1
if grep -q '"source": "corpus"' "$OUT/recsum_correct_rerun/report.json"; then
  echo "PASS  recsum corpus pickup on re-run"
else
  echo "FAIL  recsum corpus not picked up on re-run"; fail=1
fi

exit $fail
