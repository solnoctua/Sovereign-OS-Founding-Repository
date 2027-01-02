# ADR-0030 — Grok through the person's own plan

- Status: **PROPOSED.** A model/provider contract and disclosure destination (Tier 2). Not yet run with a real sign-in:
  that needs the founder's own plan on their own machine.
- Date: 2026-12-31.
- Decision owner: founder ("we should incorporate grok likely", 2026-12-31; API credit is not wanted, 2026-12-30).
- Sources, read 2026-12-31: xAI's Grok Build docs (`docs.grok.com/build/overview`, `/build/cli/headless-scripting`) and
  the guide shipped in the program (`~/.grok/docs/user-guide`); plan usage (`docs.grok.com/build/agents-window/help/models-and-usage/usage-limits`);
  consumer terms and acceptable use policy (`spacexsi.com/legal`).

## Why this route

xAI documents its own program, Grok Build, signed in with a Grok plan, for headless use and "integration into other
apps". It announces plan sign-in inside named third-party apps too, but publishes no way for a private app to register
for that, so Sovereign does not imitate it. The API is billed separately; Grok is already reachable per token through
the OpenRouter route, so no xAI API-key route is added.

## Decision

1. A new route, `grok-subscription`, runs the unmodified `grok` program for one approved request. Sovereign tells it
   where the person's sign-in file is, never opens that file and never calls xAI with a plan credential itself.
2. The program is reduced to a text model: every built-in tool removed, no web search, memory, plan mode or subagents,
   one turn, no retries. It runs in a throwaway home (no personal settings, rules, hooks, plugins or MCP servers) and an
   empty working folder, both deleted when the request ends, with the only local transcript the program writes. Its
   start-up report must show no tool, no MCP server and the plan sign-in before any text is accepted; a tool call ends it.
3. **No spill to a paid API or another vendor.** The program gets a fixed environment, not the shell's, so an inherited
   `XAI_API_KEY` or `GROK_*` redirect never reaches it. Only `grok-` models are accepted, because the program can also
   reach other vendors' models. A limit or error ends the request; nothing else is tried.
4. A cloud route and its own disclosure destination. The review shows the exact system prompt and prompt, and states what
   the program adds. The text goes in owner-only files, not in process arguments.
5. Off by default: `SOVEREIGN_GROK_SUBSCRIPTION=1`. Interactive turns only.

## Observed with the real program (1.0.122, stand-in server on the same computer, stand-in sign-in)

- The answer request carried no tools, Sovereign's system prompt and the approved prompt unchanged, with the plan token.
- The program adds a note of its own (operating system, shell, temporary folder path, date, one writing rule) and makes a
  second request with the prompt to name its session. No setting that stops either was found. Both go to xAI.
- `--tools ""` and an unknown tool name leave every tool on, so one real tool is allowed and then removed.

`test_the_real_program_offers_no_tool_and_sends_only_the_approved_text` repeats this wherever `grok` is installed.

## Data handling

The plan is covered by xAI's consumer terms, not the API's no-training promise. Whether plan content may be used for
training is an account setting: in `grok`, `/privacy` opts out. Telemetry and trace upload are switched off for these
runs. An outside test of an older version reported traces still being sent and discarded by xAI after an opt-out; this
was not re-tested. The acceptable use policy forbids using output to build products that compete with the company.

## Known limits

- A stopped server ends the program and removes its files. One that is killed cannot: the prompt then stays in an owner-only
  temporary folder until Sovereign starts again, which removes it unless another program has taken the old process number by then, and the program may finish its request.
- Not verified with a signed-in plan. The program's guide says signed-in runs may use a background service with different
  tool names; if a tool were offered there, the start-up check refuses the reply, but the prompt has been sent by then.
- Whether prepaid credit on the account is used after the weekly pool runs out is xAI's setting, not Sovereign's.
- Usage: Sovereign counts its own answers and links to Grok's usage page; it does not read the plan's figure.
- Exit: remove `grok.py`, the provider entry and the usage entries. Saved turns keep the provider name as text.
