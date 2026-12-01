# Connect model APIs

This candidate implements three real HTTP adapters. Authorized synthetic live calls subsequently succeeded for Anthropic and Kimi; OpenAI is user-confirmed working after two assistant-observed authentication/permission failures. See the [exact evidence and limitations](REPOSITORY-RECONCILIATION-2026-12-01.md#operational-application-and-providers). **Configured** means the backend sees a key and model; **verified** remains false until an explicitly authorized live test proves access. Local evidence is retrieval without an AI model. Mock tests are separate and do not establish live compatibility. Use only synthetic or deliberately approved non-sensitive content; the Security Gate is NOT PASSED.

## Configure locally

Use the launcher supplied with this increment. Enter a key through its hidden prompt or the operating system's reviewed secret-management path. Do not put a key in a shell command, Git file, browser, chat, screenshot, transcript or exported conversation. Avoid typing `export KEY=secret` into shell history. Environment keys are an initial local compromise, not macOS Keychain protection; child-process environment access remains a known limitation.

| Service | Secret variable | Default model | Additional selectable models |
| --- | --- | --- | --- |
| OpenAI | `OPENAI_API_KEY` | `OPENAI_MODEL` | `OPENAI_MODELS` |
| Claude API | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` | `ANTHROPIC_MODELS` |
| Kimi API | `KIMI_API_KEY` | `KIMI_MODEL` | `KIMI_MODELS` |

Additional models are comma-separated API model IDs. The default is automatically included. Choose available text-capable IDs from your provider account. No model catalogue is fetched automatically and a configured ID is not evidence that your account can use it. Only current reviewed Kimi profiles `kimi-k3`, `kimi-k3.1-pro` and `kimi-k3.1-pro-highspeed` are accepted.

Set only non-secret model configuration in the launcher's configuration file. API credentials remain backend-only. Restart after configuration changes, inspect the provider/model selector, and re-preview any pending request; a changed configuration invalidates previous approvals.

Create API credentials using the [OpenAI API key page](https://platform.openai.com/api-keys), [Anthropic console](https://console.anthropic.com/) and [Kimi platform](https://platform.moonshot.ai/). Confirm API account access, model availability, billing and usage limits there. ChatGPT/Claude consumer subscriptions must not be assumed to authorize these separate API credentials or unrestricted usage. Any eligible account credits must be confirmed in your actual account. Do not recover keys from app sessions or browser cookies.

## Use a configured model

Choose provider and model, write a non-sensitive message, inspect the exact disclosed context and request profile, then explicitly approve. OpenAI and Claude support the approved content-only multi-turn history. **Kimi K3/K3.1 is single-turn in this candidate**: current provider documentation requires opaque reasoning-state replay for continuation, which the existing Sovereign contract does not authorize. Start a new conversation for a Kimi request. Neither an error nor a retry switches providers automatically.

The provider profile caps output at 2,048 tokens and 16,000 characters, with a 60-second total timeout. Stop closes the upstream connection, but the provider may still charge for work already performed. Interrupted, incomplete or failed replies must not enter future history. The receipt shows usage and request ID when returned; dollars are unknown and shown as unavailable, never as zero. Reasoning or cache tokens can affect provider billing. Inspect the provider console for actual charges.

## Bounded verification when authorized

The connection test is a normal exact-approved request, not a background probe. Before making it, explicitly authorize the provider, synthetic prompt and maximum total dollar spend; set the provider's account/project usage limit if available. Suggested prompt: `Reply with only: SYNTHETIC CONNECTION OK`. One request per provider, no retry and no fallback. Record the selected model, timestamp, request ID, usage, observed charge and result without retaining credentials. The four authorized assistant requests have been used; additional tests require new authorization. Backend readiness does not set `verified:true` merely because a key exists, and observed success is recorded separately from configuration.

Authentication errors require checking the selected account/key. Rate-limit errors may mean quota, billing or rate restrictions; inspect the provider console. Timeout or incomplete output leaves a partial reply that is excluded from history; retry is a new explicitly approved request and may cost again. Never paste raw provider errors or request headers into engineering artifacts.

The exact proposal and protocol sources are in [ADR-0010](../adr/0010-provider-streaming.md). Runtime isolation, local authentication, private-data prerequisites, durable conversation storage and Kimi reasoning-state continuation remain separate governed work.

Dynamic model discovery/reasoning controls exist on the separate frozen UI candidate, not this operational build. See [integration requirements](GENERATIVE-UI-INTEGRATION.md); its mocked/metadata tests do not establish live access to every listed model or endpoint.
