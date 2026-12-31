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
3. **No silent spill to paid API.** `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and other providers' keys are blanked
   for the subprocess. A plan limit, sign-in failure or error ends the request with a fixed message; no other route is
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
- The runtime still lists its built-in skills and agents at start-up; with no tools it cannot invoke them. To confirm
  on the first signed-in run.
- Usage counts against the subscription's limits, which Anthropic sets and can change. Terms of use are Anthropic's.
- Reasoning effort is not exposed yet on this route. Token counts are reported; cost is not meaningful here.
- A dependency on a vendor program (`claude-agent-sdk`, pinned `<0.3`). Exit: remove `subscription.py`, the provider
  entry and the extra; nothing stored depends on it.

## Addendum 2026-12-31: inherited routing overrides (review of PR 35)

The runtime inherits the shell's environment, and settings such as `CLAUDE_CODE_USE_BEDROCK`,
`CLAUDE_CODE_USE_VERTEX` or `ANTHROPIC_BASE_URL` send its requests to another provider or endpoint. A request
approved as subscription use could then have gone elsewhere. The route is now refused, before the runtime starts,
while any such setting is present (`subscription.rerouted`), Connections names the setting (never its value), and the
same names are blanked for the subprocess as defence in depth. The list is the documented set at the time of
writing; a new vendor setting would need adding. Tests:
`test_an_inherited_setting_that_redirects_the_runtime_refuses_the_route_before_anything_starts`,
`test_routing_settings_are_also_blanked_for_the_runtime`.
