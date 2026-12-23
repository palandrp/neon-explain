#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
[[ -f private/settings.env ]] || { echo 'Deployment is not initialized. Run scripts/start.sh first.' >&2; exit 1; }
[[ $# -le 1 && ( $# == 0 || ${1:-} == --agent || ${1:-} == --no-mcp || ${1:-} == --settings-only ) ]] || { echo 'Usage: scripts/update.sh [--agent|--no-mcp|--settings-only]' >&2; exit 2; }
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

if [[ ${1:-} == --settings-only ]]; then
  # Preserve the current auth mode and image; this is not a source update.
  # The sidecar shares app's network namespace, but MCP does not.
  app=$(docker compose ps --status running -q app)
  [[ -n "$app" ]] || { echo 'Application is not running. Run scripts/start.sh first.' >&2; exit 1; }
  validate_compose
  binding=$(docker compose port app 8080)
  [[ "$binding" == "127.0.0.1:$NEON_PORT" ]] || {
    echo 'Saved local port differs from the running application; use scripts/update.sh for deployment changes.' >&2; exit 1;
  }
  live_public=$(docker compose exec -T app python -c 'import os; print(os.getenv("PUBLIC_URL", "").strip().rstrip("/"))')
  image=$(docker compose --profile publication config --format json |
    LIVE_PUBLIC_URL="$live_public" python3 -c '
import json, os, sys
try:
    app = json.load(sys.stdin)["services"]["app"]
    public = (app["environment"].get("PUBLIC_URL") or "").strip().rstrip("/")
    if public != os.environ["LIVE_PUBLIC_URL"]:
        sys.exit("Saved PUBLIC_URL differs from the running application; use publication lifecycle commands first.")
    image = app["image"]
    if not isinstance(image, str) or not image:
        raise ValueError()
    print(image)
except (ValueError, KeyError, TypeError, AttributeError):
    sys.exit("Cannot validate the saved application settings.")
')
  current=$(docker inspect --format '{{.Image}}' "$app")
  selected=$(docker image inspect --format '{{.Id}}' "$image")
  [[ -n "$current" && "$current" == "$selected" ]] || {
    echo 'Saved image differs from the running application; use scripts/update.sh for deployment changes.' >&2; exit 1;
  }

  # Use Core directly to withdraw/restore the route without changing the
  # local-mode override or switching between local and OAuth listeners.
  if [[ -n "$sidecar" ]]; then
    bash core/scripts/publish.sh off
  fi
  if ! docker compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 120 app; then
    echo 'Application settings could not be applied. Check app health; restore the previous publication mode if needed.' >&2
    echo "Previous publication mode: $mode." >&2
    exit 1
  fi
  case "$mode" in
    public|enrolled)
      action=init
      [[ "$mode" != public ]] || action=on
      if ! bash core/scripts/publish.sh "$action"; then
        echo "Application settings applied, but publication restoration failed. Previous mode: $mode." >&2
        echo "After correcting the error, run scripts/publish.sh $action." >&2
        exit 1
      fi ;;
  esac
  printf 'Settings applied without rebuilding. Publication mode: %s. MCP left unchanged.\n' "$mode"
  exit 0
fi

# Snapshot older installations before the running MCP container is replaced.
if [[ ${1:-} != --no-mcp && -f private/mcp.env ]]; then
  if ! python3 scripts/mcp-update.py before; then
    echo 'WARNING: Previous MCP tools could not be checked. After updating, run ./scripts/agent.sh hermes-connect mcp for your existing Hermes connection and restart its gateway.' >&2
  fi
fi

# start.sh builds before stopping services and checks app/MCP readiness.
./scripts/start.sh "$@"
case "$mode" in
  public) ./scripts/publish.sh on ;;
  enrolled) ./scripts/publish.sh init ;;
esac
# Restore publication before any optional agent work.
if [[ ${1:-} != --no-mcp && -f private/hermes-mcp.json ]]; then
  if ! python3 scripts/mcp-update.py after; then
    echo 'WARNING: Hermes MCP refresh is pending. Recheck the configured container, run ./scripts/agent.sh hermes-connect mcp and restart the gateway after success.' >&2
  fi
fi
printf 'Update complete. Previous publication mode: %s.\n' "$mode"
