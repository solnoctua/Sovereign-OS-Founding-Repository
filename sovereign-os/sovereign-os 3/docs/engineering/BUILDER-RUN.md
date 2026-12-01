# Run the bounded Builder proof

Status: implementation candidate for non-sensitive synthetic experiments. See
[the bounded amendment](BUILDER-PROOF-AMENDMENT.md) and ADR-0009. No personal-vault
access, paid model calls, automatic agent dispatch, pushes or merges are implemented.
This is a trusted-operator CLI; its argument strings do not authenticate a founder.

From the canonical project directory, Python 3.11+ and Git are sufficient:

```sh
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite adapters
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite intake /absolute/tasks.json --approval 'reference to explicit task authorization'
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite status
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite handoff C --builder 'codex:independent-session-id'
```

The handoff creates a detached Git worktree at the pinned baseline and returns its
lease token, approved scope, contract hash and instructions. The operator gives that
bounded task to an available, already authorized Codex subagent or official coding
agent. **Keep the ledger/review paths outside the agent's instructions and write
scope.** This is a manually assisted bridge, not OS isolation. The built-in Codex
and Claude adapter reports deliberately say BLOCKED: no autonomous start method is
exposed until containment, authentication, disclosure and budget are reviewed.

Repositories must be clean, locally available and deliberately disposable, with a
committed `sovereign-builder-synthetic.json` containing `{"synthetic":true}`. Symlinks
and submodules are refused. This marker is an operator assertion, not a secret
scanner or trustworthy provenance proof. Never point this tool at private projects.

After the agent commits and the operator confirms it stopped:

```sh
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite submit C --token TOKEN --receipt 'attributable execution reference; worker stopped; effects reconciled'
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite verify C
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite review C /absolute/reviewer-owned.json --attribution 'independent reviewer session and original artifact'
PYTHONPATH=src python3 -m sovereign_builder --state /absolute/outside-repo/builder/ledger.sqlite packet C
```

Verification runs Python isolated-mode `unittest discover -s tests -v` with a
minimal environment and finite timeout, from a fresh temporary tree of the exact committed Git blobs, without checkout
filters or `export-ignore`/`export-subst` transformations. The worker tree is compared
directly with those blobs: ignored/untracked files, bytecode, symlinks, missing files
and index-hidden edits are refused without deleting worker evidence. Both trees are
checked after execution. Zero tests, a dirty/changed candidate or test tree, timeouts,
excessive captured output or nonzero exit fail.
Only reviewed synthetic tests may run: the process group cleanup is not a sandbox
and cannot contain a malicious child that escapes its process group. The tool does
not run repository hooks. Worktrees share Git object/configuration storage and must
not be represented as security boundaries. Test output is development evidence;
never run tests that print secrets or private content.

A failed test or unresolved review returns FIX_REQUIRED. A new handoff makes a new
worktree from the **original pinned baseline**, so the builder must carry forward
only the approved previous changes explicitly; this avoids silently importing
unknown side effects. Attempts never exceed the contract's maximum (1–3). Task
worker and verification time accumulates; no spend is authorized. Usage and cost
are unknown (`null`), never invented as zero.

Every review pins the exact candidate and follows the existing finding field names.
The envelope has `candidate`, `reviewer`, `verdict` (PASS/FAIL), `findings`, and
`resolutions`. Findings have the fields from FINDINGS-FORMAT.md and original
`builder_response: []`. The operator imports original reviewer evidence unchanged;
the ledger records its hash, attribution receipt and full original document.
A later review cannot remove an unresolved finding by omission. An independent fix
resolution names `review-sha256:F-n`, sets `status: fixed` and
`independent_disposition: accepted`, and supplies reproduction evidence for the new
candidate. Deferred P2s conservatively remain blocked in this proof. A different
reviewer string is not proof of identity; verify attribution outside this tool.
Original events and task contracts resist ordinary SQL edits through triggers;
this does not resist someone who owns the database file or can change its schema.

Founder acceptance is a separate explicit `accept TASK --candidate SHA --decision
REFERENCE`; it never merges. `authorize TASK --decision REFERENCE` clears a founder
hold only. No timeout or silence does so. Prerequisites mean founder-accepted
artifacts, **not integrated commits**: code dependencies requiring integration are
unsupported and must remain blocked until a new contract pins the integrated base.

`cancel TASK --reason TEXT` immediately revokes completion eligibility. For a live
lease it becomes CANCEL_PENDING and retains locks. `expire` marks expired leases
STOP_REQUIRED without reassigning work. Only `stopped TASK --token TOKEN --receipt
TEXT`, after independently confirming the worker/descendants stopped and effects
are reconciled, releases the lock. There is no automatic remote kill capability.
Restart reopens the same ledger and preserves holds, attempts, receipts and tokens.

`lesson TASK --finding REF --regression EVIDENCE --proposal TEXT` records a candidate
lesson from either a confirmed reviewer finding (`review-hash:F-n`) or failed test
receipt (`tests:event-sequence`) followed by the current attempt's passing regression
evidence. A confirmed finding also requires a later independent accepted fix
resolution for the current candidate. Lesson records bind those event IDs and the
candidate; a text claim cannot substitute for a test run or fix resolution. There is
no automatic lesson approval or permission/criterion change operation. Independent
curation remains a separate review. Skill versions and baseline/candidate are in
contracts/receipts; costs and unmeasured outcomes remain unknown.

Run the deterministic adversarial coverage:

```sh
PYTHONPATH=src python3 -m pytest tests/builder -q
```

The tests explicitly label scripted agents/reviews as fixtures. They cover blocked
A and dependent B while C/D progress, overlapping scopes and shared contracts,
leases/cancel/restart, bounded retries, stale head refusal, failed tests, independent
review identity, retained serious findings, repair and candidate lessons. They do
not certify autonomous runtime execution, spend enforcement or OS containment.
