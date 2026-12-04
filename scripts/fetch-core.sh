#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(pwd -P)
commit=$(cat CORE_COMMIT)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid Core commit pin.' >&2; exit 1; }
# A Git checkout uses its recorded gitlink; a source archive uses the same pin.
if [[ $(git rev-parse --show-toplevel 2>/dev/null || true) == "$root" ]]; then
  entry=$(git ls-files --stage -- core)
  if [[ $entry == 160000\ * ]]; then
    read -r mode linked stage path <<< "$entry"
    [[ $linked == "$commit" && $stage == 0 && $path == core ]] || { echo 'Core gitlink does not match CORE_COMMIT.' >&2; exit 1; }
    if [[ ! -e core/.git ]]; then
      git submodule update --init --checkout -- core
    fi
  fi
fi
if [[ ! -e core/.git ]]; then
  [[ ! -e core ]] || { echo 'Existing core path is not a Git checkout.' >&2; exit 1; }
  # Publish the checkout only after the exact pinned revision is available.
  tmp=$(mktemp -d "$root/.core-fetch.XXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  git clone --no-checkout https://github.com/palandrp/neon-core.git "$tmp/core"
  git -C "$tmp/core" checkout --detach "$commit"
  mv -T "$tmp/core" core
  rm -rf -- "$tmp"
  trap - EXIT
fi
[[ $(git -C core rev-parse --show-toplevel) == "$root/core" ]] || { echo 'Invalid Core checkout.' >&2; exit 1; }
[[ $(git -C core rev-parse HEAD) == "$commit" ]] || { echo 'Core pin mismatch; explicitly check out CORE_COMMIT.' >&2; exit 1; }
[[ -z $(git -C core status --porcelain) ]] || { echo 'Core checkout contains local changes.' >&2; exit 1; }
