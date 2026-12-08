#!/usr/bin/env bash
# Validate the landing-zone plan against the requirements and the real region list.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

python3 "$dir/check.py" "$dir/$target/landing-zone.yaml" "$dir/data/regions.json"
echo "PASS ($target): EU regions with a separate DR region, one account/project per environment, multi-zone prod, log archive, tags"
