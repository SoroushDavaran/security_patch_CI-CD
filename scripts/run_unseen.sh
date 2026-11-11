#!/usr/bin/env bash
# Run the step-5 unseen patches on recsum via --patch and check the expected exit codes.
# Also re-runs each with a randomized file name to confirm name-independence (R26).
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
PY="${PVT_PYTHON:-python3}"
export PYTHONPATH="$HERE/src"
WORK="${WORK:-/tmp/unseen_work}"
OUT="${OUT:-/tmp/unseen_out}"
REG="${REG:-/tmp/unseen_reg}"
rm -rf "$WORK" "$OUT" "$REG"
mkdir -p "$WORK" "$OUT" "$REG"
bash scripts/build_target_repo.sh targets/recsum "$WORK" >/dev/null || { echo "repo build failed"; exit 2; }

declare -A EXPECT=( [comment_only]=10 [caller_fix]=0 [new_issue]=10 [build_break]=30 [harden_weaken]=0 )
fail=0
for name in comment_only caller_fix new_issue build_break harden_weaken; do
  exp="${EXPECT[$name]}"
  "$PY" -m pvt validate --target targets/recsum/target.yaml --repo "$WORK/recsum" --base base \
      --patch "targets/recsum/unseen/$name.patch" --out "$OUT/$name" --regression "$REG" >"$OUT/$name.log" 2>&1
  rc=$?
  tag="OK"; [ "$rc" != "$exp" ] && { tag="FAIL"; fail=1; }
  extra=""
  if [ "$name" = "harden_weaken" ] && grep -q "weakened" "$OUT/$name/report.json" 2>/dev/null; then
    extra=" [hardening warning present]"
  fi
  if [ "$name" = "caller_fix" ]; then
    relation=$(grep -o '"relation": "[^"]*"' "$OUT/$name/report.json" 2>/dev/null | head -1)
    extra=" [$relation]"
  fi
  if [ "$name" = "new_issue" ]; then
    grep -q NEW_ISSUE "$OUT/$name/report.json" 2>/dev/null && extra=" [NEW_ISSUE present]"
  fi
  echo "$tag  $name -> exit $rc (expected $exp)$extra"

  # name-independence: same patch under a random name
  rnd="$OUT/rnd_$RANDOM$RANDOM.patch"; cp "targets/recsum/unseen/$name.patch" "$rnd"
  "$PY" -m pvt validate --target targets/recsum/target.yaml --repo "$WORK/recsum" --base base \
      --patch "$rnd" --out "$OUT/${name}_rnd" --regression "$REG" >/dev/null 2>&1
  rc2=$?
  [ "$rc2" = "$rc" ] || { echo "    FAIL name-independence: renamed gave $rc2 vs $rc"; fail=1; }
done
exit $fail
