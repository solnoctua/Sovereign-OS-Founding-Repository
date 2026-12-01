# Repository and architecture reconciliation — 2026-12-01

**Coordination update (after the first handoff):** the UI owner reported new user-authorized consolidation work and reopened `codex/generative-ui-model-registry`. `2ed5357` remains the previous tested snapshot, not the final head of that continuing work. Its new handoff, tests and final-head review are awaited; no UI merge or replacement of the operational application is authorized.

This record distinguishes source, tests, independent review, approval and deployment. It consolidates existing decisions; it does not ratify the Constitution, proposed ADRs or the Security Gate. The master sequence remains [ROADMAP §H](../../ROADMAP.md#h-consolidated-execution-sequence-updated-2026-12-01), with existing WP-0…WP-6 in the [execution plan](BUILD-AND-INTEGRATION-PLAN.md).

## Source baselines and status vocabulary

| State | Evidence and meaning |
| --- | --- |
| Remote `main` | `f8457a468d820cac9d158b1accf584f85772213e`, PR #26 merged; this does not contain the later local operational increment |
| Operational candidate | `codex/operational-integration`, `d59c1c87a1f9de20cdf11f66b7a31a7ec878134f`; running local build at port 8765; tested and independently reviewed, not founder-accepted or merged |
| Reconciliation branch | `codex/repository-reconciliation-20261201`, based on `d59c1c8`; canonical documentation, historical evidence recovery and vendor whitespace normalization; final commit and publication status in the handoff |
| Separate UI candidate | `codex/generative-ui-model-registry`, `2ed535797ad345d20ba0b9da9c0899960d8ffa4c`; frozen, separate preview on port 8766; tested, conditional review only, not integrated |
| Historical Builder 1 proposal | `docs/builder1-spec`, `11affa3c0d58ea288af9d3fcd9366981c0a61626`; specification/benchmark-freeze tooling, not the planned compiler |
| Separate upstream Symphony repair | `a0030ed1c585ae6f1ebde332c4324806fa62b01f` over `be10a1b79df723d6d7612b5651c8522704dafb2e`; tested and independently reviewed narrow patch, not adopted into Sovereign |

**Implemented** means code exists at the stated ref, not necessarily on main. **Tested** names an executed check and scope. **Independently verified** needs a reviewer-owned artifact tied to that exact candidate/scope. **Approved** requires the recorded founder act; direction approval is narrower than detailed contract approval. **Proposed** is awaiting decision. **Deferred** remains in the architecture but is not authorized now. A live connection, passing test or merge of proposal text is not a ratification.

## Operational application and providers

The operational candidate has one loopback backend serving the browser and API, a dedicated external development state directory, hash-pinned Python 3.12/macOS ARM dependencies and setup/start/status/stop/restart/configure lifecycle. The generic launch command from the canonical folder is `python3.12 scripts/sovereign-dev.py start` after `setup`; see [local run guide](LOCAL-RUN.md). Existing source notes and MemoryClaims persist in SQLite; conversations remain tab-only.

OpenAI Responses, Anthropic Messages and Kimi Chat Completions use separate official HTTP transformations behind one content-egress site. Preview approval binds provider, individual model, messages, wire body and execution limits. Streaming, Stop, error classification and usage metadata exist; no automatic fallback or retry. Keys stay in the backend process environment via hidden local input, never the browser or Git. Keychain integration is not implemented, and restarting requires re-entry.

| Provider | Observed connectivity | Limits / remaining uncertainty |
| --- | --- | --- |
| OpenAI | Two assistant tests returned normalized authentication/permission errors; the founder subsequently reported **“openai works”** on 2026-12-01 | Current status is user-confirmed working. Successful model/usage were not independently captured. Earlier attempted model was `gpt-6.2-sol`; do not infer the final model or exact cause of the earlier failure |
| Anthropic | One authorized synthetic response succeeded with `claude-sonnet-5-5`: 584 input / 18 output tokens | This proves that request, not sustained live multi-turn reliability or every model/configuration |
| Kimi | One authorized synthetic response succeeded with `kimi-k3.1-pro`: 475 input / 32 output tokens | Single-turn only; opaque reasoning-state continuation is not authorized by the content-only conversation contract |

All checks used an empty memory/source selection and the synthetic prompt `Reply with only: SYNTHETIC CONNECTION OK`. Four assistant requests were authorized: initially one per provider, then one explicit OpenAI retest. Conservative reservation was US$0.60 against a US$1 cap; billed cost is unknown and subsequent user activity is not counted. No further call allowance remains. Backend readiness records configured credentials, not durable live verification; observed success is separate evidence. [Evidence summary](../reviews/evidence/2026-12-01-operational/summary.json).

In `d59c1c8`, selectable model IDs come from explicit local `*_MODEL` / `*_MODELS` configuration; there is no discovery or general reasoning selector. Kimi's bounded profile uses fixed low effort. The separate UI candidate adds the dynamic registry, explicit discovery, known reasoning options, comparisons and model preferences described in [its integration record](GENERATIVE-UI-INTEGRATION.md). OpenRouter/Ollama in that candidate are not live-verified providers in the operational build. “Local evidence” is retrieval, not local generative inference.

## Conversations, study and artifacts

The operational interface supports blank conversations, sidebar/titles, OpenAI/Claude content-only multi-turn context, model selection, streaming/Stop, edit/retry/regenerate, copy, Markdown, math, highlighted code, tables, exact context inspection, export and deletion. It accepts bounded text/Markdown previews through existing source capture; PDF/OCR/large-paper parsing and durable document/project entities remain unimplemented.

The six [study starters](STUDY-STARTERS.md) are **Explain a concept**, **Ask me questions**, **Guide a solution**, **Practice independently**, **Challenge my reasoning**, and **Synthesize sources**. That document preserves their complete current prompts and purposes. They only populate editable text: no hidden cognitive policy, automated browsing or measured learning effect. Collaborate/Train/Challenge remain intended postures; a governed mode contract is future work.

Recent repairs cover unreadable/inconsistent Forget success receipts, failed regeneration continuation, stale dependencies on streamed retry, late stream completion after Forget/restore, and Anthropic refusal incorrectly completing partial text. Immutable original findings and later independent dispositions are preserved; no new code creates persistent history or cross-tab Forget guarantees. Exported transcripts are user-held snapshots, not vault backups. Persistent interactive artifacts need the separate lifecycle/portability contract described in the UI integration record.

## Builder scope and recovered history

Start at [Builder capability matrix and dependencies](BUILDER-CAPABILITY-MATRIX.md), [Builder history](BUILDER-HISTORY.md), [historical Builder 1 archive](history/builder1-11affa3/README.md), [execution contract](BUILDER-EXECUTION-CONTRACT.md) and [CLI guide](BUILDER-RUN.md). These preserve the original broader engineering department: research, planning, agent configuration, delegation, software/tool/dashboard creation, independent critique, verification, orchestration, evidence, learning and human oversight. They do not reduce Builder to a chat interface or claim those responsibilities are all implemented.

The native bounded ledger and operator-assisted Codex path are implemented. Actual synthetic C and D2 agent tasks have tested commits and independent review packets at READY_FOR_FOUNDER; A remains on its decision hold and B cannot bypass it. Autonomous Codex/Claude execution, general network/credential containment and K3 authority are not implemented. A conversational Claude API response is not Claude Code execution. Test coverage includes leases, recovery, cancellation, conflicting scopes, exact Git blobs and candidate-bound reviews/lessons; these are not an OS sandbox.

The actual Symphony executable/scheduler was evaluated using synthetic tracker and stdio workers. Input/approval-required events were retried after a later generic terminal error. Separate repair `a0030ed` preserves blocking outcomes: original regressions 2 failed/1 passed; repaired 3 passed; independent adjacent suite 64 passed/1 excluded. Full `make all` was unavailable; holds remain in memory and can redispatch after restart. No real coding-provider execution was performed by that experiment. Native ledger/assisted execution is retained; Symphony remains a possible replaceable substrate, and Paperclip remains source/document inspection only. Earlier “missing Mix prevents any runtime evaluation” text is historical, not the present result.

## Existing architecture and unresolved decisions

The Constitution v0.3 remains NOT RATIFIED. **Strategic Slack / Capacity Sovereignty** is candidate G in [constitutional amendment candidates](../CONSTITUTIONAL-AMENDMENT-CANDIDATES.md), not an enforced capacity percentage or ratified principle. It proposes preserving discretionary attention, time and resources for recovery and valuable opportunities; any scheduling policy requires its own user-controlled contract.

ADR-0005's L1–L5 techniques, SB-0…SB-9 and M0–M5 keep their existing meanings. SB-2a computed provenance navigation is implemented on main. Semantic/hybrid production retrieval, typed domain relations, human-declared dossiers, the Obsidian one-way snapshot exporter and Level 5 automation remain separately gated; the synthetic Obsidian demo is not an exporter. Model-authored relationships stay proposed claims, never automatic graph authority. Benchmark 0003 remains the only retrieval evaluation harness.

Open PR #27 retains the dense-retrieval research/pilot; #28 retains the knowledge-bank/reflective-intelligence proposals and recorded founder direction. The latest recorded direction (§13.6 of PR #28, superseding §12) starts D0/Benchmark 0003 and local-inference groundwork now, then #26/B/C, A2, D1, D4, D5, D2, D6, E, contextual reflection, outcome continuity and SB-2b; D3 follows D2 off the critical path. A2/D4/D2 are focused migrations to plan together, not ratified schemas. N4 separates secure archive storage from local inference: the applicable Security Gate and verified archive lifecycle govern retention; local inference separately gates model reasoning over cloud-ineligible content. No schema migration is adopted here. Details such as N2's forward-only private label and stop-at-first-ineligible history selection remain provisional pending confirmation/review. The register links those records without treating unmerged text as executed policy.

Private use still requires the Security Gate: D15 detailed ratification/implementation/audit, authentication, key custody, encrypted recovery and the relevant threshold. D16 is deferred. Persistent conversations (A2/T3), ADR-0008 revision 5, ADR-0009/0010/0011 and feature ADR-0012 need their own decisions; publication and testing do not ratify them. Known Issues #14–17, #23 and #25 remain open. Phone capture, authenticated sync, voice, computer control, Pocket, Optical Keyhole, Virtual Window and native model research remain long-term interfaces/capabilities, not dependencies for today's app or implicit permission to act.

## GitHub publication and inventory

The [inventory](repository-inventory-2026-12-01.json) records related local Git stores, branches/worktrees, dirty paths and remote state. Checkouts outside this workstream were inspected read-only. Historical staged deletions and untracked review scratch directories were preserved, not “cleaned.” Upstream research and synthetic task repositories are identified separately from Sovereign branches. Local source exports and evidence packets are deliverables, not additional authoritative repos.

Live inspection confirmed public visibility, remote main `f8457a4`, open draft PRs #12/#27/#28, and active ruleset 25374786 with required reviews/checks plus an **always-bypass RepositoryRole actor_id 5**. Connector list/direct lookups returned no records/404 for #18–21 and #24; their historical merge/specification evidence remains in Git and documents, so their live API status is not invented. No repository permissions changed.

The founder explicitly authorized committing and publishing this reconciliation through the established process on 2026-12-01. That authorizes reviewed non-sensitive source/document publication to the known repository, not a merge, new bypass, constitutional ratification or private-data disclosure. D-F still requires the agent identity `owlbuilder`; the available connector reported `solnoctua`, and the local Git HTTPS helper supplied no usable identity. Default SSH also authenticated as `solnoctua`; it was not used to push. The founder subsequently explicitly authorized temporary publication as `solnoctua` and prohibited final merges. That resolves the identity block for this workstream only; D-F remains the default. No settings or review/check gates are waived, and founder-authored PR approval limitations remain unresolved for a future merge. Publication status and URL are recorded in the final handoff.

## Verification and next actions

Operational `d59c1c8`: full suite **1,118 passed**, including browser tests; separate adversarial run **689 passed**. Different-session/different-model runtime, frontend and Builder delta audits have bounded PASS findings at that head; all are same-provider reviews, not cross-provider verification. Final reconciliation verification and its exact-head reviewer disposition are recorded in the handoff and [evidence index](../reviews/evidence/2026-12-01-operational/summary.json). Two texmath files were normalized only for line endings/trailing whitespace; the vendor manifest retains original hashes and transformation provenance. The existing whitespace gate is unchanged.

Next steps are governed work packages, not a new master plan: publish/review this candidate through D-F; finish exact-head UI review before a separate joined integration; resolve D15/A2 and artifact contracts; complete Builder 1 review/benchmark and the bounded WP-6 containment/budget gates. Historical proposals and superseded statements remain discoverable, explicitly scoped, and cannot serve as fresh approval.
