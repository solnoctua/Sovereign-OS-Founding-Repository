# ADR-0009 — Bounded Builder execution alongside the personal interface

- Status: **PROPOSED** (Tier 2 execution/isolation contract; any trust-model change requires Tier 3 review).
- Date: 2026-12-01.
- Owner: founder. The operationalization directive approves the parallel development direction, not every detail below.
- Governing workflow: DEVELOPMENT.md. Canonical sequence: ROADMAP §H. Detailed contract: [BUILDER-EXECUTION-CONTRACT.md](../engineering/BUILDER-EXECUTION-CONTRACT.md).

## Context and amendment scope

SB-2a and schema 5 are on main. Builder 0 exists as methodology; Builder 1 has substantial proposed spec and benchmark-freeze work on `docs/builder1-spec` (`11affa3`). Neither advanced personal-memory features nor an Obsidian exporter is intrinsically required for an isolated engineering run. The founder now asks for useful interface, security/memory completion and bounded independently executable Builder to advance in parallel.

This records the explicit amendment to **ROADMAP §H D2** and the October blanket Builder 2 deferral. It does not amend **ADR-0005 D2**, which requires a reviewed canonical schema for human-declared projects/concepts. General autonomy, model-written authority, personal action brokering, spending and private-data use are not approved by the sequencing change.

## Proposed decision

1. Keep Builder source in Sovereign, with independent project runtime state and replaceable CLI/service interfaces. No personal vault mount, path, credentials or implicit context access. Property OS remains independently owned/deployed and requires its founders' permissions; no code/IP transfer is authorized here.
2. First prove bounded scheduling/evidence with synthetic tasks and a fake runtime. Reject invalid dependency graphs, preserve decision holds across restart, continue eligible independent work and invalidate stale candidate evidence. This proves logic only, not process containment.
3. Evaluate pinned Symphony as the first live substrate candidate, Paperclip as the main alternative. Reuse maintained tracker/runtime mechanics; implement only missing task/evidence/governance contracts. The catalog contains pinned evidence and limits. No dependency/runtime is adopted by this ADR while PROPOSED.
4. Separate deterministic readiness, locks, budgets, leases and approval checks from model planning/implementation. ACCEPTED binds a founder decision to a candidate; merge is a separate human act. A completed model turn or closed tracker issue cannot satisfy a prerequisite by itself.
5. Protect reviewer artifacts and acceptance criteria outside builder write authority. Use exact candidate heads and fresh independent contexts; consequential changes need cross-model review where available, with missing diversity reported honestly. Reuse existing findings schema and development loop.
6. Require OS/credential/network containment for live execution, including descendants/hooks/package scripts. A worktree, path promise or hash is not a security boundary. Bound retries and costs, preserve unknown outcomes, revoke/fence old workers before reassignment and test stop failure.
7. Learning proposals are versioned, evidence-linked and evaluated on protected held-out tasks. The learner cannot promote itself or edit its evaluator, governance or permission boundary. No weight training or silent self-replacement.

## Acceptance and evidence

The execution contract defines adversarial fixtures. Demonstrate blocked A with independent C progressing, B waiting for the required accepted artifact/integrated commit, restart without lost holds, stale evidence refusal, bounded attempts, cancellation and no duplicate effects. A live trial additionally proves actual containment and independent artifact ownership. Compare ordinary assisted development with the bounded workflow on matched tasks, including setup/maintenance and founder review time; 1.5–2× is a hypothesis, not a promised gain.

## Alternatives and reversibility

A new general orchestrator is rejected without a measured gap. Installing Symphony and Paperclip together adds competing control planes. Paperclip becomes the preferred comparison if Symphony adaptations amount to rebuilding durable scheduling. LangGraph/Temporal remain alternatives for demonstrated persistence/scale needs, not additional layers by default. Remove the optional coordinator/adapter and separate synthetic state to reverse the experiment; personal memory and Git remain intact.

## Decisions still required

Approve the detailed contract and chosen live runtime/version; containment mechanism and scoped identities; permitted repository/data/provider disclosure; finite spend/time budgets; protected evaluator/reviewer ownership; criteria for real-project trial and configuration promotion. No silence, issue label or timer supplies those approvals. UI, existing reliability work and offline synthetic experiments can continue while those decisions wait. No merge or settings change is authorized by this document.
