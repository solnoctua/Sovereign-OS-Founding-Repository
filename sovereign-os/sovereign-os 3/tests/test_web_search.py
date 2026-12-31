"""Web search run by the provider (ADR-0025, PROPOSED). Synthetic data only; no test contacts a provider or the web."""
import asyncio
import json

import httpx
import pytest

from sovereign import providers, web

SYSTEM, QUESTION = {"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "lantern price?"}
PAGE, OTHER = "https://example.com/lantern", "https://example.org/other"

CLIENT = httpx.AsyncClient


@pytest.fixture
def keys(monkeypatch):
    for provider, name, model in (("anthropic", "ANTHROPIC", "claude-opus-5-6"), ("openai", "OPENAI", "gpt-6.2-sol")):
        monkeypatch.setenv(f"{name}_API_KEY", "synthetic")
        monkeypatch.setenv(f"{name}_MODEL", model)
        monkeypatch.delenv(f"{name}_MODELS", raising=False)


def sse(*events):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode()


def run(monkeypatch, provider, content, *, stream=True, web_on=True):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=content)
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **k: CLIENT(transport=httpx.MockTransport(handler), **k))
    profile = providers.resolve_profile(provider, None, stream, {}, False, web_on)
    if not stream:
        out = providers.generate(provider, [SYSTEM, QUESTION], profile=profile)
        return sent[0], str(out), out.metadata

    async def collect():
        return [e async for e in providers.generate(provider, [SYSTEM, QUESTION], profile=profile, stream=True)]
    events = asyncio.run(collect())
    return sent[0], events, events[-1]


def text_of(events):
    return "".join(e["text"] for e in events if e["type"] == "delta")


SEARCH = {"type": "web_search_call", "id": "ws", "status": "completed", "action": {"type": "search", "queries": ["lantern price"]}}
CITATION = {"type": "url_citation", "url": PAGE, "title": "Lantern\n prices", "start_index": 0, "end_index": 1}
MESSAGE = {"type": "message", "content": [{"type": "output_text", "text": f"It is 12 ([example]({PAGE})).", "annotations": [CITATION]}]}
OPENAI = sse({"type": "response.output_item.added", "item": {"type": "web_search_call"}},
             {"type": "response.output_item.done", "item": SEARCH},
             {"type": "response.output_text.delta", "delta": MESSAGE["content"][0]["text"]},
             {"type": "response.output_text.annotation.added", "annotation": CITATION},
             {"type": "response.completed", "response": {"status": "completed", "output": [SEARCH, MESSAGE], "usage": {}}})


def test_openai_searches_stream_and_cited_pages_come_back(keys, monkeypatch):
    body, events, done = run(monkeypatch, "openai", OPENAI)
    assert body["tools"] == [{"type": "web_search"}] and body["max_tool_calls"] == web.MAX_TOOL_CALLS and body["store"] is False
    assert [e.get("query") for e in events if e["type"] == "tool"] == [None, "lantern price"]
    assert done["web"] == {"queries": ["lantern price"], "sources": [{"title": "Lantern prices", "url": PAGE}], "cited": True}
    _, text, metadata = run(monkeypatch, "openai", json.dumps({"status": "completed", "output": [SEARCH, MESSAGE], "usage": {}}).encode(), stream=False)
    assert text == MESSAGE["content"][0]["text"] and metadata["web"] == done["web"]


RESULTS = {"type": "web_search_tool_result", "tool_use_id": "s", "content": [
    {"type": "web_search_result", "url": PAGE, "title": "Prices", "encrypted_content": "x" * 300_000},
    {"type": "web_search_result", "url": OTHER, "title": "Other"}, {"type": "web_search_result", "url": "javascript:alert(1)", "title": "bad"}]}
CITED = {"type": "web_search_result_location", "url": PAGE, "title": "Prices", "cited_text": "12"}
ANTHROPIC = sse({"type": "message_start", "message": {"usage": {}}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "server_tool_use", "name": "web_search", "input": {}}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"query": "lantern'}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": ' price"}'}},
                {"type": "content_block_stop", "index": 0},
                {"type": "content_block_start", "index": 1, "content_block": RESULTS}, {"type": "content_block_stop", "index": 1},
                {"type": "content_block_start", "index": 2, "content_block": {"type": "text", "text": ""}},
                {"type": "content_block_delta", "index": 2, "delta": {"type": "text_delta", "text": "It is 12"}},
                {"type": "content_block_delta", "index": 2, "delta": {"type": "citations_delta", "citation": CITED}},
                {"type": "content_block_delta", "index": 2, "delta": {"type": "citations_delta", "citation": CITED}},
                {"type": "content_block_stop", "index": 2},
                {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 3}}, {"type": "message_stop"})


def test_claude_citations_are_written_into_the_reply_once(keys, monkeypatch):
    body, events, done = run(monkeypatch, "anthropic", ANTHROPIC)
    assert body["tools"] == [{"type": "web_search_20250305", "name": "web_search", "max_uses": web.API_SEARCHES}]
    assert web.PROMPT in body["system"]
    assert text_of(events) == f"It is 12 ([example.com](<{PAGE}>))"
    assert done["web"] == {"queries": ["lantern price"], "sources": [{"title": "Prices", "url": PAGE}], "cited": True}
    content = [{"type": "server_tool_use", "name": "web_search", "input": {"query": "lantern price"}}, RESULTS,
               {"type": "text", "text": "It is 12", "citations": [CITED]}]
    _, text, metadata = run(monkeypatch, "anthropic", json.dumps({"stop_reason": "end_turn", "content": content}).encode(), stream=False)
    assert text == text_of(events) and metadata["web"] == done["web"]


@pytest.mark.parametrize("provider, content", [("openai", OPENAI), ("anthropic", ANTHROPIC)])
def test_a_search_nobody_approved_is_refused_and_no_tool_is_sent(keys, monkeypatch, provider, content):
    with pytest.raises(providers.ProviderError) as raised:
        run(monkeypatch, provider, content, web_on=False)
    assert raised.value.code in ("protocol", "output_limit")
    profile = providers.resolve_profile(provider, None, True)
    assert "tools" not in providers.payload(profile, [SYSTEM, QUESTION])


@pytest.mark.parametrize("block", [{"type": "server_tool_use", "name": "web_fetch"}, {"type": "server_tool_use", "name": "bash_code_execution"},
                                   {"type": "tool_use", "name": "web_search"}])
def test_only_the_search_tool_is_accepted_when_search_is_on(keys, monkeypatch, block):
    with pytest.raises(providers.ProviderError) as raised:
        run(monkeypatch, "anthropic", sse({"type": "content_block_start", "index": 0, "content_block": block}))
    assert raised.value.code == "protocol"


@pytest.mark.parametrize("provider", ["ollama", "kimi", "openrouter", "local"])
def test_search_is_refused_where_the_provider_does_not_run_it(monkeypatch, provider):
    monkeypatch.setenv("OLLAMA_MODEL", "llama")
    with pytest.raises(ValueError):
        providers.resolve_profile(provider, None, False, {}, False, True)


def test_the_choice_is_part_of_the_approved_profile(keys):
    on, off = (providers.resolve_profile("openai", None, True, {}, False, w) for w in (True, False))
    assert on != off and on["web"] is True
    offered = {p["id"]: p.get("web_search", False) for p in providers.available()}
    assert {k for k, v in offered.items() if v} == web.PROVIDERS


def test_the_model_is_given_the_date_and_longer_limits_only_when_it_may_search(keys):
    on, off = (providers.resolve_profile("openai", None, True, {}, False, w) for w in (True, False))
    assert "today" not in off and off["timeout_seconds"] == providers.TIMEOUT_SECONDS < on["timeout_seconds"] == web.TIMEOUT_SECONDS
    assert (off["max_output_tokens"], on["max_output_tokens"]) == (providers.MAX_OUTPUT_TOKENS, web.OUTPUT_TOKENS)
    system = providers.payload(on, [SYSTEM, QUESTION])["input"][0]["content"]
    assert f"Today is {on['today']}. {web.PROMPT}" in system and "Today is" not in str(providers.payload(off, [SYSTEM, QUESTION]))


def test_a_page_opened_by_address_is_listed(keys, monkeypatch):
    opened = {"type": "web_search_call", "action": {"type": "open_page", "url": OTHER}}
    _, events, done = run(monkeypatch, "openai", OPENAI.replace(b'data: {"type": "response.output_text.delta"', b"data: " + json.dumps({"type": "response.output_item.done", "item": opened}).encode() + b'\n\ndata: {"type": "response.output_text.delta"', 1))
    assert done["web"]["queries"] == ["lantern price", f"Opened {OTHER}"] and [s["url"] for s in done["web"]["sources"]] == [PAGE]


def test_an_openrouter_model_that_searches_by_itself_is_refused(monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-x:online")
    with pytest.raises(ValueError, match="online"):
        providers.resolve_profile("openrouter", None, True)


def test_chatgpt_plan_requests_carry_the_tool_and_none_of_the_rejected_fields():
    profile = {"provider": "chatgpt-subscription", "transport": providers.CHATGPT_TRANSPORT, "model": "m", "stream": True, "web": True, "today": "2026-12-31"}
    body = providers.payload(profile, [SYSTEM, QUESTION])
    assert body["tools"] == [{"type": "web_search"}] and "max_tool_calls" not in body and web.PROMPT in body["instructions"]


@pytest.mark.parametrize("value, ok", [
    ("https://example.com/a?b=1#c", True), ("http://example.com", True), ("https://münchen.example/ä", True), ("https://[::1]:80/x", True),
    ("javascript:alert(1)", False), ("https://user@evil.example/", False), ("https://a.example\\@b.example/", False), ("//example.com/a", False),
    ("https://example.com/a b", False), ("https://example.com/<x>", False), ("https://example.com/\n", False), ("https:///nohost", False),
    ("https://" + "a" * 2000, False), (None, False)])
def test_only_plain_web_addresses_become_sources(value, ok):
    assert (web.address(value) == value) if ok else web.address(value) is None


def test_the_trail_is_bounded_and_falls_back_to_the_pages_found():
    trail = web.Trail()
    for n in range(web.MAX_SEEN + 50):
        trail.query(f"q{n}")
        trail.page(f"https://example.com/{n}", "t")
    out = trail.finish("no citation")
    assert len(out["queries"]) == web.MAX_QUERIES and len(out["sources"]) == 10 and out["cited"] is False
    assert [s["url"] for s in trail.finish("see https://example.com/77.")["sources"]] == ["https://example.com/77"]


def test_text_before_and_after_a_search_stays_apart_and_searched_pages_count_as_input(keys, monkeypatch):
    call = {"type": "server_tool_use", "name": "web_search", "input": {"query": "q"}}
    first, last = {"type": "text", "text": "Looking."}, {"type": "text", "text": "# Prices"}
    stream = sse({"type": "message_start", "message": {"usage": {"input_tokens": 9, "output_tokens": 1}}},
                 {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Looking."}},
                 {"type": "content_block_start", "index": 1, "content_block": {**call, "input": {}}},
                 {"type": "content_block_stop", "index": 1},
                 {"type": "content_block_delta", "index": 2, "delta": {"type": "text_delta", "text": "# "}},
                 {"type": "content_block_delta", "index": 2, "delta": {"type": "text_delta", "text": "Prices"}},
                 {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"input_tokens": 70, "output_tokens": 5}},
                 {"type": "message_stop"})
    _, events, done = run(monkeypatch, "anthropic", stream)
    assert text_of(events) == "Looking.\n\n# Prices" and done["usage"]["input_tokens"] == 70
    whole = {"stop_reason": "end_turn", "content": [first, call, last], "usage": {}}
    assert run(monkeypatch, "anthropic", json.dumps(whole).encode(), stream=False)[1] == "Looking.\n\n# Prices"
    say = lambda t: {"type": "message", "content": [{"type": "output_text", "text": t}]}   # noqa: E731
    output = [say("Looking."), SEARCH, say("# Prices")]
    stream = sse({"type": "response.output_text.delta", "delta": "Looking."}, {"type": "response.output_item.added", "item": {"type": "web_search_call"}},
                 {"type": "response.output_text.delta", "delta": "# "}, {"type": "response.output_text.delta", "delta": "Prices"},
                 {"type": "response.completed", "response": {"status": "completed", "output": output, "usage": {}}})
    assert text_of(run(monkeypatch, "openai", stream)[1]) == "Looking.\n\n# Prices"
    assert run(monkeypatch, "openai", json.dumps({"status": "completed", "output": output, "usage": {}}).encode(), stream=False)[1] == "Looking.\n\n# Prices"


@pytest.mark.parametrize("status, body, said", [
    (429, {"error": {"code": "subscription_sharing_usage_limit_exceeded", "message": "SECRET"}}, "Your ChatGPT plan's usage limit"),
    (429, {"error": {"type": "rate_limit_exceeded", "message": "SECRET"}}, "The provider's reason: rate_limit_exceeded. It asks to wait 30 seconds."),
    (429, {"detail": "SECRET"}, "rate or account limit is reached"), (400, {"error": {"code": "SECRET text!"}}, "rejected this model or request")])
def test_a_refusal_says_the_providers_own_reason_and_never_its_text(keys, monkeypatch, status, body, said):
    handler = lambda request: httpx.Response(status, json=body, headers={"retry-after": "30"} if "reason" in said else {})   # noqa: E731
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **k: CLIENT(transport=httpx.MockTransport(handler), **k))
    with pytest.raises(providers.ProviderError) as raised:
        providers.generate("openai", [SYSTEM, QUESTION], profile=providers.resolve_profile("openai", None, False))
    assert said in str(raised.value) and "SECRET" not in str(raised.value)
