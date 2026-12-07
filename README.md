# NEON // Explain

Local-first catalog and renderer for declarative visual explanations. External agents search, edit and select documents through MCP. [NEON Core](https://github.com/palandrp/neon-core) provides authentication, RBAC, audit, diagnostics and SQLite persistence. [NEON Visual](https://github.com/palandrp/neon-visual) owns the declarative tile contracts, asset registry and browser rendering.

## Installation

Linux or WSL2 with Git, Bash, Python 3.13 and Docker Engine/Desktop with Compose v2.24+. The first start requires network access to fetch Core and Visual and build the image.

```sh
./scripts/start.sh --agent
./scripts/import.sh --localizations --show catalog/*.json
./scripts/mcp-smoke.sh
```

Omit `--agent` to start without MCP. Sample import is optional; the catalog is initially empty.

Create the local administrator:

```sh
export NEON_PORT=8096
read -r -p 'Administrator email: ' ADMIN_EMAIL
docker compose exec app python -m neon_core.cli user "$ADMIN_EMAIL" admin --local
```

Sign in at `http://localhost:8096` (default) with the configured password (14–1024 characters). Set `NEON_PORT` before first start to change the port. Thereafter `LOCAL_URL` in `private/settings.env` determines the port; match it when invoking Compose directly from the project root.

## Workspace

- **Explain** follows the shared display. The browser checks for changes every two seconds.
- **Catalog** searches across languages and lists one entry per source, with its available locales. Previews do not change the shared display. **Following agent** resumes synchronization.
- **Focus view** hides the Core shell; Escape exits. Typography scales with available viewport height. Dense sheets scroll; diagrams and tables may scroll within their tiles.
- **Locale** selects a saved translation as a local preview without changing the shared display. Translations whose source changed are marked stale.
- **Agent chat** opens the optional overlay. Enter sends a message; ≡ opens history; × closes it. Sending resumes shared-display mode. The draft and transcript survive sheet changes but not refresh or sign-out.

| Key | Action |
| --- | --- |
| `F` | Toggle focus view |
| `A` | Toggle agent chat (administrator) |
| `C` | Open catalog |
| `/` | Open or focus catalog search |
| `L` | Focus the locale selector |
| `Esc` | Close chat history, dismiss focused chat or leave focus view |

Shortcuts do not intercept typing or modal dialogs.

Authenticated users can read the catalog. Writes require MCP credentials or host import access. Chat requires a local administrator and a configured gateway.

## Agent integration

MCP and chat are independent interfaces. MCP clients can control the display without a chat gateway.

### MCP

Start MCP independently if it is not running, then attach the client if needed:

```sh
./scripts/mcp.sh up
./scripts/mcp-smoke.sh
docker network connect neon-explain-agent <agent-container>
```

| Setting | Value |
| --- | --- |
| Server name | `neon_explain` |
| URL | `http://neon-explain-mcp:8090/mcp` |
| Transport | Stateless Streamable HTTP, JSON responses |
| Authorization | `Bearer <NEON_EXPLAIN_MCP_TOKEN>` from `private/mcp.env` |

MCP uses the application image and SQLite volume on an internal Docker network, with no published port. GET and HEAD return 405; disable incompatible client probes. SSE, sessions and remote OAuth are unsupported. See the [MCP specification](https://modelcontextprotocol.io/specification).

| Tool | Contract |
| --- | --- |
| `get_schema` | DSL schema and semantic constraints |
| `get_visual_capabilities` | Supported primitives and asset placements |
| `search_assets` | Ranked asset metadata; `query`, `category`, `limit`, `offset` |
| `get_asset` | Metadata and provenance for an asset ID |
| `search_explanations` | Ranked full-text search; `limit`, `offset`, `include_archived` |
| `get_explanation` | Full JSON, source ID and digest, available localizations with stale flags; optional `revision` |
| `validate_explanation` | Validate without writing |
| `save_explanation` | Create or replace; `expected_revision` required (`null` for a new ID) |
| `replace_tile` | Replace an existing tile by ID; current revision required |
| `list_revisions` | Revision metadata, newest first; paginated |
| `archive_explanation` | Archive and clear selection if active; current revision required |
| `restore_revision` | Copy historical content to a new revision; unarchive if needed |
| `get_display` | Active ID, document revision and display revision |
| `show_explanation` | Select a non-archived document; current revision required |
| `clear_display` | Clear selection; retain catalog data |

Search with short topic keywords and retrieve candidate documents before selecting. Search results include `source_id` to group translations. Author sources in English; use the requested language, otherwise the language of the user message. Reuse a current saved localization before translating. If none fits, retrieve the schema, validate a draft, save it and select its returned revision. Edit the `tiles` array to change layout. On a revision conflict, reread before retrying.

### Chat gateway

The gateway must implement non-streaming `POST /v1/chat/completions` with bearer authentication, `model`, system/user/assistant messages and `choices[0].message.content`. It must execute agent tool calls; a model-only endpoint cannot control the display.

Set in `private/settings.env`:

```dotenv
NEON_EXPLAIN_AGENT_HOST=neon-explain-agent-gateway
NEON_EXPLAIN_AGENT_PORT=8642
NEON_EXPLAIN_AGENT_MODEL=<gateway-model-or-agent-id>
NEON_EXPLAIN_AGENT_KEY=<private-random-key>
```

Host and port default to the values shown. Model and key are required. Use a DNS name or IPv4 address, port 1–65535, a 32–256 character secret from `A-Za-z0-9._~-`, and a 1–200 character model ID (`A-Za-z0-9._:/@+-`, starting with an alphanumeric character). Invalid configuration disables chat. The path is fixed; HTTPS and streaming are unsupported.

For a container already connected to `neon-explain-agent`, attach the chat network:

```sh
docker network connect --alias neon-explain-agent-gateway neon-explain-chat <agent-container>
```

For persistent attachment, merge these entries into the external Compose project and adapt the service name and alias:

```yaml
services:
  agent:
    networks:
      default: {}
      explain-agent: {}
      explain-chat:
        aliases: [neon-explain-agent-gateway]
networks:
  explain-agent:
    external: true
    name: neon-explain-agent
  explain-chat:
    external: true
    name: neon-explain-chat
```

Enable the gateway and configure its matching port, key and MCP server. Apply Explain settings with `./scripts/update.sh`. No gateway port needs to be published.

The bridge accepts one concurrent request, with a 180-second socket timeout and up to ten complete turns plus the new message (40,000 UTF-8 bytes total; 12,000 per message). A failed request may already have changed the catalog; inspect the display before retrying.

### Hermes Agent

For a running Hermes Agent Platform container with MCP enabled in Explain:

```sh
./scripts/agent.sh hermes-connect
# Explicit container and state mount:
./scripts/agent.sh hermes-connect <container> /opt/data
```

The adapter discovers Compose project `hermes-agent-platform`, service `hermes`, or uses the specified container. It attaches both networks, verifies MCP discovery, merges the MCP entry into `config.yaml`, and sets gateway credentials in the mounted `.env` and Explain's `private/settings.env`. Existing valid gateway key and port are retained. Other YAML values are preserved, but formatting and comments may change. Credentials are not printed.

The adapter does not control either deployment. Reload the agent configuration and apply gateway settings through its own controls (`hermes gateway run` to start a stopped gateway). Run `./scripts/update.sh` in Explain. Retain network attachments in the external Compose file for container recreation. If configuration fails partway through, resolve the error and rerun the adapter.

For manual setup, merge [`docs/hermes.example.yaml`](docs/hermes.example.yaml), set `NEON_EXPLAIN_MCP_TOKEN` and configure `API_SERVER_ENABLED=true`, `API_SERVER_HOST=0.0.0.0`, `API_SERVER_PORT` and `API_SERVER_KEY`. Use model `hermes-agent` in Explain. See [MCP configuration](https://hermes-agent.nousresearch.com/docs/reference/mcp-config-reference) and [API server](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server).

## Offline authoring

For external conversion agents, start with [`AGENTS.md`](AGENTS.md) and
[`contracts/authoring.json`](contracts/authoring.json) from the target Explain release.
The manifest links to the exact pinned Visual commit and the full
[`document schema`](contracts/document.schema.json). Use this manifest to select the
consumer-compatible Visual contract.

```sh
make authoring-check
PYTHONPATH=visual:. python3 -m neon_explain.authoring --validate catalog/devops.json catalog/devops.ru.json
```

No agent credentials or running containers are required. Include the canonical
source with its variants. The validator checks document semantics, source digests
and visual structure; it does not check translation accuracy, catalog conflicts
or rendering. After updating the Visual pin or product version, run
`make authoring-contracts` and commit the generated files. `make test` rejects stale
contracts.

## Document format

The document envelope is defined in `neon_explain/schema.py`; tile contracts are provided by the pinned `visual/` submodule. The complete document schema is exposed by `get_schema`. `get_visual_capabilities` reports the installed Visual version. Documents contain an ID, title, subtitle, language, tags, sources and an ordered tile array.

```json
{
  "schema_version": 1,
  "id": "tcp-basics",
  "title": "TCP connection setup",
  "subtitle": "Three-way handshake",
  "language": "en",
  "tags": ["tcp", "networking"],
  "sources": [],
  "tiles": [
    {
      "id": "handshake",
      "title": "Handshake",
      "span": 12,
      "tone": "cyan",
      "type": "flow",
      "items": [
        {"label": "SYN", "body": "Client sends its initial sequence number.", "tone": "blue"},
        {"label": "SYN-ACK", "body": "Server acknowledges and sends its own initial sequence number.", "tone": "pink"},
        {"label": "ACK", "body": "Client acknowledges the server's SYN.", "tone": "green"}
      ]
    }
  ]
}
```

| Primitive | Content |
| --- | --- |
| `list` | Labeled facts |
| `table` | Headers and rows |
| `flow` | Ordered steps |
| `graph` | Nodes and directed edges on a 600×220 coordinate plane |
| `levels` | Ordered maturity levels |
| `cycle` | Circular sequence of steps |
| `loop` | Two connected lobes of ordered steps |
| `hierarchy` | Rooted tree |
| `architecture` | Layered topology with directed connections and optional infrastructure objects |
| `chart` | Bar, line, donut, histogram and heatmap data |
| `metric` | Single numerical value with unit |
| `gauge` | Value within an explicit range |
| `formula` | Plain-text expression and variable definitions |

Documents contain 1–24 tiles with unique IDs and spans of 2–12 columns. Desktop, tablet and mobile grids use 12, 6 and 1 columns. Validation checks table dimensions, graph bounds, node overlap and edge references. Inspect dense graphs visually; automatic edge routing and exact glyph fit are not guaranteed. Content uses plain text and registered visual asset IDs, not executable markup. Validation does not establish factual accuracy.

### Diagrams

Automatic diagrams require no node coordinates. Use `cycle` for recurring steps, `loop` for two-phase feedback, `hierarchy` for a rooted tree, and `architecture` for a layered topology. Discover limits and object parameters with `get_visual_capabilities` and `get_schema`. The diagram module contract and standalone tests are in [`visual/neon_visual/diagrams/CONTRACT.md`](visual/neon_visual/diagrams/CONTRACT.md). Large diagrams scroll within their tile; routing does not guarantee crossing-free edges.

### Quantitative tiles

Use `chart`, `metric`, `gauge` and `formula` for numerical explanations. Chart coordinates are computed from data. Every numerical tile declares a unit and `data_kind`: `illustrative`, `observed` or `derived`. Observations and derived values require a source or derivation; the renderer displays provenance. Line charts use equally spaced categories; histogram area encodes counts. Full data tables remain available under each chart. Formula expressions are displayed as text, not executed.

See [`visual/neon_visual/charts/CONTRACT.md`](visual/neon_visual/charts/CONTRACT.md) for the module interface and standalone tests. The agent discovers chart types and limits through `get_visual_capabilities` and `get_schema`.

### Visual assets

Discover asset IDs with `search_assets`; use `get_visual_capabilities` and `get_schema` for placement and constraints. Icons can be assigned to tile headers, list/flow/levels items and diagram nodes with `icon: "lucide:rocket"`. For a table cell use `cell_icons: [{"row":0,"column":1,"icons":["brand:docker"]}]`; indices are zero-based. For multiple named technologies in a cell, add `labels` (one unique exact cell substring per icon) to place each icon beside its own name. Keep a visible text label. Semantic icons inherit the local tone; brand glyphs retain their registered color, with a contrast plate where needed. Preserve IDs when translating a document.

The local visual registry, browser provider and build contract are documented in [`visual/neon_visual/visual_assets/CONTRACT.md`](visual/neon_visual/visual_assets/CONTRACT.md). Assets are distributed with the image; no runtime CDN, image generation or agent-provided SVG is required.

### Localizations

Each translation is a regular revisioned document. Its ID is `<source-id>--l10n--<lowercase-language>`, e.g. `tcp-basics--l10n--ru`. Set `language` to the target locale and add `translation: {"source_id":"tcp-basics","source_digest":"<digest from get_explanation>"}`. Keep the source unchanged; translate its text, preserving meaning and tile IDs. `source_digest` is SHA-256 of the source JSON serialized with sorted keys, UTF-8 and compact separators.

`get_explanation` lists current, non-archived variants and flags those whose source digest no longer matches. Refresh stale translations using their current revision. Historical revisions remain readable. Archive variants before archiving their source.

## Data

SQLite is the runtime source of truth. Files in `catalog/` are portable imports excluded from the runtime image. SQLite requires JSON functions and FTS5 with the trigram tokenizer.

| Table | Contents |
| --- | --- |
| `explanations` | Document metadata, current revision, archive state, unique ID and integer FTS key |
| `explanation_revisions` | Immutable JSON and revision metadata, keyed by `(id, rev)` |
| `explanation_fts` | Case-folded current document text |
| `explain_display` | Selected ID and display revision |

Writes update revisions, metadata, FTS and audit in one transaction. Search matches all terms; title and ID matches rank higher. Terms of three or more characters use the trigram index; shorter terms scan text. Search returns metadata (up to 100 records per page). Document limit: 96 KiB; MCP request limit: 768 KiB. Revision history has no automatic retention or purge.

```sh
./scripts/import.sh FILE.json
./scripts/import.sh --localizations --show catalog/*.json
umask 077
./scripts/export-catalog.sh > private/catalog.ndjson
./scripts/import.sh --ndjson private/catalog.ndjson
```

Import creates revision 1. Identical content is a no-op; conflicting or archived IDs require revision-aware MCP operations. Each file is atomic; `--show` selects the first imported document. No rebuild or restart is required. Archive excludes documents from normal search, not historical reads. Restore copies historical content into a new revision.

Use `--localizations` for a bundle of related JSON files. It imports sources before translations in one transaction and promotes a matching legacy non-English source to the supplied English source while retaining its previous revision. A differing or locally edited source rejects the bundle; import or edit it separately through revision-aware operations. Repeating the same import is a no-op.

For a curated catalog update, pass the expected digests of the previous documents:

```sh
./scripts/import.sh --upgrade-from catalog/upgrade/visual-content.json catalog/*.json
```

The digest file maps document IDs to SHA-256 hashes of canonical JSON (sorted keys, UTF-8, compact separators). All documents must match the expected digest or the new content, or be absent; archived or independently edited documents reject the entire import. Sources are written before translations, with revision history retained. The active selection is unchanged unless `--show` is specified.

NDJSON includes current non-archived documents only. Use a SQLite backup to preserve accounts, audit, archive state, revision history and display selection.

### Database compatibility

In-place migration from an incompatible schema is unsupported. Export and back up the running deployment before replacing it:

```sh
umask 077
./scripts/export-catalog.sh > private/catalog-export.ndjson
./scripts/backup.sh
```

Verify both outputs; retain the old image and volume or an independently restorable backup. Provision an empty app database separately, preserving `private/` and `tailscale_state`. Recreate accounts and import NDJSON; revision numbers are reassigned. If account or audit history must remain in the live database, do not reset it without a compatible migration.

## Operations

| Command | Purpose |
| --- | --- |
| `./scripts/start.sh [--agent]` | Initialize and start; restart MCP if enabled or previously running |
| `./scripts/update.sh [--agent]` | Apply local sources to an initialized deployment using the same build and health checks |
| `./scripts/mcp.sh {up,off,status,logs}` | Manage MCP without recreating the app; `up` requires a healthy matching app image |
| `./scripts/agent.sh hermes-connect [container] [state-dir]` | Configure and connect an existing external agent |
| `./scripts/mcp-smoke.sh` | Read-only MCP wire check |
| `./scripts/backup.sh` | Online SQLite backup to `private/backups/` |
| `./scripts/restore.sh BACKUP` | Confirm and restore a compatible database; stop publication and MCP |
| `./scripts/publish.sh {init,on,off,status}` | Manage Tailscale publication |
| `./scripts/configure-oauth.sh` | Configure Google OAuth for public access |

Apply local source changes before running `./scripts/update.sh`. It does not pull Git changes. Running MCP is restarted automatically; `--agent` enables it if stopped. Publication is disabled until explicitly re-enabled.

Serialize lifecycle operations. Build failure leaves running services untouched. If startup fails after MCP and publication have stopped, inspect app logs before restarting them. After restore, verify data and app health before enabling MCP or publication. Rotate MCP credentials with MCP stopped; update both private environments, then restart MCP and reload the agent.

Preserve `private/`, the Compose project name, volume keys (`app_data`, `tailscale_state`) and database filename. `docker compose down -v` destroys both volumes. Back up private configuration separately. Stop MCP before manual restore or schema changes.

### Tailscale publication

Configure the tag, Funnel policy and tagged auth key in `private/tailscale.env` as described in `core/docs/admin/publication.md`. Authorize the intended Google identity before publishing.

```sh
./scripts/publish.sh init
./scripts/configure-oauth.sh
./scripts/update.sh
./scripts/publish.sh on
./scripts/publish.sh status
```

Funnel forwards to Core's OAuth-only listener. Public mode disables local password login and agent chat. Stop publication with `./scripts/publish.sh off`.

### Security

MCP and gateway HTTP traffic is unencrypted on internal Docker networks. Do not publish either port or commit private environment files. Binding the gateway to `0.0.0.0` exposes it on all attached networks; restrict peers and retain authentication. Use a dedicated agent or restricted profile with Explain tools, without unrelated credentials, sensitive mounts or the Docker socket. The system prompt is not an authorization boundary. Catalog and display state are installation-wide, without tenant isolation. Set `NEON_EXPLAIN_MCP_MODE=read-only` in `private/mcp.env` for a catalog reader; recreate MCP with `./scripts/mcp.sh up`. Full mode is required for agent-controlled display and edits. See [Security model](docs/security.md) for trust boundaries, resource limits and acceptance checks.

## Development

Core is tracked at `core/` as a Git submodule. Source archives contain `.gitmodules` but no gitlink; `scripts/fetch-core.sh` fetches the revision in `CORE_COMMIT`. Both modes reject dirty or mismatched checkouts.

To register the submodule after importing an archive into Git:

```sh
./scripts/fetch-core.sh
git add .gitmodules CORE_COMMIT
git update-index --add --cacheinfo "160000,$(cat CORE_COMMIT),core"
git ls-files --stage core
```

Commit the `160000` gitlink with `.gitmodules` and `CORE_COMMIT`. Keep the gitlink and pin in sync when updating Core.

Visual is tracked at `visual/` with the exact revision in `VISUAL_COMMIT`. `scripts/fetch-visual.sh` rejects mismatched or dirty dependencies. On a fresh clone `git submodule update --init --recursive` initializes both dependencies; startup also initializes missing pinned checkouts. For an archive, the fetch script clones the pinned revision. Update the gitlink and `VISUAL_COMMIT` together; publish Visual independently before updating Explain. Do not expand or modify assets in the Explain submodule. Use `make contracts` in the independent Visual repository and publish a new release instead.

`contracts/authoring.json` links the complete Explain schema to the Visual commit in `VISUAL_COMMIT`. Use the [offline authoring workflow](#offline-authoring) after changing the pin.

Product code resides in `neon_explain/`, workspace browser code in `static/`, portable documents in `catalog/`. See [Architecture](docs/architecture.md) for module boundaries, composition and independent development. Add agent adapters as `scripts/agent_adapters/<name>.py`; `agent.sh <name>-connect` dispatches to them.

### Tests

```sh
make test
make core-test
make browser-test
make acceptance
PYTHONPATH=visual:. python3 tests/benchmark_catalog.py --documents 10000 --samples 100
```

The product test target runs the independent Visual suite and the Explain integration suite. Python 3.13 and Node.js are required. Lifecycle tests use a stub Docker CLI. For direct Python invocations from the repository root, set `PYTHONPATH=visual:.`. Core tests use the pinned checkout. Browser tests require Playwright and Chromium (`CHROMIUM_PATH`, default `/usr/bin/chromium`) and simulate Core APIs. The benchmark measures local SQLite reads on synthetic documents with a warm filesystem cache.

`make acceptance` runs the product and dependency suites, serves the pinned Visual gallery on an ephemeral loopback port, and runs both browser harnesses. It checks the published schema against the runtime, all registered tile types, every asset in all three appearance modes, text escaping, CSP enforcement and page width at five viewport sizes. The Explain harness uses simulated Core APIs; this target does not replace deployment acceptance. In a network-restricted test environment, `PYTHONPATH=visual:. python3 tests/visual_acceptance.py --fixture-transport` uses in-page fixtures instead of HTTP and reports CSP as not run.

For deployment acceptance, verify app/MCP health (`docker compose --profile agent ps`), login, catalog search, agent tool discovery, switching and editing documents, revision conflicts, archive/restore and chat access. Test database recovery on a disposable deployment. For publication, follow Core's OAuth/Funnel acceptance and verify both agent ports remain private.
