# ADR-0013 — Versioned application identity in exact context previews

Status: PROPOSED; reversible candidate implementation authorized by the focused operational milestone. Tier 2 independent review and founder acceptance required before adoption. Security Gate NOT PASSED.

## Requirement and boundaries

Give every supported intelligence provider the same conservative Sovereign identity through the existing Context Compiler. Application policy is reviewed source code; imported knowledge, including documents describing Sovereign, remains untrusted evidence. Neither document titles, manifests nor model responses can change this policy.

Files: new `identity.py`, narrow `context.py` rendering changes, `/api/status` identity metadata, focused adversarial tests. No storage schema, ranking, relevance, admission, authority or provider endpoint changes. The D15 context-policy version is not consumed by this prompt-only change. A different final system message already changes the exact disclosure token and wire body; old approvals must fail.

## Proposed contract

`sovereign.application-identity.v1` is a source-controlled text constant with a SHA-256 digest. It states purpose, local canonical state, replaceable providers, human authority, honest current limitations and planned capabilities. It contains no personal profile and no dynamic raw configuration. Unknown provider access remains unknown; a configured model is not a verified successful run. Exact target identity/configuration remains separately visible and bound by the existing provider profile.

Prepend the same versioned text to both single-question and conversation system instructions, preserving their existing injection, citation, temporal and authority safeguards. The compiler's complete outbound system message is visible in the disclosure preview and included in token computation. All adapters consume that same message, with their existing wire transformations. Status exposes the version/hash for inspection, not authentication. Local evidence mode still makes no provider call.

The initial capability text truthfully describes tab-only history, governed source/claim storage and native declarative visualization. It states that durable conversations, the full Builder loop and sensitive personal-data readiness are unfinished. Update the text/version and review it when those capabilities change. This does not ingest the supplied knowledge package, establish model understanding, ratify other ADRs or claim a passed Security Gate.

## Acceptance and rollback

Hostile imported identity instructions remain in the user evidence payload; they never become system text. OpenAI/Anthropic/Kimi and other supported profile transforms contain the exact same identity. A text/version change between preview and send returns 409 and makes zero provider calls. Ordinary evidence and earlier model statements cannot rewrite identity or become authoritative memory. Default Benchmark 0003 metrics must remain reproducible. Live understanding tests await exact knowledge admission and paid-call authorization.

Rollback reverts identity rendering/status metadata and invalidates old previews; no database migration or personal-state removal is involved.

## Revision: identity v2 (2026-12-05)

- **Decision.** The founder decided on 2026-12-05: "VELA: Sovereign Project in the backend". `sovereign.application-identity.v2`
  introduces the application to every provider as **VELA**. Sovereign is described as its engineering codename: it
  names the backend, its data formats and the `SOVEREIGN CONTEXT` block, and refers to the same application.
- **Capabilities.** The text now says that conversations are saved on the person's computer (ADR-0014) and that Forget
  removes saved turns that depended on what was forgotten. It no longer says "tab-only".
- **Wording.** The header reads `VELA APPLICATION IDENTITY (…)`. The conversation system prompt says "You are VELA, a
  reasoning partner", matching the identity.
- **Unchanged.**
  - The `SOVEREIGN CONTEXT` marker and its anti-spoofing rule (ADR-0008 §3).
  - The context policy (`sovereign.context.v0`) and the conversation contract (`sovereign.conversation.v0`).
  - Every safeguard sentence of v1.
- **Effect.** The system message changes, so every outstanding preview token is refused with 409 and nothing is sent.
- **Rollback.** Restore the v1 text and version.
- **Review.** This is Tier 2 and part of the pending independent audit.

## Revision: identity v3 (2026-12-31)

- **Decision.** The founder ratified Constitution v1.0 on 2026-12-31. The text no longer calls it unratified, and names
  spare capacity as Article I.7 has it.
- **Effect and rollback.** As for v2: outstanding preview tokens are refused with 409; restoring the v2 text undoes it.
