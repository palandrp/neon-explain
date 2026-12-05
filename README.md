# NEON // Explain

Local-first catalog and renderer for declarative visual explanations. External agents access the catalog and control the display through MCP. [NEON Core](https://github.com/palandrp/neon-core) provides identity, RBAC, audit, diagnostics, SQLite and deployment.

## Installation

Requirements: Git, Bash, Python 3, Docker Engine/Desktop with Compose v2.24+ and a browser. Run on Linux or WSL2 with Docker integration. Initial setup requires network access to fetch Core and build the image. The first build downloads the base image and packages; subsequent builds reuse the local build cache. Startup validates Compose settings and builds the application image before stopping an existing deployment.

```sh
./scripts/start.sh --agent
./scripts/import.sh --show catalog/devops.json catalog/sre.json
./scripts/mcp-smoke.sh
```

Omit `--agent` to run without MCP. The default local origin is `http://localhost:8096`. Set `NEON_PORT` before the first start to choose another port; subsequent starts use `LOCAL_URL` in `private/settings.env`. For direct Compose commands, set `NEON_PORT` to match that origin and run from the project root.

Create an administrator:

```sh
export NEON_PORT=8096
read -r -p 'Administrator email: ' ADMIN_EMAIL
docker compose exec app python -m neon_core.cli user "$ADMIN_EMAIL" admin --local
```

Enter a 14–1024 character password and sign in at the configured origin. A fresh database starts with an empty catalog. Importing the sample documents is optional. For existing databases, check [schema compatibility](#database-compatibility) before starting a different release.

## Workspace

**Explain** follows the shared display selected through MCP. **Catalog** searches and previews documents without changing that display. **Following agent** returns to shared mode. **Focus view** hides the Core shell; Escape exits focus mode. Desktop typography grows to use available viewport height, up to a bounded scale. Dense sheets and small screens scroll rather than shrink; wide diagrams and tables scroll within their tiles. The chat overlay does not affect sheet layout.

The browser polls the shared display every two seconds. Selecting another document or saving a new revision of the active document updates following browsers without reloading the page. All authenticated users can read the catalog. Catalog writes require the MCP credential or host-side import access.

## Agent integration

An MCP client can manage the catalog and shared display without using the chat bridge. The agent must support authenticated, stateless Streamable HTTP and tool calls. MCP runs as a separate unprivileged process using the application image and SQLite volume. It listens on the internal Docker network `neon-explain-agent`, without a published host port. Its bearer token is independent of Core accounts.

```sh
./scripts/mcp.sh up
./scripts/mcp-smoke.sh
docker network connect neon-explain-agent <agent-container>
```

Configure the agent's MCP client:

| Setting | Value |
| --- | --- |
| Server name | `neon_explain` |
| URL | `http://neon-explain-mcp:8090/mcp` |
| Transport | Streamable HTTP, stateless JSON responses |
| Authorization | `Bearer <NEON_EXPLAIN_MCP_TOKEN>` from `private/mcp.env` |

GET and HEAD return 405. Clients that probe these methods must tolerate 405 or disable the probe. SSE, MCP sessions and remote OAuth are unsupported. Restart or reload the client and verify tool discovery. See [MCP specification](https://modelcontextprotocol.io/specification).

### MCP tools

| Tool | Contract |
| --- | --- |
| `get_schema` | DSL schema and semantic constraints |
| `search_explanations` | Ranked full-text search; `limit`, `offset`, `include_archived` |
| `get_explanation` | Full JSON document; optional `revision` |
| `validate_explanation` | Validate without writing |
| `save_explanation` | Create or replace; `expected_revision` required (`null` for a new ID) |
| `replace_tile` | Replace an existing tile by ID; current revision required |
| `list_revisions` | Revision metadata, newest first; paginated |
| `archive_explanation` | Archive and clear selection if active; current revision required |
| `restore_revision` | Copy historical content to a new revision; unarchive if needed |
| `get_display` | Active ID, document revision and display revision |
| `show_explanation` | Select a non-archived document; current revision required |
| `clear_display` | Clear selection; retain catalog data |

For topic selection, search with short keywords, retrieve candidate JSON documents and select the best match. If no document fits, retrieve the schema, create and validate a document, save it and select its returned revision. To change layout, edit the `tiles` array and save with the observed revision. On conflict, read the current revision before retrying.

### Chat gateway

The optional bridge sends non-streaming `POST /v1/chat/completions` requests to an external agent gateway. The gateway must accept bearer authentication, a `model` identifier and system/user/assistant messages, execute the configured agent's MCP tools and return text in `choices[0].message.content`. A plain model endpoint without an agent/tool loop cannot control the display. MCP-only clients can omit the chat gateway.

Only local Core administrators can use chat. Public mode (`PUBLIC_URL`) disables it. Configure a dedicated agent instance or restricted profile with the Explain MCP tools. Exclude unrelated credentials, sensitive mounts and the Docker socket; the system prompt is not an authorization boundary.

Set the gateway connection in `private/settings.env`:

```dotenv
NEON_EXPLAIN_AGENT_HOST=neon-explain-agent-gateway
NEON_EXPLAIN_AGENT_PORT=8642
NEON_EXPLAIN_AGENT_MODEL=<gateway-model-or-agent-id>
NEON_EXPLAIN_AGENT_KEY=<private-random-key>
```

Host and port default to the values shown; model and bearer key are required. Use a Docker DNS name or IPv4 address, a port in 1–65535, and a 32–256 character URL-safe secret. The model identifier must be 1–200 characters (letters, digits and `._:/@+-`; starts with a letter or digit). Routing is operator-controlled, not supplied by the browser. Invalid or incomplete configuration disables chat. The gateway uses HTTP on a private network; HTTPS endpoints, arbitrary API paths and streaming are not supported.

Start Explain with `./scripts/start.sh --agent`. Merge the following into the external agent's Compose project, retaining its existing networks and adapting the service name and alias as needed:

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

Temporary attachment to an existing container:

```sh
docker network connect neon-explain-agent <agent-container>
docker network connect --alias neon-explain-agent-gateway neon-explain-chat <agent-container>
```

Use the gateway's own configuration to enable its API, set the matching port and key, and register the MCP server. Do not publish its API port. Binding to `0.0.0.0` exposes the API on all attached container networks; restrict peers and retain authentication.

The composer overlays the bottom of Explain. Enter submits a message; **Chat history** (≡) opens replies. Escape or × closes the history; × on the composer hides it. **Agent chat** reopens it. Sending resumes shared-display mode. The draft and transcript survive sheet changes but not a page refresh or sign-out.

The bridge admits one request at a time, with a 180-second socket timeout. It sends up to ten complete turns plus the new message (40,000 UTF-8 bytes total; 12,000 per message). Responses are not streamed. No automatic retry: a failed or timed-out request may already have modified the catalog.

### Example: Hermes Agent

For an existing running Hermes Agent Platform container:

```sh
./scripts/agent.sh hermes-connect
# Or select a running container and its mounted state directory:
./scripts/agent.sh hermes-connect <container> /opt/data
```

The adapter discovers the `hermes-agent-platform` Compose service `hermes` or uses the specified container. It attaches the private MCP and chat networks, verifies MCP tool discovery from the container, merges the `neon_explain` server into the mounted `config.yaml`, and sets the required gateway and MCP credentials in its `.env`. Existing API port and valid key are retained. Other YAML values are preserved; YAML formatting and comments may change when the server entry is updated. Explain's gateway settings are written to `private/settings.env`. Credentials are not printed.

The adapter never starts, stops, builds or restarts either application or the external gateway. Apply the settings through the agent's own gateway controls (for Hermes, `hermes gateway run` if the gateway is not running) and `./scripts/update.sh` for an existing Explain deployment. Attachments persist for the lifetime of the container; use the Compose network configuration above for recreation, with the actual container DNS name or a configured stable alias. Configuration and network attachment are not a distributed transaction; rerun the adapter after resolving errors. Use a dedicated agent instance: enabling the API binds it to all container networks.

For manual setup, merge [`docs/hermes.example.yaml`](docs/hermes.example.yaml) into the agent's configuration, set `NEON_EXPLAIN_MCP_TOKEN`, and enable its API server with `API_SERVER_ENABLED=true`, `API_SERVER_HOST=0.0.0.0`, `API_SERVER_PORT` and `API_SERVER_KEY`. Configure Explain's gateway as above with model `hermes-agent` and the same key.

Add other agent adapters as `scripts/agent_adapters/<name>.py`; the dispatcher exposes them as `<name>-connect`. An MCP-only agent need not expose a chat gateway.

References: [MCP configuration](https://hermes-agent.nousresearch.com/docs/reference/mcp-config-reference), [API server](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server).

## Document format

`neon_explain/schema.py` defines the DSL; `get_schema` exposes the same contract to agents. A document contains its ID, language, title, tags, source references and an ordered tile array.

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

A document contains 1–24 tiles with unique IDs and spans of 2–12 columns. Desktop, tablet and mobile layouts use 12, 6 and 1 columns respectively. Validation checks table dimensions, graph bounds, node overlap and edge references. Dense graphs require visual inspection; arbitrary edge routing and glyph fit are not guaranteed. Text is escaped; executable markup is rejected. The renderer has no network or application-state dependency. Validation does not establish factual accuracy.

## Storage and data operations

The Core-managed SQLite database is the runtime source of truth; JSON files under `catalog/` are portable imports excluded from the image. SQLite must support JSON functions and FTS5 with the trigram tokenizer.

| Table | Contents |
| --- | --- |
| `explanations` | Document metadata, current revision, archive state, unique ID and integer FTS key |
| `explanation_revisions` | Immutable JSON and revision metadata, keyed by `(id, rev)` |
| `explanation_fts` | Case-folded current document text |
| `explain_display` | Selected ID and display revision |

Writes append revisions and update metadata, FTS and audit in a single transaction. Search matches every term and ranks title and ID matches above incidental text. Terms of at least three characters use the trigram index; shorter terms scan indexed text. Results contain metadata, not document bodies. Pages contain at most 100 records. Documents are limited to 96 KiB and MCP requests to 768 KiB. Catalog size is limited by storage capacity; revision history has no automatic retention or purge.

```sh
./scripts/import.sh FILE.json
./scripts/import.sh --show catalog/*.json
umask 077
./scripts/export-catalog.sh > private/catalog.ndjson
./scripts/import.sh --ndjson private/catalog.ndjson
```

Import creates revision 1; identical existing content is accepted without a write. Conflicting or archived IDs require revision-aware MCP operations. Each file is imported atomically; `--show` selects the first imported document. Import does not require rebuilding or restarting the service.

Archive excludes a document from normal search. Historical revisions remain readable; archive is not an access-control mechanism. Restore copies historical content into a new current revision.

Portable NDJSON export includes current non-archived content only. Use a database backup to retain accounts, audit, archive state, revisions, FTS and the display selection.

### Database compatibility

The application requires a compatible database or an empty app volume. In-place migration from an incompatible schema is unsupported. Before replacing an incompatible deployment, export its documents and back up the database while the old application is still running. The export helper reads the supported catalog layouts.

```sh
umask 077
./scripts/export-catalog.sh > private/catalog-export.ndjson
./scripts/backup.sh
```

Verify both outputs and retain the old image, volume or independently restorable backup. Provision an empty app database separately; retain `private/` and `tailscale_state`. Recreate accounts and import the NDJSON into the new deployment. Portable import assigns fresh revision numbers; account and audit history remain in the old backup. If those records must be retained in the live database, do not reset it without a compatible migration.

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

Apply source changes before running `./scripts/update.sh`. It does not pull Git changes. A running MCP service is restarted automatically; use `--agent` to enable MCP if it is stopped. Publication remains off until explicitly enabled again.

Run lifecycle commands sequentially. If the image build fails, running services are left untouched. If startup fails after publication and MCP have been stopped, inspect the application logs before restarting them. After restore, verify app health and data before starting MCP or publication. To rotate the MCP token, stop MCP, replace the secret in both private environments and restart MCP and the agent.

Preserve `private/`, the Compose project name, volume keys (`app_data`, `tailscale_state`) and database filename across compatible releases. `docker compose down -v` destroys both volumes. Stop MCP before manual restore or schema changes. Back up private configuration separately from SQLite.

### Tailscale publication

Follow `core/docs/admin/publication.md` to configure the dedicated tag, Funnel policy and tagged auth key in `private/tailscale.env`. Authorize the intended Google identity before publishing.

```sh
./scripts/publish.sh init
./scripts/configure-oauth.sh
./scripts/start.sh
./scripts/publish.sh on
./scripts/publish.sh status
```

Funnel forwards to Core's OAuth-only listener. Public mode disables local password login and agent chat. Starting the application clears publication; re-enable it explicitly after a successful start. Stop publication with `./scripts/publish.sh off`.

MCP and agent gateway traffic uses private Docker HTTP networks, without transport encryption. Trust only authorized peers and host administrators. Never publish the MCP or agent gateway ports, or commit private environment files. The catalog and active display are installation-wide; this deployment provides no tenant isolation.

## Development

```text
neon_explain/    Product manifest, DSL, storage, Core adapter, MCP, chat bridge
catalog/         Portable JSON documents
static/          Browser state, renderer, chat and styles
scripts/         Deployment and data operations
tests/           Product, integration and browser tests
CORE_COMMIT      Core dependency pin
compose.yaml     App, MCP and publication sidecar
```

Git repositories track Core as a submodule at `core/`. Source archives include `.gitmodules` but contain no gitlink; `./scripts/fetch-core.sh` fetches the revision in `CORE_COMMIT`. Both modes reject mismatched or dirty Core checkouts.

To register Core when importing the source archive into a Git repository, run from the repository root:

```sh
./scripts/fetch-core.sh
git submodule add --force https://github.com/palandrp/neon-core.git core
git add .gitmodules
git add -f core
git ls-files --stage core
```

Commit `.gitmodules` and the `160000` gitlink together with `CORE_COMMIT`. On subsequent clones, `./scripts/start.sh` initializes the submodule automatically. To update Core, review and test the new revision, then stage the gitlink and matching `CORE_COMMIT` together.

The browser adapter requires Core authentication; chat also requires CSRF and the local admin role. The catalog validates all documents and uses parameterized SQL and revision checks. Audit records contain operation metadata; revision rows retain document content.

### Tests

```sh
make test
make core-test
python tests/browser_smoke.py
python tests/benchmark_catalog.py --documents 10000 --samples 100
```

`make test` uses the standard library and optionally Node for JavaScript syntax checks. Lifecycle tests use a stub Docker CLI. `make core-test` checks the pinned Core integration. The browser suite requires Playwright and Chromium (`CHROMIUM_PATH`, default `/usr/bin/chromium`); it uses a simulated Core shell and APIs. The benchmark reports local SQLite latency with synthetic documents and a warm filesystem cache.

### Deployment acceptance

1. Run Core integration and MCP smoke tests; confirm app and MCP are healthy with `docker compose --profile agent ps`.
2. Sign in, import the sample sheets and verify catalog search, focus mode and rendering.
3. Connect an MCP-capable agent; verify MCP tool discovery. Request SRE, then DevOps. Confirm that the agent retrieves candidate documents and switches the active sheet without creating duplicates. Edit a test sheet, reject a stale revision, archive and restore it, and clear the display. Verify chat continuity and deny viewer chat requests.
4. Restore a database backup on a disposable deployment; verify documents, revisions, index and display. Confirm MCP remains stopped until explicitly started.
5. For public deployments, complete Core's external OAuth/Funnel acceptance and verify that neither agent endpoint is publicly accessible.

Container, OAuth and agent interoperability require a live deployment; simulated tests do not cover them.
