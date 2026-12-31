# Generative UI, model registry and portable artifacts — integration record

**Combined candidate (2026-12-01):** this branch joins completed UI `b8d3ddc` with reconciled core `229fce5`, including the Linux launcher repair and accepted metadata correction. Executable source was tested at `e55d378`: 1,163 tests including 108 browser tests, plus six native checks. Subsequent changes are documentation/review only; final independent attestation and CI are recorded in the publication handoff. This remains an unmerged candidate; the running application is unchanged.

Status: separate implemented candidate, included in this isolated combined branch, not on main or the running application, not an approved ADR or private-data release. Final owner handoff: `b8d3ddcdc5e945d7852ba71a9fe674570e918571`, branch `codex/generative-ui-model-registry`, tree `736124971f9aad25dae1805fbcd2cd85224e70f9`. Source `8752181`; final four-file documentation/review successor independently attested. The owner checkout remains unchanged by reconciliation.

## Actual scope and evidence

The completed candidate enables validated native visuals in ordinary explicitly approved requests, with five labeled synthetic examples in the existing turn list and default visual support bound to the request profile. Fixtures are excluded from outbound history/comparisons; control state survives rerender/expansion only within its transient turn. It provides streaming Markdown/LaTeX with validated `sovereign.ui.v1` JSON components; native SVG charts, functions, distributions, OLS, tables, diagrams, grids and metrics; local numeric controls and selectors; light/dark and mobile layouts; editable visual specifications; and an opt-in executable simulation prototype. The shared `sovereign.models.v1` registry supplies explicit metadata discovery for OpenAI, Anthropic, Kimi, OpenRouter and Ollama, individual model choices, known reasoning options, capability/price provenance, favorites, task preferences, comparisons and price-only recommendations. Requested and provider-reported identities remain distinct. Unknown metadata is not fabricated.

Builder-reported final verification: **1,054 backend**, **108 Chromium** and **6 native tests**. Independent final-source review ran **174 targeted tests and 3 authored probes**; **689 adversarial** and six native checks have earlier scoped timing. Counts overlap. No paid API calls, credential checks or live-model visual reliability measurements occurred; operational provider success at `d59c1c8` does not verify the changed adapters.

The independent reviewer retained the four original repaired findings and independently verified a later P2 sandbox message-listener retention repair at `8752181`. No remaining confirmed defect in that scope. Its CONDITIONAL PASS covers isolated synthetic acceptance; the independent final `b8d3ddc` attestation verifies all 20 recorded source hashes. [Evidence index](../reviews/evidence/2026-12-01-operational/ui-handoff.json) preserves original reviewer hashes and exact scope. Later core governance/launcher changes are included here with separate combined verification.

## Integration requirements

1. Preserve owner head `b8d3ddc`. Its local join `984c975` incorporates core `2cf2dc1`, including Builder `f58e270`, conversation `d59c1c8` and vendor normalization. Six original conflict resolutions were reviewed. The separate combined candidate now includes later core governance and launcher changes; its net delta preserves the recorded UI source hashes. Do not replay an already adapted repair.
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

## Combined successor

The requirements above describe the owner handoff and its acceptance boundaries. This branch now joins core `229fce5` without conflicts or changes to the 20 reviewed UI source files. [The combined record](COMBINED-CANDIDATE-2026-12-01.md) records the new exact evidence. Future code still needs fresh applicable review; proposed ADRs, persistence and private-data gates remain unresolved.
