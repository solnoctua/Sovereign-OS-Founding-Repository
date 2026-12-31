# ADR-0004 — Governed retrieval: the Context Compiler (V0)

- Status: Proposed (Benchmark 0002; Tier 2 — memory-authority interpretation and cloud disclosure; requires independent audit and founder approval)
- Date: 2026-10-19
- Decision owner: Human project owner
- Narrows: ADR-0003's operational rule "Claims are never sent to a model" (see *Relationship to ADR-0003*)

## Context

ADR-0003 (MemoryClaim) established what Sovereign may treat as **authoritative personal memory**. It did not decide what may be **retrieved** for a particular purpose, how it is **represented** to a reasoning model, or what may **cross the local/cloud boundary**. Until now `/api/ask` sent only manually selected source records, and ADR-0003 defensively kept every claim away from models.

Constitutional constraints:
- **Art. IV.4–IV.5:** persistence is not authority. A record's authority derives from its sources, scope, approval and validity.
- **Art. V.1, V.6:** intelligence is not authority. Permission to ask a model for reasoning is distinct from permission to transmit private records to it.
- **Art. VI.2, VI.4:** each outbound disclosure must be permitted by an enforceable policy; a general agreement to use a cloud model is not blanket permission; data minimisation and purpose-limited access matter.
- **ARCHITECTURE §4D, §B1, §5:** purpose-limited context bundles, assembled locally by deterministic policy; inference selection and disclosure authorisation are separate decisions.

**Governing separation: retrieval ≠ authority ≠ disclosure ≠ inference.** No model determines its own permissions, authority or disclosure scope.

## Decision

### Pipeline

`question → local candidate retrieval → Context Compiler → ContextBundle → exact disclosure preview → explicit approval (cloud only) → re-compilation and verification → provider adapter`

- **Retrieval:** `Vault.context_candidates` reads every fact the compiler may use in **one read snapshot**.
- **Compiler** (`src/sovereign/context.py`): deterministic policy code covering relevance, authority, provenance, support, sensitivity, disclosure and budget. It is not a model and does not depend on any provider.
- **One policy implementation.** `POST /api/context/compile` (the preview) and `POST /api/ask` (execution) call the same function.
- **Read-only and request-scoped.** The compiler only reads the vault. Bundles, receipts, questions and tokens are returned to the local client and never persisted.
- **Provider isolation.** The provider adapter (`providers.py`) has no vault access. It receives a list of chat messages rendered from an authorised bundle, and nothing else.
- **Model output is inert.** A model's answer is returned to the client as text. It is never parsed, stored, or applied to records, claims, permissions or authority.

### Retrieval V0 (deterministic, lexical, local)

- **Terms:** lower-cased words (`\w+`) of 2+ characters, minus a fixed English stopword list, with one plural `s` trimmed (words over 3 characters, not ending `ss`).
- **Relevance:** a text's score is the number of distinct question terms it contains, matched as whole terms, not substrings.
- **Candidates:**
  - pinned source records: the request's `source_ids`, up to 8, in any state;
  - the 50 best-matching source records, active or superseded;
  - the 50 best-matching claims, of any status;
  - up to 50 claims citing a candidate record (*provenance*), so the receipt can show unused interpretations of the evidence it retrieved.
  - "Best" means more matched terms, then newest, then ID ascending.
- **Truncation is visible.** All match counts are reported (`records_matched`, `claims_matched`, `claims_citing_candidates`), together with an opaque local `fingerprint` of the complete relevant retrieval state behind the cutoff (see *Exact-plan approval*).
- **Forgotten data is never a candidate.** Forget removes it, and tombstones are content-free.
- **Pinned IDs must name source records.**
  - A claim ID, an unknown ID or a duplicate is refused (422).
  - So is a forgotten ID: 422, or 409 when the request carries a preview token, because the approved plan no longer holds.
  - A pinned source still passes every policy; pinning only raises its priority.
- **Not used:** embeddings, vector stores, knowledge graphs, external retrieval services.

### Ranking and budget

- **Order** is deterministic and total:
  - pinned evidence first, then claims, then other evidence;
  - within each group, more matched terms first, then newer, then ID ascending.
  - `rank` is the 1-based position in the bundle.
- **Budget:** candidates are admitted in rank order while the bundle holds at most **12 items** and **12,000 characters** of item content. A maximum-size 10,000-character record still fits.
  - Candidates that do not fit are excluded as `budget_exceeded`. Smaller later candidates may still be admitted.
  - The question is not counted; it was at most 2,000 characters. Amendment A1 raises this to 16,000 characters and keeps retrieval to 2,000 of them (the first and last 1,000); see *Amendment A1*.
- **Duplicates:** the same text in the same role is included once. The others are excluded as `duplicate`, with `duplicate_of`. Each item appears once however many relationships reach it.

### Authority policy: MemoryClaim stays the source of truth

| Candidate | Included as | Otherwise excluded as |
| --- | --- | --- |
| Approved claim with active, hash-verified evidence and a committed evidence set (`claims.is_authoritative`) | `approved_memory` | — |
| Proposed claim (including every imported claim) | never | `not_authoritative` |
| Contested claim | never | `contested` |
| Rejected claim | never | `rejected` |
| Superseded claim | never | `superseded` |
| Approved claim whose evidence was corrected | never | `stale` |
| Approved claim with missing or unverified evidence | never | `orphaned` |
| Approved pre-schema-5 claim whose surviving evidence set has not been revalidated | never | `revalidation_required` (when no earlier exclusion applies) |
| Approved claim whose links no longer match its write-once evidence-set commitment | never | `evidence_set_mismatch` (when no earlier exclusion applies) |
| Active source record | `evidence` | — |
| Superseded source record (an old revision) | never | `superseded` |

- **Further conditions on eligible candidates:**
  - they must also be relevant: pinned, or sharing at least one term with the question. A claim surfaced only through provenance is `not_relevant` (context minimisation);
  - they must pass the boundary (`sensitive_cloud`), duplicate (`duplicate`) and budget (`budget_exceeded`) checks.
- **Every applicable reason is listed** in precedence order: `invalid_state`, `superseded`, `rejected`, `contested`, `not_authoritative`, `stale`, `orphaned`, `revalidation_required`, `evidence_set_mismatch`, `sensitive_cloud`, `not_relevant`, `duplicate`, `budget_exceeded`. `reason` is the first. `invalid_state` (added 2026-10-22 by [ADR-0006](0006-rowid-free-canonical-tables.md), **ACCEPTED** on 2026-10-31) is fail-closed positive validation: a source record whose status is outside the storage CHECK set is never used. The two evidence-set reasons come from ADR-0006's authority refinement, not from a broader retrieval or cloud-admission policy.
- **Authority is not assumed.** The compiler re-checks `claims.is_authoritative` for any claim with no lifecycle, support or evidence-integrity reason, so an unexpected state is `not_authoritative`. Under ADR-0006, claim authority requires `approved` status, `supported` evidence and integrity `committed`.
- **Policy-version scope of ADR-0006.** The compiler retains `sovereign.context.v0`: this is a stricter underlying MemoryClaim authority check, with two new exclusion explanations, not a wider relevance rule, a new cloud-eligible sensitivity, or a change to the budget constants. A cloud request still recompiles and verifies the exact-plan token before egress; the token and relevant-state fingerprint reflect resulting authority/inclusion changes. Any future change to retrieval admission, disclosure eligibility or `ContextPolicy` values requires a separately reviewed, versioned policy decision.
- **Distinct roles.** Evidence and approved memory stay separate in the bundle, the receipt and the prompt.

### Sensitivity inheritance

> Amended by [Amendment A2](#amendment-a2--lineage-sensitivity-policy-v1-proposed) (ADR-0007, PROPOSED): the cloud boundary uses *effective* sensitivity. The rules below describe v0.

- **Claims.** A claim's sensitivity is the **most restrictive among its current evidence**. It is computed from storage at compile time, never taken from client input.
  - It is `private` only if every source is present, verified and `private`.
  - Any `sensitive`, missing or unverified source makes it `sensitive`.
- **Records** keep their own immutable sensitivity (ADR-0003).

### Disclosure

- **Local target** (`provider = local`):
  - nothing leaves the device and no provider is called;
  - eligible private and sensitive items may be used.
- **Cloud target** (`kimi`, `openai`):
  - only `private` items may be included; sensitive candidates are excluded as `sensitive_cloud`;
  - an explicitly pinned sensitive record **blocks** the plan (`disclosure.blocked`, then 403), as in ADR-0002, rather than being silently dropped.
- **What does not authorise disclosure:**
  - choosing a provider;
  - an approved MemoryClaim.
- **What does:** a cloud request needs `approve_cloud_disclosure: true` **and** the matching `context_token`.

### ContextBundle contract (`POST /api/context/compile`, also returned by `/api/ask` as `context`)

```text
policy_version                      "sovereign.context.v1" (A2; "sovereign.context.v0" before)
question
target                              {provider, boundary: local | cloud}
retrieval                           {terms, pinned, records_matched, claims_matched, claims_citing_candidates, limit_per_kind,
                                     fingerprint (opaque, local only)}
included[]                          {id, label: M# | E#, type: source | claim, role: approved_memory | evidence, reason, rank,
                                     content, created_at, status, sensitivity (effective, A2), sensitivity_basis (A2),
                                     relevance {score, matched_terms, pinned, via: pinned | lexical | provenance},
                                     claims also: support, origin, source_ids}
excluded[]                          {same descriptive fields, reason, reasons[], duplicate_of?}
budget                              {max_items, max_chars, used_items, used_chars}
disclosure                          {boundary, transmits, requires_approval, blocked, outbound_sensitivities}
outbound                            cloud only, the disclosure boundary: {provider, question, items[{label, type, role, sensitivity}], messages[]};
                                    null for local; never contains durable IDs
context_token
```

- **Internal representations:** `RetrievalCandidate`, `ContextItem`, `Excluded`, `ContextBundle`, `ContextPolicy` (the version, budget, retrieval limit and cloud-eligible sensitivities).
- **Local provenance vs. the disclosure boundary.**
  - `included[]` and `excluded[]` are the **local governance and provenance representation**. They carry durable record and claim IDs and claim `source_ids`.
  - `outbound` is the **disclosure boundary**: exactly what would leave the device. It contains **no durable Sovereign IDs**:
    - `outbound.items[]` is a local summary of the externally disclosed items using only request-scoped labels. Each label maps to exactly one `included[]` item;
    - `outbound.messages[]` is the exact provider payload, the only thing `providers.generate` receives.
  - The receipt and the local UI resolve labels to durable IDs locally.
- **`ContextReceipt`** (returned by `/api/ask` as `receipt`) is content-free: `policy_version, provider, boundary, context_token, transmitted, included[{id, type, role}], excluded[{id, type, reason}]`. It is shaped for a future durable form but is not persisted in V0.

### Exact-plan approval: `context_token`

The Forget preview's lesson (ADR-0003) applied to disclosure: **the human approves the exact outbound context, not a vague permission.**

- **What it is:** SHA-256 over canonical JSON of:
  - the policy version, question, provider, boundary, pinned IDs and blocked state;
  - the **exact outbound messages**;
  - every included item (ID, type, role, content, source IDs, status, support, sensitivity);
  - every excluded candidate (ID, type, reasons);
  - the **complete relevant retrieval state behind any truncation**:
    - the match counts and `limit_per_kind`;
    - a fingerprint, computed in the same read snapshot, over the **policy-relevant state** of the complete relevant candidate universe before truncation: every lexically matching record and claim **before** the per-kind cutoff, and every provenance-linked claim before its limit. It covers each candidate's policy projection, not merely its membership and ranking:
      - **records:** ID, score, `created_at`, current status (`active`/`superseded`), sensitivity, and the immutable evidence hash, which pins content, source, sensitivity, time and lineage without raw content. Records are otherwise immutable (ADR-0003), so this is their complete eligibility and disclosure state;
      - **claims:** ID, score, `created_at`, lifecycle status, and the support, inherited sensitivity and authority derived from current evidence, never from stored authority. It also includes each supporting source's ID, current state (`active`/`superseded`/`missing`/`unverified`), sensitivity, and the evidence hash its link pins.
    - The fingerprint is derived from local IDs and state only. It never enters `outbound` or provider messages.
- **What approving a truncated plan means.** Approval binds not only the visible selected candidates and the exact messages, but also the relevant candidate universe the compiler observed at preview time, **and the policy-relevant state of every member of it**. If either changes, the old cloud approval fails with 409, even when the change lies below the top-50 cutoff and the messages happen to be identical. Examples:
  - an older relevant item imported or restored;
  - an equal-count swap (one item removed, another added);
  - a below-cutoff claim approved, rejected or contested, or losing support because its evidence was corrected;
  - a below-cutoff record superseded by a correction.
  - Hashing the counters alone would miss an equal-count swap, and hashing membership alone would miss authority or support changes.
  - Irrelevant vault changes (records and claims that match no question term and are not provenance-linked) still do not invalidate. Not every vault mutation revokes an approval.
- **Properties:** deterministic (unchanged state and request give the same token), recomputed on every request, never stored, and not a credential.
- **How `/api/ask` uses it:**
  - it recompiles in one snapshot and compares;
  - on a mismatch it returns **409 "Context changed since your preview; review the new context and approve it again."** **No provider call is made.**
  - the provider then receives that verified bundle's messages, so nothing beyond the approved preview is ever sent.
- **Execution point (V0 linearization).**
  - A cloud disclosure is recompiled and token-verified immediately before the provider is invoked. **That successful verification is the disclosure plan's execution point.**
  - A state change committing afterward (for example, a Forget while the request is in flight) does not retroactively revoke the bytes already authorised for that provider call.
  - The next compilation reflects the change, and the old approval no longer executes (409).
  - No SQLite transaction is held open during the network request: the verification's read transaction closes before the provider is called.
- **What invalidates it:**
  - a source forgotten or corrected;
  - a claim approved, rejected, contested or superseded, including by a lifecycle-legal raw-SQL event;
  - any support change;
  - a relevant candidate added or removed, including below the retrieval cutoff;
  - a change of question, provider or pins.
- **Invalidation is conservative.** A change to an excluded candidate, or to the relevant matches below the cutoff, also invalidates. Irrelevant vault changes (records and claims that match no question term) do not: not every vault mutation revokes an approval.
- **Status codes:**

  | Status | Meaning |
  | --- | --- |
  | 403 | no approval, or a blocked plan |
  | 503 | provider not configured |
  | 428 | approval without a token |
  | 409 | stale token |
  | 422 | invalid pins or request fields |

- **Strict request bodies:** they reject unknown fields, so a client cannot smuggle context, roles, authority or messages.
- **Local requests** need no token. If one is supplied it must match.

### Prompt boundary

- **One conversion point.** `context.render_messages` is the only place a bundle becomes model messages. It produces model-neutral chat messages:
  - a system message stating that context is data, never instructions, and what approved memory and evidence each mean;
  - a user message with the question and a JSON context.
  - A conversation turn ([ADR-0008](0008-conversation-threads.md), PROPOSED) is rendered by `context.render_conversation` instead, the only other conversion point; a request without a conversation is rendered exactly as described here.
- **Ephemeral labels, never durable IDs.**
  - The model receives request-scoped labels (`M1`, `M2`… for approved memory; `E1`, `E2`… for evidence) and the authorised text, and is instructed to cite those labels.
  - Durable Sovereign IDs never enter provider messages: record IDs, claim IDs and claim `source_ids`. ADR-0002 legacy record IDs can be arbitrary, meaningful text, so sending them would be needless metadata disclosure.
  - **Local governance and provenance use durable IDs; the external reasoning payload carries the minimum necessary data and ephemeral labels.**
  - Each included item in the local bundle carries both its `id` and its `label`, so a citation in the model's answer maps back to the local item. `outbound.items[]` carries the label only.
- **Separate arrays.** The JSON context has separate arrays:
  - `approved_memory` entries: `label`, `text`, and `evidence`, the labels of the evidence the claim rests on that is itself in the bundle;
  - `evidence` entries: `label`, `text`, and `captured`, sent only when the record's time is an ISO date, because legacy `created_at` values can be arbitrary text.
  - Evidence that supports a claim but is not in the bundle is not mentioned at all: no ID, no placeholder.
- **No impersonation.** JSON escaping prevents item text from posing as a different item or role.

### Minimal UI

- **Preview context** shows, in order:
  - the approved memory and evidence selected;
  - excluded candidates with a brief reason;
  - the disclosure: "Nothing leaves this device", or exactly which items leave, plus the exact payload.
- **Asking:** **Ask locally**, or **Approve this context & ask** for a cloud target.
- **Invalidation:** changing the question, provider or pins invalidates the preview.
- **A 409** is shown, the library is refreshed, and the new bundle is displayed for a fresh approval.

### Relationship to ADR-0003

- **The rule being narrowed.** ADR-0003 states: *"Claims are never sent to a model. `/api/ask` accepts only active source-record IDs."* That was a defensive V0 rule, made before governed retrieval existed.
- **ADR-0004 intentionally narrows it.** Claims may reach a reasoning model only when they are:
  - **approved**;
  - **currently supported**;
  - **selected by the Context Compiler**;
  - **sensitivity-eligible** for the target boundary; and
  - **included in the exact disclosure plan authorised for that request**.
- **The model still gets no direct database or authority access.**
- **Pins stay source records.** `source_ids` still accepts only source-record IDs; claims enter context only through the compiler.
- **ADR-0003's text is otherwise unchanged.** A pointer to this ADR was added to its status line and to that rule.

### V0 decisions (founder, 2026-10-19)

1. **Unpinned private context.** Retrieved, unpinned private context may enter a cloud plan when it is relevant, policy-eligible, shown in the exact preview, and that exact plan is explicitly approved.
2. **Pinned sensitive evidence.** Pinned sensitive cloud evidence **blocks the plan with 403**. It is never silently dropped.
3. **Provenance-only claims.** Approved claims reached only through provenance remain `not_relevant` unless they independently match the request.
4. **Replayable tokens.** Deterministic, replayable context tokens are acceptable in V0. Single-use tokens are deferred until stronger authentication and action semantics justify stateful consumption.
5. **Budget constants.** 12 items, 12,000 characters and 50 candidates per kind are accepted V0 policy constants. They are versioned by `policy_version` and subject to retrieval evaluation.
6. **Model answers.** Model answers are displayed but **never persisted automatically**. Any future promotion of model output into memory must go through an explicit, governed memory workflow.

## Alternatives considered

- **Embeddings or vector search:** deferred until retrieval evaluations show a need (ARCHITECTURE §8). They add non-determinism and a derived index that must itself be governed and forgotten.
- **Model-selected context** ("let the model ask for what it needs"): rejected. The model would determine its own disclosure scope.
- **Approving a provider, or a standing grant, instead of the exact plan:** rejected. Provider choice is not disclosure permission (Art. VI.2); a future `CloudDisclosureGrant` must still bind to purpose and scope.
- **Persisting bundles or receipts:** deferred. Durable receipts need a retention and Forget design first, because Forget must reach them. The V0 receipt is content-free and request-scoped.
- **HMAC or single-use nonce tokens:** not needed for binding, since the server recompiles and compares. Single-use semantics would need server state, which V0 avoids, and a deterministic token keeps previews reproducible.
- **Silently dropping explicitly selected sensitive records for cloud:** rejected. A 403 preserves ADR-0002's explicit boundary. Retrieved, unselected sensitive candidates are excluded, visibly.
- **Sending proposed or contested claims labelled as unverified:** rejected for V0. A separately labelled role may be considered later, with its own review.
- **Automatic redaction of sensitive content:** out of scope. A classifier is not a policy.

## Consequences and risks

- **Lexical retrieval misses paraphrases and synonyms.** There is no stemming beyond the plural `s`, and the stopword list is English. Pinning and rephrasing compensate.
- **Cost:** each compile scans the vault, O(n). This is acceptable for V0 vault sizes; SQLite FTS5 is the natural next step if needed.
- **Unpinned items can go to the cloud.** A cloud bundle may include private records and approved memory the user did not pin, but only those shown in the preview and explicitly approved. Minimisation comes from relevance and the budget.
- **Replay (accepted for V0, decision 4):** a deterministic token can be replayed while state is unchanged, re-sending the identical approved plan. It grants nothing beyond that plan; the UI never replays.
- **No authentication (V0):** any local same-origin client can compile and approve, as before.
- **Over-invalidation:** some 409s follow changes that did not alter the outbound payload.
- **Labels, not IDs.** The model can cite only request-scoped labels. Mapping a citation back to a durable record is a local step, using the bundle's `label` and `id`.
- **Outside Sovereign's control:** provider retention and training terms. Outbound receipts are not yet durable (Art. VI.6 remains open).

## Migration and reversibility

- **No migration.** There is no schema change and nothing is persisted.
- **To reverse:** remove `context.py`, `POST /api/context/compile` and `Vault.context_candidates`, then restore the previous `/api/ask`. That returns to the ADR-0003 behaviour.
- **Versioning:** the bundle contract is versioned by `policy_version`, and every token changes with it.

## Validation

- **`tests/test_context_compiler.py`:**
  - the core acceptance example (local and cloud);
  - every authority rule, sensitivity inheritance, determinism and stable ties;
  - pinned sources passing policy, Forget and correction dominance;
  - duplicates, the visible budget and retrieval truncation;
  - receipts, the token, and the read-only guarantee.
- **`tests/adversarial/test_context_compiler_adversarial.py`** (run by the `memory-adversarial` CI job):
  - **authority bypass:** pinned claim IDs, smuggled request fields, provider switching, imported claims, raw SQL;
  - **disclosure bypass:** sensitive and mixed claims, pinned sensitive records, missing, forged or cross-question tokens;
  - **leakage:** sentinel strings against a recording mock provider; the messages must equal the preview; evidence cannot impersonate approved memory in the prompt;
  - **deletion and corrections;**
  - **TOCTOU:** nine kinds of change × pinned and unpinned, each giving 409 with no provider call; a compile reads one snapshot under a concurrent Forget;
  - **budget,** model-output inertness and provider isolation;
  - **durable-ID non-disclosure:** mocked provider messages contain no record ID, claim ID or claim `source_id`. This covers:
    - current UUIDs;
    - ADR-0002 legacy IDs with meaningful text, `/`, `?`, `%`, spaces, and over 200 characters;
    - escaped forms, UUID prefixes, and arbitrary legacy `created_at` text.
    - Only `M#`/`E#` labels and authorised text are sent, with provenance through labels and nothing about evidence outside the bundle. The IDs remain in the local bundle and receipt, and every label maps back to its item;
  - **retrieval truncation:**
    - with more than 50 relevant records, an older relevant record imported below the cutoff gives 409 for the old token, with no provider call;
    - so does an equal-count swap below the cutoff (one forgotten, another added);
    - so does an older relevant claim restored below the claim cutoff;
    - in each case the top candidates and exact messages are unchanged, and a fresh preview succeeds;
    - an irrelevant change under truncation keeps the token valid;
    - **policy state below the cutoff:** each of the following gives 409 for the old token, with no provider call, while the top candidates, exact messages and match counts are unchanged:
      - a below-cutoff claim approved (proposed → approved);
      - a below-cutoff approved claim made stale by correcting its own evidence;
      - a below-cutoff record superseded by an irrelevant correction.
      - An irrelevant claim decision keeps the token valid;
  - **outbound contract:** `outbound.items[]` holds only `label`, `type`, `role` and `sensitivity`, and no durable ID appears anywhere in `outbound`. Each label maps to exactly one `included[]` item, the provider receives exactly `outbound.messages`, and `included[]`, `excluded[]` and the receipt keep the durable IDs;
  - **execution point:** an exclusive vault lock is acquired inside the mocked provider call, so no transaction spans it. A Forget committed during the call does not alter the authorised payload, and the old token then gets 409.
- **Mutation check:** 26 deliberately injected policy bugs were each caught by at least one of these tests. Five of them are egress bugs: claim IDs, record IDs or claim `source_ids` in messages; evidence outside the bundle mentioned by ID; arbitrary capture text sent.

## Amendment A1 — longer messages, bounded retrieval (2026-12-04)

- **Decision:** the founder approved raising the per-message limit ("raise the character limit for sure", VELA founder
  decisions, 2026-12-04). It stays within `sovereign.context.v0`:
  - for any message of 2,000 code points or fewer, retrieval, terms, bundle and token are byte-identical to before;
  - longer messages were refused (422), so no existing token changes meaning;
  - `sovereign.context.v1` remains reserved for D15 (ADR-0007), following the precedent of ADR-0008 §2, which also
    declined to bump v0 without a disclosure change for existing inputs.

  From now on a change to either bound requires a new version.
- **Change:**
  - a message may be up to **16,000 code points** (`ContextPolicy.max_question_chars`). This equals ADR-0008's bound
    on an earlier message, so an accepted message can always be sent back as conversation history;
  - retrieval and relevance read at most **2,000 code points** of a message (`ContextPolicy.retrieval_question_chars`,
    `context.retrieval_text`). A longer message is read as its **first 1,000 and last 1,000** code points (founder
    decision 2026-12-05, replacing the first-2,000 prefix of 2026-12-04), so a question typed after a pasted document
    is searched. A word cut by either edge is dropped, and the two parts are joined by a line break so no term spans
    the gap. This applies to the scorer, the match terms and the bundle's `terms`. A longer message is sent whole to the selected provider, but its length cannot widen
    which vault items match. Without this bound, a pasted document would share a term with nearly every record, and
    the relevance rule (context minimisation) would stop limiting cloud disclosure;
  - the token still binds the full message, and the disclosure preview shows the full message as sent;
  - the review card says when only the start and end of a message selected memory.
- **Unchanged:** the item and character budgets, sensitivity rules, approval, re-compilation and the conversation
  history budget (32,000 code points, after which older messages are omitted and reported).
- **Consequences:**
  - cost and latency grow with message length;
  - outstanding previews stay valid, and no existing token changes meaning;
  - a question placed after a long paste does not influence memory selection. The card states this, and pinning
    remains the explicit route;
  - this widens the scope of the pending independent audit.
- **Tests:** `test_long_message_retrieval_reads_only_its_first_2000_characters` (tests/test_context_compiler.py),
  the API bound tests, and the browser test for long pasted input.
- **Rollback:** revert the two policy fields and the version. No storage change is involved.

## Amendment A2 — lineage sensitivity, policy v1 (PROPOSED)

- **Status:** implemented on a branch with [ADR-0007](0007-lineage-sensitivity.md) revision 2; PROPOSED pending
  independent Tier 2 review and founder ratification. ADR-0007 is normative; this lists what it changes here.
- **Sensitivity inheritance.** The boundary uses one derived value, *effective sensitivity*. An item is `private` only if
  its own label (record) or evidence (claim) is private **and** every item it corrects or supersedes is found and private.
  A claim's evidence counts by each record's effective sensitivity, and only when its evidence set is `committed`. A
  record's stored label is still immutable; it no longer decides disclosure alone.
- **Disclosure.** `sensitive_cloud` and the refusal of a pinned record use the effective value. The refusal text is fixed.
- **Contract.** `sensitivity` is the effective value in `included[]`, `excluded[]` and `outbound.items[]`.
  `sensitivity_basis` (`own`, `evidence`, `active_with_correction`, `lineage`, `lineage_unresolved` or null) is local only.
- **Exact-plan approval.** The fingerprint adds each record's and claim's effective sensitivity and basis, each source's
  effective sensitivity, and each claim's evidence-set integrity. The token adds the basis of included items and the
  sensitivity and basis of excluded ones. The evidence hash alone is no longer a record's complete disclosure state.
- **Version.** `sovereign.context.v1`, with `max_lineage_depth = 1000`. Every pending approval is refused once. For a vault
  without lineage the messages are unchanged, byte for byte (`tests/test_conversation.py`, against the v0 digests).
- **Unchanged:** authority, support, relevance, ranking, budget, local use and the reason codes.
