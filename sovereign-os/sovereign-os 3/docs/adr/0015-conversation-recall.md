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
   (`recall: false`). A plan describes at most 30 exchanges it left out and counts the rest (`excluded_omitted`), so
   that a large history cannot make it too big to deliver; the fingerprint still covers every match. A quoted
   conversation is named by its first message, never by its manual title, which can repeat a later exchange that Forget
   removes. The name is display only. Without a match the request and its token are ADR-0008's, byte for byte; a single question
   (ADR-0004) never recalls.
5. **Sensitivity.** An exchange may leave the device only if every vault item its reply was compiled with still exists
   and is effectively private under ADR-0007's rule, lineage and evidence-set integrity included, and nothing it rests on
   is restricted: the exchanges before it, those it quotes, and so on back (ADR-0007 §20). Otherwise it is listed as `sensitive_cloud` and never sent. The recall read is a second snapshot; the token is recomputed on send and saving
   re-checks that every quoted exchange exists.
6. **Forget removes what is necessary** (founder's direction of 2026-12-31: "we should try to delete only whats
   essential/neccessary to delete"), in one transaction (`Vault._exchanges_to_forget`):
   - every exchange that used the forgotten item, because its reply was written with the text in view;
   - every exchange that rests on such a one, however indirectly (it quotes it, or comes after it in its conversation),
     **if its own text repeats the item** (`_repeating`). The comparison is by words and errs towards deleting: a word of the
     item that fewer than three other places of the vault hold (two such words for a long item, four for a very long one),
     any such number, or half of the item's words. However common they are elsewhere, a number of five digits or more counts,
     and so does the whole item: written literally, or all its words and numbers. Case, accents, width, invisible characters, `_`, and the marks inside a
     number make no difference, and a word of four letters or more also counts inside a longer one. An item without
     comparable words, or in Korean or a script written without spaces, counts as repeated everywhere.

   An exchange that only took over a reference when another was removed did not use the item itself, so it is compared too.
   A manual title goes when an exchange of its conversation goes, or when it repeats the item.

   The others stay and can still be continued and quoted. They keep every other reference and restriction that reached
   them; one that was restricted to this device before stays restricted for good, whatever the
   reason was. The preview says how many stay, how many of those share some telling words with the item but too few to count
   as repeating it (`exchanges_kept_similar`), and how many manual titles are cleared (`titles_cleared`). The person can
   have the kept ones deleted too (`everything=true`), which is the full reach built first. The impact token binds the
   choice, what goes, what stays, what is similar, and the titles that are cleared. The same rule holds for deleting a claim and for tombstones that a
   trusted restore applies, which cannot ask and so keep the default.
   - One exception: removing a local search that also used a sensitive item restricts the cloud exchange directly after it.
   - **What this gives up.** A rewording, a translation, another form of a word, a word split in two (`am-ber`) or a hint that shares no telling word
     is kept, and may later be sent to a cloud model. So is a single telling word of a long item. The dialog
     says before the choice that a rewording, a translation, another form of a word or a single word can be missed; the notice left in a conversation says only that something was removed and that related text may remain.
   - Restoring an older backup still withholds everything that rests on an item forgotten here: that is a copy coming
     back, not a deletion.
   - An exchange whose link was lost, by an older version or because nothing here or in the backup holds what it quoted,
     is reached only through the references it holds itself. A tombstone written by raw SQL reaches direct references and
     what follows them in the same conversation (ADR-0014).
   - References are copied only where a link would be lost (ADR-0007 §20), without a schema change.
   - **Cost of the full reach**, which is why it is no longer the default. Conversations that quote across topics become one connected web, and one Forget can remove much of
     it. Measured in a synthetic vault: 1,000 records, 25 topics, three same-topic quotations per exchange.

     | Saved exchanges | One in five also quotes another topic | Full reach: median / most | One step: median / most |
     | --- | --- | --- | --- |
     | 2,000 | no | 3% / 5% | 2% / 4% |
     | 2,000 | yes | 23% / 80% | 2% / 5% |
     | 4,000 | yes | **54% / 92%** | 2% / 5% |

     "One step" removes exchanges that used the item, those that quote one of them directly, and what follows in the same
     conversation. The model quotes in every exchange, so real use should lie lower; that has not been measured. It grows
     with the vault: at 14,600 exchanges with mixed topics, the largest of six sampled Forgets removed 14,092. Preview and
     Forget took 0.3 s and 1.1 s there. The default compares text and takes longer: about 4 s for the preview and 4.5 s for
     the deletion in 14,600 exchanges when most of them rest on the item. The third review measured longer times on a
     slower machine. A reply that finishes meanwhile waits up to three minutes for its turn to be saved, and the rest of
     the application keeps answering.
7. **Correction by the person.** Deleting a conversation or an exchange removes it from recall; archiving a
   conversation removes it from recall until it is unarchived. Deleting a conversation does not remove later turns
   that already quoted it: those are the person's own conversations, and unlike Forget, deletion makes no such promise. They take over the deleted
   exchange's references and links, so they stay usable, and a later Forget or restriction still reaches them.

8. **Corrected memory (2027-01-02).** When an item an answer was written from, or the source behind a claim it used, was
   corrected since, a quotation of that answer, and that answer as history, carries a note for the model that it rests on an
   earlier version. The conversation shows the same mark. The text stays: a correction is not a Forget.

### What the Forget dialog asks (2027-01-02)

When related exchanges would stay, the dialog has three answers: forget and keep them, forget and delete them too, or
cancel. It says what the comparison can miss, and that what is kept may be sent again. Three limits belong to that choice:

- **Numbers.** A number of fewer than five digits that is common in the vault does not count, also when it matches exactly.
- **Pictures.** An exchange whose file holds only a picture has no words to compare. The comparison reads the text that was
  extracted, never the picture.
- **Copies.** Earlier exports and backups, and other vaults, are separate copies. No choice in the dialog reaches them.

Only the second answer deletes the related exchanges. The files, searches and pictures of a deleted exchange go with it.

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
- D-3: **direction given on 2026-12-31**, "delete only whats essential/neccessary". Decision 6 is the implementation; accept
  its rule for what counts as repeating, and that a rewording can remain.

## Evidence

`tests/test_conversation_recall.py` (acceptance scenario, token binding, opt-out, Forget through recall, sensitivity,
budgets, marker quoting). Rollback: remove `recall.py` and its call sites; stored turns stay readable because a
`recall` entry in a turn's `items` is ignored by older readers only after that removal is paired with the one-line
filter in `Vault.get_conversation`. Forget in a version before this one follows stored references only, so after a
rollback it would miss exchanges that quote.
