#!/usr/bin/env bash
# Validate the Terraform config: structure always; fmt/init/validate/plan if terraform is installed.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

python3 "$dir/check.py" "$dir/$target"

if command -v terraform >/dev/null 2>&1; then
  terraform -chdir="$dir/$target" fmt -check -diff >/dev/null \
    || { echo "FAIL: not formatted; run: terraform -chdir=$target fmt"; exit 1; }
  # Work on a temp copy so the check never touches your state or .terraform/.
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  cp "$dir/$target"/*.tf "$dir/$target"/*.tfvars "$tmp"/
  if terraform -chdir="$tmp" init -backend=false -input=false >/dev/null 2>&1; then
    terraform -chdir="$tmp" validate >/dev/null || { terraform -chdir="$tmp" validate; echo "FAIL: terraform validate"; exit 1; }
    terraform -chdir="$tmp" plan -input=false -var-file=dev.tfvars >/dev/null \
      || { echo "FAIL: terraform plan -var-file=dev.tfvars failed"; exit 1; }
  else
    echo "SKIP terraform init failed (offline? providers must be downloaded once); validate/plan not run"
  fi
else
  echo "SKIP terraform not installed (structural checks only)"
fi

echo "PASS ($target): pinned providers, validated variables, resources and a sensitive output"
