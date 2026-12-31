# Focused operational milestone — implementation and acceptance

Checkpoint: **2026-12-02**. This continues reviewed core PR [#29](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/29) at `229fce5` and combined PR [#30](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/30) at `6334010`. It does not reopen the completed [historical reconciliation](REPOSITORY-RECONCILIATION-2026-12-01.md). Primary product order: one usable application, non-sensitive contextual continuity, one governed Builder loop, then independently verified sensitive-personal use. Security engineering proceeds in parallel.

**Acceptance is incomplete.** Source changes and tests do not establish current provider operation, package admission, durable conversations, live visual quality, an autonomous Builder loop or a passed Security Gate. The Constitution remains unratified; Strategic Slack / Capacity Sovereignty remains proposed. No final merge, primary-app replacement, paid request, Keychain activation or personal-data import has occurred in this milestone.

## Candidate and review evidence

Current joined application source is `3d9a27dc3139bae6aa896653a19818ab7529cbc3`, branch `codex/operational-milestone-20261201`. The five implementation commits after `6334010` are:

| Commit | Implemented change | Verification and acceptance limit |
|---|---|---|
| `e9926d9` | Gather and validate launch credentials before stopping the current process; install browser/native CI and reject skipped browser suites | Independent review found a credential-byte failure, fixed below. CI source is implemented; new Linux execution must still be observed |
| `5a45377` | Same versioned Sovereign application identity in single-question and conversation context for every adapter; status exposes version/hash | Independent PASS: 318 focused tests and 20 intercepted wire scenarios. [ADR-0013](../adr/0013-application-identity.md) remains proposed pending founder acceptance; model understanding is untested live |
| `909c895` | Reject NUL, controls, spaces and non-ASCII credential bytes before stopping a working instance | Original P2 finding preserved; independent remediation PASS, 33 launcher tests |
| `63bfe33` | Content-free strict SQLite text failure and fixed HTTP409, cherry-picked from `74e380f` | Independent PASS: 848 related tests plus malformed-text/real-server probes. No repair or offline recovery; affected Forget still refuses safely |
| `3d9a27d` | Extend Benchmark0003 with frozen external inputs and legitimate no-source/false-admission metrics, from `40fa24b` | Separate-session review PASS, 47 focused tests and an independent metric/output probe. Production ranking unchanged; no package or blind evaluation result yet |

Fresh combined regression at `3d9a27d`: **1,251 passed**, including **108 Chromium scenarios**, one existing Starlette/httpx deprecation warning, 186.71 seconds on Python3.12/macOS. Earlier source `909c895` passed 1,197 plus six native visualization checks; those are separate runs. New Linux/Node22 CI is not inferred from local Node24 evidence. See [browser CI contract](BROWSER-CI.md).

Reviewer-owned [implementation findings](../reviews/evidence/2026-12-02-milestone-review/README.txt), [retrieval review](../reviews/evidence/2026-12-02-retrieval-review/findings.json) and [D15/N2 policy findings](../reviews/evidence/2026-12-02-d15-n2-policy/d15-n2-findings.json) remain attributable. The implementation bundle is a reviewer-authored public sanitization, with original hashes and provenance retained. Separate sessions are established; actual backend identity/model diversity is not independently attested.

## A. Runtime and provider configuration

The observed defect is separate process state plus environment-only secret custody. Non-secret model selections persist in the launcher state file. A newly started preview does not inherit keys from another server; a selected-provider restart constructs a fresh environment and can omit other providers. Repeated hidden prompts therefore do not provide durable configuration. No process environment or secret value was read to diagnose this.

| Instance | Reconstructed or pinned source | Observed provider state |
|---|---|---|
| Primary8765 | Exported operational `d59c1c8`, build identifier `6bf9793f1cd5a5583fa2643ed6be89ecfe3ce4b1e4ac5c2bccb9c70310ac848a` | OpenAI configured but unverified, selected `gpt-6.2-sol`; Anthropic/Kimi selections retained but credentials absent |
| Existing UI8766 | Owner's launch at `984c975`; backend source unchanged through `b8d3ddc`, static files subsequently changed on disk | Build reports unidentified; all generative credentials absent. This is reconstructed provenance, not an immutable exact-head launch receipt |
| Admission review8767 | Credential-free Git export of `3d9a27d`; 97 source files, bootstrap, listener and actual vault binding independently checked | No generative provider configured; empty separate non-sensitive project vault, admission awaiting explicit approval |

These are dated observations, not continuing health monitoring. No primary process was replaced. The launch repair preserves a working instance when credential collection is cancelled or invalid; it does **not** yet provide Keychain persistence. An isolated, unactivated Keychain proposal is being prepared on `codex/milestone-keychain`; native compilation and real ACL/prompt behavior are unverified. File-based same-user Keychain access is not a malware boundary. Activation requires exact reviewed code, explicit device-test authorization and independent on-device results.

Configured credentials, discovery results, model selection and successful generation are different states. Do not silently substitute a provider/model. Existing Anthropic/Kimi single synthetic successes and the founder's OpenAI confirmation remain historical evidence; they do not certify the current previews. Kimi continuation remains refused under the existing reasoning-state contract. A new bounded paid evaluation and exact disclosure approvals are required for model availability, usage, streaming/retry/switching, reasoning and live native visuals. No fixture may stand in for a failed live response.

## B–D. Identity, knowledge, persistence and evaluation

Application identity is reviewed source policy, separate from imported untrusted documents. Exact final instructions remain previewed and token-bound; changing identity after preview invalidates consent. The supplied ten knowledge documents were checked against the pinned candidate, hashes and size bounds. They remain dated source material; no rewrite, authority promotion or ingestion occurred. README, manifest and evaluation prompts are excluded from ordinary memory.

A dedicated empty project vault was created outside Git/known sync locations with new0700directory/0600file, without changing existing permissions. Independent checks verified all canonical tables empty, source/runtime binding and all ten planned source/body hashes. The exact capture plan adds a footer so the existing API's outer-whitespace trimming cannot remove source trailing newlines. Local technical preflight passed; owner discipline and exact ingestion approval remain pending. Plaintext storage, unauthenticated local APIs, same-user access and unverified host backup/sync remain explicit Threshold2 residual risks. Private paths and admission receipts stay outside public Git.

D15 amended ADR-0007 revision2 passed independent specification consistency review with30 paper-model cases. Detailed founder ratification remains pending; those cases are not production resolver tests. N2 first-private-forward-only classification and contiguous eligible cloud-history suffix rules await founder confirmation. Then implement D15 separately, followed by one reviewed A2/T3 in-vault migration. [Security completion register](SECURITY-COMPLETION-REGISTER.md) records the concrete dependencies. Durable conversation history is not authoritative memory; no parallel store, compiler or claim lifecycle is introduced.

Benchmark0003 now accepts frozen external corpus/query/alias inputs and honest no-relevant-source metrics. Default committed artifacts remain reproducible. The prior first-use1/6 paraphrase result is still unresolved; neither an evaluation extension nor identity instructions improve ranking by themselves. Package smoke tests and separately authored frozen blind cases follow admission. No tuning on held-out questions. Persistent/portable artifact retention remains a separate contract; native visual controls remain transient, executable artifacts developer-only and explicitly invoked.

## E. Builder and preserved architectural intent

The [Builder capability matrix](BUILDER-CAPABILITY-MATRIX.md) and [original history/specifications](BUILDER-HISTORY.md) remain canonical. A real offline `devcontext` compiler candidate now exists at `6623163`, branch `codex/milestone-builder-compiler`, after `a56dec9`. It follows the archived revision4 pipeline and proposed technical defaults; it is separate from the personal Context Compiler and WP-6 ledger. It has not yet joined this application branch or completed independent review/full AT-1–AT-23 acceptance. Structural implementation is authorized by the focused milestone; L0 protocol ownership and budget decisions still gate comparative experiments, not reversible offline implementation.

No throughput improvement or autonomous run is claimed. Historical WP-6 assisted tasks C/D2 remain assisted evidence. Actual Codex/Claude execution still needs authenticated agent/reviewer identity, OS/filesystem/process/credential/network containment, enforced spending and execution limits, cancellation/recovery, independent review, bounded repair and founder acceptance. Worktrees do not satisfy those boundaries. Installed CLI presence is not authenticated runtime proof; no container/Claude runtime was installed or granted permissions. Builder never receives the personal vault.

Research, critique, multi-model collaboration, reusable workflows/software/dashboards, persistent provenance and future voice/computer/hardware integration remain Builder responsibilities. Second-brain L3/L4, optional Obsidian snapshots, context compilation and long-term hardware plans are preserved; none is silently removed or declared implemented by this narrow milestone.

## Integration and rollback

Remote inspection reconfirmed `main=f8457a4`, PR29 draft at229fce5 targeting main, and PR30 draft at6334010 targeting PR29's branch. No merge occurred. Reconcile each dependency against the **actual merged base**, rerun required checks and obtain exact-head review before subsequent integration. Do not retarget PR30 as if PR29 had merged.

Temporary publication through `solnoctua` remains limited to the authorized workstream; D-F identity separation is unchanged. Founder-authored PRs cannot receive the author's approving review. Persistent ruleset bypass and reviewer eligibility still require founder action; no settings or permissions were changed. Proposed ADR acceptance is not inferred from tests or publication.

These application changes need no database migration. Revert their scoped commits or return to6334010, invalidate old previews, and leave the primary source/vault untouched. The empty review instance can be stopped independently. A later non-disposable A2 migration requires a tested protected backup/recovery and explicit rollback contract; Git revert alone will not reverse new personal state.
