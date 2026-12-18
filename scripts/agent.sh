#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
usage() {
  echo 'Usage: scripts/agent.sh <adapter>-connect [adapter arguments]' >&2
  echo 'Available connections:' >&2
  for adapter in scripts/agent_adapters/*.py; do
    [[ -f "$adapter" ]] && printf '  %s-connect\n' "$(basename "$adapter" .py)" >&2
  done
  echo 'Hermes: hermes-connect {mcp|chat|chat-check|chat-apply} [container-name] [--state PATH] [--reply-mode dialogue|commands]' >&2
  echo 'MCP service lifecycle: scripts/mcp.sh {up|off|status|logs}' >&2
}
case "${1:-}" in
  -h|--help|help) usage; exit 0 ;;
  *-connect)
    adapter=${1%-connect}; shift
    [[ $adapter =~ ^[a-z0-9]+(-[a-z0-9]+)*$ && -f scripts/agent_adapters/$adapter.py ]] || { usage; exit 2; }
    exec python3 "scripts/agent_adapters/$adapter.py" "$@" ;;
  *) usage; exit 2 ;;
esac
