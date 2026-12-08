# Performance baseline — Explain 0.1.27

Operator measurements, 2026-12-08, OL9 / WSL2. Core 0.1.3; Visual 0.1.0. Each reported p95 is from 100 measured calls. SQLite uses a temporary synthetic catalog and a warm filesystem cache; HTTP and MCP use the running local deployment and its existing catalog. These workloads are not equivalent.

## SQLite

SQLite 3.54.1; 10,000 documents, 5,000 EN/RU families; mean JSON 12,922 bytes; database 402.8 MiB; population 30.16 s.

| Operation | p95 (ms) |
| --- | ---: |
| Get latest | 0.476 |
| Describe | 0.546 |
| Selective text search | 2.291 |
| Broad text search | 6.849 |
| Grouped selective | 2.696 |
| Grouped broad | 7.244 |
| Grouped short term | 30.116 |
| Catalog page | 0.519 |
| Grouped catalog page | 0.931 |
| Active marker | 0.143 |
| Active document | 0.609 |
| Grouped translation match | 2.125 |

## Runtime

| Operation | p95 (ms) | Response body (B) |
| --- | ---: | ---: |
| HTTP session | 0.961 | 559 |
| HTTP active marker | 0.955 | 199 |
| HTTP active document | 1.896 | 19291 |
| HTTP catalog page | 1.065 | 2235 |
| HTTP catalog search | 1.248 | 881 |
| HTTP get document | 1.748 | 19062 |
| HTTP marker, 4 workers | 5.198 | 199 |
| MCP get_display | 1.106 | 290 |
| MCP search_explanations | 1.363 | 6049 |
| MCP search_explanations query | 1.350 | 2986 |
| MCP get_schema | 1.153 | 22679 |
| MCP get_visual_capabilities | 0.822 | 3429 |
| MCP search_assets | 1.444 | 408 |
| MCP get_explanation | 2.139 | 20473 |
| MCP validate_explanation | 7.929 | 165 |
| MCP marker, 4 workers | 5.483 | 290 |

Browser observation: 12.0 seconds, 6 marker responses, 0 active-document responses, 0 page errors. CSP remained enabled.

Retain SQLite, FTS5 and marker-based polling for this workload. Short-term searches scan text because trigram matching requires at least three characters. No storage or cache changes are justified by these measurements. Remote-agent latency, sustained multi-user load, cold-cache behavior and the full browser rendering cost were not measured.
