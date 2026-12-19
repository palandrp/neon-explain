# NEON // Explain — Visual-first authoring standard

**Purpose:** produce an accurate, graphically rich, readable explanation on the first complete authoring pass, using the Visual contract installed by the consumer. This policy applies to both an offline author producing JSON files and an agent creating or revising explanations through MCP.

This standard supplements the target Explain release's `AGENTS.md` and generated authoring contracts. The installed schema, capability and asset contracts remain authoritative. The policy describes authoring decisions, not a replacement layout engine.

## Runtime instructions

<!-- BEGIN RUNTIME INSTRUCTIONS -->
### NEON // Explain — visual-first authoring

Preserve the teaching value of the source. A reader should be able to trace the main relationship, look up a value and interpret a consequence without searching repeated panels.

1. **Check the contract.** Use the consumer’s installed schema, capabilities and asset IDs. With MCP, discover tools and use the available schema, capability and asset lookups. Offline, read AGENTS.md and the authoring contract. Keep layout and rendering within the declared DSL.
2. **Plan the reading path.** Identify the main question, supporting examples, comparisons, mechanisms and reference data. Preserve distinct facts, relationships, values, units and important qualifiers. Combine repeated material. Select a visual focus where the source provides a meaningful relationship.
3. **Choose by meaning.** A graph shows connections, a sequence shows actual exchanges, a flow shows ordered steps, and a chart or range shows quantities. Use native packet fields for bit layouts. A short labelled list works well for independent roles and symptoms. A table keeps comparable values aligned. Pick the simplest form that preserves the information.
4. **Test every arrow.** Name its verb and both endpoints. If you cannot say who queries, depends on, transitions to or sends what, reconsider the graphic. Distinguish alternatives, optional dependencies and ongoing services from ordered actions. Never turn a set of related nouns into a chain.
5. **Balance the whole sheet.** Set no target percentage for visual tiles. Ask what distinction would disappear if each diagram became a list. Retain diagrams that carry meaning through position, scale or direction. Look for runs of near-identical box grids, oversized outlines, repeated captions and reference tables pushed into a separate lower band. Put each comparison or practical example near the mechanism it explains.
6. **Make graphics legible.** Fit each node to its labels and icon. Leave room for arrows, branches and grouping. On a dense graph, a short text-only label may be clearer. Use color consistently to identify roles, conditions and outcomes. Prefer a concise caption for the one fact the graphic cannot show. Do not hide the main explanation in small caption text.
7. **Leave page composition to Visual.** Use supported relative width or emphasis hints appropriate to the content. Reserve the strongest emphasis for the main model. Avoid uniform wide spans and hand-positioned pages. Use coordinates only inside primitives that require them. Check long text, narrow columns, units and numeric values in each locale.
8. **Keep public content clean.** Include the relevant technical qualifications and source provenance. Leave author commentary, validation notes, incidental disclaimers and internal instructions outside the atlas. Report material corrections to the operator. Never invent data or a measurement to add a chart.
9. **Prepare one document family.** Keep canonical EN and localized RU structurally equivalent when both are required. Preserve semantic IDs where appropriate, topology, units, geometry, tones and assets across translations. Calculate the translation digest from the final canonical source. For revisions, keep document IDs and check the exact previous revisions or digests.
10. **Review and deliver once.** Review fidelity, whole-sheet balance and legibility, then contract, assets and localization. Use the available renderer and distinguish a markup check from a viewport test. Resolve issues before saving. Use supported MCP operations or supply portable files, the required upgrade manifest and an exact import command. State any unresolved limitations separately. Avoid automatic revision loops.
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

**Graph geometry on the 600 × 220 coordinate plane**

Choose the connections first. Place endpoints far enough apart to see the shaft and direction of each arrow. In a branching diagram, reserve space between a hub and its children. Use the full plane for the relationship. Empty space inside each rectangle does little to clarify a connection.

Start from the actual text height. On Visual 0.1.6, a short state can fit a 28–32 unit node. Two lines can often fit 40–48 units. Check the longest localized labels and the icon lane. Taller nodes need a reason such as another line of information. These are examples for this primitive and version only. Keep page coordinates under renderer control.

**Whole-sheet review**

- **Traceability.** Cover the caption. Can the reader follow a request or identify a decision using the diagram alone? Supply missing labels or change the representation.
- **Meaning.** Read each arrow as a sentence. A device querying DNS and a portal reading LDAP are meaningful directed relationships. DNS, NTP and LDAP listed as common prerequisites do not form a serial request path.
- **Visual weight.** Scan the complete sheet at its expected scale. Which tile stands out first? Is that the most useful mechanism? Look for adjacent grids that have different names but identical silhouettes. Collapse repeated definitions into a nearby compact list or matrix.
- **Lookup.** Check that a reader can find a service, its transport and the complete port number in a single glance. For a narrow table, combine transport and port in one field, shorten the headers or split by subject.
- **Representation.** The TCP reference makes fields, timed exchanges, byte ranges, a numerical trend and state transitions visually distinct. Its short lists explain independent concepts. Transfer this reasoning to other topics. Use only the forms justified by the material.

### 5. Example transformation: networking atlas

An inferior first draft contains a tiny host-to-server chain surrounded by empty space, seven textual paragraphs about packet processing, a prose description of NAT, and a long diagnostic checklist.

Choose among these representations according to the actual source. Combine panels where the same relationship would otherwise appear twice.

- A focal topology with host, gateway, intervening network and server; relevant addresses/ports and local frame, translated tuple and forwarding state sit beside the corresponding entities.
- A separate readable directed process from application and socket through transport, IP, next-hop resolution, frame and physical transmission to the receiving host. Label it as a conceptual processing walk, not as a second physical topology.
- An aligned table or grouped diagram for OSI/TCP-IP correspondence.
- An accurately sized encapsulation diagram with header/payload values.
- A request/reply sequence for NAT when address rewriting matters. Use a VLAN diagram when the source distinguishes broadcast domains.
- A diagnostic path connecting symptoms to commands, and a lookup table for command details.
- Tables for TCP/UDP properties, CIDR examples and common ports; no conversion of a concise lookup matrix into meaningless boxes.

For a service reference, mix the mechanism and its lookup data. A portal dependency map, a directory request and a table of service ports answer different questions. Repeating a separate hub-and-spoke diagram for each port adds visual weight without improving lookup.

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

- [ ] The principal question is easy to locate. Diagrams carry distinct information. Adjacent tiles avoid repeated silhouettes unless readers benefit from direct comparison.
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

Evaluate the **first committed result**, not a document corrected through repeated user prompts. Acceptance requires semantic coverage, visual usefulness, contract validity, and clean revision/localization behavior. Check whether the reader can trace the mechanism, retrieve key values and recognize failures. Tile counts may help investigate repetition. Never set a target mix.
