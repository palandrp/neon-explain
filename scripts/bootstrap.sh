#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
./scripts/fetch-core.sh
./scripts/fetch-visual.sh
bash core/scripts/bootstrap.sh
umask 077
if [[ ! -f private/mcp.env ]]; then
  python3 - <<'PY'
import os,secrets
with open('private/mcp.env','x',encoding='utf-8') as f:
    f.write('NEON_EXPLAIN_MCP_TOKEN='+secrets.token_urlsafe(48)+'\n')
PY
fi
chmod 600 private/mcp.env
