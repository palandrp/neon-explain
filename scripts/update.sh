#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
[[ -f private/settings.env ]] || { echo 'Deployment is not initialized. Run scripts/start.sh first.' >&2; exit 1; }
[[ $# -le 1 && ( $# == 0 || ${1:-} == --agent || ${1:-} == --no-mcp ) ]] || { echo 'Usage: scripts/update.sh [--agent|--no-mcp]' >&2; exit 2; }
source core/scripts/common.sh
compose=(docker compose --profile publication)

# Capture the live route before start.sh removes the shared-network sidecar.
mode=local
if ! sidecar=$("${compose[@]}" ps --status running -q tailscale); then
  echo 'Cannot inspect publication state; update aborted.' >&2
  exit 1
fi
if [[ -n "$sidecar" ]]; then
  if ! origin=$(./scripts/publish.sh origin); then
    echo 'Cannot resolve Tailscale origin; update aborted.' >&2
    exit 1
  fi
  if ! route=$("${compose[@]}" exec -T tailscale tailscale serve status --json); then
    echo 'Cannot read existing Tailscale routes; update aborted.' >&2
    exit 1
  fi
  if ! mode=$(printf '%s' "$route" | docker compose exec -T app python -c '
import json, sys
from neon_core.publication import verify_config
try:
    route = json.load(sys.stdin)
    if verify_config(route, sys.argv[1]):
        print("public")
    elif route is None or (isinstance(route, dict) and not any(route.values())):
        print("enrolled")
    else:
        sys.exit(1)
except (ValueError, TypeError):
    sys.exit(1)
' "$origin"); then
    echo 'Cannot verify existing Tailscale routes; update aborted.' >&2
    exit 1
  fi
  case "$mode" in
    public) validate_compose --oauth --origin "$origin" ;;
    enrolled) ;;
    *) echo 'Unexpected publication state; update aborted.' >&2; exit 1 ;;
  esac
fi

# start.sh builds before stopping services and checks app/MCP readiness.
./scripts/start.sh "$@"
case "$mode" in
  public) ./scripts/publish.sh on ;;
  enrolled) ./scripts/publish.sh init ;;
esac
printf 'Update complete. Previous publication mode: %s.\n' "$mode"
