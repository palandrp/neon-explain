#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ -f private/settings.env ]] || { echo 'Deployment is not initialized. Run scripts/start.sh first.' >&2; exit 1; }
exec ./scripts/start.sh "$@"
