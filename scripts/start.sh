#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
[[ $# -le 1 && ( $# == 0 || ${1:-} == --agent || ${1:-} == --no-mcp ) ]] || { echo 'Usage: scripts/start.sh [--agent|--no-mcp]' >&2; exit 2; }
for tool in git python3 docker timeout; do
  command -v "$tool" >/dev/null || { echo "Required command not found: $tool" >&2; exit 1; }
done
docker compose version >/dev/null || { echo 'Docker Compose v2 is required.' >&2; exit 1; }
docker info --format '{{.ServerVersion}}' >/dev/null || { echo 'Docker Engine is unavailable.' >&2; exit 1; }
./scripts/bootstrap.sh
source core/scripts/common.sh
validate_compose
docker compose --profile agent config --format json | python3 scripts/validate-build.py
was_agent=$(docker compose --profile agent ps -q --status running mcp)
# Build before stopping running services; a failed build leaves them untouched.
docker compose build app
# The publication sidecar shares the app network namespace.
./scripts/publish.sh off --prepare
if [[ -n $was_agent ]]; then docker compose --profile agent stop mcp; fi
docker compose up -d --no-build --wait --wait-timeout 120 app
if [[ ${1:-} != --no-mcp ]]; then
  ./scripts/mcp.sh up
  echo 'MCP: ready.'
else
  echo 'MCP: disabled for this start.'
fi
# Probe the configured gateway from the running app after local services are ready.
# Allow time for Docker exec to launch the bounded in-container probe.
echo 'Checking Chat Gateway...'
if timeout --kill-after=2s 20s docker compose exec -T app python -m neon_explain.chat_readiness; then
  :
else
  status=$?
  if [[ $status == 124 || $status == 137 ]]; then
    echo 'Chat Gateway: Docker exec timed out or was terminated.' >&2
  fi
  echo "WARNING: Chat Gateway readiness failed (exit $status). Explain remains available. Check the agent gateway and its listener; run scripts/agent.sh hermes-connect chat-check for Hermes." >&2
fi
printf '\nReady. Open http://localhost:%s (or configured LOCAL_URL). If no account exists, create an administrator with:\n  docker compose exec app python -m %s.cli user you@example.com admin --local\n' "$NEON_PORT" "$NEON_RUNTIME_MODULE"
