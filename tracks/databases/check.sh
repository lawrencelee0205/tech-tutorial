#!/usr/bin/env bash
# Run a lesson's SQL in a fresh schema and its assertions.
# Usage: ./check.sh <lesson-dir> [--solution]
set -euo pipefail
cd "$(dirname "$0")"

lesson=${1:?usage: ./check.sh <lesson-dir> [--solution]}
lesson=${lesson%/}
target=exercise
[[ ${2:-} == --solution ]] && target=solution

files=()
[[ -f $lesson/setup.sql ]] && files+=("$lesson/setup.sql")
files+=("$lesson/$target"/*.sql "$lesson/check.sql")

{
  echo "DROP SCHEMA IF EXISTS lesson CASCADE; CREATE SCHEMA lesson; SET search_path TO lesson;"
  cat "${files[@]}"
} | docker compose exec -T db psql -v ON_ERROR_STOP=1 -q -U learn -d learn

echo "PASS: $lesson ($target)"
