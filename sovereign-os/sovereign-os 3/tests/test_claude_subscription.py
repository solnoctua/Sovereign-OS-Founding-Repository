"""Claude through the person's own subscription (ADR-0017, PROPOSED). Synthetic data only.

The runtime is replaced by a scripted `query` here; `test_the_real_runtime_*` runs the real bundled program, which is
not signed in on a test machine, and checks what it reports about itself before it fails.
"""
import asyncio
import json

from fastapi.testclient import TestClient
import pytest

sdk = pytest.importorskip("claude_agent_sdk")

from sovereign import providers, subscription   # noqa: E402
from sovereign.app import create_app   # noqa: E402

MESSAGES = [{"role": "system", "content": "SYSTEM-FROM-COMPILER"}, {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "first answer"}, {"role": "user", "content": "CONTEXT\n\nMESSAGE:\nsecond"}]


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("SOVEREIGN_CLAUDE_SUBSCRIPTION", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api-key-that-must-never-be-used")
    for name in ("CLAUDE_SUBSCRIPTION_MODEL", "CLAUDE_SUBSCRIPTION_MODELS"):
        monkeypatch.delenv(name, raising=False)
    for name in subscription.rerouted():                # a developer's own shell must not decide these tests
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
    assert options.env["ANTHROPIC_API_KEY"] == "" and options.env["OPENAI_API_KEY"] == ""    # never an API account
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


# --- Web search on this route (ADR-0025, PROPOSED) ------------------------------------------------------------------

PAGE = "https://example.com/lantern"
TINY = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAAQABABAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APSKKKK//9k="


def search_run(web=True, images=None):
    profile = providers.resolve_profile("claude-subscription", None, True, {}, False, web)

    async def collect():
        return [e async for e in providers.generate("claude-subscription", [MESSAGES[0], {**MESSAGES[-1], **({'images': images} if images else {})}], profile=profile, stream=True)]
    return asyncio.run(collect())


def test_web_search_is_the_only_tool_and_its_pages_come_back(monkeypatch, enabled):
    seen = {}
    found = sdk.UserMessage(content=[], tool_use_result={"query": "q", "results": [
        {"tool_use_id": "s", "content": [{"title": "Prices", "url": PAGE}, {"title": "bad", "url": "file:///etc/passwd"}]}, "summary"]})
    scripted(monkeypatch, [init(tools=["WebSearch"]), text("Let me check."),
                           sdk.AssistantMessage(content=[sdk.ToolUseBlock(id="t", name="WebSearch", input={"query": "lantern price"})], model="m"),
                           found, text(f"It is 12 ([Prices]({PAGE}))."), result()], seen)
    events = search_run()
    assert seen["options"].tools == ["WebSearch"] == seen["options"].allowed_tools
    assert seen["options"].permission_mode == "dontAsk" and seen["options"].max_turns > 1
    assert "".join(e["text"] for e in events if e["type"] == "delta") == f"Let me check.\n\nIt is 12 ([Prices]({PAGE}))."
    assert {"type": "tool", "tool": "web_search", "query": "lantern price"} in events
    assert events[-1]["web"] == {"queries": ["lantern price"], "sources": [{"title": "Prices", "url": PAGE}], "cited": True}


@pytest.mark.parametrize("web, messages", [
    (True, [init(tools=["WebSearch", "WebFetch"])]), (True, [init(tools=[])]), (False, [init(tools=["WebSearch"])]),
    (True, [init(tools=["WebSearch"]), sdk.AssistantMessage(content=[sdk.ToolUseBlock(id="t", name="Bash", input={})], model="m"), result()]),
    (False, [init(), sdk.AssistantMessage(content=[sdk.ToolUseBlock(id="t", name="WebSearch", input={})], model="m"), result()])])
def test_any_other_tool_ends_the_request(monkeypatch, enabled, web, messages):
    scripted(monkeypatch, messages, {})
    with pytest.raises(providers.ProviderError) as raised:
        search_run(web)
    assert raised.value.code == "protocol"


@pytest.mark.parametrize("asked, turns", [(1, 1), (15, 1), (1, 14)])      # many at once, and one after another
def test_the_real_runtime_searches_through_a_stand_in_and_sends_the_search_only_the_query(monkeypatch, enabled, tmp_path, asked, turns):
    """The real bundled program against a local stand-in for Anthropic's API: no account, no internet."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    requests = []

    def reply(blocks, stop):
        out = [{"type": "message_start", "message": {"id": "msg", "type": "message", "role": "assistant", "model": "claude-x", "content": [],
                                                     "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}]
        for i, b in enumerate(blocks):
            delta = ({"type": "text_delta", "text": b["text"]} if b["type"] == "text" else
                     {"type": "input_json_delta", "partial_json": json.dumps(b["input"])} if "input" in b else None)
            out.append({"type": "content_block_start", "index": i, "content_block": {**b, **({"text": ""} if "text" in b else {"input": {}} if "input" in b else {})}})
            out += [{"type": "content_block_delta", "index": i, "delta": delta}] if delta else []
            out.append({"type": "content_block_stop", "index": i})
        out += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 2}}, {"type": "message_stop"}]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in out).encode()

    class Api(BaseHTTPRequestHandler):
        def log_message(self, *args): pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            requests.append(body)
            names = [t.get("name") for t in body.get("tools", [])]
            if "web_search" in names:
                data = reply([{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "lantern price"}},
                              {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                                  {"type": "web_search_result", "title": "Prices", "url": PAGE, "encrypted_content": "x", "page_age": None}]},
                              {"type": "text", "text": "Lanterns cost 12."}], "end_turn")
            elif json.dumps(body["messages"]).count('"tool_result"') >= asked * turns:
                data = reply([{"type": "text", "text": f"It is 12 ([Prices]({PAGE}))."}], "end_turn")
            else:
                data = reply([{"type": "tool_use", "id": f"toolu_{len(requests)}_{n}", "name": "WebSearch", "input": {"query": "lantern price"}} for n in range(asked)], "tool_use")
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real = sdk.ClaudeAgentOptions

    def options(**kwargs):
        kwargs["env"] = {**kwargs["env"], "ANTHROPIC_API_KEY": "synthetic", "CLAUDE_CONFIG_DIR": str(tmp_path),
                         "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1"}
        return real(**kwargs)
    monkeypatch.setattr(sdk, "ClaudeAgentOptions", options)
    try:
        events = search_run(images=[{'label': 'F1', 'page': 1, 'data': TINY}])
    finally:
        server.shutdown()
        server.server_close()
    assert events[-1]["web"] == {"queries": ["lantern price"], "sources": [{"title": "Prices", "url": PAGE}], "cited": True}
    offered = {t["name"] for body in requests for t in body.get("tools", []) if not t.get("defer_loading")}
    assert offered == {"WebSearch", "web_search"}                     # nothing that reads files, runs commands or fetches
    searches = [json.dumps(b) for b in requests if any(t.get("name") == "web_search" for t in b.get("tools", []))]
    assert len(searches) == min(asked * turns, 12)                             # the runtime itself stops at the limit
    assert TINY in json.dumps(requests[0]) and not any(TINY in s for s in searches)       # the picture reaches the model only
    assert not any("SYSTEM-FROM-COMPILER" in s or "MESSAGE:" in s for s in searches)


@pytest.mark.parametrize("name", ["CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "ANTHROPIC_BASE_URL",
                                  "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_CUSTOM_HEADERS"])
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


def test_routing_settings_are_also_blanked_for_the_runtime(monkeypatch, enabled):
    seen = {}
    scripted(monkeypatch, [init(), text("Hello."), result()], seen)
    run()
    assert all(seen["options"].env[name] == "" for name in subscription.ROUTING)
