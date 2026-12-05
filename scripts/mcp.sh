#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
source core/scripts/common.sh
case "${1:-status}" in
  up)
    ./scripts/fetch-core.sh
    validate_compose
    app=$(docker compose ps -q --status running app)
    [[ -n "$app" ]] || { echo 'Start the application with scripts/start.sh first.' >&2; exit 1; }
    version=$(python3 -c 'from neon_explain import __version__; print(__version__)')
    expected=$(docker image inspect --format '{{.Id}}' "neon-explain:$version")
    actual=$(docker inspect --format '{{.State.Health.Status}} {{.Image}}' "$app")
    [[ "$actual" == "healthy $expected" ]] || { echo 'Application is unhealthy or uses another image. Check app health and run scripts/update.sh --agent.' >&2; exit 1; }
    # Never recreate the app (and invalidate its Tailscale network namespace) here.
    docker compose --profile agent up -d --no-deps --no-build --wait --wait-timeout 120 mcp
    ;;
  off) docker compose --profile agent stop mcp ;;
  status) docker compose --profile agent ps mcp ;;
  logs) docker compose --profile agent logs --tail 100 mcp ;;
  *) echo 'Usage: scripts/mcp.sh {up|off|status|logs}' >&2; exit 2 ;;
esac
