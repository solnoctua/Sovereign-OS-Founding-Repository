# Bounded execution proof amendment

Status: **PROPOSED Tier 2 implementation contract**, subordinate to ADR-0009,
BUILDER-EXECUTION-CONTRACT.md and DEVELOPMENT.md. The December 1 operational-intelligence
directive authorizes reversible non-sensitive proof work. It does not ratify a live
execution boundary, grant paid access, or authorize merges.

## Scope and continuity

Add only `src/sovereign_builder/`, `tests/builder/`, this amendment and BUILDER-RUN.md.
The independent CLI uses standard-library SQLite, Git and Python tests. It imports
no `sovereign` package and does not read `SOVEREIGN_DB_PATH`, provider credentials,
Keychain, browser sessions or personal memory. Existing non-Builder databases are
refused unchanged. The state file is a separate development artifact, not a personal
schema or development-memory authority lifecycle.

Before implementation, the two November 5 workspace repositories, their handoff
fixtures and `origin/docs/builder1-spec` at `11affa3c0d58ea288af9d3fcd9366981c0a61626`
were inspected. Available artifacts are the proposed Git-first development-context
compiler contract, benchmark schemas, freeze tooling and handoffs. No executable
scheduler or `devcontext` package was found in those inspected source trees. Preserve
that branch and its independent audits. This proof does not supersede it, copy its
10,000-line specification, or claim its benchmark results. It uses the existing
five-field handoff principle and exact Git commits; compiler integration waits on
that separate package's acceptance.

## Historical initial substrate attempt (superseded as current status)

The following records the initial environment check, before a working Elixir/Mix runtime became available. Subsequent actual executable evaluation and independent repair review are recorded in the [Builder history](BUILDER-HISTORY.md) and [reconciliation](REPOSITORY-RECONCILIATION-2026-12-01.md). Symphony pin `be10a1b` was executed with synthetic workers; repair `a0030ed` passed 64 adjacent checks with one exclusion. It remains unadopted; no autonomous coding-provider execution or full upstream validation is implied.


Symphony checkout `be10a1b79df723d6d7612b5651c8522704dafb2e` was inspected locally.
Attempting `mix test` on December 1 exited **127: command not found: mix**. Neither
Elixir nor Mix is on PATH. The host has Codex CLI `0.162.0-alpha.2`; its official
`exec --help` advertises structured JSON events, isolated execution policies and
ephemeral sessions. Version/help inspection makes no model call. Claude Code,
Docker and Podman are absent from PATH. `sandbox-exec` exists but has not been
validated as the complete coding-agent boundary. No credentials were inspected.

Therefore task intake, tracker scheduling, recovery, cancellation, execution,
budgets and review integration were **not executed in Symphony**. The prior pinned
source analysis remains source evidence only: its in-memory scheduler/re-poll
recovery does not supply Sovereign's durable holds, dependencies and review ledger.
No Symphony worker performance or cost result is claimed. Paperclip has not been
executed here either, so no empirical winner is declared.

Decision for this bounded increment: retain Symphony as the first live substrate
candidate, with Paperclip as the main alternative if maintaining durable scheduling
would require rebuilding that substrate. Implement only the small Sovereign-owned
contract/evidence proof needed to exercise requirements independently of a blocked
runtime. This CLI is not a new always-on scheduler service, tracker, general agent
framework or replacement for either maintained project. Live adoption remains open;
installing a second platform now would not prove a safe execution boundary.

## Exact proof boundary

Immutable task contracts pin a synthetic repository, baseline, acceptance text and
protected paths, scopes, locks, dependencies, skill identifiers, attempts and time.
One SQLite admission transaction checks readiness and reserves a fenced token. It
records original events append-only, keeps explicit founder holds, preserves unknown
worker outcomes and requires stop/effect reconciliation before retry. Coordination
continues for independent tasks. Review PASS requires passing deterministic checks
on the exact candidate, independently attributed review and no unresolved serious
findings. A changed workspace prevents a current acceptance packet. Acceptance is
not integration or merge. Original evidence is never rewritten by a repair.

The independent-review boundary is operational: a trusted operator imports an
artifact after checking its independent origin. The ledger cannot authenticate
string principals or protect itself from the same OS identity. It must never be
passed to workers. A worktree does not prevent reading the owner's filesystem,
Keychain or ambient credentials. Consequently direct Codex/Claude launch remains
BLOCKED and manually assisted task handoffs are clearly labeled. Unknown usage and
cost remain null; paid execution is not supported. No self-promotion operation
exists for candidate lessons, and criteria cannot be edited through the CLI.

## Acceptance and reversal

Required checks are the Builder tests, source compilation, `git diff --check`, and
independent exact-head review. Adversarial tests include founder/dependency holds,
parallel eligibility, overlap locks, cycle/unknown prerequisite refusal, atomic
intake, restart, stale workers, cancellation, finite attempts/time, real Git
workspaces/test execution, rejected protected-test edits, stale-head reviews,
retained unresolved findings, repair and candidate lessons. A live trial separately
needs containment, scoped credentials, approved disclosure/budget and runtime stop
proof; neither a mock nor an assisted handoff satisfies those checks.

Rollback removes this optional package and its separate disposable ledger/worktrees;
no personal state, migration, provider contract or application route changes. Keep
original review evidence when discontinuing a proof. The Security Gate remains
**NOT PASSED**. Property OS and Company OS are untouched.

## Independent review remediation

The independent Builder review at `8bb18b3` confirmed F-1 (ignored unchecked Python
bytecode could replace protected tests) and F-2 (confirmed-finding lessons could
precede regression verification). Original reviewer artifacts remain reviewer-owned.
The repair executes a fresh exact-blob tree, compares worker contents independently
of Git ignore/index flags, refuses contaminated trees without deleting evidence,
and detects test-tree mutation. Confirmed-finding lessons now require the current
attempt's later passing test receipt and independent accepted fix resolution; the
stored lesson binds both event IDs. Regression tests execute the forged unchecked
bytecode failure mechanism, assume-unchanged/skip-worktree masking, archive attribute
traps, test-tree mutation and premature/stale lesson attempts. These repairs remain
subject to independent exact-head re-review and do not establish OS containment.
