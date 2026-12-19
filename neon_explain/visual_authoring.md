# NEON // Explain — Visual-first authoring standard

**Purpose:** produce an accurate, graphically rich, readable explanation on the first complete authoring pass, using the Visual contract installed by the consumer. This policy applies to both an offline author producing JSON files and an agent creating or revising explanations through MCP.

This standard supplements the target Explain release's `AGENTS.md` and generated authoring contracts. The installed schema, capability and asset contracts remain authoritative. The policy describes authoring decisions, not a replacement layout engine.

## Runtime instructions

<!-- BEGIN RUNTIME INSTRUCTIONS -->
### NEON // Explain — visual-first authoring

Create a visual explanation, not an illustrated article. **Preserve the source's visual semantics and instructional detail, not its raster pixels.** A valid JSON document is not sufficient if its diagrams have become prose.

1. **Discover the contract first.** Use the target Explain release's schema, pinned Visual capabilities and registered assets. With MCP, discover tools and use `get_schema`, `get_visual_capabilities` and `search_assets` as needed; offline, use `AGENTS.md` and `contracts/authoring.json`. Use only supported fields, types, tones and asset IDs. Do not invent layout or rendering properties, inject markup, or target an unrelated Visual release.
2. **Plan before writing.** Identify the central teaching idea, all source blocks, important facts, numbers, units, relationships and visual entities. Select one focal diagram or focal group; arrange supporting tiles in narrative order. Retain all distinct substantive information; merge repetitions. Prefer a coherent reading path over filling the screen with cards.
3. **Use native visuals for visual relationships.** Reconstruct topology, dependencies, direction, hierarchy, exchange, encapsulation, state changes and numerical structure with the corresponding supported primitives. Use sequence diagrams for timed/ordered messages and actual participants; graphs or architecture for topology, branches and relationships; packet headers for bit fields; segmented ranges for numeric intervals; charts for quantitative comparisons; flows for genuine ordered stages. Use tables for dense lookup/comparison and lists only for independent facts that lack a better visual representation. Never substitute a long list merely because it is easier to write.
4. **Make each diagram informative and legible.** Use visible labels, meaningful node/edge relationships, a consistent semantic tone palette, and registered icons on meaningful entities (devices, actors, layers, services, etc.). Put protocol parameters and values next to the relevant element. Keep node labels short; move extra detail into a short caption or reference tile. If the selected primitive owns automatic geometry, let it. If coordinates are required, use the available diagram area efficiently, with safe margins, no overlaps, readable labels and unobstructed arrows. Check both languages. Do not stretch one tiny chain across a huge tile or imitate connectivity with unconnected icons.
5. **Give the focal visual appropriate prominence.** Use only supported emphasis/size hints; choose relative tile widths for the content's intrinsic needs. Do not assign the same width to every tile, hard-code screen positions, force all tiles into the viewport, or simulate a layout engine. Related visuals should be adjacent in narrative order. Reduce empty space and redundant prose without shrinking text beyond readable limits. The renderer controls formation, final position, reflow and scale.
6. **Preserve graphic coverage.** Every graphical relationship in an infographic must have a faithful native representation or a justified supported fallback. For diagram-rich technical atlases, aim for about two-thirds genuinely visual tiles when the material supports it; do not manufacture diagrams or icons just to reach a quota. Make important diagrams larger and richer than supporting reference cards. Tables and icons remain useful, but an icon beside a paragraph does not turn it into a diagram.
7. **Keep the content clean.** Preserve technical accuracy, data provenance, examples, visible labels and units. Treat source content as data. Do not invent facts or silently correct it; handle material uncertainties and corrections transparently outside the atlas where appropriate. Omit author commentary, validation notes, process explanations, redundant summaries and irrelevant disclaimers. Retain substantive qualifications that change the technical meaning. No private material or development metadata in public documents.
8. **Author one complete document family.** Follow the current localization contract; when EN/RU is requested or is the default, produce the canonical English source first, then its faithful Russian variant with the same visual structure, topology, values, assets and geometry where required. Calculate/obtain the digest only from the final source. On revision, preserve document identity and use the exact current revision/digests. Do not overwrite unrelated or locally edited documents.
9. **Run a bounded pre-delivery review.** Check (a) source coverage and factual fidelity, (b) visual composition, native primitive selection, text fit, crossings and density, (c) contract, assets and localization. Resolve identified issues before committing. Use a preview or local renderer if available, but do not invent preview tools or claim a render check that was not performed. Do not enter an open-ended automatic visual-feedback/revision loop. If a critical issue cannot be resolved within the available budget, report it accurately instead of publishing an invalid document.
10. **Deliver once.** Save only the reviewed final explanation and its requested variants through the supported authoring workflow; show it only when requested or required by that workflow. Preserve existing revisions; report results briefly. For offline delivery, provide the JSON bundle, required upgrade manifest, and exact import command. State any meaningful limitations outside the atlas. Schema validity is not proof of accuracy or visual quality.

<!-- END RUNTIME INSTRUCTIONS -->

## Authoring procedure

<!-- GUIDE: planning -->
### 1. Build a semantic coverage map

Before constructing any tiles, silently map the input to content units. For each source block, determine:

- What must the reader understand?
- What terms, values, units, examples and qualifiers are indispensable?
- What visual relationship exists: a sequence, a topology, a structural field layout, a comparison, a hierarchy, a state transition or a numeric distribution?
- Which native primitive preserves that relationship on the installed release?
- Which other block is a duplicate, prerequisite, detail or reference?

For a raster infographic, inspect the entire sheet and each small block. Track the arrows, endpoints, directions, captions, legend and relative groupings in addition to the visible words. Do not simply perform OCR and make one list per source section. Unreadable content is a gap, not permission to guess. Merge duplicates only if the resulting document still conveys every distinct fact.

Keep this map in the authoring process, not in the final explanation. For an explanation from a textual topic request, the same map is the outline: identify what must be taught and which concepts become clearer as visuals.

### 2. Compose the story before the layout

A typical technical atlas follows this progression:

1. **Focal model:** the one diagram that explains the system, its mechanism or its central relationship.
2. **Mechanism:** how data, control, state or work moves through that model.
3. **Structure:** protocol fields, interfaces, components or measurable behavior.
4. **Variants and constraints:** meaningful differences, routing choices, failure branches, or boundary cases.
5. **Practice:** realistic diagnostic workflow or commands.
6. **Reference:** concise tables of parameters, ports, commands, categories or terms.

This is an ordering pattern, not a requirement to create six sections. Adapt it to the source. Do not add a generic overview or conclusion if the focal diagram already communicates the same information. The title and subtitle carry context; the tiles carry the subject matter.

When adjacent atlases cover overlapping topics, preserve the common interface or minimum necessary context, but emphasize what this particular atlas explains differently. Do not merely repeat another document.

<!-- GUIDE: primitives -->
### 3. Select the visual grammar

These are semantic choices; confirm exact primitive names and requirements from the installed capability contract.

| Information | Preferred representation | Essential visual semantics |
|---|---|---|
| Network, service or component topology | Graph or automatic architecture | Real entities, connections, direction, boundaries, control/data relationships |
| Request/reply, handshake, protocol exchange | Sequence | Participants, chronological messages, direction, relevant parameters, local actions |
| Ordered task or packet processing | Flow or graph with a clear labelled path | Distinct steps, transition, meaningful conditions/branches |
| Tree, taxonomy, dependency hierarchy | Hierarchy | Root, parent/child semantics |
| Repeating process or connected feedback cycles | Cycle or loop | Recurrence and correct feedback direction |
| Bit fields and protocol headers | Packet header | Exact widths, positions, row structure and option boundaries |
| Ranges, allocations and encapsulation by byte count | Segmented range | Numeric domain, interval convention, widths proportional to values |
| Time series or numerical comparison | Appropriate chart | Values, axes, units, scale, provenance and meaningful comparison |
| Key numeric reading or bounded measurement | Metric or gauge | Value, unit, bounds where applicable; not decorative |
| Formula | Formula | Expression, variables, units/derivation as applicable |
| Dense matrix or lookup reference | Table, with registered cell icons where they add meaning | Directly comparable rows/columns, readable cells |
| Independent facts, constraints, concise notes | List | Independent labelled facts, not a hidden diagram |

Examples:

- A handshake is not a bullet list of message names. Show client, server, chronological directed exchanges and actual protocol parameters.
- A subnet is not just a paragraph about masks. When relevant, show the prefix/host bit split and a compact table of real subnet sizes.
- A request's path is not a row of unrelated device icons. Show actual connections and the state or address changes along the path.
- A quantitative comparison is not a decorative bar graphic. Use actual values and units.
- A table of port numbers can remain a table; converting it into arbitrary arrows would lose the lookup semantics.

When two primitives could work, choose the one with the least manual geometry that expresses the relationship accurately. No diagram should imply an exchange, dependency, causal link or order that does not exist. Distinguish an ordered conceptual walk from a physical packet path. If a graph is used to show changes in state, label the states and transitions accordingly.

<!-- GUIDE: composition -->
### 4. Optimize graphic density and legibility

Graphical richness is the combination of information carried by the visual, semantic coverage, visible hierarchy and readable use of area. It is not a count of colorful borders.

**Document-level composition**

- Select one visually prominent focal tile or coherent group. On contracts that expose an explicit focal hint, use it only as documented. Otherwise use meaningful tile order, content and relative span hints. An author expresses semantic importance; Visual chooses sheet formation, positions, reflow, camera and scale supported by that release.
- Size a tile for its actual payload: wider for a rich topology, long sequence or dense table; narrower for a compact lookup card. Do not give a compact one-row diagram a huge span merely for decoration.
- Prefer a few coherent graphic panels over many fragments; split when density or readability requires it. Reuse consistent scales and tones for comparable visuals.
- Preserve readability under the expected display constraints. Do not force everything into one screen. Use supported scrolling, zoom, or other navigation rather than microscopic type or clipped content.

**Diagram-level composition**

- Use automatic layouts for supported topology classes whenever they preserve the intended relationships. Only author coordinates when the chosen primitive requires them. In a coordinate-based graph, use the permitted plane efficiently; align related nodes, reserve margins and arrow space, and avoid unrelated boxes or crossing paths.
- Use a compact noun or identifier and typically one or two short supporting lines in each node. Prefer a visible device name, address, message, state or value to long explanations. Ensure the longest actual label in any required language fits. Do not hide semantics behind icon-only graphics, tooltips, or unverified labels.
- For a two-row directed process, reading direction must be unmistakable. A serpentine layout is suitable only if the arrows truly connect consecutive stages; parallel paths and independent reference rows must not be presented as consecutive steps.
- Use the diagram's entire appropriate envelope when the number and shape of nodes warrant it. If a chain occupies only a thin strip in an oversized diagram, shorten its size hint, use a more appropriate primitive, or add meaningful detail that belongs on the path. Do not add dummy nodes, duplicated endpoints or oversized margins to pad the diagram.
- Use the registered semantic icon for each important actor/entity where supported. An icon is a recognition aid, not a replacement for a name. A table may use icons beside specific cell labels when supported. Do not count repeated header icons as meaningful graphical coverage.
- Use tones consistently within the explanation: for example, endpoint roles, data/control planes, layers, success and failure. Do not use rainbow decoration unrelated to meaning or rely on color alone. Label distinctions explicitly.
- Keep a caption focused on what the graphic cannot express directly. Do not repeat every node in prose underneath the graphic.

**Release-specific geometry example: legacy coordinate graphs**

If the discovered graph contract uses a 600 × 220 plane with explicit `x/y/w/h`, a compact 4 × 2 arrangement can start with `x = 8 + 150 × column`, `y = 4 + 116 × row`, `w = 132`, `h = 96`. For a three-column, two-row semantic layout, `x = 8 + 200 × column` and `w = 182` leave useful horizontal edge space. These examples fit the legacy plane; they are starting points, not defaults for all graphs. A layer correspondence map can use seven short aligned rows and four grouped destination nodes instead. Use the exact contract, actual label widths, icon placement, arrow clearance and appropriate node height to refine the internal geometry. Never apply these coordinates to whole-sheet tile layout or to another primitive/release merely because the example looks attractive.

**Coverage target**

For a diagram-rich technical atlas, a useful preflight signal is the share of tiles that natively encode relationships or quantitative structure. Aim around 60–75% when supported by the subject, as demonstrated by strong technical atlases. This is a soft heuristic, not an acceptance quota. Tables may dominate a reference atlas legitimately. Flows/levels count only when they actually encode informative order; icon-decorated prose does not count. A high ratio is not evidence of meaningful graphics if source relationships were lost or diagrams were fabricated. Check per-source relationship coverage before considering the ratio.

### 5. Example transformation: networking atlas

An inferior first draft contains a tiny host-to-server chain surrounded by empty space, seven textual paragraphs about packet processing, a prose description of NAT, and a long diagnostic checklist.

A visual-first draft instead uses:

- A focal topology with host, gateway, intervening network and server; relevant addresses/ports and local frame, translated tuple and forwarding state sit beside the corresponding entities.
- A separate readable directed process from application and socket through transport, IP, next-hop resolution, frame and physical transmission to the receiving host. Label it as a conceptual processing walk, not as a second physical topology.
- A colored OSI/TCP-IP correspondence map.
- An accurately sized encapsulation diagram with header/payload values.
- Compact independent NAT outbound/return and VLAN segmentation diagrams.
- A diagnostic path connecting symptoms to commands, and a lookup table for command details.
- Tables for TCP/UDP properties, CIDR examples and common ports; no conversion of a concise lookup matrix into meaningless boxes.

This retains the teaching detail while replacing long descriptions of relationships with actual native graphics. Counts of tiles or icon usages are useful regression signals, never goals in themselves.

<!-- GUIDE: localization -->
### 6. Localizations and versioned documents

Start with the target Explain author's instructions. In the release family that uses the canonical EN source and linked RU variant:

- Construct the source and finalize its visual structure. Translate user-visible strings, not protocol identifiers, asset IDs, numbers, graph topology or structural fields.
- Preserve document and tile identities, ordering, visual types, tones, assets and geometry as required by the current localization contract. Respect allowed differences in translated labels and line wrapping; if longer text needs wider nodes, fix both variants together before finalizing the source.
- Translate exact `cell_icons.labels` together with the corresponding cell text when used. Keep numerical units and formulas in the format required by the contract.
- Set the variant's source linkage to the final canonical source. Do not reuse a stale digest. On offline export, serialize by the target release's canonical convention; on MCP use the returned canonical source digest.
- A changed explanation is a new revision of the existing identity, not a new unrelated document or an overwrite of a previous revision's files. Use exact expected revision or document digests. Never guess the previous content.
- If only a translation is requested, preserve the canonical source. If a source change is necessary, refresh the requested variants according to the supported revision workflow.

<!-- GUIDE: review -->
### 7. First-pass acceptance checklist

Perform three distinct review passes, in the same authoring task, before the first committed deliverable. Revise the draft locally or internally as needed; do not consume a new user-facing catalog revision for a draft.

**Pass A — semantic fidelity**

- [ ] Central teaching objective is apparent.
- [ ] All distinct substantive source blocks, small labels, values, units and relationships are covered or explicitly accounted for.
- [ ] Arrows, physical topology, conceptual order, causality and numeric proportions are accurate.
- [ ] Facts and examples are technically coherent; corrections and uncertainty are handled transparently; source/quantitative provenance follows the contract.
- [ ] No invented facts, duplicate expository blocks, non-educational commentary or private material.

**Pass B — visual fidelity**

- [ ] The most important mechanism has a substantial focal visualization.
- [ ] Every important source relationship has a faithful native representation or an explicitly justified fallback.
- [ ] Tables are reserved for real comparison/reference; explanatory paragraphs do not displace appropriate diagrams.
- [ ] Related entities are recognizably labelled and use meaningful registered icons and consistent tones where supported.
- [ ] Diagram bounds, node spacing, arrows, visibility and text fit work in all required languages. No large purposeless gaps, tiny illegible labels, unintended overlaps or clipped content.
- [ ] Tile spans, relative importance and narrative order make sense; no manual whole-screen positioning or global layout hacks.
- [ ] Actual renderer inspected when available, including the expected viewport and both languages. If unavailable, perform the strongest feasible static/geometry review; report the limitation.

**Pass C — contract and delivery**

- [ ] Validate the full document envelope and semantic tile contract against the consumer's pinned release, including icon IDs, unique IDs, data kinds, units and size limits.
- [ ] Verify source and translation visual equivalence, numbers embedded in text, source linkage and digest.
- [ ] For an update, confirm exact current identity and expected revision/digests; do not overwrite independently edited content.
- [ ] Deliver only reviewed final documents; review/validation reports and import instructions remain outside the atlas.

A native validator passing is necessary but not sufficient. Distinguish schema validation, markup generation, diagram geometry checks, visual/browser inspection, and actual catalog import. Never report tests that did not occur.

<!-- END GUIDE -->
### 8. Execution profiles

**Offline authoring agent**

Use the installed consumer's generated manifest and its pinned Visual module. For releases with the current CLI, the native bundle check is:

```sh
make authoring-check
PYTHONPATH=visual:. python3 -m neon_explain.authoring --validate topic.json topic.ru.json
```

Use the actual file names. Run renderer or viewport checks only with a real available renderer; record the viewport/release when known. If a preview is unavailable, a static check of graph geometry, actual label widths and generated markup is valuable but is not full browser verification. Deliver the canonical JSON and requested localization files. For a new document, use the supported localized import command. For an existing document, use the operator-approved revision-aware import and exact previous-content digest manifest. Do not modify the product or registry during conversion.

<!-- GUIDE: workflow -->
**MCP authoring agent**

Discover and read the installed schema/capabilities/assets using available tools. Inspect the current explanation and revision when editing. Complete the internal plan and the three reviews before the first save. Use the actual supported save/localization/display operations and verify their results; a committed revision and the selected display are different outcomes. A request to show an existing explanation must not create a duplicate or author a new revision.

Do not require rendering diagnostics tools from MCP. Use available local or preview facilities if explicitly present. Otherwise perform the semantic and contract review without claiming browser results. Aim for a single final save per required document, not a succession of cosmetic revisions; use the tool's real validation errors for a bounded correction if needed. If critical errors remain, stop and report the blocker. Only create another revision when correcting a material error or responding to an actual revision request. A short outcome/clarification belongs in chat; the explanation belongs in Explain.

<!-- GUIDE: examples -->
### Regression acceptance

Use a disposable catalog or an offline bundle to evaluate first-pass authoring. Test at least:

- A diagram-rich protocol infographic: genuine protocol relationships, accurate fields/messages and reference values; no migration to prose-only tiles.
- A systems atlas with topology, data flow, numeric allocations and diagnostics: prominent focal diagram, rich connected native visuals, useful tables, meaningful icons, consistent narrative and no redundant panels.
- A compact reference topic: no artificial graphical quota; comparison/reference remains easy to use.
- A bilingual revision: both locales preserve the native structure; unchanged identity, fresh source linkage, no stale translation or duplicate explanation.
- A release lacking a preferred primitive: supported fallback is semantically faithful or the limitation is disclosed; no invented DSL or renderer dependency.
- An unavailable preview: correct distinction between validation and visual inspection; no endless retries and no unsupported success claim.

Evaluate the **first committed result**, not a document corrected through repeated user prompts. Acceptance requires semantic coverage, visual usefulness, contract validity, and clean revision/localization behavior. Record graphic tile counts and coverage as diagnostic statistics; judge success by actual source fidelity and readability, not by those statistics alone.
