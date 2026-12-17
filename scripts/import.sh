#!/usr/bin/env bash
set -euo pipefail
show=0
ndjson=0
localizations=0
upgrade=
owner=()
while [[ ${1:-} == --* ]]; do
  case "$1" in --owner) [[ $# -ge 2 && -n $2 ]] || { echo "Owner email required." >&2; exit 2; }; owner=(--owner "$2"); shift;; --upgrade-from) [[ $# -ge 2 && -r $2 && -f $2 ]] || { echo 'Expected digest file required.' >&2; exit 2; }; upgrade=$(realpath "$2"); localizations=1; shift;; --show) show=1;; --ndjson) ndjson=1;; --localizations) localizations=1;; *) echo 'Usage: scripts/import.sh [--owner EMAIL] [--show] [--ndjson|--localizations|--upgrade-from DIGESTS.json] FILE...' >&2; exit 2;; esac
  shift
done
[[ $# -gt 0 ]] || { echo 'Usage: scripts/import.sh [--owner EMAIL] [--show] [--ndjson|--localizations|--upgrade-from DIGESTS.json] FILE...' >&2; exit 2; }
files=()
for file in "$@"; do
  [[ -f $file && -r $file ]] || { echo 'Input file missing or unreadable.' >&2; exit 2; }
  files+=("$(realpath "$file")")
done
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
source core/scripts/common.sh
if (( localizations )); then
  if (( ndjson )); then echo 'Choose --ndjson or --localizations.' >&2; exit 2; fi
  args=(--localizations "${owner[@]}")
  if (( show )); then args+=(--show); fi
  if [[ -n $upgrade ]]; then args+=(--upgrade); fi
  python3 -c 'import json,sys; from pathlib import Path
def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValueError("Duplicate JSON key")
        result[k]=v
    return result
rows=[json.dumps(json.loads(Path(name).read_text(encoding="utf-8"),object_pairs_hook=unique),ensure_ascii=True,allow_nan=False) for name in sys.argv[1:]]
print("\n".join(rows))' ${upgrade:+"$upgrade"} "${files[@]}" | docker compose exec -T app python -m neon_explain.data_cli "${args[@]}"
  exit
fi
for file in "${files[@]}"; do
  args=("${owner[@]}")
  if (( show )); then args+=(--show); fi
  if (( ndjson )); then args+=(--ndjson); fi
  docker compose exec -T app python -m neon_explain.data_cli "${args[@]}" < "$file"
  show=0
done
