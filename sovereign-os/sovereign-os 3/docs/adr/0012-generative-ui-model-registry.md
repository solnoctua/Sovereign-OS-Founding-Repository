# ADR-0012 — Portable visuals and explicit model registry

Status: PROPOSED; independent Tier 2 audit and founder approval required before merge. Baseline e0ee3a1. 2026-12-01.

Requirement: an isolated local visual playground and a dynamic model selector in the existing conversation UI. No canonical storage migration. No Constitution changes. Preserve the context compiler, exact disclosure token, sole provider dispatch, Forget fences and tab-only history.

Files: additive registry.py, visual contract/static renderer/playground; bounded changes to providers.py, app.py and conversation assets; tests and engineering documentation.

Contract: sovereign.ui.v1 fenced JSON blocks interleaved with Markdown, validated before DOM creation. Native components never execute code, fetch URLs, or call tools. Component state is transient. A schema JSON endpoint and shared capability registry are used by playground and conversation. Invalid/incomplete blocks remain inert text. UI instructions are visible in the exact provider body and bound into approval. Model configuration is validated against known capabilities and bound into the profile. Discovery is explicit, metadata-only, bounded, fixed endpoints, no redirects, no prompts. A changed catalog/configuration invalidates previews. Unknown capabilities/prices remain unknown.

OpenRouter requires a named upstream with allow_fallbacks:false. Local inference uses fixed loopback Ollama with explicit enablement, rejects cloud-suffixed models and retains the conservative external-process disclosure review. The existing evidence-only local mode is unchanged. No automatic fallback. Optional routing only recommends a favorite; user selects and approves the resulting target. Agent/task assignments are tab preferences, not authorization to execute agents.

Executable artifact prototype runs code only in a disposable opaque-origin iframe plus blob Worker, with CSP sandbox allow-scripts and no same-origin permission, with no DOM, no provider/context/vault API, denied network, restricted message output and host timeout/termination. Code is opt-in and bounded; output is revalidated native UI data. This is not an OS process sandbox or a hard memory quota. Arbitrary executable DOM artifacts remain deferred.

Acceptance: five synthetic interactive scenarios; light/dark/mobile; streaming mixed text; strict schema and hostile input tests; preview configuration binding; discovery pagination/error bounds; no silent substitutions; cancellation/Forget invariants. Live tests use synthetic prompts only when credentials are available; report fixture versus live evidence distinctly.

Rollback: revert this feature commit, discard old preview tokens. No data migration. Do not merge before independent findings, full tests, and founder approval.

Implementation and integration details: [guide](../engineering/GENERATIVE-UI.md), [dependency evaluation](../engineering/GENERATIVE-UI-DEPENDENCIES.md), [builder security response](../engineering/GENERATIVE-UI-SECURITY.md), [independent review](../engineering/GENERATIVE-UI-REVIEW.md). Final exact-head review and founder approval remain required.

## Consolidation amendment — 2026-12-01 (proposed)

The product is the existing Sovereign conversation workspace. The independently accessible `/playground` route is development tooling, not product navigation. Ordinary non-evidence requests now explicitly send `visuals:true` through the existing compile/approve path; the server default and API remain compatible. The provider chooses whether a visual helps. Instructions remain in the exact approved wire body; neither default visual support nor model metadata grants egress.

Examples share the same shell, composer, model selection and transient turn list. They have `status:fixture`, a null provider/model, explicit synthetic labels, and are excluded from `historyBefore` and provider comparisons. Using their questions only fills an empty composer. There is no fixture provider or separate conversation store. Exports label fixture origin. Per-turn controls live in a WeakMap; rebuilding a visible turn preserves values while removing the owning turn makes them unreachable. The original specification, not modified interaction state, remains the conversation content. Expanded visuals use the same DOM in the message flow rather than a second artifact copy.

The same theme tokens style conversation, memory, model picker and visuals. No durable preferences, conversation/artifact schema, retrieval policy, provider adapter, executable-code permission or memory-authority transition is introduced. Persistent artifacts require the core workstream's future governed contract. Executable artifacts remain an explicitly run developer-only prototype; model code never auto-executes.

Acceptance: five fixtures within the ordinary workspace; arbitrary question-derived mock replies through OpenAI/Anthropic/Kimi paths without an opt-in checkbox; unchanged approval gate; portable history; preserved transient controls and deletion fences; citations; light/dark/mobile; complete combined regression and independent review. Live semantic quality is unmeasured: no paid budget authorized for this increment.
