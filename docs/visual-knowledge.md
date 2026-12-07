# Visual knowledge infrastructure

Status: accepted design direction, scheduled after the product release gates.
This document specifies boundaries, not currently available features.

## Modules

| Module | Responsibility |
| --- | --- |
| Domain Asset Packs | Independently versioned collections, manifests, licenses and searchable terminology |
| Persistent Asset Store | Immutable local asset identities, content digests, provenance and retained versions |
| Asset Acquisition | Provider discovery, retrieval or creation, policy, validation and registration |
| Procedural Graphics Engine | Bounded declarative geometry, groups, labels and composition |
| Image Generation Providers | External generation behind a replaceable, budgeted adapter |
| Asset Quality & Provenance | License, accuracy, source and review-state policies |

Existing Visual Asset Registry, Diagram Engine and Chart Engine retain their
contracts. Acquisition depends on registry/store ports, never renderer internals.
A renderer only resolves registered local resources. No external fetch occurs
while displaying a document. A future service may implement the same ports
through a network adapter.

## Acquisition policy

Search local assets, then permitted domain collections. Prefer curated scientific
illustrations over generated images for anatomy and medical facts. If no match
exists, use a procedural illustration where appropriate, then an approved
retrieval or generation provider. Validate the candidate and register it before
use. If validation fails, use a clearly identified simplified schematic or text.
Do not silently substitute a similar but inaccurate asset.

Candidate collections include Health Icons, Servier Medical Art, Bioicons and
Wikimedia Commons. Verify individual licenses, attribution, derivative-work
restrictions and source accuracy before distributing each pack. Domain packs are
not tied to the product release cadence. Preserve scientifically meaningful color
encoding; NEON styling must not alter the meaning of a scientific illustration.

## Security requirements

- Treat every candidate as untrusted; acquire through explicitly enabled provider
  adapters with destination allowlists, redirect validation, DNS/IP protections
  against SSRF and strict byte/time limits. Do not expose a generic URL fetch tool.
- Separate acquisition from rendering and application credentials. No arbitrary
  host file access, code execution, Docker access or secret forwarding.
- Validate media type, file signature, decoded dimensions, geometry complexity
  and resource limits before committing. Reject active content and remote
  references; raster decoding and conversion require a sandbox and quotas.
- Store immutable content digests and stable versioned references. Maintain
  source, author, license, attribution, modification, acquisition method and
  review state. Updating an asset cannot silently change older explanations.
- Enforce operator policy for permitted providers, generation spend, retention,
  and approval. Separate acquisition from publication. Unverified medical
  illustrations must not be presented as validated anatomical references.
- Bound storage, decoding and processing, prevent duplicate work by content
  digest and preserve local offline use. Backups must include registered assets.

Future MCP discovery and acquisition tools (`discover_assets`, `request_asset`,
`get_asset_status`) require distinct authorization and review gates. A proposed
asset is not a trusted renderer input. `search_assets` and `get_asset` remain the
existing discovery interfaces. No new tools are introduced by this document.

## Delivery order

1. Domain Asset Packs
2. Persistent Asset Store
3. Asset Acquisition and Provider API
4. Procedural Graphics Engine
5. Image Generation Providers
6. Asset Quality and Provenance

Security and provenance requirements apply from the first stage, not only the
last. Start implementation after the current release gates, including live agent
acceptance and creation of new explanations from source infographics.
