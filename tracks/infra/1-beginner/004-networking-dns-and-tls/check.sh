#!/usr/bin/env bash
# Run netfacts.py on the captured outputs and compare with expected.txt.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

if ! out=$(python3 "$dir/$target/netfacts.py" "$dir/captures" 2>&1); then
  echo "$out"
  echo "FAIL: netfacts.py crashed (traceback above)"
  exit 1
fi

if diff <(echo "$out") "$dir/expected.txt"; then
  echo "PASS ($target)"
else
  echo "FAIL: output differs from expected.txt (< yours, > expected)"
  exit 1
fi
