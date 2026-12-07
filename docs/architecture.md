# Architecture

NEON Explain owns the knowledge catalog, document envelope, localization, revisions,
shared display and agent transport. Core owns authentication, transactions and audit.
The application and private MCP listener share an image and SQLite database.

## Ownership

| Boundary | Contract | Implementation |
| --- | --- | --- |
| Core runtime | Product descriptor, auth, transactions and audit | `core/`, `product.py`, `domain.py` |
| Document validation | Document envelope, `validate(document)` | `neon_explain/schema.py` delegates tiles to Visual |
| Catalog | `CatalogReader`, `CatalogPort` | `catalog_service.py`, `catalog.py`, `catalog_schema.py` |
| Import | Atomic document/bundle operations | `catalog_import.py`, `data_cli.py` |
| Visual tile validation | `neon_visual.schema.validate_tiles`, tile schema | `visual/neon_visual/` |
| Asset lookup | `AssetRegistry` | `visual/neon_visual/visual_assets/` |
| Rendering | `NEONVisual.renderTile(tile, index)` | `visual/static/` |
| Workspace | Sheet, catalog, localization, focus and chat | `static/app.js`, `static/explain.css`, `static/chat.js` |
| Agent transport | MCP tools and chat gateway | `mcp_server.py`, `chat.py`, `scripts/agent_adapters/` |

Visual is a separately versioned Git dependency, not a service. Its validation,
assets and browser files are loaded from the same commit. Explain owns no duplicate
visual implementations. The product Dockerfile follows the pinned Core runtime
recipe and includes Visual's Python package and browser assets; the Core submodule
and shared runtime remain unchanged. Static routes expose only explicitly listed
files, and the visual renderer consumes validated data rather than agent markup.

## Contracts and dependencies

- The document envelope has schema version 1. Visual tile schema is versioned
  separately. `get_schema` composes the envelope with the installed tile contract;
  `get_visual_capabilities` identifies the installed Visual version.
- `neon_visual.schema.validate_tiles` owns tile semantic validation and asset
  membership. Explain owns document size, identity and translation invariants.
- MCP `Tools` depends on `CatalogPort`. `LocalCatalog` translates commands into
  SQLite operations and owns transaction and audit composition. Browser queries
  use `LocalCatalogReader` inside Core's authorization transaction. CLI import
  and MCP share `json_codec.py`; neither is a dependency of the other.
- Catalog commands carry IDs and expected revisions, not SQL connections. Any
  future remote adapter must preserve atomic writes, revision conflicts, display
  selection, bundle import and audit semantics.

## Independent development

Use the independent [NEON Visual repository](https://github.com/palandrp/neon-visual)
for changes to visual contracts, assets and rendering. Develop and test it without
Core, Explain, storage or MCP. Publish an accepted release, then update the
Explain gitlink and `VISUAL_COMMIT` together. `make test` in Explain runs both
suites, including envelope and integration checks; `make browser-test` exercises
workspace integration with a simulated Core shell. No automatic ticket exchange
or agent repository writes are required.

See [Security model](security.md) and the pinned Visual
[architecture](../visual/docs/architecture.md) and
[future visual knowledge infrastructure](../visual/docs/visual-knowledge.md).
