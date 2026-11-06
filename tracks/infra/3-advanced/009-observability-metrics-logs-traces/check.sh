#!/usr/bin/env bash
# 1) burn.py output must match expected.txt  2) alerts.yaml structure (+ promtool if installed)
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

if ! out=$(cd "$dir" && python3 "$target/burn.py" data/incident.csv data/blip.csv data/recovered.csv 2>&1); then
  echo "$out"; echo "FAIL: burn.py crashed (traceback above)"; exit 1
fi
if ! diff <(echo "$out") "$dir/expected.txt"; then
  echo "FAIL: burn.py output differs from expected.txt (< yours, > expected)"; exit 1
fi

python3 "$dir/check.py" "$dir/$target/alerts.yaml"

if command -v promtool >/dev/null 2>&1; then
  promtool check rules "$dir/$target/alerts.yaml" >/dev/null \
    || { promtool check rules "$dir/$target/alerts.yaml"; echo "FAIL: promtool check rules"; exit 1; }
else
  echo "SKIP promtool not installed (PromQL syntax not verified)"
fi

echo "PASS ($target): burn rates match, alert rules are rate-based, multi-window and actionable"
