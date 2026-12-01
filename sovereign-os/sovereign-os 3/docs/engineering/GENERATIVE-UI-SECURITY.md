# Generative UI security assessment — builder response

The canonical Security Gate remains NOT PASSED. Use synthetic or explicitly approved non-sensitive data. This document is the builder's assessment and response; it does not replace or modify the independent review artifact.

## Boundaries retained and added

- The existing Context Compiler and approved-token dispatch remain the only content egress. Discovery is a separate, explicit metadata-only operation with fixed endpoints and bounded responses. Browser clients never receive API keys.
- Visual specifications are untrusted data. Native rendering has no eval, arbitrary HTML, network URL, tool/action, file or persistence primitive. Untrusted text uses textContent or the existing sanitized Markdown renderer. Unknown properties, executable attributes, undeclared variables and oversized/nested data fail validation.
- Model pinning and exact configuration binding prevent client-selected fallback. OpenRouter upstream/fallback controls are explicit. A changed key or selected capability metadata invalidates an old preview. Provider-reported identity is retained separately from requested identity.
- The executable prototype is separated from the application origin and DOM. CSP denies network and permits only the nonce bootstrap plus blob worker. No same-origin permission is granted. Parent/worker communication is checked and output revalidated. Deadlines and removal bound normal execution lifetime.
- Comparison closure data is explicitly erased on close, Forget, restore, deletion and mutation invalidation. Mutation suspension prevents new previews while vault changes settle; generation tokens fence late responses. Incomplete results never enter portable history.

## Independent findings and builder remediation

See the unedited reviewer-owned `docs/reviews/2026-12-01-generative-ui-findings.json` and `GENERATIVE-UI-REVIEW.md`.

| Finding | Builder change | Verification |
| --- | --- | --- |
| F-1 same-origin worker storage | Replaced direct worker with opaque sandbox iframe plus blob worker, network-denying CSP and frame/origin/token checks | Reviewer reproduced initial IndexedDB persistence, then verified valid output, storage/network denial, channel isolation and timeout |
| F-2 pin/task divergence | Kept task preferences separate from conversation target; pin binds settings and survives chat changes | Reviewer independently verified; committed browser regression also exercises task assignment/pin |
| F-3 misleading context copy | Disclosed eligible vault retrieval and directed users to the exact request | Reviewer seeded synthetic matching evidence and confirmed compiler behavior |
| F-4 comparison Forget resurrection | Dispose captured base, prompt and dialog; suspend during mutation; clear at mutation completion; fence asynchronous responses | Reviewer independently reproduced and accepted fix; browser regressions cover disposal/suspension |

After writing its artifact, the reviewer also identified early Close while catalog refresh is pending. The builder moved the close handler before the first await and added a regression proving late refresh cannot recreate the dialog. Additional final deltas preserve unavailable selected models, normalize Kimi's explicit low default in receipts and expose discovered Claude effort flags. The final candidate also incorporates core repair d59c1c8 for refusals and retry/Forget races, retaining identity/configuration receipts and clearing refused comparison output. These changes and final packaging require exact-head independent confirmation: the reviewer's session reached its usage limit before final commit binding. Its CONDITIONAL PASS remains scoped to the recorded hashes; the builder has not promoted it to unconditional approval.

## Residual risks and intentionally limited scope

Browser execution has no hard memory quota or OS process isolation. A malicious allocation/message can consume renderer memory before output validation; timer scheduling is best effort. The prototype is suitable for inspected local simulations, not arbitrary hostile applications. A production execution service needs independently enforced CPU/memory/process quotas and an explicit capability broker.

Catalog metadata can be wrong or stale. Account availability does not establish model quality, schema compliance or endpoint compatibility. Provider response identity/usage cannot be independently attested by this client. OpenRouter pricing may omit upstream-specific charges. A loopback inference process can itself contact a remote service despite its name; no process-level network isolation is claimed.

Conversation history/favorites/task assignments/control state remain tab-only; no durable model preference store was added. Cross-tab/API Forget synchronization is not newly implemented. Provider copies and user-exported transcripts cannot be erased by local Forget. The inherited Kimi continuation restriction remains until full reasoning-state replay has a separate approved disclosure contract. There is no automatic agent execution, quality-based routing, MCP tool access or arbitrary artifact DOM.

No live API credential was available in this environment. All automated model streams/catalogs used synthetic doubles. Live generation reliability, cost and latency remain unmeasured.


## Consolidation review response — artifact listener cleanup

Independent reviewer `/root/consolidation_review` reproduced a P2 resource-retention defect at source `5705cba`: manual termination or replacement removed the sandbox iframe but retained its window message listener and captured code/frame/token until page unload. Builder reproduced the exact reviewer test (one failure, listener count 1 instead of 0). No sandbox escape was demonstrated.

The repair makes `stopWorker` own frame, timer and listener cleanup for every exit path. The regression instruments message listeners and verifies replacement retains exactly one active listener, then manual stop, execution deadline, valid completion, invalid output and pagehide each leave none. No sandbox permission, network policy, source authority or execution capability is expanded. Independent verification is recorded in the new reviewer-owned consolidation evidence, separate from this builder response.
