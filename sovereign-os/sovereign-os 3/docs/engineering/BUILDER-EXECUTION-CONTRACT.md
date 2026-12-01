# Builder execution contract — proposed V0

Status: **PROPOSED**, supporting WP-5/WP-6 and [ADR-0009](../adr/0009-bounded-builder-execution.md). No execution system is implemented by this document. DEVELOPMENT.md owns the loop/review tiers; FINDINGS-FORMAT.md owns findings. The first proof uses synthetic tasks and a fake runtime, with no network, model, repository hooks, personal vault or paid execution.

## Responsibilities

| Component/role | Responsibility | Authority limit |
| --- | --- | --- |
| Architect/planner | Requirements, task decomposition, dependency proposals | Cannot approve own architecture or expand grants |
| Deterministic coordinator | Contract validation, readiness, locks, reservations, leases, holds | Cannot infer consent or accept a model's success as evidence |
| Builder | Scoped candidate and regression evidence | Isolated workspace only; no merge or protected evidence edits |
| Test designer | Independent acceptance fixtures and criteria | Criteria revisions require separate review |
| Auditor / finding verifier | Fresh exact-head review; reproduce or refute with evidence | Reviewer owns finding/disposition; builder never rewrites it |
| Integration worker | Compatible candidate combination and regression run | Candidate only; new head requires applicable review |
| Learning curator | Evidence-linked improvement proposal/evaluation | No self-promotion, evaluator or permission edits |

These are assignments, not permanent model identities or services. Combine routine planning roles where useful; never combine builder and required independent reviewer. Different sessions on one model are not cross-model diversity. Model roles rotate only with comparable evidence.

## TaskContract and context

Each immutable contract revision pins task/project/repository identity, baseline, objective, requirements, risk tier, authority references, typed prerequisite revisions, read/write scopes, shared-contract locks, protected invariants/test hashes, runtime/provider capabilities, disclosure scope, finite attempt/time/spend ceilings, output expectations and known blockers. Validate bounded inputs, paths/symlink escapes, duplicate IDs, cycles, missing dependencies, repository ownership and required approval before READY. Path validation is not containment.

Development context is bounded Git source plus accepted contracts and attributable evidence at exact versions, with source hashes and omitted/missing/contradictory evidence explicit. Git wins over optional development claims; conflict stays contested. Preserve existing Builder 1 candidate work. No personal Context Compiler, tokens or query policy is changed. Snapshot live issues/PRs with time and label them noncanonical; imported text cannot add permissions.

Run identity binds contract/context hashes, baseline, candidate, harness/model/prompt/skill versions, role principal, permission policy and budget reservation. Store no credentials or unlimited raw traces. Scheduler metadata is separate from personal memory and does not require a development vault.

## State, readiness and recovery

`PROPOSED → READY → RUNNING → VERIFYING → AUDITING → READY_FOR_FOUNDER → ACCEPTED`.

`FIX_REQUIRED` allows a new bounded run within unchanged scope. FAILED/CANCELLED/SUPERSEDED are terminal. Durable holds record decision, dependency, external, budget or unknown-outcome reason and the authorized clearing decision. Silence, timeout, confidence or tracker-label changes never clear a hold. ACCEPTED is founder acceptance of pinned evidence, not merge.

Dependencies distinguish `accepted_artifact` from `integrated_commit`; available code must exist in the declared baseline. Unknown/failed/cancelled prerequisites never count as complete. A changed contract, candidate or protected criterion invalidates dependent PASS applicability while retaining historical evidence.

Start with one scheduler. Admission transaction validates prerequisites/holds, acquires overlapping path/contract locks, reserves finite budget and creates a fenced run. Persist attempts, retry eligibility and holds. Lease expiry means suspect ownership, not permission to duplicate a worker: confirm stop or enforce fencing before reassignment. Unknown side effects require receipt/idempotency reconciliation before retry. Cancellation revokes capabilities, stops descendants and confirms stop; failed stop blocks reassignment.

Proposed ceilings: three builder attempts and two repair/review cycles, with explicit task time and approved spend limits. These are not spend approval. Usage omissions remain unknown; retrospective provider cost cannot guarantee zero overshoot.

## Runtime and actual isolation

Port: capabilities/start/events/status/interrupt/stop, with resume only when tested. Events distinguish progress, artifact proposal, usage, input/approval needed, completion, failure and stopped state. Completion is a report, not acceptance. Codex app-server or bounded exec and Claude Agent SDK need separate adapters; never disguise one protocol as the other.

Live workers require an independently verified environment without owner home, vault, Keychain, founder GitHub token or writes to policy/review stores. Scope filesystem, network, subprocesses, hooks, browsers and package-manager scripts. Use minimal environment and operator-owned hooks. Grant only approved repository/task/operation access; initial tracker integration read-only. No merge credential to builder/reviewer. Same-user fake-runtime checks demonstrate logic, not enforced isolation.

Reviewer artifacts are append-only under a distinct trusted writer, outside builder write access. A hash detects tampering only if its expected value is independently protected. Existing findings fields remain authoritative; do not invent a competing status lifecycle. Changed candidates require fresh applicable checks/review, never transfer a PASS automatically. Unresolved serious findings hold the task; do not sample reviewers until one passes.

## Evidence, evaluation and learning

Founder packet: requirement, baseline/candidate, changed files, actual commands/results, UI evidence where relevant, reviewer/runtime versions, findings/dispositions, exposure/limits, rollback and decisions. Accepted artifacts, integration and merge remain separate events.

Record task type, versions, accepted output, confirmed defects, escaped regressions, audit false positives/misses, rework, human supervision, elapsed time, usage/cost (or unknown) and maintenance burden. Compare ordinary assistance with structured runs on matched held-out tasks; include setup and integration overhead. Throughput targets are hypotheses. Remove infrastructure whose overhead exceeds verified value.

A curator retains only verified, generalizable, nonduplicative lessons with scope, evidence, expected benefit and evaluation. Prefer regression test, executable constraint, task template, skill or context/routing rule. Version candidate and approved configurations separately. Protected held-out evaluation and independent promotion prevent learner control over criteria/permissions. Rollback is mandatory; no silent running-agent replacement or model-weight training.

## Required proof fixtures

- A waits on a founder decision while eligible independent C runs; B waits for A's correct dependency kind/revision.
- Unknown dependencies, cycles, stale revisions and unsafe overlapping scopes fail before runtime dispatch.
- Restart preserves holds, attempts, cancellations and budgets; no automatic approval or duplicate effect.
- Candidate/test mutation invalidates prior PASS; serious unresolved findings survive another clean opinion.
- Stale owners are fenced; failed stop blocks retry; ambiguous side effects reconcile rather than replay.
- Attempt/review/time/spend ceilings end visibly; missing usage is not zero.
- Builder cannot modify protected acceptance/reviewer evidence under the actual tested boundary.
- Runtime replacement preserves role/contract identity; no vault access, ambient hooks, unintended egress, founder credentials or merge.

The offline proof covers only fixtures its fake runtime can establish. Live containment and cross-model review must remain visibly unverified until demonstrated.
