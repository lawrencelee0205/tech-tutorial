#!/usr/bin/env bash
# Build the image, run it, and check health, user and size.
# Usage: check.sh [--solution]
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
target=exercise
[[ ${1:-} == --solution ]] && target=solution
image=tech-tutorial/infra-002:$target
name=infra-002-check
port=18000

cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build -q -f "$dir/$target/Dockerfile" -t "$image" "$dir/app" >/dev/null
cleanup
docker run -d --name "$name" -p "$port:8000" "$image" >/dev/null

for _ in $(seq 1 20); do
  curl -fs "http://localhost:$port/health" >/dev/null && break
  sleep 0.5
done
curl -fs "http://localhost:$port/health" | grep -q '"status": "ok"' \
  || { echo "FAIL: GET /health did not return ok"; docker logs "$name"; exit 1; }

user=$(docker inspect -f '{{.Config.User}}' "$image")
[[ -n $user && $user != root && $user != 0 ]] \
  || { echo "FAIL: container runs as root (set USER)"; exit 1; }

size_mb=$(( $(docker image inspect -f '{{.Size}}' "$image") / 1000000 ))
(( size_mb < 250 )) \
  || { echo "FAIL: image is ${size_mb}MB; use a slim base image (limit 250MB)"; exit 1; }

echo "PASS ($target): healthy, runs as '$user', ${size_mb}MB"
