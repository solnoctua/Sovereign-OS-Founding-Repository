# Unified Sovereign visual workspace

Implementation candidate; Security Gate NOT PASSED. Synthetic or deliberately approved non-sensitive data only. The user authorized isolated UI consolidation and synthetic mock testing, not live provider spending, primary-app replacement or merge to the canonical branch.

## Integration contract with the operational workstream

Coordinated on 2026-12-01. Operational executable baseline is `d59c1c87a1f9de20cdf11f66b7a31a7ec878134f`. Reconciliation candidate is `2cf2dc1d7d43ce1f424a6d784a55675a536da3d7`, branch `codex/repository-reconciliation-20261201`; it includes Builder repair `f58e270` and vendored texmath normalization `62c2c81`. Main confirms no changed provider/message/persistence API. Shared canonical documentation remains owned by that workstream.

| Interface | Existing owner and consumption |
| --- | --- |
| Conversation history | Existing `app.js` turn list and `historyBefore` → role/content/provider messages; no second store. UI JSON remains fenced content. Completed real replies travel through the same history clipping and disclosure rules. Fixtures, failed and partial replies do not. |
| Context and source references | Core Context Compiler hydrates and approves exact request. UI keeps source chips and source-qualified Forget dependencies. Visual markdown receives the same citation resolver. No direct vault reads from the renderer. |
| Models and configuration | Existing `providers.py` adapters and shared `sovereign.models.v1` registry. Configuration/visual instructions bind into the core profile and token. The selector changes an explicit target; there is no hidden routing or replacement. |
| Response stream | Existing start/delta/done/error envelope. Render completed UI fences inside deltas and the final content. Requested identity, reported identity, configuration and usage remain on the owning response. |
| User interaction | Bounded local calculations and transient controls. No automatic state feedback, memory write or tool call. Expanded visuals stay inside the message tree and inherit its deletion lifecycle. |
| Persistence and artifacts | No durable contract exists yet. Future T3/A2 storage must own turn IDs, provenance, artifact versions, source dependency/deletion, export/restore and retention. This UI creates no tables, persistence endpoint or localStorage. |

Shared conflict paths identified by main's read-only merge preflight: ADR-0010, ADR-0011, app.js, style.css, browser test_chat_ui.py and test_operational_ui.py. Preserve core stream refusal, late-start Forget and retry-source reset fixes from d59; retain f58 Builder exact-blob/lesson repair. Preserve main's canonical documentation and vendor manifest. Do not reapply adapted d59 blindly: UI already carries it as `3ede178`.

Proposed sequence: finish owned UI increment; join the exact stable reconciliation commit only in the isolated feature candidate; inspect shared conflict resolutions; run backend/adversarial/browser/native suites; freeze source commit; obtain independent Tier 2 review of the combined source; fix/retest/review any findings; request founder authorization for canonical integration and 8765 deployment. No push, merge to protected main or primary service replacement is implied by the local join. A newer core increment requires another exact-commit reconciliation before promotion.

## User experience and evidence boundaries

Open `/` on the isolated 8766 candidate. Ordinary questions use the same composer, context review and selected model as any text response. The visual protocol is available by default, but the model decides when it helps. Plain prose remains valid. Example conversations open five synthetic fixtures inside the conversation workspace; "Use this question" fills the composer for a real request without sending it. Fixtures themselves are excluded from model history. Follow-up questions about a fixture must supply the needed assumptions explicitly or use its starter question.

| Kind | What is implemented / what it proves |
| --- | --- |
| Hardcoded fixture | Five shared synthetic JSON examples. Demonstrates rendering and interaction, not model generation. |
| Model-generated UI | Unrestricted user question → canonical compile → exact approval → provider stream → validated fences. Mock tests derive a function from the submitted question for each direct provider. Real provider semantic reliability has not been measured. |
| Computational visualization | Native finite expression evaluation, sampled functions, OLS and distributions run in the browser. Unit tests recover known coefficients. User/model inputs and assumptions are not independently verified evidence. |
| Interactive state | Sliders, numeric inputs and selectors recalculate locally and survive message redraw/navigation within the owning tab. Changes are excluded from history/export and cleared when their owning turn is removed. Reload clears all transient state. |
| Executable artifact | Existing opt-in `/playground` developer prototype, opaque iframe plus worker, no network/DOM/storage authority, deadline and validated output. No hard memory quota or arbitrary DOM apps. Not automatically available to model output. |

No live model requests were made for consolidation. Live evaluation requires an explicitly authorized provider/data/cost budget. Credentials or successful operational connectivity do not authorize spending or establish visual quality.

## Security and rollback

No storage schema, Context Compiler policy, egress adapter or memory authority changes. Automatic availability of visual instructions still requires exact per-request approval. Untrusted generated JSON validates before native rendering. The renderer has no HTML/URL/action sinks. Interactive state is scoped to an existing turn via WeakMap and never replayed. Invalid content remains inert; source chips retain canonical provenance. Theme is tab-local. Remove the consolidation commit to recover the earlier UI; no data migration is needed.

## Local join resolution

The local feature branch joins the exact frozen reconciliation commit `2cf2dc1` after UI increment `d927aca`. Conflicts in ADR-0010/0011 take the core reconciliation appendices unchanged. App conflicts retain the UI's superset of the d59 fixes: retry clears source dependencies and visual state plus reported identity; stream completion retains configuration/reported identity; exact request JSON remains inspectable including visual instructions. Style retains the shared theme and request-profile styles. Browser conflicts retain request-abort assertions, the mixed renderer selectors and isolated server URLs. `providers.py` has no net change from the pre-join UI source. Core Builder runtime/ledger fixes, vendor bytes/manifest and canonical docs are imported intact. No canonical merge or service replacement is performed.


## Outstanding operational dependency after the UI freeze

Main reports core draft PR #29 at `8cf749a13f978c0a8653a0db4bbbf9131a77deec` with a Linux CI failure in managed launcher process identity (`test_real_process_lifecycle_and_readiness_identity`). It is investigating a narrow `scripts/sovereign-dev.py` / `tests/test_local_launch.py` repair. This candidate retains the agreed executable baseline `2cf2dc1`; no speculative fix or CI skip was added here. The isolated macOS foreground preview works, but a canonical promotion must reconcile the exact forthcoming core fix, rerun the combined relevant checks and review the join before founder deployment authorization. Core commits after `2cf2dc1` so far contain publication-exception and review metadata only. Publication permission does not authorize final merge or 8765 replacement.
