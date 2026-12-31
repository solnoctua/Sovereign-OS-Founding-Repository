# SOVEREIGN — Initial Architecture

**Focused operational milestone (2026-12-02):** see the [implementation and acceptance record](docs/engineering/OPERATIONAL-MILESTONE.md) for the new launcher, identity, browser CI, unreadable-text and retrieval-evaluation changes, and the [security completion register](docs/engineering/SECURITY-COMPLETION-REGISTER.md). New engineering work is distinct from the historical combined-candidate evidence below.

**Historical combined candidate (2026-12-01):** this branch joins completed UI `b8d3ddc` with reconciled core `229fce5`, including the Linux launcher repair and accepted metadata correction. Executable source was tested at `e55d378`: 1,163 tests including 108 browser tests, plus six native checks. Changes from that source through `6334010` were documentation/review only; final independent attestation and CI are recorded in the publication handoff. This remains an unmerged candidate; the running application is unchanged.

**Architecture hypothesis v0.2 · October 18, 2026 · REVIEW BRANCH, NOT RATIFIED · Revisable**

**Constitutional authority:** [`CONSTITUTION.md`](CONSTITUTION.md)  
**Status:** proposed, not an implementation specification or security certification.

**Current implementation and branch reconciliation (2026-12-01):** see [the repository record](docs/engineering/REPOSITORY-RECONCILIATION-2026-12-01.md), [Builder capability matrix](docs/engineering/BUILDER-CAPABILITY-MATRIX.md), [Builder history](docs/engineering/BUILDER-HISTORY.md) and [separate generative UI integration](docs/engineering/GENERATIVE-UI-INTEGRATION.md). The founding vision below remains intact; dated implementation claims are scoped to their stated commits. Publication, tests, direction approval and architectural ratification are different acts.

## 1. What is being built?

Sovereign is an **AI-native personal computing layer**, initially for one person and their devices. It is *not* a replacement operating-system kernel for macOS/iOS/Linux in V0. It owns a durable personal state and governs how replaceable intelligences, tools, interfaces, and future devices interact with that state. In time it can become the main interface through which the user engages with digital life.

Its underlying purpose is a lifelong personal cognitive companion and platform that strengthens rather than displaces human intelligence and presence.

## 1A. Founding decisions recorded October 16, 2026

1. **Sovereignty:** local-first durable control, with scoped, independently authorized use of remote intelligence. Provider access and data disclosure are distinct decisions; no model receives blanket vault access.
2. **Audience:** one founder's actual lifelong system first. Multi-user product requirements are future hypotheses, not requirements that complicate V0 or override other people's agency.
3. **Cognitive posture:** proactively challenge when useful, but make the intervention visible and easily overridable. Tool-policy denials are independent of coaching and cannot be overridden merely by choosing a conversational mode.
4. **Memory governance:** risk-based, source-linked promotion. Capture, inference, and promotion are distinct; low-risk promotion may be automated within a visible policy, sensitive or identity-shaping claims require human approval.

See [`docs/adr/0001-founding-choices.md`](docs/adr/0001-founding-choices.md). These are human decisions; the amendments implementing them are still proposals.

## 2. Invariants versus implementation choices

| Preserve across architectures | Deliberately replaceable |
| --- | --- |
| User authority, identity and controlled permissions | Cloud or local models; Kimi, OpenAI, or future AGI |
| Portable personal records, sources and history (subject to retention/deletion) | PostgreSQL, SQLite, object stores, sync systems |
| Explicit separation between observations, claims and authorizations | Embeddings, vector search, knowledge graphs, RAG methods |
| Provenance, corrective pathways, inspectable action receipts | Prompts, agents, orchestration frameworks and model routers |
| Versioned contracts, migrations, recovery, tested exits | Desktop, web, iPhone, Pocket or other interfaces |
| Policy enforcement independent from model instructions | Individual software services and hardware vendors |

**Design rule:** a component may be as sophisticated as necessary, but it should have an intelligible contract and a tested path to replacement.

## 3. Conceptual topology

```text
INTERFACES                    Sovereign Pocket | iPhone capture | Desktop | future surfaces
       |                      (interfaces change; personal state persists)
       v
SOVEREIGN KERNEL              Identity & Key Access
  |                            Policy / Capability Gate -----> External tools & agents
  |                            Context Compiler
  |                            Cognitive Governor
  |                            Model Gateway -----------> Kimi | other cloud models | local models
  |                            Evaluation / Observability
       |
       v
PERSONAL STATE                Source Events + Attachments
                               Derived Memory / Claims / Knowledge
                               Projects / Goals / Skills / Preferences / Relationships
                               Authority Grants / Action Receipts / Costs
                               Portable Export / Recovery / Sync
```

The kernel is a **control plane and set of enforceable boundaries**, not necessarily one monolithic process. A user request can use the model and the tools, but a model cannot grant itself capabilities or rewrite approved personal facts merely by generating text.

## 4. The six core architectural domains

### A. Personal state & memory (Sovereign Brain)

Preserve a source record for authorized inputs and transformations; derive useful knowledge without confusing a summary with its evidence. The user may opt out of storing a source or choose limited retention. Different types of state should remain distinguishable:

- **Events / evidence:** user inputs, imported files, messages, observations and execution outcomes, with source, time, consent, and retention policy.
- **Derived memory / claims:** assertions extracted or inferred from evidence, explicitly typed, scoped, time-bounded where appropriate, linked to sources, and revisable. **Stored** does not mean **promoted to authoritative memory**.
- **Working context:** temporary context assembled for a particular task, model, purpose, and disclosure boundary; *not* the canonical memory itself.
- **Life/project models:** explicit goals, workstreams, commitments, skills, interests, relationships, habits and evolving hypotheses about the user. These are useful models, not an authoritative definition of a person.
- **World knowledge:** externally sourced facts and models with citation, date, uncertainty and freshness policies; distinguished from autobiographical memory.
- **Governance records:** approvals, grants, denials, changes, revocations and important action receipts.

Indexing, embedding, semantic search, graphs, condensed profiles, and future memory algorithms are **derived projections**. They should be disposable and rebuildable from the retained evidence where possible. A non-deterministic model output may not be exactly reproducible; its inputs, provenance, model version and outcome can still be traceable.

**Memory authority policy (proposed V0):** Claims use `proposed → active → contested / superseded / deleted`, with possible `rejected` for proposals not accepted. Importing a record can create a proposal without promoting it. A verified user declaration may be given higher evidentiary weight than an inferred preference, but both retain links to the original and the user's current corrections. Do not feed `proposed` or `contested` claims into a model as established personal facts. Every automatic promotion records its policy version, reasons, source IDs, and a reversible decision.

| Promotion class | Examples | Default treatment |
| --- | --- | --- |
| Routine / low impact | User-authorized project titles, factual task descriptions, source-linked notes | Policy-limited automatic promotion *may* be enabled; visible history and undo required |
| Uncertain / conflicting | Contradictory project deadlines, ambiguous personal preferences, inferred intentions | Keep proposed or contested; ask when material to a decision |
| Sensitive / identity-shaping | Health, finances, relationships, intimate information, traits, personal value judgments | No autonomous approval of AI inferences; explicit human confirmation before canonical promotion |
| External action or public claim | Sending a message, publishing a statement, authorizing payment or deletion | Memory status does not itself authorize action; separate capability grant and action approval |

Risk class and approval requirements must depend on **source, inference type, sensitivity, downstream consequence, and user policy**, not a model confidence score alone.

**Deletion design:** Append-only logical event history is a useful audit pattern, **not** a perpetual-retention mandate. Deletion must support physical removal or cryptographic erasure of personal content, lifecycle-aware backup deletion, and appropriate tombstones to prevent sync resurrection. Never claim to erase content already retained by outside providers.

### B. Identity, trust and authorization (Sovereign Kernel)

Separate identity and permission from the reasoning model. A `CapabilityGrant` should, when relevant, name subject/agent, permitted operation, resources, scope, duration, spending ceiling, confirmation policy, and revocation state.

All external tool calls pass an enforcement boundary *outside the LLM*. The model may propose actions; the policy service determines what is permitted; the user approves consequential actions. Retrieval from untrusted webpages, transcripts, emails or files must not itself confer instructions or authority.

A future multi-device / multi-agent system requires authenticated device identity, key rotation/recovery, independent audit records, and possibly cryptographically verifiable receipts. Those are evolution targets, not proof of security at V0.

### B1. Cloud disclosure and local authority

**Control plane local-first:** policy decisions, key access, canonical memory writes, approval records, and outgoing-context assembly occur in the user-controlled environment by default. Remote models may compute over **minimized, preapproved context bundles**; they do not receive general vault credentials, self-authorized tool access, or master keys.

A cloud request requires two independent decisions:

1. **Inference selection** — whether this task may use a named model/provider class, taking into account task quality, cost, latency, availability, and provider conditions.
2. **Data disclosure authorization** — exactly which content and sensitivity classes may leave the private boundary, for which purpose, under what expiry and retention/training guarantees *actually supported* by the provider.

A prompt cannot grant its own exception. Implement a local, deterministic gateway policy independent of the LLM. If authorization is insufficient, ask for explicit permission, use a suitable local mode, or refuse disclosure. A grant controls future exports; it cannot retroactively withdraw data already delivered to a provider. Keep an outbound disclosure receipt containing only the minimum metadata necessary to audit transmission. Avoid logging secret content into observability systems.

**Offline/degraded mode:** basic capture, local storage, search, review, deletion, and policy management should remain usable without cloud inference. The iPhone may queue authenticated, locally protected capture until its chosen vault is reachable. V0 need not offer high-quality offline generative intelligence or continuous Pocket availability. Lost-device revocation, sync conflicts, and recovery must be designed before multi-device sync expands.

### C. Intelligence layer (model gateway)

Models should be interchangeable behind a thin request/response and tool-call adapter. Route by task complexity, privacy classification, latency, cost, and observed reliability. Support remote and local models without granting either implicit access to the complete vault.

The **development assistant subscription** (e.g., Kimi Code) is distinct from the **runtime model API budget** incurred by Sovereign itself. Keep model-use logs and opt-in spending ceilings. Avoid premature multi-model orchestration; one primary model and one independently evaluated alternative are sufficient for early tests.

Candidate contract: `ModelRequest(context_bundle_id, purpose, allowed_tools, privacy_class, budget)` → `ModelResponse(content, model_id, usage, proposed_tool_calls, references, limitations)`.

### D. Context compiler and epistemic governance

For each request, assemble a **purpose-limited context bundle** from relevant, permitted records. Filter by access rights, source type, relevance, staleness, user approvals, contradictions and sensitivity. Label direct evidence separately from inference. Record what material sources were considered and selected when meaningful.

**V0 implementation:** [ADR-0004](docs/adr/0004-governed-retrieval-context-compiler.md) — deterministic lexical retrieval; only approved, currently supported MemoryClaims as `approved_memory` and active records as `evidence`; sensitivity inherited from evidence and from everything an item corrects or supersedes, failing closed ([ADR-0007](docs/adr/0007-lineage-sensitivity.md), PROPOSED, policy v1); a cloud model receives only the exact previewed bundle after approval bound to it.

A model output is **not** automatically trustworthy. Risk-scoped automatic promotion is allowed only for categories expressly authorized in `MemoryPromotionPolicy`; every such decision is logged, linked to evidence, correctable, and undoable. Sensitive, disputed, identity-shaping, or high-impact claims require explicit approval before entering canonical state. If an assistant paraphrases a user declaration, its status and meaning must not exceed the underlying source. In a recall answer, display source-linked observations separately from inferred hypotheses.

### E. Cognitive Governor

Choose an interaction posture in service of agency and attention:

- **Automate:** handle low-value repetition within a defined mandate.
- **Collaborate:** think together; offer evidence, options, and critique.
- **Train:** teach, elicit retrieval and reasoning, and preserve productive struggle.
- **Challenge:** stress-test assumptions or decisions rather than agree reflexively.
- **Silence:** defer, batch or suppress nonessential intervention.

An optional **Raw** mode bypasses pedagogical shaping to give a direct answer when requested. The governor should be user-steerable and accountable, not covertly optimize the user according to a model's private theory of flourishing.

**Challenge policy:** Default is measured, relevant challenge—e.g., when evidence conflicts with a declared objective, an assumption is unsupported, or a decision has material downsides. User controls include `direct answer`, `challenge`, `training`, `silence`, frequency, and dismissal. Repeatedly pushing a dismissed suggestion is a failure. A cognitive-mode override does **not** bypass privacy, tool authorization, legal constraints, or third-party rights. Self-model objectives are explicit, tentative, and editable; do not infer a person's ultimate values from engagement metrics.

### F. Interfaces and embodiment

The intelligence and personal state are continuous while input/output changes by context:

- **Mac/Desktop:** deep research, creation, studying, coding, audits and complicated decisions.
- **iPhone first:** fast voice/text capture, secure recall and notifications before custom hardware exists.
- **Sovereign Pocket, later:** a small, discreet, largely screenless, physical interface for presence-first capture, calls, private audio, minimal gesture/physical controls and haptic cues. Silent composition/review of essential private messages must remain possible via an appropriate private interface (not necessarily a large phone screen).
- **Future research:** Optical Keyhole, Virtual Window, richer local sensing, standalone communications, and advanced physical interfaces; these remain research directions, not architectural dependencies.

Do not design the core around a future Pocket device; validate the experience on existing hardware first.

## 5. Trust boundaries and permitted information flow

| Boundary | Rule | Failure to test |
| --- | --- | --- |
| Capture → state | Source, consent, data class and retention must be recorded or handled explicitly | Audio retained without intent/permission |
| Source → memory | Derivation is identified and correctable; sensitive inferences not silently canonical | A hallucinated belief becomes 'fact' |
| State → cloud model | Separately authorize inference and outbound disclosure; apply context minimization; log egress metadata | Provider gets the whole vault, or implicit disclosure from model choice |
| Model → tool | Proposal only; independent capability check + confirmation when required | Prompt injection causes send/delete/pay |
| Tool → state | Store results, receipts, failures and reversal options | Agent claims success despite failed action |
| Device → sync | Authenticated device and revocable access; conflict/deletion handling | Lost device restores erased information |
| Stable → experimental | Versioned schema / eval gates / rollback | New model rewrites identity or breaks migration |

**No security claims should be made until the boundary has been tested.**

## 6. Minimal data contracts (conceptual)

| Contract | Essential fields | Responsibility |
| --- | --- | --- |
| `SourceEvent` | id, source, actor, occurred_at, captured_at, consent, classification, payload_ref, retention | What was captured; not automatically believed |
| `MemoryClaim` | id, text/structure, kind, source_ids, confidence, valid_time, status, revision, risk_class | What may be inferred or recalled, not necessarily authoritative |
| `MemoryPromotionDecision` | claim_id, before_status, after_status, approver_or_policy, policy_version, rationale, time, undo_ref | Why a claim became authoritative (or did not) |
| `MemoryPromotionPolicy` | version, eligible_types, prohibited_types, risk_thresholds, approval_requirements | Controls automatic promotion with human override |
| `CloudDisclosureGrant` | id, recipient, purpose, permitted_classes, record_scope, expiry, provider_terms, revocation | What information may leave the local control boundary |
| `ContextBundle` | id, purpose, model_target, included_record_ids, exclusions, policy_version | What a model was authorized to see |
| `CapabilityGrant` | id, subject, capability, resource_scope, expiry, budget, approval, revocation | What an agent may attempt |
| `ActionReceipt` | id, actor, intent, grant_id, request, outcome, evidence, timestamp, reversal | What actually happened |
| `CognitivePolicy` | mode, scope, override, feedback | How to help without overriding agency |

These are **conceptual fields, not frozen schemas**. Stable versions and migration paths become mandatory when code is introduced.

## 7. The first complete user journey (V0 golden path)

1. Capture a spoken or written thought on a device you already own.
2. Store its source, provenance, classification and retention intent in a locally controlled vault.
3. Transcribe or transform it, creating a *proposed*, source-linked claim or task.
4. Independently verify whether model selection and disclosure of the chosen context are allowed; use local recall if not, then optionally route through an approved model.
5. Give an evidence-linked answer and clearly separate fact from inference.
6. Correct, supersede or delete the claim; verify it changes future recall.
7. Export, back up, restore and retrieve it *without requiring the original model provider*.
8. Demonstrate a denied unauthorized tool action and inspect a comprehensible receipt.

**Definition of useful first system:** all eight behaviors work end-to-end in a small, local, single-user workflow. Not necessary initially: autonomous swarms, social graph, elaborate RAG, custom Pocket hardware, phone replacement, cryptographic blockchain infrastructure, or an on-device frontier model.

## 8. Candidate implementation (NOT constitutional)

- **Host / boundary:** founder's user-controlled Mac as canonical first vault; separate local capture queue on iPhone when unreachable. No public internet exposure in V0.
- **Language / API:** Python with a thin HTTP service (FastAPI is one candidate).
- **Durable store:** local SQLite for minimum operational burden *or* locally hosted PostgreSQL for stronger multi-service growth. **Decision open**; decide with migration/backup tests, not ideology.
- **Files / audio:** content-addressed files in a user-owned local vault with metadata in the store; never store secrets or recordings in Git.
- **Indexing:** simple structured lookups / full-text search first; add embeddings only after retrieval evaluations demonstrate the need.
- **Models:** Kimi or another provider through one adapter; local model fallback as capability permits.
- **Security:** OS credential store/key management, encryption where appropriate, network access controlled, separate cloud authorization from inference; documented threat model and clear recovery/key-loss rules before exposure to other devices or providers.
- **Testing:** unit/schema/migration tests and scenario-based evals; no test credentials or personal recordings in repo.

## 9. Evolution channels

- **Stable:** trusted daily-driver; only evaluated upgrades, backup compatibility, easy rollback.
- **Next:** candidate upgrades against a scrubbed or permissioned test corpus; measurable quality, cost, latency, usability and safety.
- **Lab:** speculative world models, memory research, new interfaces, agent frameworks, automated self-improvement and hardware experiments—isolated from sensitive stable state unless specifically approved.

An experiment cannot promote itself to Stable or expand its authority. A governance gate must preserve evaluation records and approval.

## 10. Evaluation framework

Before adding sophistication, measure:

- **Memory:** sourced factual recall, false-memory rate, contradiction handling, staleness, corrections, deletion, unauthorized promotion and recovery from rejected claims.
- **Agency:** user override of cognitive challenge works, unauthorized actions still fail, high-impact actions wait for approval, productivity *and* independent competence.
- **Privacy:** no unapproved context disclosure, no provider receives raw vault credentials, scrubbed egress logs, secure recovery, deliberate retention, tested provider exit.
- **Resilience:** offline core behavior, restore time, migration to a second model and second store.
- **Experience:** speed of capture, task completion, interruptions, unnecessary friction, sense of presence.
- **Economics:** task-level model cost, spending thresholds, accuracy per dollar.

Tests should include negative cases: revoked permission, contradictory old/new memories, source injection, cloud outage, device loss, and malicious imported content.

## 11. Decisions intentionally deferred

See [`OPEN-QUESTIONS.md`](OPEN-QUESTIONS.md). No architecture preference becomes an invariant without testing it against the Constitution. Future architecture decision records (ADRs) belong in `docs/adr/`.

---

## 12. Founding implementation — vertical slice, October 18, 2026

This section describes a **replaceable prototype**, not a locked architecture or a claim of ratified governance. For details see [ADR-0002](docs/adr/0002-first-vertical-slice.md) and [Security Gate](docs/SECURITY-GATE.md).

### Loop implemented

`Browser UI → local FastAPI endpoints → SQLite source records and MemoryClaims → Context Compiler (deterministic retrieval, authority, sensitivity, disclosure) → exact context preview → local evidence or approved-exact-plan cloud model adapter → source-linked answer`

The service exposes `/api/memories` (create/list/search), `/api/memories/{id}/correct`, `/api/memories/{id}` (delete), `/api/export`, `/api/import`, `/api/ask`, `/api/status`, `/api/claims` (paged list/propose/approve/reject/contest/supersede/delete), `/api/memories/{id}/forget-preview` (the exact effect of Forget), `/api/context/compile` (the exact ContextBundle a request would use and transmit), `/api/restore` (explicitly confirmed trusted restore) and the browser UI. Prototype records are human-entered **evidence**, not automatically authoritative biographical claims. Source-linked `MemoryClaim`s start `proposed` and change status (`approved`, `rejected`, `contested`, `superseded`) only by explicit, recorded human decisions; their support is derived from current, identity-pinned evidence (records are insert-only and never replaced under the same ID), so corrected sources make them non-authoritative, and forgetting a source forgets the claims derived from it. Ordinary import is untrusted and yields only proposed claims; only an explicitly confirmed trusted restore preserves prior approvals (see [ADR-0003](docs/adr/0003-memory-claim-authority.md)). No model may create an approved claim; no model has a tool-execution capability. All model-bound context is compiled by the Context Compiler ([ADR-0004](docs/adr/0004-governed-retrieval-context-compiler.md)): approved, supported claims as approved memory and active records as evidence; a cloud request sends only the exact previewed bundle, approved per request and bound by a context token. The UI is conversation-first: a conversation turn ([ADR-0008](docs/adr/0008-conversation-threads.md), revision 4 ACCEPTED) adds the active conversation's earlier cloud exchanges to the same request, rendered as conversation text under a separately versioned conversation policy, shown in the exact preview and bound by the token; retrieval reads only the current message, earlier turns' context is never replayed, and conversations are held only in the browser tab, never in the vault.

### Boundaries demonstrated

- Selecting a cloud model is separate from approving the transfer of the exact compiled context (question and items) for that request; any change before sending requires a new review (409).
- No bulk context (a small, visible budget). Sensitive records, claims inheriting sensitivity from their evidence, and corrections or successors of either never leave; explicitly selecting a sensitive record for a cloud request is refused.
- The server, not the UI alone, rejects requests missing an explicit approval.
- Source IDs and original evidence are returned to the interface. Generative model citations are not verified; source evidence can be manually inspected.
- Offline local evidence reads never call a model. API keys are process environment variables.
- SQLite schema export/restore with tombstones supports a first portability smoke test; tombstones from a trusted restore dominate live state, while an untrusted import cannot delete local data. It does **not** guarantee secure removal from backups or forensic images.

### Deliberately unfinished

- Threat-model-reviewed user/device authentication and all-device capture.
- Encryption/key recovery, backup/restore and sensitive-data deletion.
- Automatic claim extraction, risk classes and promotion policy; user goals/intentions, timeline semantics, outcome measurement and cognitive modes.
- Embeddings, sophisticated indexing, trained inference, full agent tool execution and Pocket hardware.

The next milestone is a trusted **memory authority/permissions layer** and real-data security gate, followed by a human-value workflow. The implementation layer may be discarded without changing the Constitution.

## 13. Governed second-brain extension — approved direction (ADR-0005), partially implemented

[ADR-0005](docs/adr/0005-governed-second-brain-architecture.md) defines a future **Level 3–4 knowledge architecture** without replacing the six core domains or changing their authority boundaries. The levels are complementary: **L1** structured files/routing, **L2** linked wiki/backlinks, **L3** semantic/hybrid retrieval, **L4** source-backed typed knowledge/provenance graph, **L5** always-on/scheduled intelligence (deferred). For exact definitions, decision rules, risks and Obsidian constraints see [the detailed guide](docs/second-brain/LEVELS-AND-OBSIDIAN.md).

Canonical records, MemoryClaims with their decision history, correction/Forget and governance remain the durable state. Deterministic wiki/index pages, full-text and vector indexes, the provenance graph and Obsidian notes are **derived, regenerable projections** (an Obsidian export is regenerated from current state; an earlier snapshot is not rebuilt). Model-proposed relationships or summaries are not projections: if kept, they are `proposed` MemoryClaims, and a typed relationship is a MemoryClaim with a structured form rather than a new lifecycle (ADR-0005 §3). Derived in-vault structure (the provenance graph, any future index) may yield only candidate IDs for hydration by the single Context Compiler and cannot grant authority or disclosure; rendered projections such as Obsidian notes are output-only and never feed retrieval or the compiler.

Adopting semantic or graph retrieval is a **Context Compiler policy change**, not a plug-in: the V0 relevance gate is lexical, ADR-0004 keeps provenance-only claims out of context, and the exact-plan token binds the complete relevant candidate universe, which must not be weakened for convenience. Each such change needs a new `policy_version`, adversarial tests and founder approval (ADR-0005 §6). The retrieval evaluation is Benchmark 0003, executed in PR #4 and merged to `main` on 2026-10-22 as evaluation infrastructure only. By founder direction, production retrieval stays the merged lexical retriever: no experimental retriever is approved, Porter normalization and the exact-stem tie-break are evaluated candidates only, and weighted ranking and embeddings are deferred (ADR-0005 §12).

A first **read-only provenance graph**, computed on read, shows source-to-claim, revision and supersession links for local navigation; it never makes linked items relevant for model context. SB-2a is implemented on `main` through PR #21 (`3740119`). The user must eventually be able to inspect this knowledge in **Obsidian** through an optional, one-way **snapshot export**; that exporter remains unimplemented. Its contract is: on request, Sovereign reads one authorized snapshot and produces a ZIP or a new folder of Markdown notes with `[[wikilinks]]`, renders all record and claim text inert, links only items inside the authorized scope, and verifies the result before offering it. An export is labeled with its snapshot time and is not kept in sync: forgetting something in Sovereign does not erase exports already made, and Sovereign says so. Its Graph view has untyped lines, so predicates, evidence and time stay in the notes. Project and concept hubs need **human-declared organization**, which the canonical schema does not yet have; a later **typed domain graph** needs time-aware structured claims.

Do not turn this proposed direction into background agents, new persistent schemas, uploads, cloud embeddings or model-driven memory changes without separate review. The main kernel's action/cognitive/security roadmap remains intact; test requirements for the graph and the export are in the [second-brain validation spec](docs/second-brain/SECOND-BRAIN-VALIDATION.md).

The later knowledge-bank refinement preserves this authority model. [PR #28's research record at `783e312`, §13](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/blob/783e31276a8e6737eae4745210213b068eb8f8d3/sovereign-os/sovereign-os%203/docs/research/2026-11-28-knowledge-bank-architecture-review.md#13-refinements-after-the-founders-review-2026-11-28) records direction for local archive discovery, explicit use-once episode pins, dossiers, claim kind/time and governed reconstruction before opt-in reflection. Discovery is navigation, not context admission; dossier membership does not grant memory authority or disclosure. A2, D4 and D2 are planned as focused, coordinated migrations, not approved schemas or assigned migration numbers. N2's forward-only first-private-label scope and stop-at-first-ineligible history selection remain provisional. Local inference is a separate track: secure retention depends on the Security Gate and verified archive lifecycle, while reasoning over undisclosable content additionally needs the verified local model boundary. ROADMAP §H carries the superseding order from §13.6; the older §12 order is historical.

## 14. Governance Architecture and Enforcement Kernel (consolidated 2026-10-22)

This section records the separation the founder ratified on 2026-10-22 after two independent architecture reviews. It distinguishes **what must remain true** (governance) from **what the running system can demonstrably enforce today** (the Enforcement Kernel), and states for each mechanism the attacker capability it actually resists. Nothing here amends ADR-0003, ADR-0004 or ADR-0005; it describes their implemented mechanisms and names the gaps.

### 14.1 Sovereign Governance Architecture (requirements, not controls)

Human authority; epistemic integrity; personal-state governance; correction and Forget; identity and authentication; privacy and disclosure; explicit permissions; external-action accountability; recovery and portability; model independence; constitutional amendment procedure; safeguards for increasingly capable intelligence. These are governance requirements drawn from the Constitution candidate (Arts. I–X) and are **not automatically implemented controls**. A requirement with no mechanism below is a known gap, listed in `docs/SECURITY-GATE.md`.

### 14.2 Sovereign Enforcement Kernel: K1, K2, K3

```text
Human authority and approved governance (Constitution candidate, ADRs, founder decisions)
                    |
                    v
          Sovereign Enforcement:  K1 canonical store  ·  K2 governed context and disclosure  ·  K3 action gate (future)
                    |
          Governed typed contracts (export format, ContextBundle, provider messages, future channel/action envelopes)
                    |
   Intelligence (local/cloud models) · workflows · channels · interfaces · integrations   ← replaceable, no authority
                    |
          Host OS and hardware (file ACLs, FileVault, Keychain, process isolation)        ← the only real isolation
```

| Mechanism | Status | Owns | Enforced by | Resists today (verified) | Does **not** resist (stated honestly) |
| --- | --- | --- | --- | --- | --- |
| **K1 Canonical store and state authority** | Implemented (ADR-0003; schema 5, ADR-0006) | Evidence records, MemoryClaims, legal transitions, derived support, supersession, tombstones, Forget, export/restore integrity, schema migration integrity | SQLite schema, CHECK constraints, triggers, `claims.py` rules, `store.py` transactions | Any SQLite connection issuing ordinary DML, including primary-key `REPLACE`; out-of-order lifecycle; resurrection through import; concurrent conflicting decisions | Any process that can rewrite the vault file or schema (`DROP TRIGGER`, direct edits); claims made before schema 5 until revalidated (non-authoritative, by design) |
| **K2 Governed context and disclosure** | Implemented (ADR-0004) | Context compilation, retrieval eligibility, evidence/authority roles, effective-sensitivity policy (ADR-0007, PROPOSED), exact-plan fingerprint, human disclosure approval, rendering, provider egress | `context.py` policy, `app.py` token verification at execution, `providers.py` with no vault access | A client sending a stale, forged or cross-question token; any change to the relevant candidate universe between preview and execution; model output influencing state (inert) | Any code in the same Python process opening a socket (the single egress call site is a correctness property, not isolation); any local client calling the unauthenticated API (export, restore, approve); lineage sensitivity (D15: direction approved 2026-11-05, ADR-0007 PROPOSED, not implemented) |
| **K3 Action and capability gate** | **Not implemented; represented only** | Principal identity, scoped grants, resource/operation limits, revocation, credential isolation, side-effect authorization, idempotency, receipts, verified outcomes | Nothing yet. Planned: a separate broker process holding all external credentials and issuing per-run scoped tokens | Nothing (no external actions exist; model output is inert and drafting is not action) | Everything; no capability broker is built, and none should be until a real authorized external action is designed (ROADMAP §H) |
| **Host OS** | Available, not yet configured by Sovereign | Process and file isolation, disk encryption, key custody | macOS/Linux user accounts, file ACLs, FileVault, Keychain, sandboxing | Other users' processes once ACLs are set; disk theft with FileVault | Malware running as the owner's user; a compromised browser; anything with the vault file |

**Enforcement rules that follow from the table**

1. Only K1 code (`store.py`) writes canonical state; every other component reads through its API or receives rendered context.
2. Only K2's provider adapter performs network egress for personal content, and it receives rendered messages only. Any second network-capable component (local model runtime, channel runtime, workflow engine, automation tool) runs **out of process**, without the vault file, and reaches Sovereign through a narrow contract.
3. A future plugin cannot bypass authority if, and only if, it runs outside the kernel process and without the vault file. Isolation is provided by the host OS, not by Python.
4. "Local" is a location, not a security level. Loopback is not authentication; a loopback model endpoint is not proof of offline operation until the runtime's complete network behaviour is verified.
5. Claims of enforcement must state attacker and trust assumptions. The Security Gate remains **NOT PASSED**.

### 14.3 State classes and ownership

| Class | Lives in | Owner | Forget reach | Examples |
| --- | --- | --- | --- | --- |
| Canonical personal state | vault database (K1) | human via K1 | full | records, claims, events, tombstones; future grants and receipts |
| Project authority | Git, accepted ADRs, approved documents, issues, founder decisions | human | n/a | this file, `docs/adr/`, `docs/FOUNDER-DECISIONS.md` |
| Derived, rebuildable | inside the vault database or memory | Sovereign code | same transaction | provenance graph (SB-2a), any future index |
| Temporary | memory or scratch | request | never persisted | ContextBundle, exact-plan approval tokens |
| Engineering execution evidence | separate Builder runtime ledger, outside the personal vault and Git | trusted operator under approved task contracts | task retention/recovery contract; not personal Forget | durable holds, attempts, leases, test/review receipts; not personal memory or merge authority |
| Runtime cache (untrusted) | the runtime's own directory | the runtime | not reachable; disclosed | future channel/agent/automation state |
| Exported | user-held files | user | disclosed as unreachable | Obsidian snapshot (SB-2b), backups |
| External service state | provider | provider | receipts only | model-provider retention, mail, calendar |
| Secrets | OS keychain or environment, never Git | owner | n/a | provider API keys |

Development knowledge remains subordinate to Git, accepted contracts and founder decisions. An optional future **separate K1 development vault** may hold useful governed working knowledge referencing Git only if separately justified and approved; it is not a prerequisite or an existing Builder 1 implementation. The proposed Git-first `devcontext` V1 reads no vault and reuses no personal disclosure token. The implemented bounded execution ledger is separate runtime state, not that optional knowledge store, and Builder receives no personal-vault path or implicit access. See [the build plan §6](docs/engineering/BUILD-AND-INTEGRATION-PLAN.md#6-the-development-vault-and-builder-authority).

## 15. Long-term research directions (not implementation requirements)

Deeper OS and device-native integration; encrypted multi-device state and sync with tested revocation; secure offline and online agents behind K3; richer personal knowledge representations (temporal claims, typed relations as MemoryClaims, human-declared organization); governed workflow engines; proof-carrying action plans; stronger sandboxing of runtimes; continuously verified improvement of Sovereign by Sovereign (Builder 2 and beyond); and Sovereign-native model research (founder decision D5: a formal track, no training infrastructure now). A future model may be trained to understand that evidence ≠ belief, belief ≠ permission, relevance ≠ disclosure, ability ≠ authority, plan ≠ execution, attempt ≠ verified success and persistence ≠ truth; those learned behaviours never replace external enforcement, and native origin confers no authority (see `docs/CONSTITUTIONAL-AMENDMENT-CANDIDATES.md`, NOT RATIFIED).

## 16. Bounded development execution (direction update, 2026-12-01)

The founder authorizes independent Builder development alongside the personal interface and governed-memory/security work. Builder remains within this repository and independently executable with separate project runtime state; it receives no personal vault. Git and accepted contracts remain engineering authority. This changes ROADMAP §H D2 sequencing, not ADR-0005 D2's canonical organization model.

[ADR-0009](docs/adr/0009-bounded-builder-execution.md) and the [execution contract](docs/engineering/BUILDER-EXECUTION-CONTRACT.md) are PROPOSED details. The bounded proof is implemented in `src/sovereign_builder` at operational candidate `d59c1c8`: durable task/decision holds, dependency and scope checks, attempts/time, leases/cancellation, exact-blob test execution, retained independent findings and separate founder packets. Twenty-nine Builder tests and six independently authored remediation probes passed. Real operator-assisted Codex tasks C and D2 produced tested, independently reviewed candidates at `READY_FOR_FOUNDER`, while A remained held and dependent B stayed blocked. The CLI does not dispatch Codex/Claude automatically, authenticate its principal strings, enforce paid budgets or provide OS/credential/network isolation. A worktree is not a sandbox. Builder 1's `devcontext` compiler has a separate candidate at `6623163`, awaiting independent review and full acceptance before integration; its original specification and preparation tooling are [preserved separately](docs/engineering/history/builder1-11affa3/README.md).

Builder retains the broader responsibilities of research, architecture, tool/application creation, agent configuration, delegation, critique, verification, integration and measured improvement in the [capability matrix](docs/engineering/BUILDER-CAPABILITY-MATRIX.md). Candidate lessons may become regressions or independently evaluated configuration changes; neither a model nor the ledger can promote its own permissions, evaluator or governance. A separate Symphony executable experiment and narrow independently reviewed `a0030ed` repair do not adopt a runtime: full upstream validation, durable holds and containment remain gaps. Paperclip remains source-only comparison evidence. K3 personal external actions, private-data thresholds and constitutional ratification are unchanged.

ADR-0008 revision 4 is explicitly ratified in merge `f8457a4`; later safety corrections remain candidates. Live GitHub inspection on 2026-12-01 found a public repository and an always-bypass RepositoryRole actor_id 5 on active ruleset 25374786. Historical no-bypass descriptions are not current enforcement; see GITHUB-GOVERNANCE-SETUP.md.

## 17. Operational application and conditional interface integration (2026-12-01)

Operational `d59c1c87a1f9de20cdf11f66b7a31a7ec878134f` is a running local candidate, distinct from remote `main` at `f8457a4`. It adds an isolated local launch lifecycle; OpenAI Responses, Anthropic Messages and Kimi Chat Completions adapters; approval-bound provider/model/execution profiles; bounded streaming; multi-turn OpenAI/Claude conversations; math/Markdown/code rendering; text/Markdown source previews; editable study starters; and independently reviewed conversation/refusal/Forget corrections. Its full suite passed 1,118 tests, with 689 adversarial tests in a separate overlapping run. Anthropic and Kimi each returned one authorized synthetic response; OpenAI's two observed authentication/permission failures were followed by the founder's report that it works. That user confirmation is not an independently captured successful receipt. Sustained live multi-turn reliability was not measured, Kimi continuation remains blocked, and conversations remain tab-only. See [the evidence and limits](docs/engineering/REPOSITORY-RECONCILIATION-2026-12-01.md).

The separate UI/model-registry branch is frozen at `b8d3ddcdc5e945d7852ba71a9fe674570e918571`, included in this isolated combined branch, not on main or the running application. It supplies proposed `sovereign.models.v1` / `sovereign.ui.v1` contracts, explicit discovery/reasoning options, comparisons, native visual specifications and transient controls in ordinary conversation turns, plus an opaque executable-artifact prototype. It locally joined core `2cf2dc1` at `984c975`, preserving Builder `f58e270` and conversation `d59c1c8` repairs. Source `8752181` has conditional independent acceptance and the final evidence-only successor has an exact-head attestation. This branch joins those later core changes; the [combined record](docs/engineering/COMBINED-CANDIDATE-2026-12-01.md) binds its regression and review evidence. No final merge or deployment follows from that review. [The integration record](docs/engineering/GENERATIVE-UI-INTEGRATION.md) owns evidence and remaining requirements.

Model discovery does not authorize disclosure, prove live capabilities or provision agents. Native visual controls are transient local state, not automatic context or memory. Durable interactive artifacts still need an approved identity/version/provenance, retention/Forget, execution, export/import and reproducibility contract; a transcript export or Git patch is not that general artifact store. The future Builder panel must render actual runtime evidence and authorized actions, not simulated agent status. Strategic Slack / Capacity Sovereignty remains an unratified proposal in the [amendment candidates](docs/CONSTITUTIONAL-AMENDMENT-CANDIDATES.md). The Security Gate remains **NOT PASSED**.
