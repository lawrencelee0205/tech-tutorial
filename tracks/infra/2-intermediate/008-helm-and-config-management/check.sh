#!/usr/bin/env bash
# Validate the chart: structure always; helm lint + template if helm is installed.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution
chart="$dir/$target/chart"

python3 "$dir/check.py" "$chart"

if command -v helm >/dev/null 2>&1; then
  helm lint "$chart" -f "$chart/values-prod.yaml" >/dev/null || { helm lint "$chart"; echo "FAIL: helm lint"; exit 1; }
  out=$(helm template orders "$chart" -f "$chart/values-prod.yaml") || { echo "FAIL: helm template"; exit 1; }
  grep -q 'replicas: 3' <<<"$out" || { echo "FAIL: prod render should have replicas: 3"; exit 1; }
  grep -q 'LOG_LEVEL: "info"' <<<"$out" || { echo 'FAIL: prod render should have LOG_LEVEL: "info"'; exit 1; }
else
  echo "SKIP helm not installed (no lint/render)"
fi

echo "PASS ($target): values-driven templates, per-env overrides, config via ConfigMap, secret by reference"
