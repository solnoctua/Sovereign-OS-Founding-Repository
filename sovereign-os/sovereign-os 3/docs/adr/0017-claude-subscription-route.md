# ADR-0017 — Claude through the person's own subscription

- Status: **PROPOSED.** A model/provider contract and disclosure destination (Tier 2). Not yet run with a real
  sign-in: that needs the founder's own account on their own machine.
- Date: 2026-12-30.
- Decision owner: founder. Directive of 2026-12-30 §3 (use the existing subscriptions through officially supported
  integrations) and "Let's test this" on the subscription research the same day. The founder holds Claude Max.
- Amended by [ADR-0025](0025-web-search-and-files.md) (PROPOSED): while web search is on, `WebSearch` is the one tool.

## Decision

1. A new route, `claude-subscription`, sends an approved request through Anthropic's Claude Agent SDK, which starts the
   unmodified Claude Code program signed in with the person's Claude account. Sovereign never reads, stores or forwards
   the subscription credential and never calls the Anthropic API with it from its own HTTP client.
2. The runtime is reduced to a text model: the compiler's system prompt replaces the runtime's; `tools = []`; no MCP
   servers (`strict_mcp_config`); no settings, project or memory files (`setting_sources = []`, auto memory off); no
   saved session; one turn; an empty temporary working directory. Before any reply is accepted the runtime's own
   start-up report must show no tool and no MCP server, or the request is refused.
3. **No silent spill to paid API, and no other destination.** The runtime gets an allowlisted environment: home, path,
   user, language, time zone, and Claude's own sign-in variables. Everything else is blanked, so an API key, another
   base address, Bedrock or Vertex, a proxy or telemetry set for this process does not reach it. The route is off,
   with the reason shown and before anything starts, in four cases (`subscription.redirected`). First, the shell holds a
   setting that chooses another destination or model for Claude (`subscription.ROUTING`, for example
   `CLAUDE_CODE_USE_BEDROCK` or `ANTHROPIC_BASE_URL`): the message names it, never its value. The allowlist would keep it out
   anyway, but the person would not get what they set. A setting missing from that list is still not passed on. Second,
   when Claude Code's own global file (`~/.claude.json` or `~/.claude/.config.json`) has an
   `env` block. Third, when an administrator's managed settings are installed: the runtime applies both even with
   `setting_sources = []`. Fourth, when that global file holds a stored API key (`primaryApiKey`), which the runtime would use and
   bill instead of the plan. As a second check, a reply is refused before its first word when the runtime reports any key source
   but none or the sign-in, when the start-up report is missing, or when it names no key source; the prompt
   may have been sent by then, but no word of such a reply is shown or saved. Requests from Sovereign's own HTTP clients already ignore proxy variables. A plan limit, sign-in failure or error ends the request with a fixed message; no other route is
   tried.
4. It is a cloud route and its own disclosure destination: the review shows the exact runtime request (system prompt,
   prompt, empty tool list). Earlier turns travel as a transcript inside the single prompt the runtime accepts.
5. Off by default. `SOVEREIGN_CLAUDE_SUBSCRIPTION=1` enables it; `pip install 'sovereign-os[subscriptions]'` installs
   the SDK. Sign in with `python -m sovereign.subscription login` (or an existing Claude Code sign-in).
6. Interactive turns only. Unattended or bulk work belongs on an API or open-weight route.

## Known limits

- Not verified with a signed-in account. Observed on 2026-12-30 with the real bundled runtime, unsigned: it reported an
  empty tool list, no MCP server, `apiKeySource: none` with an API key planted in the environment, and an
  authentication error that maps to a fixed message.
- Observed on 2026-12-31 with the real bundled runtime (2.1.358), no network and a local recorder: before this change a
  planted `ANTHROPIC_BASE_URL` received the synthetic message, and planted telemetry received a copy. After it, the
  recorder received nothing from the environment, `settings.json`, `settings.local.json`, `~/.claude.json` or managed
  settings.
- **What remains.** Managed settings delivered another way (a macOS configuration profile, or an organisation's server
  settings after sign-in) are not detected. Another key in Claude Code's own files could matter in a later version.
  The files are read just before the start, so a change in that moment is missed. A program running as the owner can
  change all of this. A computer that can only reach the internet through a proxy variable cannot use this route.
- The runtime still lists its built-in skills and agents at start-up; with no tools it cannot invoke them. To confirm
  on the first signed-in run.
- Usage counts against the subscription's limits, which Anthropic sets and can change. Terms of use are Anthropic's.
- Reasoning effort is passed on when the person chooses one. Token counts are reported; cost is not meaningful here.
- A dependency on a vendor program (`claude-agent-sdk`, pinned `<0.3`). Exit: remove `subscription.py`, the provider
  entry and the extra; nothing stored depends on it.
