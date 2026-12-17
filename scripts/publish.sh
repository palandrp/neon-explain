#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"

# Keep settings.env untouched. Core selects its authentication mode at process
# startup, so withdrawing the Funnel route alone does not restore local access.
source core/scripts/common.sh
mode_file=private/local-mode.env
core_publish() { bash core/scripts/publish.sh "$@"; }

prepare_local() {
  # Never enable password authentication until the shared-network sidecar is gone.
  core_publish off || return 1
  local temp
  umask 077
  temp=$(mktemp private/.local-mode-XXXXXX) || return 1
  if printf 'PUBLIC_URL=\n' > "$temp" && mv -f "$temp" "$mode_file"; then return 0; fi
  rm -f "$temp"
  return 1
}

# Check the live listener, not merely the configured environment or /healthz.
local_origin() {
  docker compose exec -T app python -c '
import http.client, json, os
from urllib.parse import urlsplit
origin = os.environ["LOCAL_URL"].rstrip("/")
conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)
try:
    conn.request("GET", "/api/session", headers={"Host": urlsplit(origin).netloc})
    response = conn.getresponse()
    assert response.status == 200
    data = json.load(response)
    assert data.get("local") is True and data.get("oauth") is False
    print(origin)
finally:
    conn.close()
'
}

ensure_local() {
  local running origin binding
  running=$(docker compose ps --status running -q app) || return 1
  if [[ -z "$running" ]]; then
    echo 'Application is stopped. The next start will use local mode.'
    return 0
  fi
  validate_compose || return 1
  # An already-local application need not be restarted. Keep its sessions.
  if ! origin=$(local_origin 2>/dev/null); then
    docker compose up -d --no-build --no-deps --wait --wait-timeout 120 app || return 1
    origin=$(local_origin) || return 1
  fi
  binding=$(docker compose port app 8080) || return 1
  [[ "$binding" == "127.0.0.1:$NEON_PORT" ]] || {
    echo 'Local URL differs from app binding; verify the deployment.' >&2
    return 1
  }
  printf 'Local mode ready. Open %s\n' "$origin"
}

restore_local_after_failure() {
  echo 'Publication failed; restoring local mode.' >&2
  if ! prepare_local || ! ensure_local; then
    echo 'Could not confirm local mode. Run scripts/publish.sh off after correcting the error.' >&2
  fi
}

case "${1:-}" in
  off)
    [[ $# == 1 || ( $# == 2 && $2 == --prepare ) ]] || exit 2
    prepare_local
    # start.sh already rebuilds/recreates app and waits for it. Avoid an
    # intermediate restart of the previous image during a source upgrade.
    if [[ $# == 1 ]]; then ensure_local; fi
    ;;
  init)
    [[ $# == 1 ]] || exit 2
    ./scripts/bootstrap.sh
    prepare_local
    ensure_local
    core_publish init
    ;;
  on)
    [[ $# == 1 ]] || exit 2
    ./scripts/bootstrap.sh
    # Remove any live sidecar before switching the app to OAuth mode.
    core_publish off
    # The original OAuth settings are effectively restored when the override
    # disappears. Core still checks the exact enrolled origin and OAuth listener.
    if rm -f "$mode_file" &&
       validate_compose --oauth &&
       docker compose up -d --no-build --no-deps --wait --wait-timeout 120 app &&
       core_publish on; then
      exit 0
    fi
    restore_local_after_failure
    exit 1
    ;;
  *) exec bash core/scripts/publish.sh "$@" ;;
esac
