# ADR-0014 — Saved conversations in the vault (T3, schema 6)

- Status: **PROPOSED.** This is a Tier 2 schema, storage and deletion contract. It needs an independent audit before any
  merge. It is implemented on the local branch `vela/wp01-identity-usability`, which is not published.
- Date: 2026-12-05.
- Decision owner: founder. The founder decided on 2026-12-05: "if I close the tab I should be able to see the chats I
  was using, say yesterday", and asked for archived conversations that can be reopened. This applies the T3 direction
  chosen on 2026-11-28 (ADR-0008 §7).
- Amends: ADR-0008 §6 ("this slice persists nothing") and the T1 behaviour in §7. Supersedes, for conversation
  transcripts only, ADR-0005 §3 class 7 ("query text is never persisted") and ADR-0004 decision 6 ("model answers
  are never persisted automatically"). The reconciliation is below.

## Decision

**Versions** (`PRAGMA user_version`): 5 = the ADR-0006 schema; 6 = this schema. Schema 6 is schema 5 plus three
conversation tables, one index and two triggers. The migration is additive and runs in one transaction: 5 → 6, and
0 → 6 or 4 → 6 together with the existing steps. No existing table, trigger, index or row changes. Tested by
`tests/test_saved_conversations.py::test_schema_5_vault_migrates_additively_to_6` and the extended schema 5 tests.

### Answers to ADR-0008 §7

| Question | Decision |
| --- | --- |
| Threads and messages | `conversations` holds the id, an optional manual title (1–120 characters), the count of turns cleared by Forget, created/updated times and an optional `archived_at`. `conversation_turns` holds one completed exchange: the message (≤16,000 code points), the reply (≤400,000), the provider, model, reported model and usage, the `items` the reply was compiled with (id, type, role, label and pinned flag; never their text), and `seq` |
| Conversation versus memory authority | A transcript is never memory, authority or evidence. It is not a retrieval source for the Context Compiler, and it is never sent as context except as the earlier messages ADR-0008 already defines, shown in the exact preview |
| Classification of model output | Replies stay model output, attributed to provider and model. They become memory only through a governed contribution workflow (PR E), never by being saved |
| Sensitivity and retention | Transcripts are kept until the person deletes them or Forget removes them; there is no automatic expiry yet. They live in the same vault file under the same Security Gate limits: non-sensitive data only, no at-rest encryption |
| Who writes a turn | **Only the server**, inside `/api/ask`, after a reply completes, from the bundle it compiled. A client cannot submit a turn or its dependencies, so it cannot leave out a dependency that Forget must reach. Nothing pending, under review, interrupted or failed is stored. A streamed reply is stored after the provider's `done` event, before the browser receives it |
| Atomic deletion of known dependencies | `conversation_turn_refs` names every record and claim a stored reply was compiled with (`included` only). The triggers `conversations_forget_record` (on `tombstones`) and `conversations_forget_claim` (on `claim_tombstones`) run in the same transaction as Forget, claim deletion and any tombstone written by restore |
| Indirectly derived content (§6.2 suffix rule) | It carries over. The earliest turn of each conversation that used a forgotten item, and **every later turn**, is deleted. The conversation's manual title is cleared and `cleared` counts the removed turns, so the interface can say what happened. Turns that only *listed* a forgotten item were never stored with it, because item text is not stored |
| Fence for a Forget during a call | Before storing, the server checks that every item the reply was compiled with still exists. If one was forgotten while the reply was being written, nothing is stored (`saved: {stored: false, reason: "forgotten"}`) |
| Export and restore | **Backups never contain conversations**: the backup format names its tables, and format 3 is unchanged. A trusted restore **deletes every saved conversation** in its own transaction (founder decision of 2026-11-29). An untrusted import adds no tombstones and leaves conversations alone |
| Storage bounds | Per-field CHECKs above. The number of conversations is not bounded yet; listing is a single query |
| Historical corrections | A correction supersedes a record without forgetting it, so saved turns are kept. A reopened turn shows the current stored row for each item, read from the vault, never a stored copy |
| Deleting one conversation | `DELETE /api/conversations/{id}` deletes the row; turns and refs cascade. `secure_delete` is on for every operation connection. No claim is made about WAL, backups or the filesystem |
| Deleting one exchange | **Remove** (`DELETE …/turns/{turn}`) deletes that turn and clears the manual title (founder decision of 2026-12-04) |
| Deleting a source cited by many conversations | One tombstone fires the triggers once, and every conversation is purged in the same transaction |
| Cached summaries and derived indexes | None. Titles are derived in the interface from the first message, or set manually |
| Reconciliation with "query text is never persisted" | That rule keeps retrieval queries, query vectors and terms from being logged as a side effect of retrieval, and it **still holds**: no term, vector, preview, token or receipt is stored. What is stored is the person's own conversation, kept because they asked for it, under Forget and delete. The same reconciliation applies to ADR-0004 decision 6 for replies |

### Archive

- **Archive** hides a conversation from the main list. It stays reopenable from **Archived** and can be deleted from
  there.
- **Delete** erases a conversation entirely.
- Neither changes memory.

### API

All endpoints are same-origin, loopback only and unauthenticated (see the boundary note).

- `GET /api/conversations` lists conversations with their id, title, `cleared` count, times, `archived_at`, turn
  count and the first 200 characters of the first message.
- `GET /api/conversations/{id}` returns the turns, with their items read from the vault now.
- `PATCH /api/conversations/{id}` takes `{title?: string|null, archived?: bool}`.
- `DELETE /api/conversations/{id}` and `DELETE /api/conversations/{id}/turns/{turn}` delete a conversation or one
  exchange.
- `/api/ask` takes the optional `conversation_id`, `turn_id` and `replaces` (regeneration). These are storage
  metadata only: they are never sent to a provider and never part of the disclosure plan or token.

## Consequences and risks

- **Rollback.** Software at schema 5 refuses a schema 6 vault ("newer than this software supports"). The VELA
  candidate runs on a copy of the founder's earlier vault, so rolling back to the earlier instance uses its untouched
  schema 5 folder. Anything created in VELA stays in the VELA folder.
- **Retention grows.** Saved conversations accumulate until deleted, and the vault now holds model output. Forget
  coverage depends on `included` being complete. It is complete by construction, because the server writes it from
  the bundle.
- **Unauthenticated local clients** can read and delete conversations, exactly as they can read the vault today.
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

## Addendum 2026-12-31: two Forget repairs from review of PR 36

Both were reported by automated review, reproduced by a failing test, and repaired without a schema change.

1. **Removing or regenerating one exchange freed later ones from Forget.** A later exchange is written with the
   earlier ones in its history, so it can repeat a memory it never retrieved itself. Deleting the exchange that held
   the reference cascaded the reference away, and a later Forget of that memory no longer found the conversation.
   Before one exchange is removed or replaced, its references are now handed down to the exchange that followed it,
   which keeps exactly the same suffix within Forget's reach.
   Tests: `test_removing_an_exchange_does_not_free_later_ones_from_forget`,
   `test_regenerating_an_exchange_does_not_free_later_ones_from_forget`.
2. **The fence for a Forget during a call checked only the current question's items.** A follow-up whose question
   retrieved nothing passed the fence even when Forget had just cleared the history its reply was written from, so
   the late save could restore derived text. `/api/ask` now reads the conversation's `cleared` count before it
   compiles anything and the save is refused if the count changed.
   Tests: `test_a_reply_is_not_saved_when_forget_cleared_its_conversation_during_the_call`,
   `test_the_ask_path_binds_the_save_to_the_conversation_as_it_was_when_the_request_began`.

**Not covered:** a tab that still holds history from before a Forget in another tab. That is the tab's own fence
(ADR-0008 §6.2) and is unchanged. **Rollback:** revert the commit; no stored data changes shape.

### Three further repairs, same day (second review of PR 36)

3. **The tab hands dependencies down too.** Removing or regenerating an exchange in the tab now gives its
   dependencies to the exchange after it, as the server does, so a Forget made from the same tab clears the later
   replies there and they cannot be sent again as history.
   Test: `test_removing_the_exchange_that_used_a_memory_does_not_free_later_ones_from_forget_in_the_tab`.
4. **The save fence survives a trusted restore and a deletion.** The value read before a reply is requested now
   also changes when the conversation is deleted or created and when a trusted restore runs (a counter held by the
   running server), so a reply requested before any of them is not saved after it.
   Test: `test_a_reply_requested_before_a_trusted_restore_or_a_deletion_is_not_saved_after_it`.
5. **Unopened conversations lose their cached title and first message on Forget.** The tab blanks both at once
   and reads them again from the server; if that fails they stay blank.
   Test: `test_forget_clears_the_cached_title_and_first_message_of_a_conversation_that_is_not_open`.

**Limit:** the restore counter lives in the running server. Sovereign is one process on one computer; a second
process writing the same vault file is outside this fence.
