#!/usr/bin/env bash
# Build-time semantic asset expansion; no changes to deployed containers.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
release=0.468.0
commit=f12b0de177fbc2a6795e99be065887e72b237123
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if (($# > 1)); then
    echo "Usage: $0 [lucide-source-checkout]" >&2
    exit 2
fi
if (($# == 1)); then
    source=$1
else
    source=$work/source
    git clone --depth 1 --branch "$release" https://github.com/lucide-icons/lucide.git "$source"
fi
# Read only committed content from the exact reviewed release, not working-tree edits.
actual=$(git -C "$source" rev-parse --verify "refs/tags/$release^{commit}")
if [[ "$actual" != "$commit" ]]; then
    echo "Unexpected Lucide release commit: $actual" >&2
    exit 1
fi
mkdir "$work/pack"
git -C "$source" archive "$commit" icons LICENSE | tar -xf - -C "$work/pack"
python3 -m neon_explain.visual_assets.import_lucide "$work/pack" --release "$release" --skip-unsupported
python3 -m neon_explain.visual_assets.build --check
