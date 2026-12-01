# Generative UI, model registry and portable artifacts — integration record

**Coordination update (after the first handoff):** the UI owner reported new user-authorized consolidation work and reopened `codex/generative-ui-model-registry`. `2ed5357` remains the previous tested snapshot, not the final head of that continuing work. Its new handoff, tests and final-head review are awaited; no UI merge or replacement of the operational application is authorized.

Status: separate implemented candidate, not integrated in this tree, not an approved ADR or a private-data release. Frozen 2026-12-01 at `2ed535797ad345d20ba0b9da9c0899960d8ffa4c`, branch `codex/generative-ui-model-registry`, tree `9a780cfaa9c94c64bd5a01281b7d6b6421d52e1d`. The coordinating workstream waited for the feature owner to finish before recording this state. No files in its checkout were changed by reconciliation.

## Actual scope and evidence

The separate candidate provides five interactive fixture experiences; streaming Markdown/LaTeX with validated `sovereign.ui.v1` JSON components; native SVG charts, functions, distributions, OLS, tables, diagrams, grids and metrics; local numeric controls and selectors; light/dark and mobile layouts; editable visual specifications; and an opt-in executable simulation prototype. The shared `sovereign.models.v1` registry supplies explicit metadata discovery for OpenAI, Anthropic, Kimi, OpenRouter and Ollama, individual model choices, known reasoning options, capability/price provenance, favorites, task preferences, comparisons and price-only recommendations. Requested and provider-reported identities remain distinct. Unknown metadata is not fabricated.

Builder-reported final verification at this exact feature head: **1,047 backend tests** (including 689 adversarial), **95 Chromium tests**, **6 Node tests**, plus five desktop screenshots and a mobile dark mathematics screenshot. These counts overlap; do not add the adversarial count again. No credential validation or live generation reliability was measured in that workstream. Operational provider success at `d59c1c8` does not verify these changed adapters.

The independent reviewer accepted four reproduced fixes: same-origin worker storage, task-pin drift, misleading vault-context copy and comparison/Forget resurrection. Its artifact remains **CONDITIONAL PASS for recorded source hashes**, not an exact-head PASS at `2ed5357`; later changes and the final commit still require a fresh review. No builder has rewritten that finding artifact. Feature source and its own ADR-0012, guides and review files remain on the named branch; the [reconciliation evidence index](REPOSITORY-RECONCILIATION-2026-12-01.md) records provenance.

## Integration requirements

1. Review the net feature diff against operational `d59c1c8`. The feature starts at `e0ee3a1` and already adapts core repair `d59c1c8` in `3ede178`. Do not duplicate that repair. It does **not** contain Builder verifier/lesson repair `f58e270`; retain that repair when joining the branches.
2. Shared `app.py`, `providers.py`, `app.js`, styles and tests need a deliberate integration commit and fresh combined tests. Preserve one content-egress dispatch, exact wire-body/configuration binding, explicit provider changes, bounded outputs and cancellation/Forget/restore fences. Metadata discovery is not generation or a grant to disclose content.
3. Treat model capability metadata as provenance-bearing, fallible data. A selected model or reasoning option is explicit and approval-bound; catalog changes invalidate previews. Recommendations and task preferences neither execute agents nor silently route requests. OpenRouter's named upstream/no-fallback selection is separately visible. An Ollama loopback endpoint is not proof of offline execution or a passed device-boundary threat review.
4. Native controls stay local; a changed slider, selection or artifact state is not automatically history, memory or approved outbound context. Any later feedback to a model requires a visible, bounded representation and fresh approval.
5. Visual output remains untrusted. Invalid/incomplete specifications render inertly. Native components cannot execute code or call tools. The executable prototype uses a disposable opaque-origin iframe plus Worker with restricted messages, denied network and termination; it has **no hard memory quota** and is not an OS sandbox. Arbitrary executable DOM remains deferred.
6. Obtain fresh independent Tier 2 review of the exact integration head, resolve findings, run required CI, and obtain founder approval of ADR-0012 and the integration. No review of one branch transfers automatically to the joined candidate. The Security Gate remains NOT PASSED.

## Persistent, interactive and portable artifacts

| Capability | Current truth | Required contract / acceptance |
| --- | --- | --- |
| Interactive native visuals | Implemented and fixture-tested on the separate branch; transient local controls | Preserve validation, bounded rendering, accessibility, no tool authority and no hidden context feedback |
| Portable visual specifications | Versioned UI specification and editable fixtures exist on that branch | Independently test export/import round trips, dependency/version manifests and cross-version failures before claiming complete artifact portability |
| Conversation export | Operational candidate exports an explicit user-held JSON transcript | Not a restorable vault backup; exported copies are outside managed Forget |
| Durable conversations | Not implemented; T3/in-vault direction approved, A2 contract pending | Identity/order, edits/branching, provenance, sensitivity, transactional suffix Forget, retention, export/restore and migration |
| Durable generated artifacts and versions | No approved canonical artifact schema or general artifact store | Decide ownership/scope, immutable version IDs, source/code/data hashes, model/config/receipt provenance, execution requirements, regeneration limits, retention, deletion and portable packaging in a separate ADR |
| Executable artifact | Opt-in isolated prototype on feature branch | Resource containment, capability broker, network/credential limits, cancellation, reproducible inputs and independent hostile-code review; no implicit persistent authority |
| Builder outputs | Git commits, patches, test/review evidence and acceptance packets exist | Keep engineering provenance in Git/Builder evidence; a dashboard visualizes actual ledger state and cannot accept work, promote lessons or grant execution merely by rendering it |

A durable artifact may contain source evidence, model-generated claims and executable code; these require different permissions and lifecycles. It must not become a second personal knowledge store. Canonical memory writes remain K1 operations; retrieval still returns candidate IDs to the Context Compiler; project/dossier entities and typed knowledge relations remain under ADR-0005's schema/authority rules. The current Obsidian snapshot specification remains separate: a portable visual document is not automatically a safe Obsidian export.

The broader Builder interfaces and dependencies are in the [capability matrix](BUILDER-CAPABILITY-MATRIX.md). Voice, computer control and Pocket may later operate these same governed contracts; no interface can enlarge their authority.
