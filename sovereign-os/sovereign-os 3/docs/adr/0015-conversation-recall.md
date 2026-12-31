# ADR-0015 — Conversation recall: a new conversation may quote earlier ones

- Status: **PROPOSED.** A retrieval and disclosure change (Tier 2): it needs founder approval and an independent
  review before merge. Implemented on `claude/project-thread-9tuui4`, on top of `vela/readiness-prep`.
- Date: 2026-12-30.
- Decision owner: founder. Founder directive of 2026-12-30, section 4: after researching a topic in one conversation,
  a new conversation with any model "should naturally understand our previous research"; "changing models should
  never mean starting the intellectual relationship again"; and the NVIDIA to SpaceX example is an early acceptance test.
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
   (`recall: false`). A plan describes at most 30 exchanges it left out and counts the rest (`excluded_omitted`), so
   that a large history cannot make it too big to deliver; the fingerprint still covers every match. A quoted
   conversation is named by its first message, never by its manual title, which can repeat a later exchange that Forget
   removes. The name is display only. Without a match the request and its token are ADR-0008's, byte for byte; a single question
   (ADR-0004) never recalls.
5. **Sensitivity.** An exchange may leave the device only if every vault item its reply was compiled with still exists
   and is effectively private under ADR-0007's rule, lineage and evidence-set integrity included, and nothing it rests on
   is restricted: the exchanges before it, those it quotes, and so on back (ADR-0007 §20). Otherwise it is listed as `sensitive_cloud` and never sent. The recall read is a second snapshot; the token is recomputed on send and saving
   re-checks that every quoted exchange exists.
6. **Forget.** A saved turn inherits the vault references held by every exchange it quoted, so the existing Forget triggers
   remove it with the item, in the same transaction. No schema change (schema stays 6). It does not inherit those of
   the exchanges *before* the one it quoted. If that one is removed only because it came later in its conversation, the
   quoting turn stays on this device, restricted: it is never sent to a cloud model again (ADR-0007 §20).
   - **Known cost.** Quotations of quotations carry references on without end. In a synthetic vault (1,000 records, 25
     topics, three same-topic quotations per turn, one turn in five also quoting another topic), one Forget removed a
     median 8% and at most 71% of 2,000 saved exchanges, and 22% and 88% of 4,000. Without cross-topic quotation: 3% and
     5% of 2,000. The Forget dialog says how many before anything is removed.
     References also fill the vault file: 780 MiB for 14,600 exchanges, against 84 MiB with the alternative.
   - **Another alternative (D-3).** An earlier repair (PR 35) also copied the references of the exchanges *before* the
     quoted one, so Forget removed the quoting turn as well. This decision replaces it. Copying everything before the
     quoted and the new exchange was measured: a median 23% and at most 80% of 2,000 removed, and a 216 MiB backup for 4,000.
   - **Alternative for the founder (D-3).** Inherit only the quoted turn's own items: at most 5% of 2,000. Turns two quotations away would then stay, restricted, instead of being removed.
7. **Correction by the person.** Deleting a conversation or an exchange removes it from recall; archiving a
   conversation removes it from recall until it is unarchived. Deleting a conversation does not remove later turns
   that already quoted it: those are the person's own conversations, and unlike Forget, deletion makes no such promise. They take over the deleted
   exchange's references, so they stay usable, and a later Forget or restriction still reaches them. A reopened turn reports the references it holds (`refs`), so
   the tab can follow a Forget even when what it quoted is no longer there to show.

## What this does not do (known limits)

- It is keyword recall. A question that shares no words with the earlier research finds nothing, and a follow-up such
  as "and their margins?" recalls nothing new. Local embeddings (ADR-0005 Level 3) are the next step and must be
  measured on Benchmark 0003 before they replace this.
- It quotes passages; it does not maintain a thesis, track which conclusion is current or notice contradictions
  between conversations. That needs model-proposed claims with review (ADR-0003 `origin = model`), not more quoting.
- Conversation text carries no sensitivity label of its own. What the person typed in a cloud conversation was already
  sent to that provider; recall can send it to a second one, which is why the review names it.

## Founder decisions requested

- D-1: accept recall as described (conversation text may be quoted across conversations and providers, with review).
- D-2: archive excludes a conversation from recall (chosen here as the simplest correction control), or does not.
- D-3: how far Forget follows quotations (decision 6): quotations of quotations, all the way (as built) or one step; and
  whether it also removes a turn that quotes an exchange removed only for its position (not as built: it stays, restricted).

## Evidence

`tests/test_conversation_recall.py` (acceptance scenario, token binding, opt-out, Forget through recall, sensitivity,
budgets, marker quoting). Rollback: remove `recall.py` and its call sites; stored turns stay readable because a
`recall` entry in a turn's `items` is ignored by older readers only after that removal is paired with the one-line
filter in `Vault.get_conversation`.
