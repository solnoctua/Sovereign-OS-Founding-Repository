# ADR-0010 — Bound provider profiles and cancellable text streaming

- Status: **PROPOSED**; Tier 2, independent exact-candidate review and founder acceptance required before adoption.
- Date: 2026-12-01.
- Scope: reversible local implementation authorized by the operational-intelligence directive; synthetic/non-sensitive only. Security Gate **NOT PASSED**.

## Requirement and affected boundaries

Continue candidate `a412d93` without weakening conversation deletion, memory authority or exact-context disclosure. Implement OpenAI, Anthropic and current Kimi text adapters, explicit model selection, bounded output and cancellation. No storage schema, persistence, automatic model routing, tools, hosted conversation objects, provider-side files, paid calls, or relaxed approval are introduced. Files: `providers.py`, `app.py`, additive binding in `context.py`, runtime HTTPX declaration and backend tests; frontend integration is a separate package.

## Decision proposed by this candidate

The current pure Context Compiler and its full retrieval/history fingerprint remain intact. Every HTTP cloud plan extends that token with `sovereign.provider.v1`, the selected model, fixed official HTTPS endpoint, transport, stream flag, output-token/character/time limits, a hash of the configured default and allowlist, and the **exact provider JSON body**. The preview exposes that body under `outbound.request`, plus `outbound.profile`/`target.profile`. Authentication headers never appear in the plan, token, receipt or browser. An altered model, stream flag, limit or configuration requires a fresh preview. `generate` verifies configuration again immediately before egress. No model is silently substituted.

`OPENAI_MODEL`, `KIMI_MODEL` and new `ANTHROPIC_MODEL` remain explicit defaults; corresponding `*_MODELS` comma lists add selectable IDs. The default is included in the allowlist, or the first list entry is used if no default was configured. No catalogue-discovery request occurs. Status distinguishes configured from verified: presence is never proof of account access. Runtime model IDs are bounded and validated; unsupported Kimi profiles fail closed.

There is one app call to `providers.generate(provider, messages, profile=…, stream=…)`. The adapter receives only the compiler's approved messages and the bound execution profile. Its deterministic body transform adds no hidden prompt. HTTPX calls only fixed endpoints, with TLS verification, no inherited proxies, no redirects and no retry. It has no vault imports/access. The existing lexical test for the word `store` becomes a syntax-aware import/name/access check because Responses legitimately sends `store:false`; the single-call-site test remains, now requiring the bound profile and stream flag. Existing pure-compiler golden digests and retrieval benchmarks remain unchanged.

| Provider | Implemented transport | State and limitations |
| --- | --- | --- |
| OpenAI | Responses HTTP API | `input` is exactly the approved messages; `store:false`; no previous-response/conversation IDs, tools or reasoning-state replay. |
| Anthropic | Messages HTTP API, version `2023-06-01` | Compiler's first system message becomes `system`; remaining messages stay byte-identical. No tools, fallback, server history, or opaque reasoning replay. |
| Kimi | Current K3/K3.1 Chat Completions HTTP API | Allowlisted `kimi-k3`, `kimi-k3.1-pro`, `kimi-k3.1-pro-highspeed`; omit fixed sampling fields, use bounded `max_completion_tokens` and `reasoning_effort:low`. **Single-turn only.** Reject prior assistant exchanges before egress. |

OpenAI's Responses transport is selected to match current typed streaming and explicit non-storage control. Official migration guidance supports stateless messages; `store:false` does not establish universal zero retention. Anthropic's text/usage/stop events are handled independently. Kimi's current official guide explicitly requires full assistant-message replay, including reasoning, for multi-turn continuation. That conflicts with the approved content-only history contract. This implementation does not pretend that dropping or inventing reasoning is compatible; current Kimi continuation is blocked pending a separately approved disclosure contract. No raw reasoning text is returned or persisted by this adapter.

## Streaming contract and limits

Both compile and ask accept the same optional `model` and `stream` fields. Non-stream `/api/ask` retains JSON compatibility and adds model/usage/request-ID completion metadata. Local evidence remains JSON and refuses a model or streaming flag.

Cloud streaming uses the same `/api/ask` approval path and returns newline-delimited JSON only after approval, policy and token checks pass:

- `start`: provider, model, sources, context, proposed disclosure and receipt (`transmitted:false`, `disclosure_status:approved_not_confirmed`). This is preview identity, not proof of transmission or completion.
- `delta`: bounded plain text. It is untrusted incomplete output.
- `done`: emitted only after an explicit successful provider terminal event and upstream cleanup; includes `complete:true`, usage, provider request ID when present, model and confirmed receipt. Only this completed exchange may enter future history.
- `error`: fixed classified code/message, `complete:false`, `disclosure_status:unknown`. Never provider error bodies or keys. No automatic retry/fallback.

Bounds are 2,048 output tokens (including reasoning where the provider counts it), 16,000 output characters, 60 seconds total, 25 seconds idle read, 10 seconds connect, 4 MiB wire body, 256 KiB per SSE event and 8,192 events. The character bound matches the existing history message bound. These are execution limits, not a guaranteed dollar budget; cost is unknown (`null`) until actual account rates are known. An incomplete/token-limited response does not become a completed reply. EOF without a terminal event is failure. Tool/fallback blocks are refused. Unknown informational events may be ignored within byte/time limits. Closing or cancelling the async iterator closes the response and client; it cannot guarantee a provider stops billing after network cancellation.

## Local delivery support

The app exposes `/api/health` (database read, launch build ID and unchanged gate status) and includes `SOVEREIGN_BUILD_ID` in status. `/assets` serves only packaged static files for the separate rendering package. Responses apply a same-origin CSP with no remote scripts, connections, images, frames or objects; inline styles are permitted only because mathematical layout uses positioning attributes. `nosniff` and API `no-store` headers are set. These controls do not replace local authentication or process isolation.

## Acceptance and rollback

Acceptance: three official HTTP shapes in stream/non-stream mode; exact preview-to-wire equality; model/configuration/transport/limit token invalidation; server approval refusal; source sensitivity and existing conversation tests; bounded malformed/incomplete/error paths; no opaque replay; upstream cancellation/timeout cleanup; no implicit retries; classified secret-free errors; unchanged storage and pure-compiler benchmark. Independently audit the final candidate. Live account compatibility remains **unverified** until the founder authorizes credentials, a synthetic request and a specific spend cap.

Rollback is the preceding code commit with the same disposable database; no migration occurred. Old HTTP tokens must be discarded when changing versions. Rollback also removes the new provider/streaming capabilities. No instruction here changes the Security Gate or authorizes sensitive data.

## Official contracts consulted

- [OpenAI Responses migration](https://developers.openai.com/api/docs/guides/migrate-to-responses) and [streaming events](https://developers.openai.com/api/reference/resources/responses/streaming-events).
- [Anthropic Messages streaming](https://platform.claude.com/docs/en/build-with-claude/streaming) and [stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons).
- [Kimi K3.1 quickstart and limits](https://platform.kimi.ai/docs/guide/kimi-k3-1-pro-quickstart), [streaming](https://platform.kimi.ai/docs/guide/utilize-the-streaming-output-feature-of-kimi-api), and [multi-turn parameters](https://platform.kimi.ai/docs/guide/engage-in-multi-turn-conversations-using-kimi-api).

Sources inspected 2026-12-01. They establish protocol contracts, not successful account access or production safety.

## Independent review repair

The first independent runtime audit reproduced Anthropic `stop_reason:refusal` incorrectly completing partial output. Both transports now classify it as a refusal failure; the browser discards partial text and no completed history entry is created. The regression drives real API compilation/approval against a synthetic HTTP transport in both modes. Source: https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback. No live call was used.

## Reconciliation observation — 2026-12-01

The proposal above remains PROPOSED. Subsequent authorized synthetic tests established one successful Anthropic and one Kimi request; two OpenAI assistant attempts failed authentication/permission checks before the founder reported OpenAI working. The [reconciliation](../engineering/REPOSITORY-RECONCILIATION-2026-12-01.md) records exact scopes and unknowns. No standing test budget, universal model compatibility or contract ratification follows.
