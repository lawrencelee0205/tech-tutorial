#!/usr/bin/env bash
# Run cost.py on the price sheet + usage and compare with expected.txt.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

if ! out=$(python3 "$dir/$target/cost.py" "$dir/data/prices.json" "$dir/data/usage.json" 2>&1); then
  echo "$out"; echo "FAIL: cost.py crashed (traceback above)"; exit 1
fi

if diff <(echo "$out") "$dir/expected.txt"; then
  echo "PASS ($target)"
else
  echo "FAIL: output differs from expected.txt (< yours, > expected)"
  exit 1
fi
