"""Bounded, replaceable text providers. All egress enters through generate (ADR-0010).

No provider state, credentials, request bodies or raw provider errors are persisted. HTTPX
is used against the providers' documented HTTP interfaces; redirects, retries, proxy
inheritance, tools, hosted conversations and fallback are deliberately disabled.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from typing import AsyncIterator

import httpx

VERSION = "sovereign.provider.v1"
MAX_OUTPUT_TOKENS = 2048
MAX_OUTPUT_CHARS = 16000
TIMEOUT_SECONDS = 60
MAX_STREAM_BYTES = 4 * 1024 * 1024
MAX_EVENT_BYTES = 256 * 1024
MAX_EVENTS = 8192
PROVIDERS = {
    "openai": {"name": "OpenAI", "api_key": "OPENAI_API_KEY", "model": "OPENAI_MODEL",
               "models": "OPENAI_MODELS", "transport": "responses", "endpoint": "https://api.openai.com/v1/responses"},
    "anthropic": {"name": "Claude", "api_key": "ANTHROPIC_API_KEY", "model": "ANTHROPIC_MODEL",
                  "models": "ANTHROPIC_MODELS", "transport": "messages", "endpoint": "https://api.anthropic.com/v1/messages"},
    "kimi": {"name": "Kimi", "api_key": "KIMI_API_KEY", "model": "KIMI_MODEL",
             "models": "KIMI_MODELS", "transport": "chat_completions", "endpoint": "https://api.moonshot.ai/v1/chat/completions"},
}
KIMI_MODELS = frozenset({"kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"})
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
MESSAGES = {
    "configuration": "Provider configuration is missing or invalid. Review the local setup guide.",
    "configuration_changed": "Provider configuration changed. Preview and approve the request again.",
    "authentication": "Provider rejected the API credential. Check the configured account and key.",
    "rate_limit": "Provider rate or account limit reached. Review the provider console before retrying.",
    "unavailable": "Provider is unavailable. Retry deliberately; no other provider was called.",
    "invalid_request": "Provider rejected this model or request. Review configuration and account access.",
    "timeout": "Generation timed out. Any partial reply is incomplete and excluded from history.",
    "incomplete": "Generation ended before a complete reply. Any partial reply is excluded from history.",
    "refusal": "The provider declined to complete this reply. Partial text was discarded and excluded from history.",
    "output_limit": "Generation exceeded the local output limit. Partial text is excluded from history.",
    "protocol": "Provider returned an unsupported or malformed response. Partial text is excluded from history.",
}


class ProviderError(Exception):
    def __init__(self, code: str):
        self.code = code if code in MESSAGES else "unavailable"
        super().__init__(MESSAGES[self.code])

    def event(self):
        return {"type": "error", "code": self.code, "message": str(self), "complete": False}


def _configuration(provider: str):
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider.")
    config = PROVIDERS[provider]
    default = os.getenv(config["model"], "").strip()
    models = list(dict.fromkeys([s.strip() for s in os.getenv(config["models"], "").split(",") if s.strip()]))
    if default and default not in models:
        models.insert(0, default)
    if not default and models:
        default = models[0]
    if len(models) > 24 or any(not MODEL_ID.fullmatch(m) for m in models):
        raise ValueError("Model configuration must contain at most 24 valid model identifiers.")
    if provider == "kimi" and any(m not in KIMI_MODELS for m in models):
        raise ValueError("This Kimi adapter supports kimi-k3, kimi-k3.1-pro and kimi-k3.1-pro-highspeed only.")
    return config, default or None, models


def resolve_profile(provider: str, model: str | None = None, stream: bool = False) -> dict | None:
    """Local configuration only. No key read, no discovery call; the allowlist is explicit."""
    if provider == "local":
        if model is not None or stream:
            raise ValueError("Local evidence has no model or streaming generation.")
        return None
    config, default, models = _configuration(provider)
    selected = model if model is not None else default
    if model is not None and model not in models:
        raise ValueError("Selected model is not in the configured provider allowlist.")
    configuration = json.dumps({"default": default, "models": models}, sort_keys=True, separators=(",", ":"))
    return {"version": VERSION, "provider": provider, "model": selected, "transport": config["transport"],
            "endpoint": config["endpoint"], "stream": stream, "max_output_tokens": MAX_OUTPUT_TOKENS,
            "max_output_chars": MAX_OUTPUT_CHARS, "timeout_seconds": TIMEOUT_SECONDS,
            "history": provider != "kimi" or selected is None,
            "configuration_sha256": hashlib.sha256(configuration.encode()).hexdigest()}


def available() -> list[dict]:
    options = [{"id": "local", "name": "Local evidence (no AI)", "cloud": False, "ready": True,
                "configured": True, "verified": False, "status": "local_evidence", "default_model": None, "models": []}]
    for provider, config in PROVIDERS.items():
        error = None
        try:
            _, default, models = _configuration(provider)
        except ValueError as exc:
            default, models, error = None, [], str(exc)
        # Presence only. This never verifies an account or makes a billable request.
        has_key = bool(os.getenv(config["api_key"]))
        ready = bool(has_key and models and not error)
        options.append({"id": provider, "name": config["name"], "cloud": True, "ready": ready,
                        "configured": ready, "verified": False, "default_model": default,
                        "status": "invalid_configuration" if error else "configured_unverified" if ready else "awaiting_credentials",
                        "error": error, "models": [{"id": m, "ready": ready, "capabilities": {
                            "text": True, "streaming": True, "history": provider != "kimi", "tools": False,
                            "attachments": False}} for m in models]})
    return options


def payload(profile: dict, messages: list[dict]) -> dict:
    """Deterministic HTTP body exposed in the preview and bound into its token; no added prompt."""
    common = {"model": profile["model"], "stream": profile["stream"]}
    if profile["provider"] == "openai":
        return {**common, "input": messages, "max_output_tokens": profile["max_output_tokens"], "store": False}
    if profile["provider"] == "anthropic":
        if not messages or messages[0]["role"] != "system":
            raise ValueError("Claude requires the compiler's system message.")
        return {**common, "system": messages[0]["content"], "messages": messages[1:],
                "max_tokens": profile["max_output_tokens"]}
    if not profile["history"] and any(m["role"] == "assistant" for m in messages):
        raise ValueError("Kimi K3 continuation requires a separately approved reasoning-state contract. Start a new conversation.")
    result = {**common, "messages": messages, "max_completion_tokens": profile["max_output_tokens"], "reasoning_effort": "low"}
    if profile["stream"]:
        result["stream_options"] = {"include_usage": True}
    return result


def _integer(value):
    return value if type(value) is int and 0 <= value <= 10**10 else None


def _usage(raw: dict | None, provider: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {"input_tokens": _integer(raw.get("prompt_tokens" if provider == "kimi" else "input_tokens")),
            "output_tokens": _integer(raw.get("completion_tokens" if provider == "kimi" else "output_tokens")),
            "total_tokens": _integer(raw.get("total_tokens")), "cost_usd": None}


def _identifier(value):
    # Provider headers are untrusted; never relay arbitrary values or secret-bearing error objects.
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", value) else None


def _delta(text):
    if not isinstance(text, str):
        raise ProviderError("protocol")
    return {"type": "delta", "text": text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")}


async def _sse(response) -> AsyncIterator[dict | str]:
    """Bound wire bytes, event bytes and event count before parsing provider SSE."""
    buffer = b""
    data = []
    size = total = events = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > MAX_STREAM_BYTES:
            raise ProviderError("output_limit")
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            line = line.rstrip(b"\r")
            size += len(line)
            if size > MAX_EVENT_BYTES:
                raise ProviderError("output_limit")
            if not line:
                if data:
                    events += 1
                    if events > MAX_EVENTS:
                        raise ProviderError("output_limit")
                    raw = b"\n".join(data).decode("utf-8")
                    item = "[DONE]" if raw == "[DONE]" else json.loads(raw)
                    if not isinstance(item, (dict, str)) or (isinstance(item, str) and item != "[DONE]"):
                        raise ProviderError("protocol")
                    yield item
                data, size = [], 0
            elif line.startswith(b"data:"):
                data.append(line[5:].lstrip(b" "))
        if len(buffer) + size > MAX_EVENT_BYTES:
            raise ProviderError("output_limit")
    if buffer or data:
        raise ProviderError("incomplete")


def _complete_nonstream(data: dict, provider: str):
    if provider == "openai":
        if data.get("status") != "completed":
            raise ProviderError("incomplete")
        texts = []
        for item in data.get("output", []):
            if item.get("type") == "reasoning":
                continue
            if item.get("type") != "message":
                raise ProviderError("protocol")
            for block in item.get("content", []):
                if block.get("type") == "output_text":
                    texts.append(block["text"])
                elif block.get("type") == "refusal":
                    texts.append(block["refusal"])
                else:
                    raise ProviderError("protocol")
        return "".join(texts), _usage(data.get("usage"), provider), "completed"
    if provider == "anthropic":
        if data.get("stop_reason") == "refusal":
            raise ProviderError("refusal")
        if data.get("stop_reason") != "end_turn":
            raise ProviderError("incomplete")
        texts = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                texts.append(block["text"])
            elif block.get("type") not in {"thinking", "redacted_thinking"}:
                raise ProviderError("protocol")
        return "".join(texts), _usage(data.get("usage"), provider), data["stop_reason"]
    choices = data.get("choices", [])
    if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
        raise ProviderError("incomplete")
    message = choices[0]["message"]
    if message.get("tool_calls") or message.get("function_call"):
        raise ProviderError("protocol")
    return message.get("content"), _usage(data.get("usage"), provider), "stop"


async def _stream_events(response, provider: str):
    usage, reason = _usage(None, provider), None
    terminal = False
    async for event in _sse(response):
        if terminal:
            raise ProviderError("protocol")
        if provider == "kimi":
            if event == "[DONE]":
                if reason != "stop":
                    raise ProviderError("incomplete")
                terminal = True
                break
            if "error" in event:
                raise ProviderError("unavailable")
            if event.get("usage"):
                usage = _usage(event["usage"], provider)
            for choice in event.get("choices", []):
                if choice.get("index", 0) != 0:
                    raise ProviderError("protocol")
                delta = choice.get("delta", {})
                if delta.get("tool_calls") or delta.get("function_call"):
                    raise ProviderError("protocol")
                if delta.get("content"):
                    yield _delta(delta["content"])
                if choice.get("finish_reason"):
                    reason = choice["finish_reason"]
                    if reason != "stop":
                        raise ProviderError("incomplete")
            continue
        if event == "[DONE]":
            raise ProviderError("protocol")
        kind = event.get("type")
        if kind in {"error", "response.failed"}:
            raise ProviderError("unavailable")
        if provider == "openai":
            if kind in {"response.output_text.delta", "response.refusal.delta"}:
                yield _delta(event["delta"])
            elif kind == "response.completed":
                if event.get("response", {}).get("status") != "completed":
                    raise ProviderError("incomplete")
                usage = _usage(event["response"].get("usage"), provider)
                reason, terminal = "completed", True
                break
            elif kind in {"response.incomplete", "response.cancelled"}:
                raise ProviderError("incomplete")
            elif kind == "response.output_item.added" and event.get("item", {}).get("type") not in {"message", "reasoning"}:
                raise ProviderError("protocol")
        else:
            if kind == "message_start":
                usage = _usage(event.get("message", {}).get("usage"), provider)
            elif kind == "content_block_start" and event.get("content_block", {}).get("type") not in {"text", "thinking", "redacted_thinking"}:
                raise ProviderError("protocol")
            elif kind == "content_block_delta" and event.get("delta", {}).get("type") == "text_delta":
                yield _delta(event["delta"]["text"])
            elif kind == "message_delta":
                reason = event.get("delta", {}).get("stop_reason") or reason
                if event.get("usage"):
                    usage["output_tokens"] = _integer(event["usage"].get("output_tokens"))
            elif kind == "message_stop":
                if reason == "refusal":
                    raise ProviderError("refusal")
                if reason != "end_turn":
                    raise ProviderError("incomplete")
                terminal = True
                break
    if not terminal:
        raise ProviderError("incomplete")
    yield {"type": "done", "usage": usage, "finish_reason": reason, "complete": True}


async def _execute(provider: str, messages: list[dict], profile: dict):
    # Compare immediately before egress, including allowlist/default changes. Never consult a new model silently.
    try:
        current = resolve_profile(provider, profile.get("model"), profile.get("stream", False))
    except ValueError:
        raise ProviderError("configuration_changed") from None
    if current != profile:
        raise ProviderError("configuration_changed")
    key = os.getenv(PROVIDERS[provider]["api_key"])
    if not key or not profile["model"]:
        raise ProviderError("configuration")
    body = payload(profile, messages)
    headers = {"content-type": "application/json"}
    if provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = f"Bearer {key}"
    chars = 0
    try:
        async with asyncio.timeout(profile["timeout_seconds"]):
            async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0), follow_redirects=False, trust_env=False) as client:
                async with client.stream("POST", profile["endpoint"], headers=headers, json=body) as response:
                    if response.status_code != 200:
                        code = ("authentication" if response.status_code in {401, 403} else "rate_limit" if response.status_code == 429
                                else "invalid_request" if 400 <= response.status_code < 500 else "unavailable")
                        raise ProviderError(code)
                    request_id = _identifier(response.headers.get("x-request-id") or response.headers.get("request-id"))
                    if profile["stream"]:
                        async for event in _stream_events(response, provider):
                            if event["type"] == "delta":
                                chars += len(event["text"])
                                if chars > profile["max_output_chars"]:
                                    raise ProviderError("output_limit")
                                yield event
                            else:
                                if not chars:
                                    raise ProviderError("incomplete")
                                yield {**event, "provider": provider, "model": profile["model"], "request_id": request_id}
                    else:
                        chunks = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(chunks) + len(chunk) > MAX_STREAM_BYTES:
                                raise ProviderError("output_limit")
                            chunks.extend(chunk)
                        text, usage, reason = _complete_nonstream(json.loads(chunks), provider)
                        event = _delta(text)
                        if not event["text"]:
                            raise ProviderError("incomplete")
                        if len(event["text"]) > profile["max_output_chars"]:
                            raise ProviderError("output_limit")
                        yield event
                        yield {"type": "done", "provider": provider, "model": profile["model"], "request_id": request_id,
                               "usage": usage, "finish_reason": reason, "complete": True}
    except (TimeoutError, httpx.TimeoutException):
        raise ProviderError("timeout") from None
    except httpx.HTTPError:
        raise ProviderError("unavailable") from None
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        raise ProviderError("protocol") from None
    # CancelledError deliberately propagates: async context managers close response/client on abort.


class Completion(str):
    """Backward-compatible string result with a content-free completion receipt."""
    def __new__(cls, text, metadata):
        obj = super().__new__(cls, text)
        obj.metadata = metadata
        return obj


async def _collect(events):
    pieces, metadata = [], None
    try:
        async for event in events:
            if event["type"] == "delta":
                pieces.append(event["text"])
            elif event["type"] == "done":
                metadata = event
    finally:
        await events.aclose()
    if metadata is None:
        raise ProviderError("incomplete")
    return Completion("".join(pieces), metadata)


def generate(provider: str, messages: list[dict], *, profile: dict, stream: bool = False):
    """The one reviewed dispatch. Caller supplies only approved messages and the bound profile.

    Streaming returns an async generator that must be closed by the caller on cancellation.
    Legacy /api/ask runs this synchronous collector in FastAPI's worker thread.
    """
    if profile.get("provider") != provider or profile.get("stream") is not stream:
        raise ProviderError("configuration_changed")
    events = _execute(provider, messages, profile)
    return events if stream else asyncio.run(_collect(events))
