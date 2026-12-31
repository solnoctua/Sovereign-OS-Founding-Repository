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
import time
from . import registry
from . import chatgpt
from . import grok
from . import subscription
import re
from typing import AsyncIterator

import httpx

VERSION = "sovereign.provider.v1"
# Raised on 2026-12-30 (founder directive: frontier-quality answers). The earlier 2,048 tokens and 60 seconds cut long
# answers short and, on models whose reasoning counts against the output limit, could leave no room for a reply at
# all. Every value below is part of the previewed, token-bound profile, so a change always needs a new approval.
# SOVEREIGN_MAX_OUTPUT_TOKENS lowers or raises the token limit for a model that accepts less or more.
def _output_tokens() -> int:
    raw = os.getenv("SOVEREIGN_MAX_OUTPUT_TOKENS", "")
    return int(raw) if raw.isascii() and raw.isdigit() and 256 <= int(raw) <= 128_000 else 16_000


MAX_OUTPUT_TOKENS = _output_tokens()
MAX_OUTPUT_CHARS = 120_000
TIMEOUT_SECONDS = 600        # one whole generation
READ_TIMEOUT_SECONDS = 120   # silence between two chunks (a model may think before its first word)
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
PROVIDERS.update({
 "openrouter":{"name":"OpenRouter","api_key":"OPENROUTER_API_KEY","model":"OPENROUTER_MODEL","models":"OPENROUTER_MODELS","transport":"chat_completions","endpoint":"https://openrouter.ai/api/v1/chat/completions"},
 "ollama":{"name":"Ollama (local inference)","api_key":"SOVEREIGN_OLLAMA_ENABLED","model":"OLLAMA_MODEL","models":"OLLAMA_MODELS","transport":"chat_completions","endpoint":"http://127.0.0.1:11434/v1/chat/completions"}
})
# ADR-0017 (PROPOSED): Claude through the person's own subscription, in Anthropic's own runtime. Enabled by a flag, not
# a key: Sovereign holds no credential for it. No catalog; the runtime resolves the model names.
PROVIDERS["claude-subscription"] = {"name": "Claude (your subscription)", "api_key": "SOVEREIGN_CLAUDE_SUBSCRIPTION",
    "model": "CLAUDE_SUBSCRIPTION_MODEL", "models": "CLAUDE_SUBSCRIPTION_MODELS", "transport": subscription.TRANSPORT,
    "endpoint": subscription.ENDPOINT, "defaults": ("opus", "fable", "sonnet", "haiku")}
# ADR-0018 (PROPOSED): ChatGPT plan usage through Sign in with ChatGPT, OpenAI's documented flow for locally run apps.
# The sign-in lives in a protected file (chatgpt.py), never in the environment; its model list comes from the account.
CHATGPT_TRANSPORT = "responses_chatgpt"
PROVIDERS["chatgpt-subscription"] = {"name": "ChatGPT (your subscription)", "api_key": "SOVEREIGN_CHATGPT_SUBSCRIPTION",
    "model": "CHATGPT_SUBSCRIPTION_MODEL", "models": "CHATGPT_SUBSCRIPTION_MODELS", "transport": CHATGPT_TRANSPORT,
    "endpoint": chatgpt.RESPONSES}
# ADR-0030 (PROPOSED): Grok through the person's own plan, in xAI's own program. A flag, not a key, as for Claude.
PROVIDERS["grok-subscription"] = {"name": "Grok (your subscription)", "api_key": "SOVEREIGN_GROK_SUBSCRIPTION",
    "model": "GROK_SUBSCRIPTION_MODEL", "models": "GROK_SUBSCRIPTION_MODELS", "transport": grok.TRANSPORT,
    "endpoint": grok.ENDPOINT, "defaults": ("grok-4.7", "grok-4.6", "grok-4.5")}
RUNTIMES = {subscription.TRANSPORT: subscription, grok.TRANSPORT: grok}      # vendor programs run on this computer
SUBSCRIPTIONS = frozenset({"claude-subscription", "chatgpt-subscription", "grok-subscription"})
FLAG_ENABLED = frozenset({"ollama"}) | SUBSCRIPTIONS              # enabled with "1"; there is no API key to hold
CATALOG_URLS={"openai":"https://api.openai.com/v1/models", "anthropic":"https://api.anthropic.com/v1/models", "kimi":"https://api.moonshot.ai/v1/models", "openrouter":"https://openrouter.ai/api/v1/models", "ollama":"http://127.0.0.1:11434/api/tags"}
CATALOGS={}
CATALOG_ERRORS={}

def credential_fingerprint(provider):
    # For ChatGPT the approval is also bound to which sign-in would be used (an opaque value, never a token).
    signed = provider == "chatgpt-subscription" and os.getenv(PROVIDERS[provider]["api_key"]) == "1"
    extra = "\n" + chatgpt.identity() if signed else ""
    return hashlib.sha256((os.getenv(PROVIDERS[provider]["api_key"], "") + extra).encode()).hexdigest()

def cached(provider):
    c=CATALOGS.get(provider,{})
    return c if c.get("credential")==credential_fingerprint(provider) else {}

async def discover(provider):
    """Explicit metadata-only refresh, no context or question; atomic cache replacement."""
    if provider not in CATALOG_URLS: raise ValueError("Unknown provider" if provider not in PROVIDERS else "This connection has no model catalog")
    key=os.getenv(PROVIDERS[provider]["api_key"],"")
    if not key or (provider=="ollama" and key!="1"): raise ValueError("Connection is not configured")
    fingerprint=credential_fingerprint(provider)
    headers={"Authorization":f"Bearer {key}","anthropic-version":"2026-10-21"} if provider=="anthropic" else ({"Authorization":f"Bearer {key}"} if provider!="ollama" else {})
    found={}; params={}; total=0
    try:
        async with asyncio.timeout(20):
            async with httpx.AsyncClient(timeout=10,follow_redirects=False,trust_env=False) as client:
                for page in range(10):
                    async with client.stream("GET",CATALOG_URLS[provider],headers=headers,params=params) as response:
                        if response.status_code!=200: raise ValueError("Catalog request failed; check connection")
                        chunks=bytearray()
                        async for chunk in response.aiter_bytes():
                            total+=len(chunk)
                            if total>4*1024*1024: raise ValueError("Catalog exceeds size limit")
                            chunks.extend(chunk)
                    body=json.loads(chunks)
                    rows=body.get("models" if provider=="ollama" else "data",[])
                    if not isinstance(rows,list): raise ValueError("Invalid catalog")
                    for raw in rows:
                        if not isinstance(raw,dict): raise ValueError("Invalid catalog entry")
                        identifier=raw.get("name" if provider=="ollama" else "id")
                        if not isinstance(identifier,str) or not registry.MODEL_ID.fullmatch(identifier): continue
                        if provider=="ollama" and (re.search(r"[-:]cloud(?:$|:)",identifier) or raw.get("remote_host") or raw.get("remote_model")): continue
                        found[identifier]=registry.model(provider,identifier,raw,"provider_catalog")
                        if len(found)>2500: raise ValueError("Catalog has too many models")
                    if not body.get("has_more"): break
                    cursor=body.get("last_id")
                    if not isinstance(cursor,str) or not registry.MODEL_ID.fullmatch(cursor) or cursor==params.get("after_id"): raise ValueError("Invalid catalog pagination")
                    params={"after_id":cursor,"limit":100}
                else: raise ValueError("Catalog pagination limit")
        if fingerprint!=credential_fingerprint(provider): raise ValueError("Connection changed during discovery")
        CATALOGS[provider]={"credential":fingerprint,"models":found,"fetched_at":time.time()}
        CATALOG_ERRORS.pop(provider,None)
        return {"provider":provider,"count":len(found),"fetched_at":CATALOGS[provider]["fetched_at"],"verified_generation":False}
    except (ValueError,TypeError,AttributeError,httpx.HTTPError,TimeoutError):
        CATALOG_ERRORS[provider]="Discovery failed. Existing catalog retained; retry explicitly."
        raise ValueError(CATALOG_ERRORS[provider]) from None

KIMI_MODELS = frozenset({"kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"})
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
MESSAGES = {
    "configuration": "Provider configuration is missing or invalid. Review the local setup guide.",
    "configuration_changed": "Provider configuration changed. Preview and approve the request again.",
    "authentication": "Provider rejected the credential. Check the configured key, or sign in again for a subscription route.",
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
    if not default and not models:
        if provider == "chatgpt-subscription":      # the account's own list, read only when the route is on
            models = chatgpt.models() if os.getenv(config["api_key"]) == "1" else []
        else:
            models = list(config.get("defaults", ()))
    if default and default not in models:
        models.insert(0, default)
    if not default and models:
        default = models[0]
    discovered=cached(provider).get("models",{})
    models=list(dict.fromkeys([*models,*discovered]))
    if len(models)>2500 or any(not registry.MODEL_ID.fullmatch(m) for m in models):
        raise ValueError("Invalid model configuration")
    if provider=="ollama" and any(re.search(r"[-:]cloud(?:$|:)",m) for m in models):
        raise ValueError("Cloud Ollama models are excluded from local inference")
    if provider == "grok-subscription" and any(not grok.MODEL.fullmatch(m) for m in models):
        raise ValueError("Only xAI's own grok- models can use the Grok plan route")
    return config, default or None, models


def resolve_profile(provider: str, model: str | None = None, stream: bool = False, options: dict | None = None, visuals: bool = False) -> dict | None:
    """Local configuration and cached discovery only; never performs discovery or generation."""
    if provider == "local":
        if model is not None or stream or options or visuals:
            raise ValueError("Local evidence has no model or streaming generation.")
        return None
    config, default, models = _configuration(provider)
    selected = model if model is not None else default
    if model is not None and model not in models:
        raise ValueError("Selected model is not in the configured provider allowlist.")
    metadata=cached(provider).get("models",{}).get(selected) or (registry.model(provider,selected) if selected else None)
    configuration = json.dumps({"default": default, "models": models,"selected_metadata":metadata}, sort_keys=True, separators=(",", ":"))
    return {"version": VERSION, "provider": provider, "model": selected, "transport": config["transport"],
            "endpoint": config["endpoint"], "stream": stream, "max_output_tokens": MAX_OUTPUT_TOKENS,
            "max_output_chars": MAX_OUTPUT_CHARS, "timeout_seconds": TIMEOUT_SECONDS,
            "credential_sha256": credential_fingerprint(provider),
            "history": provider != "kimi" or selected is None,
            "options": registry.options(provider, selected, options, metadata), "visuals": visuals, "registry_version": registry.VERSION,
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
        has_key = (os.getenv(config["api_key"]) == "1") if provider in FLAG_ENABLED else bool(os.getenv(config["api_key"]))
        if provider == "claude-subscription" and has_key and not subscription.available():
            error = "The Claude Agent SDK is not installed (pip install 'sovereign-os[subscriptions]')."
        if provider == "claude-subscription" and has_key and not error and subscription.rerouted():
            error = ("This shell redirects Claude away from your subscription (" + ", ".join(subscription.rerouted()[:4])
                     + "). Unset it and restart to use this route.")
        if provider == "chatgpt-subscription" and has_key and not error and not chatgpt.identity():
            error = "Not signed in with ChatGPT. Run: python -m sovereign.chatgpt login"
        if provider == "grok-subscription" and has_key and not error:
            error = grok.problem()
        ready = bool(has_key and models and not error)
        options.append({"id": provider, "name": config["name"], "cloud": True, "ready": ready,
                        "configured": ready, "verified": False, "default_model": default,
                        "status": "invalid_configuration" if error else "configured_unverified" if ready else "awaiting_credentials",
                        "error": error or CATALOG_ERRORS.get(provider), "local_inference":provider=="ollama",
                        "billing": "subscription" if provider in SUBSCRIPTIONS else "local" if provider == "ollama" else "api",
                        "discovery": {"fetched_at":cached(provider).get("fetched_at"),"generation_verified":False},
                        "models": [{**cached(provider).get("models",{}).get(m,registry.model(provider,m)), "ready":ready} for m in models]})
    return options


def payload(profile: dict, messages: list[dict]) -> dict:
    """Deterministic HTTP body, including optional UI instructions, exposed and token-bound."""
    if profile.get("visuals"):
        from .visuals import PROMPT
        messages=[dict(m) for m in messages]
        messages[0]={**messages[0],"content":messages[0]["content"]+"\n\n"+PROMPT}
    if profile["transport"] in RUNTIMES:
        body = subscription.payload(profile, messages)
        return grok.payload(profile, body) if profile["transport"] == grok.TRANSPORT else body
    settings=profile.get("options",{})
    if profile["transport"] == CHATGPT_TRANSPORT:
        # OpenAI's plan-usage rules: `store: false` and `stream: true` always; instructions instead of a system
        # message; no `max_output_tokens` and none of the other fields that route rejects.
        if not profile["stream"]:
            raise ValueError("ChatGPT plan usage requires a streamed reply.")
        if not messages or messages[0]["role"] != "system":
            raise ValueError("ChatGPT plan usage requires the compiler's system message.")
        return {"model": profile["model"], "instructions": messages[0]["content"],
                "input": [{"role": m["role"], "content": m["content"]} for m in messages[1:]], "store": False,
                "stream": True, **({"reasoning": {"effort": settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    common = {"model": profile["model"], "stream": profile["stream"]}
    if profile["provider"] == "openai":
        return {**common, "input": messages, "max_output_tokens": profile["max_output_tokens"], "store": False, **({"reasoning":{"effort":settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    if profile["provider"] == "anthropic":
        if not messages or messages[0]["role"] != "system":
            raise ValueError("Claude requires the compiler's system message.")
        return {**common, "system": messages[0]["content"], "messages": messages[1:],
                "max_tokens": profile["max_output_tokens"], **({"output_config":{"effort":settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    if not profile["history"] and any(m["role"] == "assistant" for m in messages):
        raise ValueError("Kimi K3 continuation requires a separately approved reasoning-state contract. Start a new conversation.")
    result = {**common, "messages": messages, "max_tokens" if profile["provider"]=="ollama" else "max_completion_tokens": profile["max_output_tokens"]}
    if profile["provider"]=="kimi": result["reasoning_effort"]=settings.get("reasoning_effort","low")
    if profile["provider"]=="openrouter": result["provider"]={"only":[settings["upstream"]],"allow_fallbacks":False,"require_parameters":True}
    if profile["stream"]:
        result["stream_options"] = {"include_usage": True}
    return result


def _integer(value):
    return value if type(value) is int and 0 <= value <= 10**10 else None


def _usage(raw: dict | None, provider: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {"input_tokens": _integer(raw.get("prompt_tokens" if provider in {"kimi","openrouter","ollama"} else "input_tokens")),
            "output_tokens": _integer(raw.get("completion_tokens" if provider in {"kimi","openrouter","ollama"} else "output_tokens")),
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
    reported_model = reported_provider = None
    async for event in _sse(response):
        if terminal:
            raise ProviderError("protocol")
        if isinstance(event,dict):
            identity=event.get("response") or event.get("message") or event
            if isinstance(identity,dict) and isinstance(identity.get("model"),str) and registry.MODEL_ID.fullmatch(identity["model"]):
                if reported_model is not None and reported_model!=identity["model"]: raise ProviderError("protocol")
                reported_model=identity["model"]
            if isinstance(event.get("provider"),str) and re.fullmatch(r"[A-Za-z0-9 _./:-]{1,100}",event["provider"]):
                if reported_provider is not None and reported_provider!=event["provider"]: raise ProviderError("protocol")
                reported_provider=event["provider"]
        if provider in {"kimi","openrouter","ollama"}:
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
            # A plan limit can arrive after streaming began (OpenAI plan-usage docs); it is a limit, not an outage.
            failure = event.get("error") or (event.get("response") or {}).get("error") or {}
            code = failure.get("code") if isinstance(failure, dict) else None
            raise ProviderError("rate_limit" if code == "subscription_sharing_usage_limit_exceeded" else "unavailable")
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
    yield {"type": "done", "usage": usage, "finish_reason": reason, "complete": True, "reported_model":reported_model, "reported_upstream":reported_provider}


async def _execute(provider: str, messages: list[dict], profile: dict):
    # Compare immediately before egress, including allowlist/default changes. Never consult a new model silently.
    try:
        current = resolve_profile(provider, profile.get("model"), profile.get("stream", False), profile.get("options"), profile.get("visuals",False))
    except ValueError:
        raise ProviderError("configuration_changed") from None
    if current != profile:
        raise ProviderError("configuration_changed")
    if profile["transport"] in RUNTIMES:
        if os.getenv(PROVIDERS[provider]["api_key"]) != "1" or not profile["model"]:
            raise ProviderError("configuration")
        try:
            async with asyncio.timeout(profile["timeout_seconds"]):
                async for event in RUNTIMES[profile["transport"]].execute(profile, payload(profile, messages), ProviderError, _delta):
                    yield event if event["type"] == "delta" else {
                        **event, "provider": provider, "model": profile["model"], "request_id": None,
                        "configuration": profile.get("options", {}), "transport": profile["transport"]}
        except TimeoutError:
            raise ProviderError("timeout") from None
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
            raise ProviderError("protocol") from None
        return
    key = os.getenv(PROVIDERS[provider]["api_key"])
    if not key or not profile["model"]:
        raise ProviderError("configuration")
    parser = provider
    if profile["transport"] == CHATGPT_TRANSPORT:
        if key != "1":
            raise ProviderError("configuration")
        try:
            key = chatgpt.access_token()        # renewed first when about to expire; never an API key
        except chatgpt.SignInError:
            raise ProviderError("authentication") from None
        parser = "openai"                       # the same Responses stream
    body = payload(profile, messages)
    headers = {"content-type": "application/json"}
    if provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    elif provider!="ollama":
        headers["Authorization"] = f"Bearer {key}"
    chars = 0
    try:
        async with asyncio.timeout(profile["timeout_seconds"]):
            async with httpx.AsyncClient(timeout=httpx.Timeout(READ_TIMEOUT_SECONDS, connect=10.0), follow_redirects=False, trust_env=False) as client:
                async with client.stream("POST", profile["endpoint"], headers=headers, json=body) as response:
                    if response.status_code != 200:
                        code = ("authentication" if response.status_code in {401, 403} else "rate_limit" if response.status_code == 429
                                else "invalid_request" if 400 <= response.status_code < 500 else "unavailable")
                        raise ProviderError(code)
                    request_id = _identifier(response.headers.get("x-request-id") or response.headers.get("request-id"))
                    if profile["stream"]:
                        async for event in _stream_events(response, parser):
                            if event["type"] == "delta":
                                chars += len(event["text"])
                                if chars > profile["max_output_chars"]:
                                    raise ProviderError("output_limit")
                                yield event
                            else:
                                if not chars:
                                    raise ProviderError("incomplete")
                                yield {**event, "provider": provider, "model": profile["model"], "request_id": request_id, "configuration":profile.get("options",{}), "transport":profile["transport"]}
                    else:
                        chunks = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(chunks) + len(chunk) > MAX_STREAM_BYTES:
                                raise ProviderError("output_limit")
                            chunks.extend(chunk)
                        data=json.loads(chunks)
                        text, usage, reason = _complete_nonstream(data, provider)
                        event = _delta(text)
                        if not event["text"]:
                            raise ProviderError("incomplete")
                        if len(event["text"]) > profile["max_output_chars"]:
                            raise ProviderError("output_limit")
                        yield event
                        yield {"type": "done", "provider": provider, "model": profile["model"], "request_id": request_id,
                               "usage": usage, "finish_reason": reason, "complete": True,
                               "reported_model": data.get("model") if isinstance(data.get("model"),str) and registry.MODEL_ID.fullmatch(data["model"]) else None,
                               "reported_upstream": _identifier(data.get("provider")), "configuration":profile.get("options",{})}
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
