# SOVEREIGN — First steps and build plan

**Focused operational milestone (2026-12-02):** see the [implementation and acceptance record](docs/engineering/OPERATIONAL-MILESTONE.md) for the new launcher, identity, browser CI, unreadable-text and retrieval-evaluation changes, and the [security completion register](docs/engineering/SECURITY-COMPLETION-REGISTER.md). New engineering work is distinct from the historical combined-candidate evidence below.

**Historical combined candidate (2026-12-01):** this branch joins completed UI `b8d3ddc` with reconciled core `229fce5`, including the Linux launcher repair and accepted metadata correction. Executable source was tested at `e55d378`: 1,163 tests including 108 browser tests, plus six native checks. Changes from that source through `6334010` were documentation/review only; final independent attestation and CI are recorded in the publication handoff. This remains an unmerged candidate; the running application is unchanged.

**Working draft v0.2 · October 16, 2026 · founding review branch**

**Reconciled 2026-12-01:** M0–M5 and SB-0…SB-9 preserve their founding meaning; §H is the current dependency sequence. [Repository/branch evidence](docs/engineering/REPOSITORY-RECONCILIATION-2026-12-01.md), [Builder capability matrix](docs/engineering/BUILDER-CAPABILITY-MATRIX.md), [Builder history](docs/engineering/BUILDER-HISTORY.md) and [separate UI integration](docs/engineering/GENERATIVE-UI-INTEGRATION.md) distinguish implemented candidates, verification, proposals and approval.

## A. Founding sequence (do this before coding)

1. **Review v0.2 amendments; do not ratify by implication.** Four strategic founding choices have been decided (ADR-0001), but the actual textual amendments in `CONSTITUTION.md` still require signoff.
2. **Reconcile source discussions or expressly waive the gap.** Export or copy the original Kimi *Sovereign* folder, pinned AI chat, and long *Estimate Kimi Costs* discussion. Note confirmations/contradictions. Do not represent the v0.2 review as a full audit.
3. **Select V0's narrow use case.** Default recommendation: iPhone/Mac thought capture → provenance-aware memory → reliable recall/correction → export and restore.
4. **Choose the trust baseline.** Mac-local authority and permissioned cloud inference are the current direction. Specify per-category cloud disclosure, raw audio retention, memory approval classes, and keys/backups before importing real sensitive data.
5. **Choose the V0 store via an ADR.** SQLite versus local PostgreSQL, with one sample migration and restoration test. Don't prematurely optimize for multi-user scale.

## B. Git protocol

- `main` is the reviewed, intended current specification and later stable product.
- New architecture proposals and features use short-lived branches, pull requests or reviewable diffs.
- Every substantive architecture change includes an ADR: context, decision, alternatives, consequences, migration/reversal plan.
- Constitution changes include explicit human approval, reasons, semantic version increment, and a dedicated commit.
- Provider secrets, private recordings, vault databases, identity keys and sensitive real data are **never committed**.
- First remote repository should be private; publication and licensing are separate conscious decisions.

## C. Development milestones

### M0 — Birth / governance

**Deliverable:** candidate Constitution v0.3 + documented architecture + Git feature branch and tested proof-of-concept. Ratification is a separate explicit decision, taken on 2026-12-31 (v1.0).

Acceptance: user can explain what must remain invariant, what can change, and what counts as unauthorized power.

### M1 — The owned record

**Deliverable:** local event store and import/capture API, provenance, retention metadata, correction, deletion and export.

Acceptance: one new thought survives process restart and export/restore; deletion is not accidentally reversed by reimport.

### M2 — The first intelligence loop

**Deliverable:** one replaceable model adapter, context compiler, basic retrieval, derived claims, cited recall.

Acceptance: five seeded test memories answered from sources; ambiguity identified; provider swap does not lose state.

### M3 — Bounded action and cognitive modes

**Deliverable:** permission-gated tool calls, user-confirmed high-impact action, audit receipts; Automate/Collaborate/Train/Challenge/Silence modes.

Acceptance: adversarial 'ignore permissions' instructions fail; revoked capability fails; study mode improves engagement rather than simply answers.

### M4 — Daily use and recovery

**Deliverable:** iPhone quick capture + Desktop retrieval; encryption and backup posture tested; basic cost and error monitoring; local documentation.

Acceptance: a week of personal use with correctable memory and no unapproved cloud disclosure; recovery from a fresh machine/directory.

### M5 — Hardware R&D (later)

**Deliverable:** Pocket experience requirements based on daily M4 use; hardware design studies only after software flow is useful.

Acceptance: device reduces interaction costs without losing core functionality or meaningful privacy.

## D. The very first coding ticket

**Ticket SOV-001 — Save, retrieve, correct, delete and export a sourced thought.**

Input: one text thought (audio capture can be next). Output: locally stored `SourceEvent` and optional linked `MemoryClaim`. A command or tiny UI should allow source-backed retrieval, explicit correction, deletion, portable export, and a successful restore into an empty instance.

**Out of scope:** embeddings, fine-tuning, autonomous agents, hardware, real-world email access, phone replacement and permanent architectural commitments.

## E. Questions to answer at the founding review

See [`OPEN-QUESTIONS.md`](OPEN-QUESTIONS.md). The four high-level founder questions are settled; the remaining decisions are concrete security, source-completeness, and V0 architecture choices.


## F. Development execution strategy — provisional

Sovereign development uses the authoritative loop and review tiers in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md). Git remains canonical; AI chats do not. Builder 0 is adopted practice, Builder 1 is the proposed Git-first context compiler, and WP-6 is the implemented bounded assisted-execution candidate; these are distinct responsibilities, not interchangeable version names.

Current provisional tooling: ChatGPT/Codex for architecture, reasoning and/or implementation; Claude Code as an alternate implementation system; selective frontier API inference for difficult or foundational problems. These are personal development resources, **not** product architecture or constitutional commitments.

Before choosing a default coding agent, run [`docs/benchmarks/0001-builder-memory-claims.md`](docs/benchmarks/0001-builder-memory-claims.md) from the same starting commit. The benchmark implements real M2 work: explicit source-evidence versus derived-memory-claim authority. Choose the builder on correctness, security, test quality, maintainability and execution efficiency, and re-benchmark after major model/tool changes.

Tier 2/3 changes (state schemas, memory authority, permissions/disclosure, deletion/recovery, security, major architecture, Constitution) require independent review and founder approval. Routine changes do not require two models.

## Historical prototype progress — October 18–22, 2026

- Prototype local app is implemented under `src/sovereign`.
- API for save/search/correct/delete/export/import is implemented and tested on synthetic records.
- UI previews the compiled context and requires approval of that exact context before any cloud request; no cloud model is contacted by default.
- MemoryClaim authority (ADR-0003, Benchmark 0001) and **Context Compiler V0 / governed retrieval** (ADR-0004, Benchmark 0002) are merged: deterministic local retrieval, MemoryClaim-derived authority, inherited sensitivity and exact-plan cloud approval (M2).
- **Retrieval evaluation** ([Benchmark 0003](docs/benchmarks/0003-retrieval-evaluation.md), the second-brain track's SB-1) is merged to `main` on 2026-10-22 (`eeed753`) as evaluation infrastructure only (PR #4): a synthetic corpus and harness measuring retrieval before and after policy, with its precision, disclosure and token-stability costs. Production retrieval stays the merged lexical retriever (founder direction 2026-10-20; ADR-0005 R1–R7 approved as planning positions on 2026-10-21): no experimental retriever is approved, and IDF, BM25, FTS5 and embeddings are deferred.
- One provider adapter supports Moonshot/Kimi and OpenAI Chat Completions if separately configured. Live provider calls are **not** verified here without credentials.
- `python -m sovereign` serves at `127.0.0.1:8765`.
- **Not yet safe for sensitive real-world data:** the Security Gate is NOT PASSED. The database is unencrypted beyond FileVault. A sign-in token, lineage sensitivity and backups with conversations are implemented (ADR-0019, ADR-0007, ADR-0020, all PROPOSED), pending ratification and checks on the owner's Mac.

## Current operational progress — December 1, 2026

Remote `main` is `f8457a4` (PR #26). Local operational candidate `d59c1c8` includes the safety corrections through `f945c27`, study starters, launcher, OpenAI/Anthropic/Kimi adapters, approval-bound model profiles, bounded streaming, rendered math/Markdown/code and the independent Builder CLI. It passed 1,118 full-suite tests and a separate overlapping 689-test adversarial run, with bounded independent frontend/runtime/Builder reviews. Anthropic and Kimi each passed an observed authorized synthetic call; OpenAI is subsequently founder-confirmed working after two recorded assistant authentication/permission failures. Successful OpenAI model/usage and sustained live multi-turn reliability were not independently captured. Kimi remains single-turn; conversations remain tab-only; PDF parsing, durable projects and artifact persistence are absent. Six study starters populate editable text and do not establish governed cognitive modes or measured learning outcomes.

Separate UI candidate `b8d3ddc` is complete on `codex/generative-ui-model-registry`, with discovery/reasoning, comparisons and native visuals in ordinary conversations. It locally joins core `2cf2dc1` and preserves `f58e270`. Its source and evidence-only final head have conditional independent acceptance for isolated synthetic use; this branch includes the later core changes, with combined verification recorded separately; founder acceptance remains a separate gate. [The integration record](docs/engineering/GENERATIVE-UI-INTEGRATION.md) defines the join. Neither candidate is private-data certification or amendment approval; the Security Gate is **NOT PASSED**.

## G. Governed second-brain track (proposed; complementary to M0–M5)

See [ADR-0005](docs/adr/0005-governed-second-brain-architecture.md) (direction approved 2026-10-21; SB-1 evaluation and SB-2a navigation implemented, broader track unimplemented), [the five-level guide](docs/second-brain/LEVELS-AND-OBSIDIAN.md), [the Obsidian export spec](docs/second-brain/OBSIDIAN-PROJECTION.md) and [the second-brain validation spec](docs/second-brain/SECOND-BRAIN-VALIDATION.md). This track **extends memory and the context pipeline**, not the kernel's permissions or goals. **Target Levels 3–4**, with Levels 1–2 as readable routing/wiki views; Level 5 continuous intelligence stays a later option behind cost, consent and security gates. L1–L5 are techniques; the slices below retain their meanings, with later PR D slices mapped in §H (acceptance details in ADR-0005 §11).

**Status as of 2026-10-22:** the Context Compiler (PR #2) and ADR-0005 (PR #3) are merged to `main`. Retrieval evaluation is **Benchmark 0003**, executed in [PR #4](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/4) and merged to `main` on 2026-10-22 (`eeed753`) as evaluation infrastructure only (its Codex P2 was resolved at `da52ce9`; CI passed; no production retrieval change). By founder direction, production retrieval stays the merged lexical retriever; ADR-0005's retrieval positions R1–R7 (§12.2) agree; on 2026-10-21 the founder approved ADR-0005's direction (D1–D14) and R1–R7 as planning positions, and deferred D15 (ADR-0005 §15.1). The founder has also simplified the Obsidian requirement to a user-requested **snapshot export** (D8, D9, D14 settled).

| Slice | Delivers | State / gate |
| --- | --- | --- |
| **SB-0** | Direction docs, Obsidian and validation specs, synthetic demo vault (PR #3) | D1–D14 approved 2026-10-21; D15 deferred (ADR-0005 §15.1) |
| **SB-1** | Benchmark 0003 retrieval evaluation (synthetic corpus, harness, governed recall/noise/precision, lexical alternatives, provenance navigation and counterfactual admission) | Executed in PR #4 and merged to `main` on 2026-10-22 (`eeed753`); Codex P2 resolved, CI passed; no production retrieval change (R1) |
| **SB-2** | Split on 2026-10-22 into **SB-2a** (provenance graph computed on read, surfaced as navigation in the existing UI — **first user-visible slice**) and **SB-2b** (one-way Obsidian **snapshot export**, ZIP first, opaque filenames with readable displayed titles, inert serialization, scope closure, structural verification; after SB-2a has shown practical value). The split is a delivery decision inside ADR-0005's approved scope, not an amendment (see §H) | Tier 2 each; no registry and no canonical schema change; validation spec §3 (SB-2a) and §4 (SB-2b); before any real personal data: the Tier 2 storage-integrity fix below (Issue #6) |
| **SB-3** | Human-declared projects/concepts and membership → project/concept hubs | Tier 2 schema ADR |
| **SB-4** | A lexical retrieval change — **none is authorized** (R1); Porter normalization and the exact-stem tie-break are evaluated candidates only | If ever proposed: its own Tier 2 PR with a policy version bump, regenerated Benchmark 0003, independent review and founder approval; IDF/BM25 and any persistent FTS5 index deferred (R2) |
| **SB-5** | Local embeddings | Deferred (R6) until representative, legitimate usage shows meaningful improvement |
| **SB-6** | Temporal claim extension: valid time, correction vs change | Tier 2 (extends ADR-0003) |
| **SB-7** | Typed relations as structured MemoryClaims; human-authored first | Tier 2/3 |
| **SB-8** | Graph- or provenance-assisted context | Deferred (R3); local exploration and independent evaluation first |
| **SB-9** | Level 5 research only | Measured utility, budget, consent, security |

**Evaluation state** (ADR-0005 §12.4, updated 2026-12-01): retrieval evaluation executed in PR #4 and merged (`eeed753`); SB-2a provenance-graph tests implemented; snapshot-export tests specified but not implemented (no native Obsidian check executed); entity, temporal and relationship tests future; semantic/hybrid experiments deferred and, when run, inside the Benchmark 0003 harness; generated-answer evaluation optional, separate and not established by SB-1.

**Delivery discipline:** distinct, reviewable changes; visualization is not evidence verification. PR #5 added repository hygiene, and PR #20 repaired the hidden-rowid replacement and zero-source authority defects in schema 5. These completed foundations do not pass the Security Gate or authorize real vault migration. Capture, recovery, remaining security controls and independent review still govern private-data use; simplifying the exporter does not waive them.

## H. Consolidated execution sequence (updated 2026-12-01)

This section replaces the provisional §H proposed in PR #7 and is the only sequence to follow. The master execution plan with work packages, acceptance criteria and gates is [`docs/engineering/BUILD-AND-INTEGRATION-PLAN.md`](docs/engineering/BUILD-AND-INTEGRATION-PLAN.md); founder decisions are recorded in [`docs/FOUNDER-DECISIONS.md`](docs/FOUNDER-DECISIONS.md). M0–M5 and SB-0…SB-9 keep their meaning; this section orders the next slices across them.

**Historical binding founder decisions (2026-10-22; D2 amended below):** D1 application-level kernel first; D2 SB-2 first, then Builder, with lightweight Builder practices immediately; D3 minimal Sovereign-owned channel contract before any OpenClaw/Hermes benchmark, neither installed by default; D4 one monorepo, incremental hygiene, major cleanup after the Builder workflow is proven; D5 Sovereign-native model research as a formal track with no training infrastructure.

**Current direction (2026-12-01):** interface usefulness, security/governed-memory completion and bounded independent Builder execution may advance in parallel. This supersedes the blanket wait for SB-2 completion and the blanket Builder 2 deferral only for authorized bounded development work. It does not approve live execution architecture or weaken gates. ROADMAP D2 is sequencing; **ADR-0005 D2 remains the separate human-declared organization/schema decision**. Detailed execution/isolation choices are [ADR-0009](docs/adr/0009-bounded-builder-execution.md), PROPOSED.

**Knowledge-bank sequence recovered from the latest founder direction:** [PR #28 at `783e312`, §13.6](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/blob/783e31276a8e6737eae4745210213b068eb8f8d3/sovereign-os/sovereign-os%203/docs/research/2026-11-28-knowledge-bank-architecture-review.md#136-the-order-after-these-decisions) explicitly supersedes that record's older §12 order. Now: first-use trial results, decision-journal practice, D0 evaluation preparation and local-inference groundwork. Product build order: **PR #26 → B → C → A2 with N2 → D1 → D4 → D5 → D2 → D6 → E → contextual reflection → outcome continuity → SB-2b with hub notes**. D3 is off the critical path after D2. These D-slice identifiers are not the historical founder decision numbers or D15. Detailed schema/policy/runtime adoption remains subject to its own independent review and founder decision. N2 rules 3 and 7 remain provisional. Local inference and Security Gate thresholds 3/4 are separate tracks; a local model is not a universal prerequisite for securely retaining conversations.

| Order | Slice | Depends on | Gate to proceed | Status |
| --- | --- | --- | --- | --- |
| 0 | **Repository truth and consolidation** (this section, ARCHITECTURE §14, registry, research catalog, decision register) | — | Founder review of the WP-0 draft PR | On `main` through PR #19, which replaced #8 (merged 2026-10-31) |
| 0 | **Repository hygiene** (PR #5) | — | Founder merge | On `main`: `.gitignore`, runtime vault and caches untracked, CI hygiene check |
| 0 | **Builder 0 practice** (WP-1: loop, reviewer-owned findings, CODEOWNERS, policy tests) | — | Founder review; founder decisions on review requirements and the draft-check gap (`docs/DEVELOPMENT.md`) | On `main` through PR #18, which replaced #9 (D-E: required jobs run on drafts); D-F applied on 2026-10-27: agent identity `owlbuilder`, one approval and Code Owner review required (`docs/engineering/GITHUB-GOVERNANCE-SETUP.md`) |
| 1 | **Storage-integrity repair** (WP-2, Issue #6, zero-source authority) | WP-0 docs | Fresh independent Codex PASS of the exact head; founder approval of ADR-0006 and its proposed ADR-0003 amendments | On `main` through PR #20, which replaced #10 (merged 2026-11-02, `99f3026`). Independent Codex Tier 2 audit of `ab51bae`: PASS (2026-10-31, as reported by the founder); ADR-0006 and its ADR-0003 amendments ratified 2026-10-31 |
| 1 | **SB-2a provenance navigation** in the existing UI | WP-2 (on `main`; the bounded, id-ordered neighbour queries rely on the schema 5 index order) | Validation spec §3 tests; fresh independent review of the exact head | On `main` through PR #21, the replacement for #11 (merged 2026-11-03, `3740119`) |
| 2 | **First-use trial** on a deliberately non-sensitive project dataset (WP-4) | SB-2a helpful but not required | Measured outcomes recorded | Existing candidate PR #12; no founder-use result claimed |
| 2 | **D15 lineage sensitivity** (Tier 2 proposal) | WP-2 | Independent Tier 2 review and founder ratification of ADR-0007; then a separate implementation PR with `policy_version` v1, adversarial tests, Benchmark 0003 regenerated and an independent audit | Direction approved 2026-11-05 (Option C: records and claims, fail closed). ADR-0007 revision 2 PROPOSED; proposal text merged in PR #13 (`ab93036`); implemented 2026-12-31 (policy v1, section 20 additions), pending ratification. D16 governed declassification deferred ([Issue #25](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/issues/25)) |
| 2 | **Conversation foundation** (PR A), tab-only chat and governed multi-turn context | ADR-0004 as merged | Revision 4 explicitly ratified in [merge commit f8457a4](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/commit/f8457a468d820cac9d158b1accf584f85772213e); later safety changes require separate review | PR #26 merged at `f8457a4`. Safety corrections through `f945c27` and later streamed retry/refusal repairs are included in independently reviewed local `d59c1c8`; still unmerged. Revision 5 remains proposed; A2 persistence remains direction only |
| 2 | **PR B operational models and response handling** | Conversation safety and exact disclosure binding | Adapter/profile/streaming independent review and founder approval | Implemented in local `d59c1c8`, tested with separate live-connectivity evidence above; not merged. Dynamic discovery/reasoning controls are in separate UI `b8d3ddc`, not this operational provider proof |
| 2, ordered | **PR C → A2 → D1/D4/D5/D2/D6 → E** | C needs ADR-0007 ratification; A2 needs its own storage contract; D dependencies below | Each slice's independent review, schema/policy contract and founder decision | Proposed implementation sequence from PR #28 §13.6, not schema adoption. D0 evaluation can proceed with an independently reviewed oracle before candidate runs |
| Parallel | **Independent interface increments and generative UI join** | Existing conversation UI; frozen owner handoff; preserve `f58e270` when integrating UI | Study-starter review; exact-head Tier 2 review for the new registry/rendering/provider contracts; founder approval | Editable study starters included in `d59c1c8`; separate `b8d3ddc` tested and conditionally independently accepted, including its local core `2cf2dc1` join; this branch includes later core integration and combined regression evidence; final merge/acceptance remains pending. Persistent artifacts need their own contract |
| Parallel | **Builder 1 specification/context proof** (WP-5) | Preserve `11affa3`, final repair re-review, founder L0 scope/protocol decisions | AT-1–AT-23 and independent implementation review; L0 protocol/ownership/budget before comparative experiments | Original spec/freeze preparation archived; offline compiler candidate `6623163` implemented separately, awaiting review/full acceptance. Original rounds 1–4 recovered; final `11affa3` disposition still missing |
| Parallel | **Bounded Builder execution proof** (WP-6) | Approved synthetic contracts and trusted operator; no personal vault | ADR-0009 detail decisions plus containment, identity, disclosure and budget verification before autonomous live dispatch | Implemented/tested assisted candidate `d59c1c8`, independent delta PASS; actual C/D2 packets ready for founder, A/B blocked. Autonomous adapters remain BLOCKED. Symphony tested/repaired separately, not adopted |
| Later product | **SB-2b snapshot exporter** (optional, ZIP first, later hub notes) | Demonstrated need; latest product sequence after outcome continuity; organization contract for hubs | Validation spec §4 subset in `BUILD-AND-INTEGRATION-PLAN.md` §5.4; independent audit and any scope amendment | Planned; existing one-way/inert/scope/Forget boundaries retained. Not a prerequisite for isolated Builder |
| Parallel groundwork | **Local generative inference** (device boundary) | Runtime network/credential boundary, out-of-process isolation | ADR-0004 device-boundary amendment, policy version and adversarial tests | Groundwork now; production local inference unimplemented. Provisional role, proactive review and reasoning over sensitive material depend on it; storage depends on Security Gate plus A2 lifecycle |
| 4 | **Capture lane** (local CLI and macOS Shortcut; offline phone-note import; authenticated capture-only API later) | Issue #6 and D15 for the authenticated step | Threat model; non-sensitive data until the private-data threshold | Planned |
| 5 | **Private-data security milestones** (thresholds in SECURITY-GATE) | The specific controls of the intended threshold; no dependency on exporter or Builder completion | Independent review and founder approval per threshold | Narrow Issue15 repair independently verified; concrete remaining controls in the security completion register |
| 5 | **Builder-assisted monorepo cleanup** | Builder 1 proven | Founder approval | Not started |
| 6 | **K3 action gate**, channel contract benchmark (OpenClaw/Hermes), governed automations | A concrete authorized action or channel need | Separate ADRs | Not started |

### PR D dependency slices (founder direction; contracts not ratified)

| Slice | Preserved scope | Dependency and acceptance |
| --- | --- | --- |
| **D0** | Benchmark 0003 corpus groups for cross-project, framework, revision, contradiction, stale fact, jargon, no-answer and archive episodes | Evaluation only, now; independent oracle review before tuning/runs; no production retrieval change |
| **D1** | Local archive discovery, including authorized unfiled conversations and hide-from-discovery | A2; navigation only, static compiler-import check, token identity over Benchmark 0003 and no network call |
| **D4 / SB-6** | Claim kind, valid time and supersession reason | Coordinated with A2 migration plan; one focused coupled migration, lifecycle/immutability/restore tests |
| **D5** | Use-once episode pins, historical roles, author/date labels, per-message scope and N2 eligibility | A2, D4, D0; new K2 policy version, regenerated benchmark and adversarial tests |
| **D2 / SB-3** | Human-declared dossiers, nesting, ordinary/core/counterexample membership, cue phrases and active flag | A2; focused organization migration and Forget/restore/export canaries; membership grants neither authority nor disclosure |
| **D6** | Dossier-aware relevance, local-first core admission, counterexample reserve and auto-reference derived on read | D2, D5, D0; framework completeness, no-answer admissions no higher than baseline and no increased cloud noise |
| **D3** | Computed-on-read time-aware knowledge map | D2 only, off the critical path; never feeds compiler and blocks no other slice; shared `app.py` ownership still serializes edits |

A2, D4 and D2 are planned as three focused migrations in that order, coordinated with chained tests from schema 5 and restore tests for every backup format; migration numbering is still a specification detail. PR E follows D2 and D4. Contextual reflection and outcome continuity follow the build sequence above; quote verification establishes what was reported, not that an outcome occurred. Stage 4 autonomy, provisional cloud knowledge and proactive pushes remain deferred. Strategic Slack / Capacity Sovereignty is a proposed principle, not an adopted concurrency policy or constitutional amendment.

**Parallel work allowed:** UI study/accessibility work, D0 evaluation and local-inference groundwork, security/reliability packages and bounded Builder work may proceed with independent scopes. Two builders must never edit `store.py`, `context.py`, `claims.py`, `app.py` or the same governing document concurrently. **Sequential joins:** current conversation safety corrections before cloud-use expansion; authenticated capture after WP-2 and D15; A2 after its storage contract; D slices as above; UI after exact-head integration review; private data only after its specific Security Gate threshold. Builder needs its own containment/review gates, not completed personal-memory features, local generative inference or an Obsidian exporter.

**Stop conditions:** a confirmed canonical-integrity defect stops real-data plans; a provider payload differing from its preview stops cloud use; personal data in Git, logs or the development vault stops all work until remediated; a change to a path listed explicitly in `.github/CODEOWNERS` (not only by the catch-all `*`) without a reviewer-owned findings artifact is not merged.
