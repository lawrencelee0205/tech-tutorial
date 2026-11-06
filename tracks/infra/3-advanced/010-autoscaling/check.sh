#!/usr/bin/env bash
# 1) replicas.py output must match expected.txt  2) hpa.yaml structure (+ kubeconform if installed)
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

if ! out=$(python3 "$dir/$target/replicas.py" "$dir/data/cpu.csv" "$dir/data/queue.csv" 2>&1); then
  echo "$out"; echo "FAIL: replicas.py crashed (traceback above)"; exit 1
fi
if ! diff <(echo "$out") "$dir/expected.txt"; then
  echo "FAIL: replicas.py output differs from expected.txt (< yours, > expected)"; exit 1
fi

python3 "$dir/check.py" "$dir/$target/hpa.yaml"

if command -v kubeconform >/dev/null 2>&1; then
  kubeconform -strict -summary "$dir/$target/hpa.yaml" || { echo "FAIL: kubeconform schema validation"; exit 1; }
else
  echo "SKIP kubeconform not installed (offline schema validation)"
fi

echo "PASS ($target): replica maths match, HPA has requests, bounds, headroom and stabilisation"
