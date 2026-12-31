# ADR-0022: Recall finds related ideas, with a model that runs on this computer

- Status: **PROPOSED.** A retrieval, disclosure, schema and dependency change (Tier 2): it needs founder approval and an
  independent review before merge.
- Date: 2026-12-31.
- Decision owner: founder. The directive of 2026-12-30 (section 4) sets the standard; on 2026-12-31 the founder approved
  this as major build 3: "It should find related ideas even when the wording differs."
- Amends: ADR-0015 items 2 (no index or embedding) and 3 (relevance), for conversation recall only. ADR-0005's position
  R6 (embeddings deferred) still holds for records and claims: their retrieval is unchanged.

## Problem

Recall v0 matched words. On questions written by an independent author it found 6 of 15 exchanges when the question was
reworded, and quoted 126 unrelated exchanges over 50 questions, because long replies share ordinary words with anything.

## Decision

1. **A small model inside the process.** all-MiniLM-L6-v2 (Apache-2.0, 90 MB, English) run by ONNX Runtime on the CPU.
   Its files are pinned by SHA-256 and refused otherwise. `sovereign.embedding` opens no connection. Only
   `scripts/recall_model.py`, run by a person, downloads the model; the request carries nothing about them. There is no
   cloud fallback of any kind. The tokenizer is our own forty lines, because the usual package depends on a network client.
2. **Optional.** Without the model or its runtime, or while a backlog is being read, recall uses words only and the
   review says so. One request is ranked entirely by one rule, never a mixture.
3. **Vectors are derived, and leave with their source.** Schema 8 adds one table, `conversation_turn_vectors`: one row
   per saved model reply, holding vectors and the index version that made them, no text. A storage trigger deletes the
   row in the transaction that deletes the exchange, so Forget, a restored tombstone, deleting a message or a
   conversation all reach it, even from a connection without foreign keys. A vector is stored only if the exchange
   still holds exactly the text it was made from, so one being computed during a Forget is dropped. Two more triggers drop a
   vector if its exchange's id or text is ever replaced beneath the application. Vectors are not in
   any export and can be rebuilt. The person's question is embedded for one comparison and never stored.
4. **The rule** (policy `sovereign.recall.v1`). Each exchange is compared part by part (the message, then passages of the
   reply). It matches when its closest part has cosine similarity of at least 0.30 and at least 0.7 of the closest
   exchange's (among those that may be quoted to this target), or when it shares at least two words that carry half the question's rarity-weighted words and is not
   plainly about something else (0.15). Rank is similarity plus a quarter of the shared-word share. Budgets, the
   sensitivity exclusion, the preview, the opt-out and the token are ADR-0015's; the token also binds which search ran.
5. **Who computes.** Compiling a request still only reads the vault. Up to 8 missing exchanges, and 30,000 characters, are embedded just before
   it; a longer backlog is worked off by one background thread.

`8 = this schema`. Schema 7 belongs to the web search and files change and must merge first.

## Evidence

`python -m evaluation.retrieval.conversations` (Benchmark 0003, conversation slice; made-up data) runs the production
rule. `dev.json` is the builder's. `tune2.json` was a blind set by an independent author; its first run showed too much
noise, so the share-of-words rule was added and the set became tuning data. `heldout.json` is a second blind set by
another independent author, opened once, after the rule was frozen in commit `45221d8`:

| Blind set, 60 exchanges, 50 questions | Words only (v0) | Words and meaning |
|---|---|---|
| Owner's own words: found | 10 of 10 | 10 of 10 |
| Reworded: found | 6 of 15 | 12 of 15 |
| Related subject: found | 8 of 14 | 11 of 14 |
| Unrelated exchanges quoted, all questions | 126 | 51 |
| Ordinary questions with nothing to find that quoted something | 6 of 10 | 1 of 10 |
| Trap questions (shared words, other subject) that quoted something | 5 of 5 | 5 of 5 |

Both authors are AI models from the same family as the builder; labels were not checked by a person. The set is spent:
later runs are regression evidence. On the build machine one passage took about 11 ms; a Mac was not measured.

## Known limits

- Related questions put a truly expected exchange first in only 4 of 10 cases, against 6 of 10 by words. More are found,
  with neighbours around them; the budget of 6 is what carries them.
- Traps still quote neighbours. The person sees every quote before approving, unless they approved the conversation.
- English only in practice. Another model needs its own thresholds and a new index version.
- A short follow-up ("and their margins?") still recalls little: only the current message is searched.
- A vector says something about its text to a holder of the vault file. It is as exposed as the saved text beside it.
- If the backlog finishes between a preview and its send, the token changes and the person reviews again.
- A saved exchange whose text is unreadable (damaged storage) keeps recall on words until it is repaired or removed.
- Copies of the vault file made outside Sovereign keep both text and vectors.

## Reversal

Set `SOVEREIGN_RECALL_MODEL=` (empty) to turn it off without a code change. To go back to schema 6 or 7 software, drop the
three `conversation_turn_vectors_*` triggers, then the table, and set `user_version` back; nothing else refers to them.

## Founder decisions requested

- D-1: accept a local embedding model and its runtime (ONNX Runtime, NumPy) as an optional dependency.
- D-2: accept schema 8 and the v1 rule for what an earlier conversation may be quoted for.
