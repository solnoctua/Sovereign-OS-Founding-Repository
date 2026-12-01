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
