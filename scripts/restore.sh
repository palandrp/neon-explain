#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 && -f "$1" && -r "$1" ]] || { echo 'Usage: scripts/restore.sh /path/to/backup.sqlite3' >&2; exit 2; }
file=$(realpath "$1")
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
./scripts/fetch-core.sh
# Confirm before stopping either writer. Core performs the offline restore and
# checks the database schema and integrity before replacing the database.
echo 'Restore replaces the live database, revokes sessions and stops publication and MCP.' >&2
printf 'Type RESTORE to continue: '
read -r answer
[[ "$answer" == RESTORE ]] || exit 1
./scripts/agent.sh off
printf 'RESTORE\n' | bash core/scripts/restore.sh "$file"
echo 'Restore finished. Restart MCP and publication explicitly if needed.'
