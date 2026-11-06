#!/usr/bin/env bash
# Validate app.yaml: structure always; kubeconform / kubectl server dry-run if available.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution
file="$dir/$target/app.yaml"

python3 "$dir/check.py" "$file"

if command -v kubeconform >/dev/null 2>&1; then
  kubeconform -strict -summary "$file" || { echo "FAIL: kubeconform schema validation"; exit 1; }
else
  echo "SKIP kubeconform not installed (offline schema validation)"
fi

if command -v kubectl >/dev/null 2>&1 && kubectl version --request-timeout=3s >/dev/null 2>&1; then
  kubectl apply --dry-run=server -f "$file" >/dev/null \
    || { echo "FAIL: kubectl apply --dry-run=server rejected the manifest"; exit 1; }
else
  echo "SKIP kubectl or a reachable cluster not found (no server-side dry run)"
fi

echo "PASS ($target): replicas, pinned image, probes, resources, Service wiring"
