# Diagram engine

## Boundary

The module owns diagram structure, semantic invariants, automatic layout and SVG
presentation. It does not own documents, localization, storage, MCP, navigation
or authentication. The host owns document size limits, tile placement, shared
field validation and registered asset membership.

| Port | Contract |
| --- | --- |
| `diagrams.variants(base, slug, tone, asset_id)` | Closed JSON Schema tile variants using the host's common fields |
| `diagrams.validate(tile)` | Check semantic invariants after structural validation; raise `DiagramError` on failure; ignore unrelated tile types |
| `diagrams.capabilities()` | JSON-compatible discovery metadata and semantic rules |
| `NEONDiagrams.kinds` | Immutable list of owned tile types |
| `NEONDiagrams.layout(tile)` | Deterministic JSON-compatible geometry (`width`, `height`, `nodes`, `edges`, `centers`, `tracks`) for a validated automatic tile; `null` otherwise |
| `NEONDiagrams.render(tile, {renderIcon})` | SVG and accessible description as HTML markup; empty string for unsupported types |

The browser port accepts an injected trusted icon provider with the signature
`renderIcon(id, {x,y,size})`. The diagram engine neither fetches nor inspects
artwork. The provider may return an empty string. The module has no runtime
network or external JavaScript dependencies. The host includes `diagrams.js`
and `diagrams.css` and supplies theme variables and a scrollable tile width.
The legacy graph keeps its original coordinates and CSS classes.

## Document contract

All diagram tiles use the standard tile header fields and `caption`. Every node
has a stable `id`, `lines`, `tone` and optional registered `icon`. The legacy
`graph` additionally requires explicit `x`, `y`, `w`, `h` and `edges`; its
coordinate and validation contract is unchanged.

| Type | Additional fields | Limits |
| --- | --- | --- |
| `cycle` | `nodes`, `center` | 3–8 ordered nodes; closing edge implicit |
| `loop` | `nodes`, `split`, `labels` | Two ordered lobes of 2–5 nodes each; closing edges implicit |
| `hierarchy` | `nodes`, `edges` | 2–14 nodes, one rooted tree, maximum five levels |
| `architecture` | `nodes`, `edges`; node `layer`, optional `object` | 2–14 nodes; layers 0–4, contiguous; maximum four nodes per layer |

Automatic nodes have 1–3 text lines, each at most 24 characters. Edges use
`{from,to}` referencing distinct node IDs; duplicates are rejected. Tree edges
point from parent to child. Architecture edges support forward, backward and
same-layer relationships. Layer and node order determine placement. Routing is
bounded and deterministic, not a general edge-crossing optimizer. Dense diagrams
may require internal horizontal scrolling. Label fit is approximate.

Architecture nodes can use either a registered icon or a built-in object:

| `object.kind` | Required parameters |
| --- | --- |
| `service`, `database`, `load-balancer` | None |
| `cluster`, `replicas`, `queue` | `count` (integer 1–6) |
| `circuit-breaker` | `state` (`open` or `closed`) |

All other object parameters are rejected. Geometry and markup cannot be supplied
by the agent. Localizations retain identifiers, ordering, links, icons, layers
and object parameters; only labels, captions and explanatory text change.

The rendering port consumes validated documents and escapes user text. The host
must not pass unchecked data or an untrusted icon provider. There are no SVG,
HTML, URL or script fields in the contract.

## Tests

```sh
python3 -m unittest discover -s tests -p test_diagrams_unit.py -v
node tests/test_diagrams.js
```

For isolated development use this module, `static/diagrams.js`, `static/diagrams.css`,
the shared contract files listed in [Architecture](../../docs/architecture.md),
`tests/diagram_fixture.json`, `tests/test_diagrams_unit.py` and `tests/test_diagrams.js`.
Host integration is covered separately by `tests/test_diagrams.py` and `tests/browser_smoke.py`. The JSON
layout output can support a future alternate renderer or service adapter without
changing stored documents. Network transport and failure handling are outside the
local port.
