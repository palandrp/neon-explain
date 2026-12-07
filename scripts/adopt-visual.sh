#!/usr/bin/env bash
# One-time transition from Explain-owned visual code to the published submodule.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(pwd -P)
[[ $(git rev-parse --show-toplevel) == "$root" ]] || { echo 'Run inside the Explain Git checkout.' >&2; exit 1; }
commit=$(cat VISUAL_COMMIT)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid Visual commit pin.' >&2; exit 1; }
# The expanded blobs are large; retire only the exact published versions, never local edits.
files=(neon_explain/visual_assets/manifest.json static/visual-assets.js)
expected=(9ee96afc556cfcd226a9e46ff9fd18f0cd161c88 beb6bfaaf11bd6f7529e2eb954646737c6b7da83)
for i in "${!files[@]}"; do
  path=${files[i]}
  entry=$(git ls-files --stage -- "$path")
  if [[ -z $entry && ! -e $path && ! -L $path ]]; then continue; fi
  [[ -f $path && ! -L $path && $(git hash-object "$path") == "${expected[i]}" ]] || { echo "Local visual file differs: $path; preserve/reconcile it before adoption." >&2; exit 1; }
  [[ $(git rev-parse ":$path") == "${expected[i]}" ]] || { echo "Staged visual file differs: $path" >&2; exit 1; }
done
# Do not overwrite an existing checkout or stage a mismatched gitlink.
entry=$(git ls-files --stage -- visual)
if [[ -n $entry ]]; then
  [[ $entry == "160000 $commit 0"$'\t'visual ]] || { echo 'Existing Visual index entry does not match pin.' >&2; exit 1; }
else
  [[ ! -e visual && ! -L visual ]] || { echo 'Existing visual path; refusing adoption.' >&2; exit 1; }
  git update-index --add --cacheinfo "160000,$commit,visual"
fi
./scripts/fetch-visual.sh
# Verify that the full expanded manifest is preserved and the new bundle is current.
[[ $(git hash-object visual/neon_visual/visual_assets/manifest.json) == "${expected[0]}" ]] || { echo 'Pinned Visual manifest does not match the Explain extraction baseline.' >&2; exit 1; }
(cd visual && python3 -m neon_visual.contracts --check && python3 -m neon_visual.visual_assets.build --check)
for path in "${files[@]}"; do
  if [[ -e $path ]]; then git rm -- "$path"; fi
done
rmdir neon_explain/visual_assets 2>/dev/null || true
printf 'Visual dependency adopted at %s.\n' "$commit"
