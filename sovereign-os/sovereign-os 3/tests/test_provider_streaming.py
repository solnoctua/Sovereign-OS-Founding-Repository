"""ADR-0010: synthetic official HTTP shapes; no live or paid provider calls."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from sovereign import providers
from sovereign.app import create_app

MODELS = {"openai": "gpt-test", "anthropic": "claude-test", "kimi": "kimi-k3.1-pro"}
MESSAGES = [{"role": "system", "content": "Synthetic system"}, {"role": "user", "content": "What is 1+1?"}]
REAL_ASYNC_CLIENT = httpx.AsyncClient


@pytest.fixture
def configured(monkeypatch):
    for provider in MODELS:
        config = providers.PROVIDERS[provider]
        monkeypatch.setenv(config["model"], MODELS[provider])
        monkeypatch.setenv(config["api_key"], "synthetic-test-key")
        monkeypatch.delenv(config["models"], raising=False)


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "synthetic.db")))


def nonstream(provider):
    if provider == "openai":
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "Two."}]}],
                "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12}}
    if provider == "anthropic":
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Two."}],
                "usage": {"input_tokens": 10, "output_tokens": 2}}
    return {"choices": [{"message": {"content": "Two.", "reasoning_content": "Not replayed."}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}}


def sse(events):
    return b"".join(("data: " + (e if isinstance(e, str) else json.dumps(e)) + "\n\n").encode() for e in events)


def events(provider):
    if provider == "openai":
        return [{"type": "response.created", "response": {"id": "resp_test"}},
                {"type": "response.output_text.delta", "delta": "Two."},
                {"type": "response.completed", "response": {"status": "completed", "usage": {"input_tokens": 10, "output_tokens": 2}}}]
    if provider == "anthropic":
        return [{"type": "message_start", "message": {"usage": {"input_tokens": 10, "output_tokens": 1}}},
                {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Two."}},
                {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}},
                {"type": "message_stop"}]
    return [{"choices": [{"index": 0, "delta": {"reasoning_content": "Not replayed."}}]},
            {"choices": [{"index": 0, "delta": {"content": "Two."}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}, "[DONE]"]


class Bytes(httpx.AsyncByteStream):
    def __init__(self, content, *, hang=False):
        self.content, self.closed, self.hang = content, False, hang
        self.waiting = asyncio.Event()

    async def __aiter__(self):
        # Fragment across UTF-8 and event boundaries: no assumption that a network chunk is an event.
        for offset in range(0, len(self.content), 7):
            yield self.content[offset:offset + 7]
        if self.hang:
            self.waiting.set()
            await asyncio.sleep(60)

    async def aclose(self):
        self.closed = True


def transport(monkeypatch, content, status=200, *, hang=False):
    seen, streams, settings = [], [], []
    async def handler(request):
        seen.append(request)
        stream = Bytes(content, hang=hang)
        streams.append(stream)
        return httpx.Response(status, stream=stream, headers={"x-request-id": "req_synthetic", "content-type": "text/event-stream"})
    def factory(**kwargs):
        settings.append(kwargs)
        return REAL_ASYNC_CLIENT(**kwargs, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(providers.httpx, "AsyncClient", factory)
    return seen, streams, settings


async def collect(iterator):
    try:
        return [e async for e in iterator]
    finally:
        await iterator.aclose()


@pytest.mark.parametrize("stream", [False, True])
def test_anthropic_refusal_discards_partial_and_never_completes(configured, client, monkeypatch, stream):
    data = nonstream("anthropic")
    data["stop_reason"] = "refusal"
    event_list = events("anthropic")
    event_list[-2]["delta"]["stop_reason"] = "refusal"
    transport(monkeypatch, sse(event_list) if stream else json.dumps(data).encode())
    request = {"question": "Synthetic refusal regression", "provider": "anthropic", "stream": stream}
    preview = client.post("/api/context/compile", json=request).json()
    response = client.post("/api/ask", json={**request, "context_token": preview["context_token"], "approve_cloud_disclosure": True})
    if stream:
        returned = [json.loads(line) for line in response.text.splitlines()]
        assert returned[-1]["type"] == "error" and returned[-1]["code"] == "refusal"
        assert not any(e.get("complete") is True for e in returned)
    else:
        assert response.status_code == 502 and response.json()["detail"]["code"] == "refusal"
        assert "answer" not in response.json()


@pytest.mark.parametrize("provider", MODELS)
@pytest.mark.parametrize("stream", [False, True])
def test_actual_adapter_body_equals_approved_preview(client, configured, monkeypatch, provider, stream):
    raw = sse(events(provider)) if stream else json.dumps(nonstream(provider)).encode()
    seen, sockets, settings = transport(monkeypatch, raw)
    body = {"provider": provider, "model": MODELS[provider], "question": "What is 1+1?", "stream": stream,
            "conversation": {"history": []}}
    plan = client.post("/api/context/compile", json=body).json()
    reply = client.post("/api/ask", json={**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True})
    assert reply.status_code == 200, reply.text
    assert len(seen) == 1
    assert json.loads(seen[0].content) == plan["outbound"]["request"]
    assert str(seen[0].url) == plan["target"]["profile"]["endpoint"]
    assert sockets[0].closed
    assert settings[0]["trust_env"] is False and settings[0]["follow_redirects"] is False
    result = [json.loads(line) for line in reply.text.splitlines()] if stream else [reply.json()]
    final = result[-1]
    assert final["complete"] is True and final["model"] == MODELS[provider]
    assert final["usage"]["input_tokens"] == 10 and final["usage"]["output_tokens"] == 2
    assert final["usage"]["cost_usd"] is None and final["request_id"] == "req_synthetic"
    assert final["receipt"]["transmitted"] is True
    assert "synthetic-test-key" not in reply.text
    assert "Not replayed" not in reply.text
    if stream:
        assert [e["type"] for e in result] == ["start", "delta", "done"]
        assert result[0]["receipt"]["transmitted"] is False
    else:
        assert final["answer"] == "Two."


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_history_reaches_exact_wire_without_hosted_ids(configured, provider):
    profile = providers.resolve_profile(provider, stream=True)
    messages = [MESSAGES[0], {"role": "user", "content": "First question"},
                {"role": "assistant", "content": "First reply"}, MESSAGES[1]]
    body = providers.payload(profile, messages)
    assert body.get("input", body.get("messages")) == (messages if provider == "openai" else messages[1:])
    assert not {"previous_response_id", "conversation", "tools"} & body.keys()
    if provider == "openai":
        assert body["store"] is False


def test_kimi_current_model_omits_fixed_sampling_and_rejects_replay(client, configured, monkeypatch):
    seen, _, _ = transport(monkeypatch, sse(events("kimi")))
    profile = providers.resolve_profile("kimi", stream=True)
    body = providers.payload(profile, MESSAGES)
    assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == providers.MAX_OUTPUT_TOKENS == 16_000
    assert not {"temperature", "top_p", "n", "presence_penalty", "frequency_penalty"} & body.keys()
    request = {"question": "Continue", "provider": "kimi", "stream": True,
               "conversation": {"history": [{"role": "user", "content": "First"},
                                              {"role": "assistant", "content": "Reply", "provider": "kimi"}]}}
    assert client.post("/api/context/compile", json=request).status_code == 422
    assert client.post("/api/ask", json={**request, "approve_cloud_disclosure": True, "context_token": "x"}).status_code == 422
    assert not seen


def test_status_reports_configured_not_verified_and_no_secret(configured, client):
    status = client.get("/api/status").json()
    for p in [p for p in status["providers"] if p["id"] in MODELS]:
        assert p["configured"] and p["ready"] and not p["verified"]
        assert p["status"] == "configured_unverified"
        assert p["models"][0]["capabilities"]["streaming"]
    assert "synthetic-test-key" not in json.dumps(status)
    assert not next(p for p in status["providers"] if p["id"]=="kimi")["models"][0]["capabilities"]["history"]


def test_missing_config_status_and_unknown_model_refuse(client, monkeypatch):
    for config in providers.PROVIDERS.values():
        for key in ("api_key", "model", "models"):
            monkeypatch.delenv(config[key], raising=False)
    assert all(not p["ready"] for p in providers.available()[1:])
    assert client.post("/api/context/compile", json={"question": "Hi", "provider": "openai", "model": "made-up"}).status_code == 422


@pytest.mark.parametrize("change", ["model", "allowlist", "default", "stream", "limit"])
def test_changed_execution_profile_invalidates_approval(client, configured, monkeypatch, change):
    monkeypatch.setenv("OPENAI_MODELS", "gpt-test,gpt-second")
    seen, _, _ = transport(monkeypatch, sse(events("openai")))
    body = {"question": "Hi", "provider": "openai", "model": "gpt-test", "stream": True}
    plan = client.post("/api/context/compile", json=body).json()
    if change == "model": body["model"] = "gpt-second"
    if change == "stream": body["stream"] = False
    if change == "allowlist": monkeypatch.setenv("OPENAI_MODELS", "gpt-test,gpt-third")
    if change == "default": monkeypatch.setenv("OPENAI_MODEL", "gpt-second")
    if change == "limit": monkeypatch.setattr(providers, "MAX_OUTPUT_TOKENS", 1024)
    response = client.post("/api/ask", json={**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True})
    assert response.status_code == 409 and not seen


@pytest.mark.parametrize("case,status", [("noapproval", 403), ("notoken", 428), ("wrongtoken", 409), ("sensitive", 403)])
def test_stream_never_bypasses_approval(client, configured, monkeypatch, case, status):
    seen, _, _ = transport(monkeypatch, sse(events("openai")))
    body = {"question": "Hi", "provider": "openai", "stream": True}
    if case == "sensitive":
        item = client.post("/api/memories", json={"content": "Synthetic secret", "sensitivity": "sensitive"}).json()
        body["source_ids"] = [item["id"]]
    plan = client.post("/api/context/compile", json=body).json()
    request = {**body, "context_token": plan["context_token"], "approve_cloud_disclosure": case != "noapproval"}
    if case == "notoken": request.pop("context_token")
    if case == "wrongtoken": request["context_token"] = "invalid"
    assert client.post("/api/ask", json=request).status_code == status
    assert not seen


@pytest.mark.parametrize("status,code", [(401, "authentication"), (403, "authentication"), (429, "rate_limit"),
                                         (400, "invalid_request"), (500, "unavailable"), (302, "unavailable")])
def test_error_classification_no_body_echo_no_retry(configured, monkeypatch, status, code):
    seen, sockets, _ = transport(monkeypatch, b'PRIVATE_ERROR_BODY synthetic-test-key', status)
    with pytest.raises(providers.ProviderError) as exc:
        providers.generate("openai", MESSAGES, profile=providers.resolve_profile("openai"))
    assert exc.value.code == code
    assert "PRIVATE" not in str(exc.value) and "synthetic-test-key" not in str(exc.value)
    assert len(seen) == 1 and sockets[0].closed


@pytest.mark.parametrize("provider", MODELS)
def test_eof_without_terminal_never_done(configured, monkeypatch, provider):
    raw = events(provider)
    raw = raw[:-1]
    transport(monkeypatch, sse(raw))
    got = []
    async def run():
        iterator = providers.generate(provider, MESSAGES, profile=providers.resolve_profile(provider, stream=True), stream=True)
        try:
            async for event in iterator: got.append(event)
        finally: await iterator.aclose()
    with pytest.raises(providers.ProviderError) as exc:
        asyncio.run(run())
    assert exc.value.code == "incomplete"
    assert any(e["type"] == "delta" for e in got)
    assert not any(e["type"] == "done" for e in got)


@pytest.mark.parametrize("raw,code", [
    (b'data: not-json\n\n', "protocol"),
    (sse([{"type": "response.incomplete"}]), "incomplete"),
    (sse([{"type": "response.output_item.added", "item": {"type": "function_call"}}]), "protocol"),
    (sse([{"type": "error", "error": {"message": "SECRET"}}]), "unavailable"),
    (sse([{"type": "response.output_text.delta", "delta": "a" * (providers.MAX_OUTPUT_CHARS + 1)}]), "output_limit"),
    (b'data: ' + b'x' * (providers.MAX_EVENT_BYTES + 1), "output_limit"),
])
def test_stream_failure_paths(configured, monkeypatch, raw, code):
    _, sockets, _ = transport(monkeypatch, raw)
    with pytest.raises(providers.ProviderError) as exc:
        asyncio.run(collect(providers.generate("openai", MESSAGES, profile=providers.resolve_profile("openai", stream=True), stream=True)))
    assert exc.value.code == code and sockets[0].closed
    assert "SECRET" not in str(exc.value)


@pytest.mark.parametrize("method", ["close", "cancel", "timeout"])
def test_abort_and_timeout_close_upstream(configured, monkeypatch, method):
    # Real async cancellation, not merely ignoring a late UI result.
    seen, sockets, _ = transport(monkeypatch, sse([{"type": "response.output_text.delta", "delta": "partial"}]), hang=True)
    if method == "timeout": monkeypatch.setattr(providers, "TIMEOUT_SECONDS", 0.01)
    async def run():
        iterator = providers.generate("openai", MESSAGES, profile=providers.resolve_profile("openai", stream=True), stream=True)
        assert (await anext(iterator))["text"] == "partial"
        if method == "close":
            await iterator.aclose()
        elif method == "cancel":
            pending = asyncio.create_task(anext(iterator))
            await sockets[0].waiting.wait()
            pending.cancel()
            with pytest.raises(asyncio.CancelledError): await pending
            await iterator.aclose()
        else:
            with pytest.raises(providers.ProviderError) as exc: await anext(iterator)
            assert exc.value.code == "timeout"
            await iterator.aclose()
        assert sockets[0].closed
    asyncio.run(run())
    assert len(seen) == 1


def test_local_never_creates_provider_client(client, monkeypatch):
    def forbidden(**kwargs): raise AssertionError("Local path created network client")
    monkeypatch.setattr(providers.httpx, "AsyncClient", forbidden)
    assert client.post("/api/ask", json={"question": "Hi"}).json()["provider"] == "local"
    assert client.post("/api/ask", json={"question": "Hi", "provider": "local", "stream": True}).status_code == 422


def test_health_identity_and_security_headers(client, monkeypatch):
    monkeypatch.setenv("SOVEREIGN_BUILD_ID", "synthetic-build")
    reply = client.get("/api/health")
    assert reply.json() == {"status": "ok", "local_only": False, "build_id": "synthetic-build", "security_gate": "NOT PASSED"}
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert "connect-src 'self'" in reply.headers["content-security-policy"]
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/assets/../../../pyproject.toml").status_code == 404


def test_prepared_generator_refuses_reconfigured_allowlist(configured, monkeypatch):
    seen, _, _ = transport(monkeypatch, sse(events("openai")))
    profile = providers.resolve_profile("openai", stream=True)
    iterator = providers.generate("openai", MESSAGES, profile=profile, stream=True)
    monkeypatch.setenv("OPENAI_MODEL", "changed-model")
    with pytest.raises(providers.ProviderError) as exc:
        asyncio.run(collect(iterator))
    assert exc.value.code == "configuration_changed" and not seen


@pytest.mark.parametrize("provider,raw", [
    ("openai", {"status": "incomplete", "output": [], "error": "SECRET"}),
    ("anthropic", {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "Partial"}]}),
    ("kimi", {"choices": [{"finish_reason": "length", "message": {"content": "Partial"}}]}),
])
def test_nonstream_incomplete_never_becomes_complete(configured, monkeypatch, provider, raw):
    _, sockets, _ = transport(monkeypatch, json.dumps(raw).encode())
    with pytest.raises(providers.ProviderError) as exc:
        providers.generate(provider, MESSAGES, profile=providers.resolve_profile(provider))
    assert exc.value.code == "incomplete" and sockets[0].closed


@pytest.mark.parametrize("provider,raw", [
    ("anthropic", [{"type": "content_block_start", "content_block": {"type": "fallback"}}]),
    ("anthropic", [{"type": "content_block_start", "content_block": {"type": "tool_use"}}]),
    ("kimi", [{"choices": [{"index": 0, "delta": {"tool_calls": [{"function": "SECRET"}]}}]}]),
])
def test_tool_and_fallback_blocks_refused(configured, monkeypatch, provider, raw):
    transport(monkeypatch, sse(raw))
    with pytest.raises(providers.ProviderError) as exc:
        asyncio.run(collect(providers.generate(provider, MESSAGES, profile=providers.resolve_profile(provider, stream=True), stream=True)))
    assert exc.value.code == "protocol"


def test_stream_errors_are_sanitized_and_have_no_complete_receipt(client, configured, monkeypatch):
    transport(monkeypatch, sse([{"type": "response.output_text.delta", "delta": "Partial"},
                              {"type": "error", "error": {"message": "SECRET synthetic-test-key"}}]))
    body = {"question": "Synthetic only", "provider": "openai", "stream": True}
    plan = client.post("/api/context/compile", json=body).json()
    response = client.post("/api/ask", json={**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True})
    parsed = [json.loads(line) for line in response.text.splitlines()]
    assert [e["type"] for e in parsed] == ["start", "delta", "error"]
    assert parsed[-1]["complete"] is False and parsed[-1]["disclosure_status"] == "unknown"
    assert "SECRET" not in response.text and "synthetic-test-key" not in response.text


def test_provider_completion_followed_by_cleanup_failure_is_not_done(client, configured, monkeypatch):
    async def bad():
        yield {"type": "delta", "text": "Partial"}
        yield {"type": "done", "complete": True}
        raise RuntimeError("SECRET cleanup failure")
    monkeypatch.setattr(providers, "generate", lambda *a, **k: bad())
    body = {"question": "Hi", "provider": "openai", "stream": True}
    plan = client.post("/api/context/compile", json=body).json()
    response = client.post("/api/ask", json={**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True})
    assert [json.loads(line)["type"] for line in response.text.splitlines()] == ["start", "delta", "error"]
    assert "SECRET" not in response.text


def test_allowlist_configuration_errors_do_not_echo_values(monkeypatch, client):
    monkeypatch.setenv("OPENAI_MODELS", "SECRET invalid model")
    value = next(p for p in client.get("/api/status").json()["providers"] if p["id"] == "openai")
    assert value["status"] == "invalid_configuration" and not value["ready"]
    assert "SECRET" not in json.dumps(value)
