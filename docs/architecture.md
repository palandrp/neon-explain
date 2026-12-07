# Architecture

NEON Explain is a modular application with a separate private MCP listener. The
application and MCP share the image and local SQLite database; this is not a
distributed document store. Module boundaries are logical interfaces, not network
boundaries. Add a network adapter only when independent deployment is required.

## Ownership

| Boundary | Public contract | Implementation / composition |
| --- | --- | --- |
| Core runtime | Product descriptor, authentication, transaction and audit API | `product.py`, `domain.py`, `scripts/` |
| Document validation | JSON document and tile schema, `validate(document)` | `schema.py`, `json_contract.py`, `tile_contract.py`, `visual_composition.py` |
| Catalog | `CatalogReader`, `CatalogPort`; revision-aware JSON commands and queries | `catalog_service.py`, `catalog.py`, `catalog_schema.py` |
| Catalog import | Atomic document/bundle operations | `catalog_import.py`; CLI owns the local transaction |
| Visual asset registry | `AssetRegistry`; `NEONVisualAssets.renderIcon()` | `visual_assets/`, generated `static/visual-assets.js` |
| Diagram engine | [Diagram contract](../neon_explain/diagrams/CONTRACT.md) | `diagrams/`, `static/diagrams.js`, `static/diagrams.css` |
| Chart engine | [Chart contract](../neon_explain/charts/CONTRACT.md) | `charts/`, `static/charts.js`, `static/charts.css` |
| Presentation | Validated tiles and trusted renderer ports | `basic_tiles.py`, `static/renderer.js`, `static/app.js`, `static/explain.css` |
| Agent transport | MCP tools and configured chat gateway | `mcp_server.py`, `chat.py`, `scripts/agent_adapters/` |

Core owns authentication, schema lifecycle, shared transactions and audit storage.
The catalog owns its tables and revision/display rules. The catalog schema is
exported by the product descriptor for Core initialization; Core does not own the
catalog's domain rules.

## Dependencies

- A visual engine owns its tile schema, semantic validation, layout and rendering.
  It does not import peer engines, storage, Core or MCP. A diagram receives a
  trusted icon provider; it does not resolve or fetch assets itself.
- `tile_contract.py` defines shared fields and the `TileModule` registration port.
  `visual_composition.py` registers providers. `schema.py` validates the document
  envelope, delegates tile semantics to its owner and resolves registered asset
  references from the declared schema. It does not traverse engine-specific
  structures. Each tile type has exactly one owner.
- `static/renderer.js` registers browser providers by their public `kinds` lists.
  Chart and diagram code supply escaped markup. The dispatcher routes only to the
  owner; it does not probe unrelated engines. Python and browser registrations
  must agree (`tests/test_tile_dispatch.js`).
- MCP `Tools` depends on `CatalogPort`. `LocalCatalog` translates commands into
  SQLite operations and owns transaction and audit composition. Browser queries
  use `LocalCatalogReader` within Core's authorization transaction. CLI import
  and MCP share `json_codec.py`; neither is a dependency of the other.
- Persistence uses the document validator, not the private geometry of visual
  engines. Catalog contents are JSON; executable markup and coordinates for
  automatic diagrams are not accepted from the agent.

A new visual provider adds its contract and implementation, registers it in the
server and browser composition roots, and declares its static files in
`product.py` if needed. It does not require changes to document persistence,
transport dispatch or another engine. Preserve existing IDs and public schemas
when replacing an implementation. Contract changes require compatibility tests.

## Independent development

For Python module tests include `neon_explain/__init__.py`. Diagram and chart unit
tests share only `json_contract.py`, `tile_contract.py`,
`visual_assets/__init__.py` and `visual_assets/contract.py` (no asset manifest or
implementation is required). The browser engines run in an isolated JS context.

| Work area | Additional context |
| --- | --- |
| Asset registry | `visual_assets/`, `static/visual-assets.js`, `static/visual-assets.css`, `tests/test_visual_assets.py` |
| Diagrams | `diagrams/`, `static/diagrams.{js,css}`, `tests/diagram_fixture.json`, `tests/test_diagrams_unit.py`, `tests/test_diagrams.js` |
| Charts | `charts/`, `static/charts.{js,css}`, `tests/chart_fixture.json`, `tests/test_charts_unit.py`, `tests/test_charts.js` |

Paths under `neon_explain/` are relative to the package. Include the module's
`CONTRACT.md` in development context. Integration tests need the full tree.

```sh
python3 -m unittest discover -s tests -p test_visual_assets.py -v
python3 -m unittest discover -s tests -p test_diagrams_unit.py -v
node tests/test_diagrams.js
python3 -m unittest discover -s tests -p test_charts_unit.py -v
node tests/test_charts.js
python3 -m unittest discover -s tests -p test_architecture.py -v
```

The architecture tests copy each visual module into a minimal source tree,
execute its Python tests there, check port substitution and verify transport
import boundaries. `make test` adds full product integration and browser-provider
contract tests. `tests/browser_smoke.py` exercises composition in Chromium.

## Service extraction constraints

Asset metadata is read-only and can be moved behind `AssetRegistry`; a remote
adapter must define availability, caching and timeout behavior. Keep browser
artwork delivery behind its own provider. Diagrams and charts expose serializable
layout results; moving geometry to a service would require an asynchronous
transport adapter and explicit failure behavior. The current browser rendering
ports are synchronous; they are not remote clients.

Catalog commands carry IDs and expected revisions, not SQL connections. A future
remote catalog adapter must preserve atomic writes, revision conflicts, display
selection, bundle import and audit semantics. Local browser reads currently share
the Core authorization transaction, and bundle import uses one local write
transaction. These boundaries must be redesigned deliberately before extracting
storage; do not share the SQLite file between independently deployed services.
No RPC layer or service discovery is required by the current deployment.

See [Security model](security.md) for runtime trust boundaries and
[Visual knowledge infrastructure](visual-knowledge.md) for future acquisition,
storage and procedural rendering ports.
