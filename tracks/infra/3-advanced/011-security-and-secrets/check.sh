#!/usr/bin/env bash
# Security checks for app.yaml: structural always; trivy config scan if installed.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution
file="$dir/$target/app.yaml"

python3 "$dir/check.py" "$file"

if command -v trivy >/dev/null 2>&1; then
  trivy config --quiet --severity HIGH,CRITICAL --exit-code 1 "$file" \
    || { echo "FAIL: trivy found HIGH/CRITICAL misconfigurations"; exit 1; }
else
  echo "SKIP trivy not installed (misconfiguration scan)"
fi

echo "PASS ($target): least-privilege RBAC, non-root locked-down pod, digest-pinned image, no plaintext secrets"
