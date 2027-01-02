# ADR-0014 — Saved conversations in the vault (T3, schema 6)

- Status: **PROPOSED.** This is a Tier 2 schema, storage and deletion contract. It needs an independent audit before any
  merge. It is implemented on the local branch `vela/wp01-identity-usability`, which is not published.
- Date: 2026-12-05.
- Decision owner: founder. The founder decided on 2026-12-05: "if I close the tab I should be able to see the chats I
  was using, say yesterday", and asked for archived conversations that can be reopened. This applies the T3 direction
  chosen on 2026-11-28 (ADR-0008 §7).
- Amended by: [ADR-0020](0020-backups-with-conversations.md) (PROPOSED): backups contain conversations, and a trusted restore no longer
  deletes the ones in the target. The *Export and restore* row below describes the behaviour before it.
- Amends: ADR-0008 §6 ("this slice persists nothing") and the T1 behaviour in §7. Supersedes, for conversation
  transcripts only, ADR-0005 §3 class 7 ("query text is never persisted") and ADR-0004 decision 6 ("model answers
  are never persisted automatically"). The reconciliation is below.

## Decision

**Versions** (`PRAGMA user_version`): 5 = the ADR-0006 schema; 6 = this schema. Schema 6 is schema 5 plus three
conversation tables, one index and two triggers, and since 2026-12-31 the one-row table `restores` (*Repairs*, 5). The migration is additive and runs in one transaction: 5 → 6, and
0 → 6 or 4 → 6 together with the existing steps. No existing table, trigger, index or row changes. Tested by
`tests/test_saved_conversations.py::test_schema_5_vault_migrates_additively_to_6` and the extended schema 5 tests.

### Answers to ADR-0008 §7

| Question | Decision |
| --- | --- |
| Threads and messages | `conversations` holds the id, an optional manual title (1–120 characters), the count of turns cleared by Forget, created/updated times and an optional `archived_at`. `conversation_turns` holds one completed exchange: the message (≤16,000 code points), the reply (≤400,000), the provider, model, reported model and usage, the `items` the reply was compiled with (id, type, role, label and pinned flag; never their text), and `seq` |
| Conversation versus memory authority | A transcript is never memory, authority or evidence. As decided on 2026-12-05, it was not a retrieval source and was sent only as the earlier messages of ADR-0008. **Since ADR-0015 (PROPOSED)** passages of saved exchanges are also recalled into the context, labelled as earlier conversation, and shown in the preview |
| Classification of model output | Replies stay model output, attributed to provider and model. They become memory only through a governed contribution workflow (PR E), never by being saved |
| Sensitivity and retention | Transcripts are kept until the person deletes them or Forget removes them; there is no automatic expiry yet. They live in the same vault file under the same Security Gate limits: non-sensitive data only, no at-rest encryption |
| Who writes a turn | **Only the server**, inside `/api/ask`, after a reply completes, from the bundle it compiled. A client cannot submit a turn or its dependencies, so it cannot leave out a dependency that Forget must reach. Nothing pending, under review, interrupted or failed is stored. A streamed reply is stored after the provider's `done` event, before the browser receives it |
| Atomic deletion of known dependencies | `conversation_turn_refs` names every record and claim a stored reply was compiled with (`included` only). Forget, claim deletion and a trusted restore delete every exchange that used the item, and those resting on one of these whose own text repeats it, in the transaction that writes the tombstone (`Vault._forget_exchanges`, ADR-0015 decision 6). The triggers `conversations_forget_record` (on `tombstones`) and `conversations_forget_claim` (on `claim_tombstones`) stay as the storage layer's own guard. **Their limit:** a tombstone written by raw SQL reaches only exchanges that hold a direct reference, and the later ones of the same conversation; not exchanges in other conversations that quote them |
| Indirectly derived content (§6.2 suffix rule) | **Narrowed on 2026-12-31** (ADR-0015 decision 6). Every turn that used a forgotten item is deleted. A later turn is deleted when its own text repeats the item, or when the person asks for everything; otherwise it stays. The conversation's manual title is cleared and `cleared` counts the removed turns, so the interface can say what happened. Turns that only *listed* a forgotten item were never stored with it, because item text is not stored |
| Fence for a change during a call | Before storing, in the write transaction, the server checks everything the reply was written from (*Repairs*, 2). If any of it is gone, nothing is stored (`saved: {stored: false, reason: "forgotten"}` or `"history_changed"`) |
| Export and restore | *Until 2026-12-31; replaced by ADR-0020, which backs conversations up and keeps those already here.* **Backups never contain conversations**: the backup format names its tables, and format 3 is unchanged. A trusted restore **deletes every saved conversation** in its own transaction (founder decision of 2026-11-29). An untrusted import adds no tombstones and leaves conversations alone |
| Storage bounds | Per-field CHECKs above. The number of conversations is not bounded yet; listing is a single query |
| Historical corrections | A correction supersedes a record without forgetting it, so saved turns are kept. A reopened turn shows the current stored row for each item, read from the vault, never a stored copy |
| Deleting one conversation | `DELETE /api/conversations/{id}` deletes the row; turns and refs cascade. `secure_delete` is on for every operation connection. No claim is made about WAL, backups or the filesystem |
| Deleting one exchange | **Remove** (`DELETE …/turns/{turn}`) deletes that turn and clears the manual title (founder decision of 2026-12-04). What it depended on passes to what rests on it (*Repairs*, 1) |
| Deleting a source cited by many conversations | One tombstone fires the triggers once, and every conversation is purged in the same transaction |
| Cached summaries and derived indexes | None. Titles are derived in the interface from the first message, or set manually |
| Reconciliation with "query text is never persisted" | That rule keeps retrieval queries, query vectors and terms from being logged as a side effect of retrieval, and it **still holds**: no term, vector, preview, token or receipt is stored. What is stored is the person's own conversation, kept because they asked for it, under Forget and delete. The same reconciliation applies to ADR-0004 decision 6 for replies |

### Archive

- **Archive** hides a conversation from the main list. It stays reopenable from **Archived** and can be deleted from
  there.
- **Delete** erases a conversation entirely.
- Neither changes memory.

### API

All endpoints are same-origin and loopback only. They were unauthenticated when this was written; since ADR-0019 (PROPOSED) each needs a token.

- `GET /api/conversations` lists conversations with their id, title, `cleared` count, times, `archived_at`, turn
  count and the first 200 characters of the first message.
- `GET /api/conversations/{id}` returns the turns, with their items read from the vault now.
- `PATCH /api/conversations/{id}` takes `{title?: string|null, archived?: bool}`.
- `DELETE /api/conversations/{id}` and `DELETE /api/conversations/{id}/turns/{turn}` delete a conversation or one
  exchange.
- `/api/ask` takes the optional `conversation_id`, `turn_id` and `replaces` (regeneration). They are never
  sent to a provider. When written they were storage metadata only; since ADR-0007 §20 and ADR-0015 the conversation id also
  decides which history may be sent and which conversation recall leaves out.

## Consequences and risks

- **Rollback.** Software at schema 5 refuses a schema 6 vault ("newer than this software supports"). The VELA
  candidate runs on a copy of the founder's earlier vault, so rolling back to the earlier instance uses its untouched
  schema 5 folder. Anything created in VELA stays in the VELA folder.
- **Retention grows.** Saved conversations accumulate until deleted, and the vault now holds model output. Forget
  coverage depends on `included` being complete. It is complete by construction, because the server writes it from
  the bundle.
- **Local clients without a token** could read and delete conversations when this was written. ADR-0019 (PROPOSED) closed that; the owner's own processes still can.
- **A reply stored but not shown.** If the person presses Stop after the provider finished but before the browser
  receives `done`, the turn is saved, and it appears after a reload.

## Validation

- `tests/test_saved_conversations.py` covers:
  - saving, ordering and hydration;
  - nothing saved without a conversation;
  - Forget suffix and title cleared in one transaction;
  - claim deletion;
  - the forgotten-during-call fence;
  - streamed replies saved only when complete;
  - regeneration replacing a turn;
  - title, archive, Remove and Delete, with no rows left behind;
  - id validation without echo;
  - backups without transcripts, and restore clearing conversations;
  - the additive 5 → 6 migration.
- The schema 5 migration tests and `test_policy_invariants.py` are extended: 46 triggers, schema 6 documented here.
- The browser tests exercise saving, reload, archive and delete through the real interface.

## Repairs of 2026-12-31

From the reviews of PR 35 and PR 36 and of the lineage work, each reproduced by a failing test. These repairs did not change the schema version, which was 6 then; repair 5 adds one small table.

1. **Removing, regenerating or deleting an exchange does not free later ones.** Later exchanges were written with it as
   history and can repeat a memory they never retrieved. Before it goes, its references pass to the exchange after it (and,
   for a cloud exchange, to the next cloud one) and to those that quote it, together with the names of what it rested on
   (`Vault._remove_turns`, ADR-0007 §20). The tab hands them on too. One case is stricter than it needs to be: removing a
   *local* exchange that used a sensitive item restricts a cloud exchange directly after it to this device.
2. **The save fence covers everything a reply was written from:** its items, the exchanges it quotes, the exchanges sent as
   history, and the conversation itself. `conversation_revision` is read before anything is compiled. It changes when
   Forget clears part of the conversation, when the conversation is created or deleted, and when a trusted restore runs.
3. **A tab with old history cannot send it.** A request that names its conversation may carry only exchanges saved in it
   (`unsaved_history`, ADR-0007 §20).
4. **After a Forget the tab clears the same exchanges as the vault,** because the server names each one it removes. Titles
   and first messages of conversations that are not open are dropped, read again at once, and stay blank if that fails.

5. **The restore counter is in the vault** (table `restores`, one row, one number), so a restore by another process also
   refuses a reply in flight. It is made with schema 6 and added when a vault from an earlier draft of it is opened. It is
   not in backups, because it says something about this file only.

## Repairs of 2027-01-02

From the third audit by a different model and a fresh review of its repairs. The schema version stays 8.

1. **Two small tables** are made when a vault is opened: `removals` (one row, a number that grows with each deletion, Forget and
   trusted restore that removes something) and `kept_by_forget` (the exchanges that a Forget kept, each with the number of that
   Forget). They replace marks that were only in the memory of one process, so a second process that writes to the same
   vault cannot save a quotation that a Forget cleared. They hold no text and are not in backups.
2. **Open pages find out by themselves.** Each page asks for that number (`GET /api/changes`, ADR-0019) every second on the
   computer and every four on a phone. When it grew through someone else, the page drops what it shows and reads it again. A page that is
   asleep or offline does this when it can ask again.
3. **A finished request is not sent twice.** A turn id that is already saved is refused before any call.
6. **Position numbers stay small.** A restored conversation whose numbers exceed 2³¹ is numbered again in the same order,
   and `cleared` is capped there, so the next reply and the next backup always work. A vault that already holds such a
   number is repaired when it is opened.
7. **A preview without a conversation id cannot carry history to a cloud model** (`unsaved_history`): nothing says what
   that text was written from. The page always sends the id.
8. **A removed exchange stays removed** ([round 3](../reviews/2026-12-31-pr36-attack-round3.md)). A reply that would replace an exchange deleted meanwhile is not saved, and
   deleting an exchange stops the reply that regenerates it. A request already answered and saved is refused when it
   arrives again, before a provider is contacted. A page picture is compared by content, so a removed picture is not
   taken for another of the same name.

**Tests:** `tests/adversarial/test_pr36_audit_round3.py`, `tests/test_saved_conversations.py`, `tests/adversarial/test_lineage_sensitivity.py`, `tests/adversarial/test_pr36_audit_round2.py`, `tests/browser/test_chat_ui.py`.
