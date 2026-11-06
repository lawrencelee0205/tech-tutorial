#!/usr/bin/env bash
# Validate ci.yml: structure always, actionlint if available.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution
file="$dir/$target/ci.yml"

python3 "$dir/check.py" "$file"

if command -v actionlint >/dev/null 2>&1; then
  actionlint -shellcheck= "$file" || { echo "FAIL: actionlint found problems"; exit 1; }
else
  echo "SKIP actionlint not installed (expression/syntax linting)"
fi

echo "PASS ($target): triggers, permissions, matrix, cache, pinned actions, gated deploy"
