# V0 Security Gate — before storing actual private life data

**Current status: NOT PASSED. Synthetic or intentionally non-sensitive demonstrations only.**

## Current concrete protections

- Loopback-only server (`127.0.0.1:8765`). Every `/api` route needs a token, except the one that opens a session with a one-time code ([ADR-0019](adr/0019-local-session-token.md), PROPOSED). `Host` must name this computer and the port in use, a browser request must come from exactly that address, and writes are JSON only.
- API keys read from environment variables rather than database or code. Repository hygiene: a root `.gitignore` excludes vault DBs, Python caches, environment files and common key formats; the previously tracked prototype `data/sovereign.db` and `__pycache__` artifacts have been removed from the current tree, and CI checks tracked paths. This is **not** a secret scanner or a Git-history purge. Review `git status` and staged diffs before every commit; if real private data ever entered Git history, treat it as a separate incident requiring investigation and remediation.
- No automatic cloud memory disclosure. Cloud context is compiled locally by deterministic policy (ADR-0004) and sent only under an approval, of the exact previewed bundle or of the conversation (below), and bound by a context token (any relevant change → 409, no provider call). Sensitive records and claims inheriting sensitivity never leave; explicitly selected sensitive records are refused server-side. Cloud prompts carry request-scoped labels (M1/E1…), never durable record or claim IDs. Bundles are not persisted. A conversation turn ([ADR-0008](adr/0008-conversation-threads.md), revision 4 ACCEPTED) also sends the active conversation's earlier cloud exchanges, including replies another provider wrote, only as shown in that exact preview and bound by the token; earlier turns' compiled context is never replayed, and the rules below apply (all PROPOSED). A Forget cannot recall what a provider already received.
  - **Conversations are saved in the vault** ([ADR-0014](adr/0014-saved-conversations.md)), unencrypted like the rest of it, until deleted. Only saved exchanges of the named conversation can be sent as history.
  - **Recall:** passages of earlier conversations can be quoted to a cloud model, also one that did not take part in them ([ADR-0015](adr/0015-conversation-recall.md)). Exchanges that rest on anything sensitive or unknown are never sent. Forget deletes the exchanges that used an item; a related one it kept can still be sent.
  - **Approval can cover a conversation:** the person can approve one provider and model for the rest of a conversation instead of each message ([ADR-0016](adr/0016-conversation-approval.md) lists what still asks again). It ends with the tab.
  - **Forget** removes what used the item and what repeats it. Other related exchanges stay unless the person asks for everything.
- Local evidence mode never calls a model provider.
- Imported content treated as data in prompts. The one external tool is **provider-run web search** ([ADR-0025](adr/0025-web-search-and-files.md), PROPOSED): available by default on the Claude and ChatGPT routes, where the model decides whether to use it (founder's decision, 2026-12-31), switched off per conversation or message, refused on local, Ollama, Kimi and OpenRouter routes, bound into the approval. Sovereign itself fetches no page. Queries are written by separate searcher calls that receive only a short task ([ADR-0031](adr/0031-private-parallel-research.md), PROPOSED). The model that holds private context writes the tasks and cannot search. A task that copies a run of words, an amount, a long number or an address from private material is held back (exact rules in the ADR). A private detail put into other words, a name, a short phrase or words copied from a picture are not recognised: an instruction and the listed tasks are the only mitigations for that.
- Attached files (ADR-0025) are read into text on this computer; PDF pages and pictures also become new JPEGs without the original's metadata, sent on the Claude and ChatGPT routes; PDF, picture and Office files are parsed in a separate process with no environment, a time limit and size limits (not a sandbox: same user, network not blocked). Only that text and those pictures enter a request, inside the exact preview. It is stored unencrypted with its turn and deleted with it.
- Memory claims: ordinary import cannot create approved claims, change or delete local data, or raise an existing claim's support; trusted restore requires explicit confirmation; claim lifecycle, history, evidence identity and links, supersession lineage and Forget are enforced by SQLite triggers for all DML including `REPLACE`/upsert forms (not against schema changes by a process controlling the vault file). **Hidden-rowid defect (found 2026-10-20, Issue #6) repaired in schema 5** ([ADR-0006](adr/0006-rowid-free-canonical-tables.md), ratified 2026-10-31; PR #20, which replaced #10, merged 2026-11-02): the canonical tables have no rowid, so `INSERT OR REPLACE`/`REPLACE` or `UPDATE OR REPLACE … SET rowid` can no longer delete or replace a row without its guard firing, with or without `recursive_triggers`. Claims made before schema 5 are preserved but not authoritative until a human revalidates their surviving evidence, new claims commit their complete evidence set write-once, a vault no backup could restore exactly is refused unchanged (no recovery tool exists yet; ADR-0006 decision 7), and an embedded NUL is refused in the canonical text and identifiers that ADR-0006 decision 6 lists. Legacy records, record tombstones and claim-tombstone timestamps are not covered. This holds against connections; a process that can change the schema or rewrite the file is outside it. Vaults migrated from schema 4 need their approved claims revalidated before they count as approved memory again. (PR #3 first documented the defect.) Exports are single-snapshot and bounded by one shared size limit. See ADR-0003.

## Missing security and reliability protections

- User authentication / device binding and comprehensive browser/localhost threat model. No remote exposure permitted.
- Encrypted vault at rest with key management and tested recovery; OS disk encryption cannot substitute for all application risks.
- Authenticated offline iPhone capture and protected synchronization.
- Consent and disclosure receipts with precise provider policy/retention metadata; sensitive-topic classification beyond a user-chosen label.
- Robust deletion across SQLite WAL, logs, backups, sync, indexes, provider transmissions; secure erasure is NOT claimed.
- Signed/integrity-checked backups (trusted restore currently trusts the file it is given) and authenticated user/device identity for claim decisions.
- Security reviews, dependency scan, input-size/rate limits, error monitoring and more complete adversarial tests.
- Backup of encrypted state plus test of restoration to a fresh Mac.
- **Lineage sensitivity (D15; ADR-0005 deferred it on 2026-10-21):** under ADR-0004 as merged on `main`, the correction or successor of a sensitive record or claim can be eligible for cloud plans. The record-correction API accepts a lower `sensitivity`; a private claim that supersedes a sensitive claim is eligible; and a missing predecessor counts as absent. **Founder direction (2026-11-05):** full transitive, fail-closed inheritance across source records and MemoryClaims (Option C). [ADR-0007](adr/0007-lineage-sensitivity.md) revision 2 specifies it and is PROPOSED, pending independent Tier 2 review and founder ratification. It is implemented on this branch (2026-12-31) and is not certified safe for real private data before that review. Governed declassification (D16) is a deferred future direction ([Issue #25](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/issues/25)), not authorized.

Do not use real sensitive medical/financial/relationship data, third-party conversations, account secrets, or raw personal history until the security gate is passed.

## Proposed second-brain/graph exposure risks — not yet mitigated

ADR-0005 discusses deferred FTS/embedding indexes, typed relationships as structured MemoryClaims (future), and an Obsidian-compatible local Markdown export. One exists since 2026-12-31: vectors of saved exchanges for recall ([ADR-0022](adr/0022-recall-by-meaning.md), PROPOSED), made on this computer, never exported and removed with their exchange. **None is a security control or safe real-data capability.** Generated filenames, note links, graph topology, entity names, vectors, preview snippets and export manifests may reveal private information even without full source text. New derived stores Sovereign manages must be protected, export-scoped and removed on Forget/correction (user-held exports: see below); unauthorized cloud uploads, Obsidian Sync/plugin leakage, residual backups and local UI/API access all require explicit threat models and tests before real personal use. Specific mechanisms to design for (ADR-0005 §6–§7 and §9, OBSIDIAN-PROJECTION §7, §8 and §11):

- **FTS5 deletions** leave terms in index segments, and therefore in the database file, unless the FTS5 `secure-delete` option (SQLite ≥ 3.42) is enabled; `PRAGMA secure_delete` alone does not remove them (reproduced on SQLite 3.45.1 during the 2026-10-19 review).
- **Embeddings are content:** published inversion attacks recover much of the input text from vectors.
- **Retrieval can disclose:** cloud embedding, query rewriting, routing, reranking or extraction would send personal content outside an approved plan.
- **A wider relevance gate is a wider disclosure gate:** semantic retrieval makes more unpinned private items eligible for cloud plans.
- **Exports are snapshots outside Sovereign's control:** an Obsidian export shows the vault as of its snapshot time and is not kept in sync. Forgetting something in Sovereign does not erase exports already made — downloaded ZIPs, extracted folders and their copies — nor Obsidian caches, file-recovery snapshots and trash, OS backups and search indexes, sync services or plugins. The design discloses this in the Forget preview and result, the export report and every exported note, makes a new export reflect its snapshot, and claims no secure deletion of exported or temporary files.
- **Untrusted Markdown is active content:** record or claim text containing links, embeds, remote images, HTML, tags or plugin code blocks would create fabricated graph edges, forged properties or network requests when opened in Obsidian. The design renders all such text inside inert fenced blocks; a zero-network-request native test is an acceptance gate.
- **Graph structure leaks excluded items:** a link, title, filename or navigation entry can reveal a sensitive or out-of-scope record even when its text is excluded. The design computes the authorized node set before any edge, replaces excluded endpoints with a fixed, non-identifying sentence, and verifies every export structurally before offering it.
- **Filesystem writes and downloads:** an export endpoint without authentication would let any local client write files or download every included note; V0 exports are CLI-only, write only a new ZIP or a new folder (plus their own hidden temporary file or staging folder beside it), always refuse Git working trees and existing files or folders, refuse other Obsidian vaults unless explicitly confirmed, and refuse known sync and network locations on a best-effort basis. A later UI download button needs its own threat review.

## Status update 2026-10-22 (founder directive; consolidation)

This section was written before the Issue #6 repair. PR #20, the replacement for #10, updated its first two items; it merged on 2026-11-02 (`99f3026`), so both repairs are on `main`. The PR that changes one of these facts updates this section in the same PR; the facts the code can show (schema version, stated limits, known gaps, what is implemented) are checked against the code by `tests/test_systems_registry.py`.

- **Issue #6 (hidden-rowid replacement):** reproduced on 2026-10-22 against `eeed753`; repaired by schema 5 (ADR-0006, PR #20), including ADR-0003's storage-contract sentence on coverage "with or without `recursive_triggers`", which is now true.
- **Zero-source authority:** `claims.support_of([])` is `orphaned` in PR #20, and authority also requires a committed evidence set. The founder-accepted invariant holds: *a MemoryClaim with missing, invalid, corrupted or insufficiently verified required evidence is never authoritative.*
- **D15 (lineage sensitivity):** *updated 2026-11-05.* The founder approved the direction (Option C: records and claims, fail closed; no declassification in V1). ADR-0007 revision 2 is the Tier 2 policy proposal (PROPOSED), covering transitive lineage, missing and forgotten predecessors, legacy and malformed lineage, correction downgrades, untrusted import and fingerprint invalidation. Implementation is a separate Tier 2 PR. Governed declassification is deferred to D16 (Issue #25). Current behaviour is unchanged and not certified safe for real private data. Threshold 3's "D15 resolved" means implemented, independently audited and ratified, not direction approved.
- **Enforcement claims:** `ARCHITECTURE.md` §14 now states, per mechanism, what K1 and K2 resist and do not resist. SQLite triggers are an integrity mechanism against connections, not a security boundary against processes; the single egress call site is a correctness property of one process, not isolation.

#### Usage thresholds (labels, not permissions)

No threshold is authorized merely by being named. Each requires explicit threat modelling, independent verification and founder approval before any data of that class enters a vault.

| Threshold | Name | Requires (all independently reviewed) | Data permitted |
| --- | --- | --- | --- |
| 1 | Safe synthetic development | Current state | Synthetic fixtures only |
| 2 | Deliberately non-sensitive project use | PR #5 merged; WP-0 reconciled; a separate project vault file; the owner's written discipline that nothing private enters it | Project, study, development and public knowledge |
| 3 | Intermediate private use under disclosed limitations | Issue #6 repair and zero-source rule merged; D15 resolved; bearer token on every `/api` route; vault file mode 0600; FileVault verified on; provider keys in Keychain; encrypted backups with a restore drill on a fresh account; no sync; residual risks written down (journal pages, Spotlight, Time Machine, provider retention) | The owner's own private data; no third-party sensitive content; no account secrets |
| 4 | Trusted lifelong personal data | Threshold 3 plus: app-level or hardware-backed encryption decision; signed backups; device identity and revocation; deletion lifecycle across backups; independent security review of the whole | Full personal life |
| 5 | Governed external actions | K3 broker in a separate process; grants, scoped tokens, receipts, idempotency; adversarial injection tests | Side effects |
| 6 | More autonomous operation | Standing grants with review cadence; budgets; stop controls; measured approval burden; ADR-0005 §10 gates | Proactive agents |

Authentication alone does not pass any threshold. Localhost is not isolation. A loopback model endpoint is not proof of offline operation.

No change to the current NOT PASSED status.

## Founder ratification and deployment limits (2026-10-31)

The founder ratified ADR-0006 (schema 5), its ADR-0003 evidence-integrity amendments and backup format 3, consistent with D-A, D-B and D-C, after the independent Codex Tier 2 audit of PR #20's head `ab51bae` returned PASS (as reported by the founder). The ratification authorizes no use of real data:

- **The Security Gate remains NOT PASSED.** No real personal-data migration and no production SB-2 deployment is authorized.
- **Authority:** a claim has authority only if it is `approved`, its support is `supported` and its evidence-set integrity is `committed`. Claims approved before schema 5, whose complete evidence cannot be proven, stay historically preserved but are not authoritative until a governed revalidation.
- **Invalid states fail closed:** migration and export refuse them and change nothing. There is no recovery tool yet (ADR-0006 decision 7).
- **Backups:** no automatic unmanaged plaintext backup is authorized, and PR #20 adds no mandatory programmatic pre-upgrade export. Before any future non-disposable vault is deployed or migrated, a verified backup and recovery procedure is required.
- **Accepted risk:** Issue #17 (unbounded import timestamps and legacy metadata) is accepted as a separately tracked availability risk for this synthetic-only prototype, not for personal-data production use. Issues #14–#17 remain open.

## Operational reconciliation — 2026-12-01

ADR-0008 revision 4 was explicitly ratified in merge `f8457a4` for the non-sensitive V0 foundation; that act did not pass this gate. Subsequent P1 conversation findings had candidate corrections at `a50d485`, and local independent review found a further valid-JSON Forget-response case. The resulting local candidate `f945c27` has independent PASS and remains unmerged; revision 5 and founder approval remain pending. Main still lacks these corrections, so no cloud-use expansion is claimed. Cross-tab/API Forget remains outside the V0 contract.

Baseline verification: 979 synthetic tests passed on Python 3.12.14 / SQLite 3.53.1, including 41 browser tests. CI success on PR #26 does not cover browser scenarios. No live provider compatibility, private vault, encrypted backup drill or device-security assumption was verified by those tests.

D15 is still unimplemented despite merged proposal PR #13; D16 remains deferred. The public repository and always-bypass RepositoryRole actor_id 5 on ruleset 25374786 require founder governance reconciliation. Bounded Builder direction permits independent development, not access to personal state, sensitive content, founder credentials or unconstrained external actions. Every threshold above retains its requirements.

## Final operational evidence reconciliation — 2026-12-01

The earlier 979-test/f945c27 paragraph is a historical checkpoint. Operational `d59c1c8` incorporates those corrections and later fixes: 1,118 full-suite tests (including browsers), 689 adversarial tests, and bounded independent runtime/frontend/Builder PASS artifacts. Anthropic/Kimi had authorized synthetic live success; OpenAI is user-confirmed working after earlier assistant failures. These observations do not verify production retention, every model, cross-tab deletion, encrypted recovery or private-data safety. The separate UI `b8d3ddc` has exact-head conditional independent acceptance for isolated synthetic testing only; this does not pass the Security Gate or approve later combined changes. See the [reconciliation evidence](engineering/REPOSITORY-RECONCILIATION-2026-12-01.md).

The Security Gate remains **NOT PASSED**. D15 details/implementation, A2 storage, artifact lifecycle and enforced autonomous-agent containment remain outstanding. Publication authorization covers reviewed non-sensitive source and docs under D-F; it does not change any usage threshold or authorize the persistent ruleset bypass.

## Unreadable-text repair candidate — 2026-12-01

The [Issue #15 repair](engineering/UNREADABLE-VAULT-TEXT.md) uses strict, content-free SQLite decoding for migration and operation connections and a fixed HTTP 409 for unreadable stored text. Export and migration retain their existing validity refusals; no malformed text is repaired or silently accepted. This addresses the decoder's content-leaking exception, subject to independent review. An affected record may still be impossible to read or Forget; offline recovery remains unimplemented. Issues #14–#17 remain open, no schema or deletion contract changes, and this gate remains **NOT PASSED**.

## Focused operational milestone checkpoint — 2026-12-02

The [completion register](engineering/SECURITY-COMPLETION-REGISTER.md) records requirements, implementation, independent evidence, residual risks and founder decisions. Issue15 repair `63bfe33` now has independent PASS; malformed-row recovery remains absent. The separate project-vault technical preflight passed, while exact admission and owner discipline remain pending. D15 policy review passed but detailed ratification/implementation remain pending; Keychain is an inactive proposal. No sensitive content or new paid inference was used. The overall Security Gate remains **NOT PASSED**.

## Threshold 3 implementation checkpoint — 2026-12-31

This section supersedes the statements above where they say that these items are missing. The Security Gate remains **NOT PASSED**, and no private data is authorized.

- **Implemented, all PROPOSED:** lineage sensitivity for records, claims, recalled conversations and conversation history ([ADR-0007](adr/0007-lineage-sensitivity.md), policy v1); a session token on every `/api` route and an owner-only vault folder outside Git ([ADR-0019](adr/0019-local-session-token.md)); backups that contain saved conversations ([ADR-0020](adr/0020-backups-with-conversations.md)); a read-only check of the machine ([ADR-0021](adr/0021-threshold3-machine-check.md)).
- **Reviewed:** by separate sessions that did not write the code, using the same model family as the builders. [Findings](reviews/2026-12-31-access-findings.json) and [findings](reviews/2026-12-31-lineage-backup-findings.json). A different model (GPT) audited PR 36 twice on 2026-12-31 and advised against merging both times. The findings of the second audit about storage, access, the machine check and these documents are repaired, with regressions in `tests/adversarial/test_pr36_audit_round2.py`; that model has not checked the repairs yet.
- **Not verified:** anything on the owner's Mac, an encrypted image made by the changed script, and a restore on a fresh account.
- **Backups and exports hold full transcripts.** Forget does not reach backups already made.
- **Forget keeps related exchanges that do not repeat the item** ([ADR-0015](adr/0015-conversation-recall.md) decision 6). The comparison is by words, so a rewording or a translation can remain, and can be sent to a cloud model later. The person is told, and can delete those too.
- **Still required for Threshold 3:** the owner's actions and acceptances in [THRESHOLD3-READINESS](engineering/THRESHOLD3-READINESS.md) section 8. The owner alone approves the threshold.
- **New ways for data to leave or be stored** (web search, files, stored vectors, local models) are separate changes. Each needs the checks listed there repeated before it is used with private data.

## Phone access — 2026-12-31

[ADR-0032](adr/0032-phone-access.md) (PROPOSED) lets a paired iPhone use Sovereign through Tailscale Serve. It is off until the owner turns it on. It replaces "No remote exposure permitted" above for that one path, only once the founder approves it. The gate remains **NOT PASSED**, and the phone changes no rule about which data is allowed. Not verified: a real iPhone, real Tailscale or macOS. Before private data is allowed on the phone, the path needs its own check on the owner's devices and a review by a different model.
