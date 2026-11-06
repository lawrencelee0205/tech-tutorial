#!/usr/bin/env bash
# Validate compose.yaml: structure always, `docker compose config` if available.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution

python3 "$dir/check.py" "$dir/$target"

if docker compose version >/dev/null 2>&1; then
  # `config` only parses and resolves the file; it doesn't need the daemon.
  if ! out=$(cd "$dir/$target" && docker compose config -q 2>&1); then
    echo "FAIL: docker compose config rejected the file:"; echo "$out"; exit 1
  fi
else
  echo "SKIP docker compose not installed (structural checks only)"
fi

echo "PASS ($target): healthchecks, depends_on conditions, env, pinned images and a named volume"
