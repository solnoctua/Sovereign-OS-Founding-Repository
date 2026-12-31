# ADR-0015 — Conversation recall: a new conversation may quote earlier ones

- Status: **PROPOSED.** A retrieval and disclosure change (Tier 2): it needs founder approval and an independent
  review before merge. Implemented on `claude/project-thread-9tuui4`, on top of `vela/readiness-prep`.
- Date: 2026-12-30.
- Decision owner: founder. Founder directive of 2026-12-30, section 4: after researching a topic in one conversation,
  a new conversation with any model "should naturally understand our previous research"; "changing models should
  never mean starting the intellectual relationship again"; and the NVIDIA to SpaceX example is an early acceptance test.
- Amended by: ADR-0022 (PROPOSED), which adds a local model and stored vectors, so items 2 and 3 describe v0.
- Amends: ADR-0014 ("saved conversations are never a retrieval source") and ADR-0008 §3 ("retrieval reads only the
  vault"). It changes nothing in ADR-0003: conversation text still never becomes memory or authority.

## Problem

Before this ADR nothing said in a conversation could reach another conversation unless the person retyped it as a
source record and approved a claim about it. Two hours of research were saved, readable and invisible to the next
question. That is the single largest gap between this application and the products it must replace.

## Decision

1. **A third role, not memory.** For a conversation turn the Context Compiler may add an `EARLIER CONVERSATIONS` block:
   passages of saved exchanges from *other* conversations, labelled `[C1]`, `[C2]`…, each with its date, the person's
   message and the name of the model that wrote the reply. The system prompt tells the model that these record what
   was discussed, are not verified facts or approved memory, and must be tested, including the person's own thesis.
   Approved memory `[M]` and evidence `[E]` keep their arrays, labels, budgets and rules, unchanged.
2. **No new store.** There is no index, summary or embedding. Every selection is computed from `conversation_turns` as
   they exist at that moment (`Vault.recall_turns`, `recall.select`). Nothing new can drift from the vault or outlive it.
3. **Relevance** is the compiler's lexical terms over the current message only, weighted by rarity across the saved
   exchanges, with at least two distinct terms required. Policy `sovereign.recall.v0`: at most 6 exchanges, 6,000
   characters, 1,200 per reply, the 2,000 most recent exchanges read. Deterministic.
4. **Disclosure.** Recalled passages are part of the exact previewed payload, are listed separately in the review, and
   are bound into the context token with a fingerprint of every match, including those the budget left out. A reply
   another provider wrote is named as such before approval. The person can send any message without them
   (`recall: false`). Without a match the request and its token are ADR-0008's, byte for byte; a single question
   (ADR-0004) never recalls.
5. **Sensitivity.** An exchange may leave the device only if every vault item its reply was compiled with still exists
   and is private (for a claim: it has evidence and every source exists and is private). Otherwise it is listed as
   `sensitive_cloud` and never sent. The recall read is a second snapshot; the token is recomputed on send and saving
   re-checks that every quoted exchange exists.
6. **Forget.** A saved turn inherits the vault references of every exchange it quoted, so the existing Forget triggers
   remove it with the item, in the same transaction. No schema change (schema stays 6).
7. **Correction by the person.** Deleting a conversation or an exchange removes it from recall; archiving a
   conversation removes it from recall until it is unarchived. Deleting a conversation does not remove later turns
   that already quoted it: those are the person's own conversations, and unlike Forget, deletion makes no such promise.

## What this does not do (known limits)

- It is keyword recall. A question that shares no words with the earlier research finds nothing, and a follow-up such
  as "and their margins?" recalls nothing new. Local embeddings (ADR-0005 Level 3) are the next step and must be
  measured on Benchmark 0003 before they replace this.
- It quotes passages; it does not maintain a thesis, track which conclusion is current or notice contradictions
  between conversations. That needs model-proposed claims with review (ADR-0003 `origin = model`), not more quoting.
- Conversation text carries no sensitivity label of its own. What the person typed in a cloud conversation was already
  sent to that provider; recall can send it to a second one, which is why the review names it.
- Lineage sensitivity (ADR-0007, PROPOSED) is not implemented; item 5 inherits that gap and no more.

## Founder decisions requested

- D-1: accept recall as described (conversation text may be quoted across conversations and providers, with review).
- D-2: archive excludes a conversation from recall (chosen here as the simplest correction control), or does not.

## Evidence

`tests/test_conversation_recall.py` (acceptance scenario, token binding, opt-out, Forget through recall, sensitivity,
budgets, marker quoting). Rollback: remove `recall.py` and its call sites; stored turns stay readable because a
`recall` entry in a turn's `items` is ignored by older readers only after that removal is paired with the one-line
filter in `Vault.get_conversation`.

## Addendum 2026-12-31: four repairs from review of PR 35

Each was reported by automated review, reproduced by a failing test, and repaired without a schema or policy-value change.

1. **A quoted exchange now brings the dependencies of the history it was written from.** An exchange can repeat a
   memory that only an earlier exchange in its conversation retrieved. Quoting it inherits, and its eligibility to
   leave the device is judged on, its own references and those of every exchange before it in that conversation.
   Tests: `test_a_quoted_exchange_brings_the_dependencies_of_the_history_it_was_written_from`,
   `test_an_exchange_after_one_that_used_non_private_memory_never_leaves_the_device`.
2. **A reopened turn reports its durable references** (`refs`), so the tab's Forget tracking still covers a turn
   whose quoted conversation was deleted and can no longer be shown.
   Test: `test_a_reopened_turn_reports_its_dependencies_even_when_what_it_quoted_is_gone`.
3. **A plan describes at most 30 left-out exchanges** and counts the rest (`excluded_omitted`), so a large history
   cannot make a plan larger than the reply stream carries. The fingerprint still covers every match.
   Test: `test_a_large_history_cannot_make_a_plan_too_big_to_deliver_and_the_approval_still_binds_every_match`.
4. **A quoted conversation is named by its first message, never by its manual title.** A manual title can repeat a
   later exchange and is cleared with it by Forget; a copy on another conversation's recall card would not be. The
   title is display only and was never sent to a model.
   Test: `test_a_quoted_conversation_is_named_by_its_first_message_never_by_a_title_that_can_repeat_later_memory`.
