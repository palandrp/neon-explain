# Visual asset registry

## Boundary

The registry resolves stable IDs to metadata. It does not own documents, revisions,
localization, authentication, MCP or layout. It has no database or network dependency.
The application imports only `neon_explain.visual_assets` and the public port defined
in `contract.py`. `local.py` is an adapter selected by `registry()`.

| Operation | Contract |
| --- | --- |
| `contains(asset_id)` | Boolean membership; malformed or unknown IDs return false |
| `get(asset_id)` | JSON metadata; unknown IDs raise `RegistryError` |
| `search(query, category, limit, offset)` | `{items, total, offset, limit}`; AND keyword match, deterministic ranking, 1–100 per page |

Metadata contains `id`, `name`, `category`, `tags`, `collection`, `release`, `source`
and optional `color` and `monochrome_color`. Artwork is not part of the search or lookup response. The
composition root can replace the local adapter with a remote implementation of this
port. Transport, availability, caching and credentials belong in that adapter.

IDs have the form `namespace:slug` (for example `lucide:rocket`, `brand:docker`).
Retain existing IDs and glyphs when adding assets; stored and historical documents
refer to them. A changed glyph requires compatibility review. Missing assets in an
old document render without the icon; new writes reject unknown IDs.

## Browser port

`NEONVisualAssets.renderIcon(id[, {x,y,size}])` returns trusted SVG markup or an empty
string. No user-supplied markup, URLs or CSS are accepted. The caller owns placement,
layout and adjacent text. The provider owns glyphs, brand color and contrast.
Semantic glyphs use `currentColor`. The default `contrast` provider retains the
registered color and gives brands below a 3:1 ratio against the dark tile surface
a neutral background. Geometry is uniformly inset on that background. Application
composition may select `NEONVisualAssets.createProvider('original')` for the
registered glyph without a plate, or `createProvider('monochrome')` for an explicitly
registered monochrome variant (otherwise the contrast rendering is used). These
are provider options, not DSL properties. No automatic brand recoloring. The browser provider can be replaced independently of the
presentation renderer if asset delivery moves to a separate service.

`static/visual-assets.js` is generated from the same manifest as the server metadata;
`static/visual-assets.css` provides base styling. Do not edit generated JavaScript.
The current provider loads the small asset bundle in one local script; a larger pack
may require sharded or demand-loaded delivery behind the same browser interface.

## Assets and build

`manifest.json` contains the base pack, including optional Lucide expansions.
`brand-pack.json` contains additional curated brands. Both are merged by the registry
and compiler; duplicate IDs are rejected. `NOTICE` records license notices and trademark considerations. Add only
reviewed assets; collection licensing does not grant rights to individual marks.
The compiler permits a closed set of SVG geometry elements and numeric/path
attributes plus literal `none` and `currentColor` paint values and numeric opacity in [0, 1]. It rejects
scripts, external links, event handlers, styles and XML entities. The input is a trusted build artifact, not an upload or MCP interface.

```sh
python3 -m neon_explain.visual_assets.build
python3 -m neon_explain.visual_assets.build --check
python3 -m unittest discover -s tests -p test_visual_assets.py -v
```

To extend semantic coverage, verify a local tagged Lucide source checkout and its
license, then merge its `icons/*.svg` and matching metadata without replacing the
existing records. Review the manifest, bundle size and license notices before commit.

```sh
python3 -m neon_explain.visual_assets.import_lucide /path/to/lucide --release X.Y.Z
python3 -m neon_explain.visual_assets.build --check
```

The shipped semantic pack can be expanded from the pinned Lucide release:

```sh
./scripts/expand-assets.sh [local-lucide-checkout]
```

Run from the repository root; omit the optional checkout argument to clone the
release. The helper verifies the release commit and reads committed files only.
The upstream release contains 1,544 SVGs with metadata. Unsupported new glyphs
are reported and skipped, not loaded with relaxed validation. Review the summary,
manifest and generated bundle before committing. After editing a pack or the compiler, regenerate the bundle with `python3 -m neon_explain.visual_assets.build` before testing or building the image. Rebuild the application to serve
the expanded pack; deployment itself never fetches artwork.

Brand assets are curated rather than bulk-imported. Preserve the glyph, source,
color and applicable brand guidelines. For new packs, record the upstream artwork
reference and individual license/guidelines where available in NOTICE. Keep
unavailable product names as text rather than assigning a different brand icon.
The module does not require Node or npm at runtime.

## Integration tests

`test_visual_assets.py` exercises the registry and compiler in isolation.
`test_visual_assets_integration.py` covers document validation. `test_explain.py`
verifies the MCP boundary and `browser_smoke.py` verifies icon placement.
Core and SQLite are not dependencies of the registry itself.
