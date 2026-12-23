# NEON // Explain

Local-first catalog and renderer for declarative visual explanations. External agents search, edit and select documents through MCP. [NEON Core](https://github.com/palandrp/neon-core) provides authentication, RBAC, audit, diagnostics and SQLite persistence. [NEON Visual](https://github.com/palandrp/neon-visual) owns the declarative tile contracts, asset registry and browser rendering.

## Installation

Linux or WSL2 with Git, Bash, GNU coreutils, Python 3.13 and Docker Engine/Desktop with Compose v2.24+. The first start requires network access to fetch Core and Visual and build the image.

```sh
./scripts/start.sh
./scripts/import.sh --localizations --show catalog/*.json
./scripts/mcp-smoke.sh
```

Startup includes MCP and checks the configured chat gateway. Use `--no-mcp` to start without the MCP listener. Sample import is optional; the catalog is initially empty.

Create the local administrator:

```sh
export NEON_PORT=8096
read -r -p 'Administrator email: ' ADMIN_EMAIL
docker compose exec app python -m neon_core.cli user "$ADMIN_EMAIL" admin --local
```

Sign in at `http://localhost:8096` (default) with the configured password (14–1024 characters). Set `NEON_PORT` before first start to change the port. Thereafter `LOCAL_URL` in `private/settings.env` determines the port; match it when invoking Compose directly from the project root.

## Workspace

- **Explain** follows the shared display. The browser checks for changes every two seconds.
- **Catalog** searches across languages and lists one entry per source, with its available locales. Previews do not change the shared display. **Following agent** resumes synchronization. Entering Catalog focuses search; Tab or Down moves to the first result, arrow keys move between cards, and Enter opens the focused card. With focus outside search and the cards, Down focuses search, Up focuses the leftmost card of the last row, Right the leftmost card of the first row, and Left the rightmost card of the last row. Number keys 1–9 select the corresponding numbered menu item outside form fields and dialogs.
- **Sheet / Canvas** switches the current explanation locally. Sheet uses the responsive grid. Canvas supports pan, zoom and tile focus. On the first visit, screens up to 760 CSS pixels wide start in Sheet and wider screens start in Canvas. The browser remembers your choice when storage is available. Use `?spatial=0` or `?spatial=1` to override the initial view for a page load.
- **Read as sheet** opens the current cloud in reading order without changing your preference. Double-click a tile heading on the canvas first to start reading at that tile. **Back to canvas** restores the camera for the same explanation revision. A different revision opens in the preferred view. Printing uses the sheet.
- **Focus view** keeps the sidebar hidden while switching between Explain and Catalog, including when opening another card. Use Exit focus, Escape or F outside text fields to leave. In catalog search, Escape moves focus out of the field and keeps the query. Press Escape again to leave focus view. Typography scales with available viewport height. Dense sheets scroll; diagrams and tables may scroll within their tiles.
- **Locale** selects a saved translation as a local preview without changing the shared display. Translations whose source changed are marked stale.
- **Export JSON** (administrator) opens the revision history for the displayed document and language. Select a saved revision to download its JSON as `<document-id>-r<revision>.json`. The download leaves the catalog and display unchanged.
- **Delete** (administrator or manager) removes the open explanation and all its language variants from the live catalog and clears the shared display if affected. Confirm the action; saved revisions are retained for recovery through MCP.
- **Agent chat** opens the optional overlay. Enter sends a message. During a request, ■ stops it and Enter interrupts it to send a follow-up. ≡ opens history and × closes the chat without stopping work. The draft and transcript survive sheet changes but not refresh or sign-out.

| Key | Action |
| --- | --- |
| `F` | Toggle focus view |
| `A` | Toggle agent chat (administrator) |
| `C` | Open catalog |
| `/` | Open or focus catalog search |
| `L` | Open the locale list. Press `L` again or use Down/Up to cycle. Enter confirms, Escape cancels. |
| `Esc` | Unfocus catalog search, close chat history, dismiss focused chat or leave focus view |

Shortcuts do not intercept typing or modal dialogs.

Authenticated users can read the live catalog. Administrators manage accounts and can assign the manager role; managers can delete explanations but cannot manage accounts or chat. Content authoring uses MCP credentials or host import access. Chat requires a local administrator and a configured gateway.

The first startup after upgrading from v0.1.32 migrates database schema 2 to 4 before serving HTTP. It retains accounts, document revisions and audit, and creates a private pre-migration backup. Restore an older-schema backup using the matching older product release on a stopped deployment before upgrading again.

### Explanation ownership

Each canonical source and all its localizations have one owner. Author names are displayed in the sheet and catalog (set first and last name under Users). Ownership is installation metadata, not part of the portable JSON or revision digest. Owners may delete their own explanations; administrators and managers retain catalog-wide deletion. Source edits, restores and translations do not change ownership. Deletion archives the whole explanation family by default. Administrators alone can select permanent deletion in the confirmation dialog, which removes all language variants, revisions, search entries and ownership metadata, freeing their IDs for a fresh import. Use **Show archive** in the administrator catalog to permanently delete a previously archived family. Existing backups and audit metadata are retained. A new source saved in a correlated Explain chat turn belongs to the authenticated requesting account. For direct MCP and CLI imports, which have no browser identity, the configured service owner is used.

After the ownership upgrade, preview then apply the one-time assignment using your actual Explain account email:

```sh
docker compose exec app python -m neon_explain.ownership_cli you@example.com
docker compose exec app python -m neon_explain.ownership_cli you@example.com --apply
```

This assigns only unowned families (including archived ones) and sets the service owner for future unattributed creation. Repeating it for the same account is safe; existing owners are never replaced. Until configured, unattributed documents remain unassigned. A trusted host import can use `./scripts/import.sh --owner you@example.com FILE.json` to select an explicit owner for newly created sources.


## Agent integration

MCP lets an external agent control the catalog and shared display. Chat Gateway
lets Explain send user messages to that agent. Configure MCP first; the gateway
is optional. The two interfaces use separate credentials and Docker networks.

### Connect Hermes to MCP

Start [Hermes Agent Platform](https://github.com/palandrp/hermes-agent-platform)
using its own lifecycle commands. From the Explain checkout:

```sh
./scripts/mcp.sh up
./scripts/agent.sh hermes-connect mcp
```

The adapter discovers the running Hermes Compose service by name. To select a
particular instance, pass its exact container name (not its ID):

```sh
./scripts/agent.sh hermes-connect mcp hermes-agent-platform-hermes-1
```

The adapter attaches the MCP network if needed, merges the server configuration
and token into the mounted Hermes state directory, probes the MCP endpoint and
runs `hermes mcp test neon_explain` inside the configured client. Both probes
must pass. This does not invoke the model or change the catalog. Open a new
Hermes session after connecting. The gateway is not configured by this command.

### New tools during updates

After a successful MCP connection, the adapter saves the container name,
state directory and tool names in `private/hermes-mcp.json`. For older
deployments, the first update reads the running MCP list before rebuilding
if the standard Hermes service is attached to the Explain agent network.
For a custom container or state path, run the explicit MCP connection command
once to register that target.

After restoring publication, `./scripts/update.sh` compares the names returned
by `tools/list`. New names trigger `./scripts/agent.sh hermes-connect mcp`
for the same client. The adapter verifies that Hermes discovers every advertised
tool and prints the gateway restart command. Restart the gateway when current
requests finish. The updater leaves it running. If a check fails, the app stays
available and the next update retries against the previous list.

Reordering, removals alone and schema-only changes do not reconnect Hermes.
For changed schemas under existing names, refresh the client explicitly.
The updater skips discovery with `--no-mcp` or `--settings-only`.

### MCP recovery after suspend

The MCP process probes its own listener every 10 seconds. Four consecutive
transport failures cause an exit so Compose can restart just MCP. Any HTTP
response resets the counter. The separate Docker health check still verifies
authenticated catalog access. A paused container must be resumed by its owner.
An intentional stop or disabled MCP stays off.

The Hermes adapter requests a 15-second idle keepalive. On Hermes Agent
Platform builds supporting `platform_fast_recovery`, a temporary outage also
uses shorter retries after the initial reconnect attempts. Reapply
`hermes-connect mcp` once after upgrading and reload existing Hermes sessions
to pick up the settings. No chat request is replayed by this recovery logic.

After resume, run `./scripts/mcp-smoke.sh` for server readiness. A successful
server check does not prove that the gateway has rediscovered tools. Confirm
with a fresh read-only request in Agent Chat and check its correlated display
probe before resubmitting any interrupted edit.

### Connect Agent Chat (optional)

From the Explain checkout:

```sh
./scripts/agent.sh hermes-connect chat
```

This configures the gateway and its private network without changing MCP
configuration. Start the gateway in a separate terminal if it is not running;
if already running with changed settings, reload it through Hermes' lifecycle
controls. For the default Hermes Agent Platform container:

```sh
docker exec -it --user hermes -e HOME=/opt/data -e HERMES_HOME=/opt/data \
  hermes-agent-platform-hermes-1 hermes gateway run
```

On the s6 container image, Hermes supervises the gateway. After changing its API
settings, reload the service with `hermes gateway restart` using the same
container, user and state directory. Persist the Hermes state mount and private
network attachment in its Compose configuration.

In the Explain terminal:

```sh
./scripts/agent.sh hermes-connect chat-apply
```

This applies saved gateway settings without building a new image. If the running
app already has the saved gateway settings, it is not recreated. In local mode
the saved endpoint must respond before the app is recreated. The existing MCP
container is left unchanged; a running publication sidecar is withdrawn and
restored as needed, so app and public access may be briefly interrupted. In
public mode the settings are applied but agent chat remains disabled. Compose
recreation also reads other saved app environment settings. Changes to the
local port, public origin or running image require the corresponding deployment
or publication lifecycle instead.

Run `./scripts/agent.sh hermes-connect chat-check` for a read-only check. The
check verifies the applied app configuration and authenticated gateway model
discovery from the running app. It does not invoke the model. Sign in as
a local administrator and use Agent chat to request an existing explanation.
The selected sheet should change; chat should only report the result briefly.

Stop closes the current chat turn and disconnects the gateway stream. Hermes
interrupts the agent when it detects the disconnect. Earlier commits remain
in place. A follow-up waits for the stopped response before starting a fresh
turn. If the original request finishes first, review and send the draft again.
In the same chat, “try again” reuses the previous user task if its receipt
and target revision still match. Otherwise, restate the task on the intended sheet.

To add a canonical English version, open the non-English original as a local
administrator and ask for the English source explicitly. The full-mode MCP
tool `promote_to_english` requires the current chat turn, display probe and
matching open revision. It keeps the source ID, owner and history, and saves
the original content as a linked localization in the same transaction.
Followers reading the original remain in that language. Existing localized
families, including archived variants, require operator review.
After upgrading, reload the agent's tool registry and verify discovery with
`./scripts/agent.sh hermes-connect mcp`.

The default `dialogue` mode supports short replies and clarifications. To use
the command-only presentation interface instead:

```sh
./scripts/agent.sh hermes-connect chat --reply-mode commands
./scripts/agent.sh hermes-connect chat-apply
```

In `commands` mode Explain accepts fixed outcome markers and displays an
application-owned status. A server-generated turn ID correlates the MCP probe
and committed catalog or display changes with the chat request. Review the
selected document to confirm the requested result. Ambiguous requests
should not change it. To restore dialogue, use `--reply-mode dialogue`.

The `mcp` and `chat` configuration commands are repeatable and do not restart
containers or start agent processes. They preserve other MCP server entries
and environment keys; YAML formatting may change. If containers are recreated, rerun the relevant
adapter unless the networks are already retained by their Compose deployment.
The default Hermes state mount is `/opt/data`; use `--state` for a different
mounted state directory. Connection failures return a nonzero exit status;
configuration may already be saved, so rerun after resolving the error.

The adapter requires full MCP mode for a display-controlling agent. The MCP
protocol and tool contracts are discoverable through `initialize`, `tools/list`,
`get_schema` and `get_visual_capabilities`. Before drafting or editing, read
`get_schema.authoring_instructions` alongside the installed contracts. For detailed
guidance, call `get_authoring_guide` with a section from its input schema, for
example `{"section":"composition"}` or `{"section":"review"}`. Both MCP modes
serve the [visual authoring standard](neon_explain/visual_authoring.md) directly.
The gateway receives a scoped system
prompt on every Explain request. Neither the prompt nor command mode restricts
the external agent's other tools or prevents disclosure through document content.
Use a dedicated restricted agent for production, and keep both network ports
private. Chat remains unavailable in published OAuth mode. See
[Security model](docs/security.md) and [Agent acceptance](docs/agent-acceptance.md).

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

Import creates revision 1. Identical content is a no-op; conflicting or archived IDs require revision-aware MCP operations. Each file is atomic; `--show` selects the first imported document. No rebuild or restart is required. Archive excludes documents from normal search, not historical reads. Restore copies historical content into a new revision. The MCP tool `search_explanations` returns active documents only. The separate `search_archived_explanations` tool returns archived documents only and requires a current authenticated administrator or manager chat turn. Direct MCP bearer credentials alone do not establish a user role. Permanent deletion is not an MCP operation.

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
| `./scripts/start.sh [--agent\|--no-mcp]` | Initialize and start app and MCP; check chat gateway readiness |
| `./scripts/update.sh [--agent\|--no-mcp]` | Rebuild, run startup checks and restore the previous publication mode |
| `./scripts/mcp.sh {up,off,status,logs}` | Manage MCP without recreating the app; `up` requires a healthy matching app image |
| `./scripts/agent.sh hermes-connect mcp [name]` | Configure and test the Hermes MCP client |
| `./scripts/agent.sh hermes-connect chat [name]` | Configure the optional gateway |
| `./scripts/agent.sh hermes-connect chat-check` | Read-only gateway check from running Explain |
| `./scripts/agent.sh hermes-connect chat-apply` | Apply saved gateway settings without rebuilding; preserve publication and MCP |
| `./scripts/mcp-smoke.sh` | Read-only MCP wire check |
| `./scripts/backup.sh` | Online SQLite backup to `private/backups/` |
| `./scripts/restore.sh BACKUP` | Confirm and restore a compatible database; stop publication and MCP |
| `./scripts/publish.sh {init,on,off,status}` | Manage Tailscale publication |
| `./scripts/configure-oauth.sh` | Configure Google OAuth for public access |

Apply local source changes before running `./scripts/update.sh`. The script uses the local checkout and starts MCP by default. `--agent` remains an alias for the default behavior. Use `--no-mcp` to stop or omit MCP; the configured chat gateway is still checked. Update restores the previous publication mode after startup succeeds. Direct `start.sh` starts in local mode. Unexpected Tailscale routes abort the update before rebuilding.

Startup checks authenticated `/v1/models` discovery from the app container.
A failed gateway check prints a warning and leaves the workspace available.
Public mode skips the chat check. The probe uses model discovery only and
leaves the external agent process running unchanged.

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

Funnel forwards to Core's OAuth-only listener. Public mode disables local password login and agent chat. Stop publication with `./scripts/publish.sh off`. It removes the public route before restoring local password access and configured agent chat, and prints the verified local URL. OAuth credentials and Tailscale identity are retained; `./scripts/publish.sh on` switches back without re-entering credentials. Switching authentication mode recreates the app and invalidates existing sessions. A local password must already be provisioned.

For scroll-jump investigation, administrators can open the workspace with `?scroll-trace=1` appended to its URL, select **Record scroll** on the Explain sheet, reproduce the issue and select **Stop & download**. The local JSON trace records viewport and layout geometry, scroll offsets and gesture deltas for up to two minutes. It collects no document text, account identifiers or input values and is never uploaded automatically. Discard cancels the recording.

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
