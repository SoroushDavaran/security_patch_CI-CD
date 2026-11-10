#!/usr/bin/env bash
# Build a git repo with one commit per version for a target, so the pvt tool can be run with
# --base/--patched (revisions) or --patch FILE (diff). Idempotent: recreates work/<name> each time.
#
# Usage: scripts/build_target_repo.sh targets/<name> [WORKROOT]
#   WORKROOT defaults to ./work . The repo is created at WORKROOT/<name>.
#
# Each patch in the target's `versions:` map becomes a branch named after the version, created from
# the base commit (patches are independent, all applied to base). The base is branch/commit `base`.
# The tool never uses these names to decide anything; they are a convenience for running scenarios.
set -euo pipefail

TARGET_DIR="${1:?usage: build_target_repo.sh targets/<name> [WORKROOT]}"
WORKROOT="${2:-work}"
TARGET_DIR="$(cd "$TARGET_DIR" && pwd)"
NAME="$(python3 -c 'import sys,yaml;print(yaml.safe_load(open(sys.argv[1]))["name"])' "$TARGET_DIR/target.yaml")"
SRC_SUB="$(python3 -c 'import sys,yaml;print(yaml.safe_load(open(sys.argv[1])).get("source_dir","src-base"))' "$TARGET_DIR/target.yaml")"
SRC="$TARGET_DIR/$SRC_SUB"

DEST="$WORKROOT/$NAME"
rm -rf "$DEST"
mkdir -p "$DEST"
cp -r "$SRC/." "$DEST/"
cd "$DEST"

git init -q
git config user.name pvt-target
git config user.email pvt@localhost
git config core.autocrlf false
git add -A
git commit -q -m "base"
git branch -M base
BASE_COMMIT="$(git rev-parse HEAD)"
echo "base $BASE_COMMIT"

# Read version -> patch mapping (skip base / null).
mapfile -t ROWS < <(python3 - "$TARGET_DIR/target.yaml" <<'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1]))
for ver, spec in (cfg.get("versions") or {}).items():
    patch = (spec or {}).get("patch")
    if patch:
        print(f"{ver}\t{patch}")
PY
)

for row in "${ROWS[@]}"; do
  ver="${row%%$'\t'*}"; patch="${row#*$'\t'}"
  git checkout -q base
  git checkout -q -b "$ver"
  git apply --whitespace=nowarn "$TARGET_DIR/$patch"
  git add -A
  git commit -q -m "$ver"
  echo "$ver $(git rev-parse HEAD)"
done

git checkout -q base
echo "repo ready at $DEST"
