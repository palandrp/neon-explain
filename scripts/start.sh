#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
[[ $# -le 1 && ( $# == 0 || ${1:-} == --agent ) ]] || { echo 'Usage: scripts/start.sh [--agent]' >&2; exit 2; }
./scripts/bootstrap.sh
# Keep a running MCP service on the same image and schema as the app.
source core/scripts/common.sh
was_agent=$(docker compose --profile agent ps -q --status running mcp)
if [[ -n $was_agent ]]; then docker compose --profile agent stop mcp; fi
bash core/scripts/start.sh
if [[ ${1:-} == --agent || -n $was_agent ]]; then ./scripts/agent.sh up; fi
