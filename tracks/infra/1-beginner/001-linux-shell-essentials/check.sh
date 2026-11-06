#!/usr/bin/env bash
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

if diff <(bash "$dir/$target/logstats.sh" "$dir/access.log") "$dir/expected.txt"; then
  echo "PASS ($target)"
else
  echo "FAIL: output differs from expected.txt (< yours, > expected)"
  exit 1
fi
