# ADR-0018 — ChatGPT plan usage through Sign in with ChatGPT

- Status: **PROPOSED.** A model/provider contract, a disclosure destination and, for the first time, a credential
  Sovereign itself stores (Tier 2; the credential handling needs an independent security review before merge). Not yet
  run against OpenAI: that needs the founder's own sign-in on their own machine.
- Date: 2026-12-30.
- Decision owner: founder. Directive of 2026-12-30 §3 and "Let's test this" the same day. The founder holds ChatGPT Plus.
- Source: OpenAI's documentation for ChatGPT plan usage in open-source and locally hosted apps,
  `developers.openai.com/siwc/token-sharing-open-source` and its sub-pages, read on 2026-12-30. It states that for
  Plus the five-hour usage limit is shared across all such apps, "including private and open-source clients".
- Amended by [ADR-0025](0025-web-search-and-files.md) (PROPOSED): web search is the one tool this route may name.

## Decision

1. A new route, `chatgpt-subscription`, follows that documented flow exactly: authorization-code OAuth with PKCE as a
   public client (no secret), a `127.0.0.1` loopback callback at `/auth/callback`, dynamic registration on first
   sign-in (`dynamic_agent_client`, name hint `Sovereign`, a persisted `urn:uuid:` host id), the issued client id
   reused afterwards, scopes `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`.
2. Nothing is saved unless the answer validates: `state`; the issued client id; the ID token's signature against
   OpenAI's published keys, with issuer, audience, expiry and nonce; the same account as before on a returning
   sign-in; and the granted plan-usage scope.
3. **Credential custody.** One record in `~/.config/sovereign/chatgpt-signin.json` (or `SOVEREIGN_STATE_DIR`): written
   atomically, mode 0600, in a 0700 folder that must be outside every Git worktree; refused if others can read it.
   Tokens are never logged, never in the vault, never in a backup, never returned by the API or shown in the
   interface. Refresh is serialized with a file lock and replaces access token, expiry, scopes and the rotating
   refresh token together. Sign-out revokes the session at OpenAI and clears the tokens.
4. **Requests** go to the public Responses API only, with the access token as bearer, under OpenAI's rules for this
   route: `store: false`, `stream: true`, the compiler's system prompt as `instructions`, history in `input`, and none
   of the rejected fields (so no `max_output_tokens`). No tools. The body is the one previewed and token-bound; the
   approval is also bound to which sign-in would be used.
5. **No silent spill.** The route never reads `OPENAI_API_KEY`. A plan limit (429), a lost sign-in or any error ends
   the request with a fixed message; no other route is tried.
6. Off by default: `SOVEREIGN_CHATGPT_SUBSCRIPTION=1` enables it, and it is ready only after
   `python -m sovereign.chatgpt login`. While off it reads and creates nothing. The model list is the account's own.
7. Interactive turns only, and its own disclosure destination, under the ChatGPT plan's terms.

## Known limits

- **Untested against OpenAI.** Every test uses an in-process stand-in built from the documentation. The first real
  sign-in decides whether dynamic registration is accepted for this app and account, and what the plan's models are.
- This flow is a preview at OpenAI; its endpoints, scopes and limits can change. The docs describe it for open-source
  and locally hosted apps; Sovereign is locally hosted and its repository is private.
- The token file is protected by file permissions only, not by the Keychain or encryption (Security Gate threshold 3
  asks for provider credentials in Keychain). Anyone who can read the owner's files can use the plan until the
  session is revoked in ChatGPT Settings.
- OpenAI's interface guidelines for this flow (button wording, account picker, usage link) are not implemented:
  sign-in is a terminal command for one account.
- No reasoning-effort control or images on this route yet.
- New dependency for sign-in: `pyjwt[crypto]` (extra `subscriptions`). Exit: remove `chatgpt.py`, the provider entry
  and the extra, and delete the state folder.
