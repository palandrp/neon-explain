#!/usr/bin/env bash
set -euo pipefail
show=0
ndjson=0
while [[ ${1:-} == --* ]]; do
  case "$1" in --show) show=1;; --ndjson) ndjson=1;; *) echo 'Usage: scripts/import.sh [--show] [--ndjson] FILE...' >&2; exit 2;; esac
  shift
done
[[ $# -gt 0 ]] || { echo 'Usage: scripts/import.sh [--show] [--ndjson] FILE...' >&2; exit 2; }
files=()
for file in "$@"; do
  [[ -f $file && -r $file ]] || { echo 'Input file missing or unreadable.' >&2; exit 2; }
  files+=("$(realpath "$file")")
done
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
source core/scripts/common.sh
for file in "${files[@]}"; do
  args=()
  if (( show )); then args+=(--show); fi
  if (( ndjson )); then args+=(--ndjson); fi
  docker compose exec -T app python -m neon_explain.data_cli "${args[@]}" < "$file"
  show=0
done
