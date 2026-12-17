# Security model

## Trust boundaries

| Principal | Capability | Boundary |
| --- | --- | --- |
| Unauthenticated browser | Login and public static resources | Core session, Host and Origin checks |
| Authenticated viewer | Read current catalog and explanations | Core authorization |
| Manager | Viewer operations and delete explanation families | Core role, session and CSRF checks |
| Local administrator | Viewer operations, deletion (including permanent deletion) and configured agent chat | Core role, session and CSRF checks |
| Published administrator | Core administration; no agent chat | OAuth-only public mode |
| MCP bearer holder | Catalog reads, validation and, in full mode, writes and shared display changes | Private listener, Host allowlist and bearer authentication |
| Deployment operator | Configuration, import, backup, restore, Docker control | Host permissions |

The catalog is installation-wide. Archive retains history and is not a
confidentiality mechanism for trusted MCP and administrator revision exports; the normal browser document endpoint excludes archived explanations. There is no
per-user document access control. The bearer token is not a browser session. Archive discovery through MCP requires a current server-issued chat turn and a still-enabled administrator or manager account; roles claimed in request text are not accepted. Ordinary MCP search cannot request archived documents. Known-ID historical reads remain available to trusted MCP credentials. Permanent deletion is an administrator-only CSRF-protected browser action; it removes the live catalog family and revision history, but does not erase prior backups or audit metadata.
Read-only MCP mode denies mutation tools at dispatch, not only in discovery.
Set `NEON_EXPLAIN_MCP_MODE=read-only` in `private/mcp.env` and recreate MCP
(`./scripts/mcp.sh up`) for a reader or draft validator. The default `full`
is required for agent-driven editing and shared display. This is a server-wide
mode, not per-token authorization. The Hermes MCP connection adapter expects full
mode. Use separate installations for mutually untrusted users or agents.

The agent and chat gateway are external trust domains. Do not attach an
untrusted container, expose either port, or give the agent a Docker socket,
privileged mounts or unrelated secrets. Network membership is not authentication.
HTTP traffic on internal Docker networks is unencrypted. A compromised host,
Docker daemon, authorized peer with network interception capability or bearer
holder is outside the isolation guarantees of this deployment. Rotate a
compromised credential in `private/mcp.env`, recreate MCP and reconcile external
agent configuration. Disconnect the old agent first. Stop MCP to revoke access
immediately. Rotation does not undo previous writes; inspect audit and revisions.
Do not disclose gateway credentials in prompts, documents or logs. Gateway
requests, MCP health probes and Hermes discovery do not follow redirects or use
ambient HTTP proxies.

## Untrusted content

- Documents are closed JSON contracts. Text is escaped by browser renderers;
  asset references resolve to registered IDs. No raw HTML, JavaScript, arbitrary
  SVG or remote image URL is rendered from document data.
- MCP and chat body decoding rejects duplicate keys, non-finite numbers,
  out-of-range signed 64-bit integers, invalid UTF-8/Unicode scalars and excessive
  JSON structure. Document size remains limited to 96 KiB.
- Asset compilation accepts only reviewed, bounded SVG geometry. External
  references, event handlers, scripts, styles, XML entities and nested arbitrary
  markup are rejected. The compiler also limits element count and coordinate
  magnitude. Import source files must be regular, bounded files. The registry
  bounds manifest size, record count and search metadata. Asset build inputs
  remain deployment-operator inputs, not agent-writable storage.
- Treat documents, asset metadata, retrieved content and agent replies as data,
  not instructions. The scoped gateway prompt requests MCP-only operations and
  brief result messages without internal details. It is not a security boundary.
  Command mode accepts fixed outcome markers and application-owned messages.
  The audit journal records the MCP probe and committed changes tagged with the
  active chat turn ID. This ID correlates operations; existing MCP credentials
  still govern access. Standalone MCP calls remain available. Review document
  content and restrict the agent's tools and credentials independently.
  Revision checks and immutable history support recovery.
- Chat is included in Core's opt-in capture for HTTP metadata and fixed error
  messages only. The Explain adapter reads its body with strict framing, without
  using Core's business-payload hook. Chat traces and operational logs include
  bounded gateway stages, status, error codes and counters, never chat content,
  gateway payloads or credentials. External gateways and model providers may log messages;
  do not submit data they are not authorized to receive.

## Resource limits

MCP accepts at most 768 KiB per HTTP request, 16 concurrent connections and a
20-second input deadline (including headers). The socket inactivity timeout is
15 seconds. Chat accepts at most 64 KiB of wire JSON, 21 messages, 40,000 UTF-8
bytes of context. Gateway responses are limited to 256 KiB for JSON or 4 MiB
for SSE (256 KiB per frame, at most 4,096 distinct tool IDs and 256 active tools).
Only one gateway request is active per app process. Dialogue replies are bounded
to 1,000 UTF-8 bytes. Streaming chat uses a renewable 120-second inactivity
budget and a nonrenewable 900-second wall-clock budget after connection
establishment. Only new tool lifecycle events or nonblank model deltas renew
the inactivity budget; status messages, polling and keepalives do not. Legacy
non-streaming requests retain the 180-second budget. Connect uses a 10-second
socket timeout; DNS resolution and remote model/tool work are not guaranteed
cancelled when the local deadline expires. The browser watchdog is 960 seconds. The browser listener still inherits Core's header parsing and timeout
policy. Tool execution and retained catalog history are not subject to a total
storage quota; monitor volume usage and backups. A hostile authorized agent can
still exhaust available storage or CPU with repeated valid requests.

## Operational checks

- Run `make test`, `make core-test` with the pinned checkout, and browser tests.
- Verify `docker compose ps` and `./scripts/mcp-smoke.sh` after deployment.
- Verify the actual resolved Compose configuration: app binding, internal agent
  networks, no published MCP or gateway port, non-root runtime, dropped
  capabilities, read-only root filesystem and private configuration permissions.
- Test unauthorized and malformed requests, the read-only mode, public-mode
  chat rejection, backup/restore and token rotation on the deployed host before
  public or agent acceptance. A test double is not a network isolation test.
- Review Core changes separately; this product inherits Core's session,
  authentication, HTTP transport, diagnostics and backup security behavior.

## Future visual acquisition

See [Visual knowledge infrastructure](visual-knowledge.md). No runtime asset
acquisition or externally generated artwork is enabled by the current product.
