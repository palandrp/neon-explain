#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(pwd -P)
commit=$(cat VISUAL_COMMIT)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid Visual commit pin.' >&2; exit 1; }
# A Git checkout uses its recorded gitlink; a source archive uses the same pin.
if [[ $(git rev-parse --show-toplevel 2>/dev/null || true) == "$root" ]]; then
  entry=$(git ls-files --stage -- visual)
  if [[ $entry == 160000\ * ]]; then
    read -r mode linked stage path <<< "$entry"
    [[ $linked == "$commit" && $stage == 0 && $path == visual ]] || { echo 'Visual gitlink does not match VISUAL_COMMIT.' >&2; exit 1; }
    if [[ ! -e visual/.git ]]; then
      git submodule update --init --checkout -- visual
    fi
  else
    echo 'Visual gitlink missing; apply the adoption step or initialize the pinned dependency.' >&2
    exit 1
  fi
fi
if [[ ! -e visual/.git ]]; then
  [[ ! -e visual && ! -L visual ]] || { echo 'Existing visual path is not a Git checkout.' >&2; exit 1; }
  # Publish the checkout only after the exact pinned revision is available.
  tmp=$(mktemp -d "$root/.visual-fetch.XXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  git clone --no-checkout https://github.com/palandrp/neon-visual.git "$tmp/visual"
  git -C "$tmp/visual" checkout --detach "$commit"
  mv -T "$tmp/visual" visual
  rm -rf -- "$tmp"
  trap - EXIT
fi
[[ $(git -C visual rev-parse --show-toplevel) == "$root/visual" ]] || { echo 'Invalid Visual checkout.' >&2; exit 1; }
[[ $(git -C visual rev-parse HEAD) == "$commit" ]] || { echo 'Visual pin mismatch; explicitly check out VISUAL_COMMIT.' >&2; exit 1; }
[[ -z $(git -C visual status --porcelain) ]] || { echo 'Visual checkout contains local changes.' >&2; exit 1; }
