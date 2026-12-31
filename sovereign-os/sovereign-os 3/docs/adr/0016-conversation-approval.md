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
