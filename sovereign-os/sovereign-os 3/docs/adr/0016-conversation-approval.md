# ADR-0016 — Approval per conversation

- Status: **PROPOSED.** A disclosure change (Tier 2): needs an independent review before merge.
- Date: 2026-12-30.
- Decision owner: founder. Decided on 2026-12-30: asked how often Sovereign should ask before sending a message to a
  cloud model, the founder chose "Approve once per conversation" over "Keep approving every message" and "Approve once
  per model, always".
- Amends: ADR-0004 decision on per-request approval and ADR-0008 §4 (a review before every message), for conversations
  the person approves this way. A single question outside a conversation is unchanged.

## Decision

1. The review card offers two approvals: **Approve & send** (this message only, as before) and **Approve for this
   conversation**.
2. A conversation approval names one provider and one model. While it holds, a later message in that conversation is
   compiled, and its exact plan sent, without the review card. It covers the person's messages, the conversation's
   earlier turns, private memory items the compiler selects and passages of earlier conversations (ADR-0015).
3. The review returns when: the provider or model differs; the plan is blocked; the provider is not configured; the
   plan would carry a reply another provider wrote inside this conversation; the person withdraws the approval
   ("Review each message again"); or the page is reloaded. The approval lives only in the open tab and is never stored.
4. Nothing changes on the server. Every request still carries the token of a plan compiled immediately before it and
   the explicit approval flag, and the server refuses anything else. Sensitive items still never leave the device.
5. Every reply sent this way says so and lists what was sent (memory items and earlier conversations).

## Consequences and limits

- The person no longer sees each payload before it leaves; they see it after, on the reply. A memory item or an earlier
  conversation they would have removed on review can be sent. The control is the approval itself, the per-message
  path, and withdrawing.
- The server cannot tell a click from an automatic send; it never could. This ADR changes interface behaviour, not an
  enforcement boundary.
- The standing, cross-conversation approval ("once per model, always") was offered and not chosen.

## Evidence

`tests/browser/test_chat_ui.py`: a conversation approval sends later messages without a review until withdrawn; it
belongs to one conversation and does not survive a reload.

## Addendum, 2026-12-31 — the approval covers only what was reviewed

An independent audit of PR 36 (finding F-06) found that decision 2 let a later message send a private memory item or a
passage of an earlier conversation the person had never been shown. The option the founder chose said a review returns
only when something new would leave, so decision 2 is narrowed to match it:

1. A conversation approval keeps the set of memory items and earlier exchanges the person has reviewed in that
   conversation for that provider and model. A plan is sent without a review only when everything it includes is in
   that set.
2. A plan that would send anything else shows the review card again and says why. **Approve & send** on that card adds
   what it shows to the set. The person's own messages and the conversation's earlier turns stay covered as before.
3. The approval also ends when the tab reads the conversation again from the vault because it changed elsewhere, and
   on a trusted restore.

This supersedes the first consequence above for items not yet reviewed: they are seen before they leave. Like the
rest of this ADR it is interface behaviour; the server's checks are unchanged.

Evidence: `test_a_conversation_approval_does_not_cover_memory_the_person_has_not_reviewed_there`.

## Addendum 2, 2026-12-31 — the approval is bound to the text shown and to the whole destination

The second independent audit of PR 36 (findings R2 and R3) showed two ways the first addendum fell short:

1. **The text, not only its source.** Recall quotes a passage chosen for each question, so two questions can quote
   different parts of one earlier exchange. The set of what was reviewed now holds, for each memory item and each
   quoted exchange, the text that was shown. A passage not yet shown brings the review back, even from an exchange
   already quoted.
2. **Every setting sent with the model.** An approval names the provider, the model and the settings sent with it. On
   a router such as OpenRouter the upstream is one of those settings and decides which company receives the
   conversation. Changing any setting ends the cover of the approval, and the review card returns. This includes the
   effort level, which does not change the recipient; it is included so that the rule has no list to keep up to date.

Evidence: `test_approving_one_passage_of_an_earlier_exchange_does_not_cover_another_passage`,
`test_a_conversation_approval_names_every_setting_sent_with_the_model`.

## Addendum 3, 2026-12-31: attached files, and a comparison

1. **A conversation approval covers the files attached in that conversation, as the review card says.** From a file too
   long to send whole, Sovereign chooses passages for each question. Later messages under the approval can therefore send
   passages of that file that no review showed. This differs from decision 1 of addendum 2 on purpose: the person attached
   the file to this conversation. Whoever wants to see each choice uses **Approve & send**.
2. **Compare models** shows, before its approval button, the memory items and earlier exchanges it sends. Before, they
   were only inside the closed exact request.
3. A reply draws only inside its own box, so a formula cannot cover a review card.
