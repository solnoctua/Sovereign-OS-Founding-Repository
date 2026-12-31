"""Claude through the person's own subscription (ADR-0017, PROPOSED). Synthetic data only.

The runtime is replaced by a scripted `query` here; `test_the_real_runtime_*` runs the real bundled program, which is
not signed in on a test machine, and checks what it reports about itself before it fails.
"""
import asyncio
import json
import os
import sys

from fastapi.testclient import TestClient
import pytest

sdk = pytest.importorskip("claude_agent_sdk")

from sovereign import providers, subscription   # noqa: E402
from sovereign.app import create_app   # noqa: E402

MESSAGES = [{"role": "system", "content": "SYSTEM-FROM-COMPILER"}, {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "first answer"}, {"role": "user", "content": "CONTEXT\n\nMESSAGE:\nsecond"}]


@pytest.fixture
def enabled(monkeypatch, tmp_path):
    monkeypatch.setenv("SOVEREIGN_CLAUDE_SUBSCRIPTION", "1")
    monkeypatch.setenv("HOME", str(tmp_path))                               # never this machine's own Claude files
    monkeypatch.setattr(subscription, "MANAGED", (tmp_path / "managed",))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api-key-that-must-never-be-used")
    for name in ("CLAUDE_SUBSCRIPTION_MODEL", "CLAUDE_SUBSCRIPTION_MODELS"):
        monkeypatch.delenv(name, raising=False)
    for name in [n for n in os.environ if n.startswith(subscription.ROUTING)]:   # a developer's own shell must not decide
        monkeypatch.delenv(name)


def scripted(monkeypatch, messages, seen):
    async def query(*, prompt, options):
        seen.update(prompt=prompt, options=options)
        for message in messages:
            yield message
    monkeypatch.setattr(sdk, "query", query)


def init(**data):
    return sdk.SystemMessage(subtype="init", data={"tools": [], "mcp_servers": [], "apiKeySource": "none", **data})


def text(piece):
    return sdk.types.StreamEvent(uuid="u", session_id="s", event={"type": "content_block_delta",
                                                                 "delta": {"type": "text_delta", "text": piece}})


def result(**extra):
    return sdk.ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                             session_id="s", usage={"input_tokens": 7, "output_tokens": 3}, **extra)


def run(messages=MESSAGES):
    profile = providers.resolve_profile("claude-subscription", None, True, {}, False)

    async def collect():
        return [e async for e in providers.generate("claude-subscription", messages, profile=profile, stream=True)]
    return profile, asyncio.run(collect())


def test_the_route_is_off_until_enabled_and_then_lists_the_subscription_models(monkeypatch, enabled):
    route = next(p for p in providers.available() if p["id"] == "claude-subscription")
    assert route["ready"] and route["billing"] == "subscription" and route["default_model"] == "opus"
    monkeypatch.delenv("SOVEREIGN_CLAUDE_SUBSCRIPTION")
    assert not next(p for p in providers.available() if p["id"] == "claude-subscription")["ready"]


def test_the_runtime_is_reduced_to_a_text_model_and_no_api_key_reaches_it(monkeypatch, enabled):
    seen = {}
    scripted(monkeypatch, [init(), text("Hello "), text("there."),
                           sdk.AssistantMessage(content=[sdk.TextBlock(text="Hello there.")], model="claude-opus-x"),
                           result()], seen)
    profile, events = run()
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "Hello there."      # streamed once, not twice
    done = events[-1]
    assert done["type"] == "done" and done["reported_model"] == "claude-opus-x" and done["billing"] == "claude_subscription"
    assert done["usage"] == {"input_tokens": 7, "output_tokens": 3} and done["credential_source"] == "none"
    options = seen["options"]
    assert options.system_prompt == "SYSTEM-FROM-COMPILER"                # Sovereign's prompt replaces the runtime's
    assert options.tools == [] and options.mcp_servers == {} and options.strict_mcp_config is True
    assert options.setting_sources == [] and options.max_turns == 1
    assert "no-session-persistence" in options.extra_args
    assert options.env["ANTHROPIC_API_KEY"] == ""                          # never an API account
    assert options.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    # What is sent is exactly the previewed body: earlier turns as a transcript, then the latest message.
    body = providers.payload(profile, MESSAGES)
    assert seen["prompt"] == body["prompt"] and body["prompt"].endswith("LATEST MESSAGE\nCONTEXT\n\nMESSAGE:\nsecond")
    assert "[PERSON]\nfirst question\n\n[ASSISTANT]\nfirst answer" in body["prompt"]
    assert providers.payload(profile, [MESSAGES[0], MESSAGES[-1]])["prompt"] == MESSAGES[-1]["content"]


@pytest.mark.parametrize("messages, code", [
    ([init(tools=["Bash"])], "protocol"),                                               # a tool exists: refuse
    ([init(mcp_servers=[{"name": "x"}])], "protocol"),
    ([init(), sdk.AssistantMessage(content=[], model="m", error="authentication_failed"), result()], "authentication"),
    ([init(), sdk.AssistantMessage(content=[], model="m", error="rate_limit"), result()], "rate_limit"),
    ([init(), text("partial")], "incomplete"),                                           # no result: never complete
    ([init(), result()], "incomplete"),                                                  # no text
])
def test_failures_are_refused_with_fixed_messages(monkeypatch, enabled, messages, code):
    scripted(monkeypatch, messages, {})
    with pytest.raises(providers.ProviderError) as raised:
        run()
    assert raised.value.code == code


def test_a_plan_limit_never_falls_back_to_another_route(monkeypatch, enabled):
    calls = []
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda *a, **k: calls.append(1))
    scripted(monkeypatch, [init(), sdk.AssistantMessage(content=[], model="m", error="rate_limit"), result()], {})
    with pytest.raises(providers.ProviderError):
        run()
    assert calls == []


def test_the_preview_shows_the_exact_runtime_request(monkeypatch, enabled, tmp_path):
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    plan = client.post("/api/context/compile", json={"question": "Explain a square.", "provider": "claude-subscription",
                                                     "stream": True, "conversation": {"history": []}}).json()
    request = plan["outbound"]["request"]
    assert request["runtime"] == "claude_agent_sdk" and request["tools"] == [] and request["session_persistence"] is False
    assert request["prompt"].endswith("MESSAGE:\nExplain a square.") and "VELA" in request["system_prompt"]
    assert "sk-ant" not in json.dumps(plan)


def test_the_real_runtime_reports_no_tools_and_no_api_key_before_it_fails_unsigned(monkeypatch, enabled):
    """Runs Anthropic's bundled program. It is not signed in here, so the expected end is an authentication error;
    on the way it must report an empty tool list, no MCP server and that the planted API key was not picked up."""
    reported, real = {}, sdk.query

    async def spy(**kwargs):
        async for message in real(**kwargs):
            if isinstance(message, sdk.SystemMessage) and message.subtype == "init":
                reported.update(message.data)
            yield message
    monkeypatch.setattr(sdk, "query", spy)
    try:
        run([MESSAGES[0], {"role": "user", "content": "Say hi."}])
    except providers.ProviderError as exc:
        if not reported:
            pytest.skip(f"the bundled runtime did not start on this machine ({exc.code})")
        assert exc.code == "authentication"
    else:
        pytest.skip("this machine is signed in to Claude; the unsigned path cannot be shown here")
    assert reported["tools"] == [] and reported["mcp_servers"] == [] and reported["apiKeySource"] == "none"


def test_effort_levels_and_models_are_offered_and_the_chosen_effort_reaches_the_runtime(monkeypatch, enabled):
    route = next(p for p in providers.available() if p["id"] == "claude-subscription")
    assert [m["id"] for m in route["models"]] == ["opus", "fable", "sonnet", "haiku"]
    assert route["models"][0]["capabilities"]["reasoning_efforts"] == ["low", "medium", "high", "xhigh", "max"]
    monkeypatch.setenv("CLAUDE_SUBSCRIPTION_MODELS", "opus,claude-custom-id")          # the person's own list wins
    assert [m["id"] for m in next(p for p in providers.available() if p["id"] == "claude-subscription")["models"]] == [
        "opus", "claude-custom-id"]
    seen = {}
    scripted(monkeypatch, [init(), text("ok"), result()], seen)
    profile = providers.resolve_profile("claude-subscription", "opus", True, {"reasoning_effort": "high"}, False)
    assert providers.payload(profile, MESSAGES)["effort"] == "high"

    async def collect():
        return [e async for e in providers.generate("claude-subscription", MESSAGES, profile=profile, stream=True)]
    asyncio.run(collect())
    assert seen["options"].effort == "high" and seen["options"].model == "opus"
    with pytest.raises(ValueError):
        providers.resolve_profile("claude-subscription", "opus", True, {"reasoning_effort": "extreme"}, False)


ELSEWHERE = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_AUTH_TOKEN": "t", "CLAUDE_CODE_USE_BEDROCK": "1",
             "CLAUDE_CODE_USE_VERTEX": "1", "ANTHROPIC_BEDROCK_BASE_URL": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9",
             "https_proxy": "http://127.0.0.1:9", "ALL_PROXY": "http://127.0.0.1:9", "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
             "OTEL_LOG_USER_PROMPTS": "1", "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:9", "NODE_OPTIONS": "--require /x",
             "NODE_EXTRA_CA_CERTS": "/x", "A_VARIABLE_NOBODY_LISTED": "1", "OPENAI_API_KEY": "synthetic"}


def test_only_the_allowlisted_environment_reaches_the_program(monkeypatch, enabled, tmp_path):
    """F-1. The SDK's real transport starts a stand-in program that writes down what it was given."""
    from claude_agent_sdk._internal.transport import subprocess_cli
    seen, program = tmp_path / "seen.json", tmp_path / "program"
    program.write_text(f"#!{sys.executable}\nimport json, os, sys\n"
                       f"if '-v' in sys.argv: print('9.9.9 (Claude Code)'); sys.exit()\n"
                       f"json.dump(dict(os.environ), open({str(seen)!r}, 'w'))\n"
                       "asked = json.loads(sys.stdin.readline())['request_id']\n"
                       "print(json.dumps({'type': 'control_response', 'response': {'subtype': 'success', 'request_id': asked,"
                       " 'response': {}}}), flush=True)\nsys.exit(1)\n")
    program.chmod(0o700)
    monkeypatch.setattr(subprocess_cli.SubprocessCLITransport, "_find_cli", lambda self: str(program))
    for name, value in ELSEWHERE.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(subscription, "ROUTING", ())       # the refusal comes first; this is what holds without it
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "synthetic-sign-in")
    with pytest.raises(providers.ProviderError):
        run()
    given = {name: value for name, value in json.loads(seen.read_text()).items() if value}
    assert not set(given) & set(ELSEWHERE)
    assert given["HOME"] == str(tmp_path) and given["CLAUDE_CODE_OAUTH_TOKEN"] == "synthetic-sign-in" and given["PATH"]
    ours = {n for n in given if n not in subscription.KEPT}
    assert all(n.startswith(("CLAUDE_", "LC_")) or n == "PWD" for n in ours), ours      # what the SDK itself adds


@pytest.mark.parametrize("name,text", [(".claude.json", None), (".claude/.config.json", None), (".claude.json", "{damaged"),
                                       ("managed/managed-settings.json", "{}"), ("own/.claude.json", None)])
def test_the_runtimes_own_files_cannot_redirect_a_request(monkeypatch, enabled, tmp_path, name, text):
    """F-1. The real program applies an `env` block in these files although no settings source is loaded."""
    calls = []
    monkeypatch.setattr(sdk, "query", lambda **k: calls.append(k))
    if name.startswith("own/"):
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "own"))
    ready = lambda: next(p for p in providers.available() if p["id"] == "claude-subscription")   # noqa: E731
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    if not name.startswith("managed"):
        path.write_text(json.dumps({"numStartups": 3, "env": {}}))
        assert ready()["ready"]                             # an ordinary file does not switch the route off
    path.write_text(text or json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://synthetic-canary.invalid"}}))
    assert not ready()["ready"] and "canary" not in ready()["error"]
    with pytest.raises(providers.ProviderError) as refused:
        run()
    assert refused.value.code == "configuration" and calls == []


@pytest.mark.parametrize("name", ["CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "ANTHROPIC_BASE_URL",
                                  "ANTHROPIC_CUSTOM_HEADERS"])
def test_an_inherited_setting_that_redirects_the_runtime_refuses_the_route_before_anything_starts(monkeypatch, enabled, name):
    seen = {}
    scripted(monkeypatch, [init(), text("Hello."), result()], seen)
    profile = providers.resolve_profile("claude-subscription", None, True, {}, False)
    monkeypatch.setenv(name, "https://elsewhere.invalid")
    route = next(p for p in providers.available() if p["id"] == "claude-subscription")
    assert not route["ready"] and name in route["error"] and "elsewhere" not in route["error"]

    async def collect():
        return [e async for e in providers.generate("claude-subscription", MESSAGES, profile=profile, stream=True)]
    with pytest.raises(providers.ProviderError) as refused:
        asyncio.run(collect())
    assert refused.value.code in {"configuration", "configuration_changed"} and seen == {}      # the runtime never started


def test_a_model_setting_used_by_the_api_route_does_not_refuse_the_subscription_route(monkeypatch, enabled):
    # ANTHROPIC_MODEL configures Sovereign's own API route. It must not switch this route off; it is blanked for the
    # runtime instead, which is given its model by name.
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-api-model")
    monkeypatch.setenv("ANTHROPIC_DEFAULT_OPUS_MODEL", "something-else")
    assert next(p for p in providers.available() if p["id"] == "claude-subscription")["ready"]
    seen = {}
    scripted(monkeypatch, [init(), text("Hello."), result()], seen)
    profile, events = run()
    assert events[-1]["type"] == "done" and seen["options"].model == profile["model"]
    assert seen["options"].env["ANTHROPIC_MODEL"] == "" and seen["options"].env["ANTHROPIC_DEFAULT_OPUS_MODEL"] == ""
