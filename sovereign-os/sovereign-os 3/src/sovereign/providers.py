"""Bounded, replaceable text providers. All egress enters through generate (ADR-0010).

No provider state, credentials, request bodies or raw provider errors are persisted. HTTPX
is used against the providers' documented HTTP interfaces; redirects, retries, proxy
inheritance, hosted conversations and fallback are deliberately disabled. The one tool is the provider's own web
search, only in a request whose approved profile says so (ADR-0025).
"""
from __future__ import annotations

import asyncio
import contextlib
from contextvars import ContextVar
import hashlib
import json
import os
import threading
import time
from datetime import date
from . import registry
from . import chatgpt
from . import grok
from . import local
from . import subscription
from . import web as websearch
from . import research as researching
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
WEB_FACTOR = 8                # a web-search reply carries the result pages back in its stream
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
 "ollama":{"name":"Ollama (local inference)","api_key":"SOVEREIGN_OLLAMA_ENABLED","model":"OLLAMA_MODEL","models":"OLLAMA_MODELS","transport":"ollama_chat","endpoint":"http://127.0.0.1:11434/api/chat"}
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
# ADR-0028 (PROPOSED): Ollama's own API, because only it can set the context size and refuse to shorten a prompt silently.
OLLAMA = "http://127.0.0.1:11434"
LOCAL_TIMEOUT_SECONDS = 1800       # a long answer from a model on a laptop
LOCAL_READ_TIMEOUT_SECONDS = 600   # loading the weights and reading a long prompt both come before the first word
MAX_LOCAL_STREAM_BYTES = 32 * 1024 * 1024
MAX_LOCAL_EVENTS = 100_000         # one line per token, reasoning included; the byte bound applies as well
LOCAL_REFRESH_SECONDS = 15
# What a vendor's runtime would read from the environment besides its own flag: removed in local-only mode.
RUNTIME_CREDENTIALS = ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "AWS_BEARER_TOKEN_BEDROCK", "XAI_API_KEY")
# ADR-0030 (PROPOSED): Grok through the person's own plan, in xAI's own program. A flag, not a key, as for Claude.
PROVIDERS["grok-subscription"] = {"name": "Grok (your subscription)", "api_key": "SOVEREIGN_GROK_SUBSCRIPTION",
    "model": "GROK_SUBSCRIPTION_MODEL", "models": "GROK_SUBSCRIPTION_MODELS", "transport": grok.TRANSPORT,
    "endpoint": grok.ENDPOINT, "defaults": ("grok-4.7", "grok-4.6", "grok-4.5")}
remove_leftovers = grok.remove_leftovers
RUNTIMES = {subscription.TRANSPORT: subscription, grok.TRANSPORT: grok}      # vendor programs run on this computer
SUBSCRIPTIONS = frozenset({"claude-subscription", "chatgpt-subscription", "grok-subscription"})
FLAG_ENABLED = frozenset({"ollama"}) | SUBSCRIPTIONS              # enabled with "1"; there is no API key to hold
CATALOG_URLS={"openai":"https://api.openai.com/v1/models", "anthropic":"https://api.anthropic.com/v1/models", "kimi":"https://api.moonshot.ai/v1/models", "openrouter":"https://openrouter.ai/api/v1/models", "ollama":OLLAMA+"/api/tags"}
CATALOGS={}
CATALOG_ERRORS={}

def _refused(provider):
    """Local-only mode: every route that is not on this computer is refused before anything is prepared for it."""
    return local.active() and provider not in local.ROUTES


def _local_context(metadata) -> int:
    """Tokens the local model may hold at once. Bigger needs more memory; never more than the model itself supports."""
    raw = os.getenv("SOVEREIGN_LOCAL_CONTEXT", "")
    wanted = int(raw) if raw.isascii() and raw.isdigit() and 2048 <= int(raw) <= 1_048_576 else 32_768
    limit = (metadata or {}).get("context_window")
    return min(wanted, int(limit)) if limit and limit >= 1 else wanted


async def _small_json(client, method, path, body=None):
    """One bounded metadata answer from Ollama on this computer."""
    chunks = bytearray()
    async with client.stream(method, OLLAMA + path, json=body) as response:
        if response.status_code != 200:
            raise ValueError("Unexpected status")
        async for chunk in response.aiter_bytes():
            chunks.extend(chunk)
            if len(chunks) > 4 * 1024 * 1024:
                raise ValueError("Answer exceeds size limit")
    found = json.loads(chunks)
    if not isinstance(found, dict):
        raise ValueError("Invalid answer")
    return found


async def _cloud_disabled(client) -> bool:
    """Whether Ollama reports its own cloud features off. An answer it cannot give (an old version) counts as on."""
    try:
        cloud = (await _small_json(client, "GET", "/api/status")).get("cloud")
        return isinstance(cloud, dict) and cloud.get("disabled") is True
    except ValueError:
        return False


async def _discover_local():
    """The chat models installed on this computer. Sends no content; models that run elsewhere are left out."""
    fingerprint = credential_fingerprint("ollama")
    try:
        async with asyncio.timeout(20):
            async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client:
                rows = (await _small_json(client, "GET", "/api/tags")).get("models", [])
                if not isinstance(rows, list) or len(rows) > 500:
                    raise ValueError("Invalid catalog")
                found = {}
                for raw in rows:
                    if not isinstance(raw, dict):
                        raise ValueError("Invalid catalog entry")
                    name, able = raw.get("name"), raw.get("capabilities")
                    if not isinstance(name, str) or not registry.MODEL_ID.fullmatch(name):
                        continue
                    if name.lower().endswith(":local"):      # Ollama reads this ending as a source, not a tag
                        continue
                    if re.search(r"[-:]cloud(?:$|:)", name) or raw.get("remote_host") or raw.get("remote_model"):
                        continue
                    if isinstance(able, list) and "completion" not in able:      # for example an embedding model
                        continue
                    details = raw.get("details") if isinstance(raw.get("details"), dict) else {}
                    meta = {"name": name, "context_length": details.get("context_length"), "digest": raw.get("digest")}
                    if isinstance(able, list) and "thinking" in able:
                        try:
                            meta["thinking"] = (await _small_json(client, "POST", "/api/show", {"model": name})).get("thinking")
                        except (ValueError, httpx.HTTPError):
                            pass                                                  # unknown controls: offer none
                    found[name] = registry.model("ollama", name, meta, "provider_catalog")
                cloud_off = await _cloud_disabled(client) if local.active() else None
    except (httpx.HTTPError, TimeoutError):
        CATALOG_ERRORS["ollama"] = MESSAGES["local_unavailable"]
        raise ValueError(CATALOG_ERRORS["ollama"]) from None
    except (ValueError, TypeError, AttributeError):
        CATALOG_ERRORS["ollama"] = "Ollama's model list could not be read. The previous list is kept."
        raise ValueError(CATALOG_ERRORS["ollama"]) from None
    CATALOGS["ollama"] = {"credential": fingerprint, "models": found, "fetched_at": time.time(), "cloud_disabled": cloud_off}
    CATALOG_ERRORS.pop("ollama", None)
    return {"provider": "ollama", "count": len(found), "fetched_at": CATALOGS["ollama"]["fetched_at"], "verified_generation": False}


_local_attempt = -1e9
_local_lock = threading.Lock()


def refresh_local() -> None:
    """Keep the installed-model list current without a button: it only asks this computer. Failure is shown, not raised."""
    global _local_attempt
    if os.getenv(PROVIDERS["ollama"]["api_key"]) != "1":
        return
    with _local_lock:           # a second caller waits for the answer instead of reporting an empty list
        if time.monotonic() - _local_attempt < LOCAL_REFRESH_SECONDS:
            return
        try:
            asyncio.run(_discover_local())
        except ValueError:
            pass
        _local_attempt = time.monotonic()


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
    if _refused(provider): raise ValueError(local.REFUSED)
    key=os.getenv(PROVIDERS[provider]["api_key"],"")
    if not key or (provider=="ollama" and key!="1"): raise ValueError("Connection is not configured")
    if provider=="ollama": return await _discover_local()
    fingerprint=credential_fingerprint(provider)
    headers={"Authorization":f"Bearer {key}","anthropic-version":"2026-10-21"} if provider=="anthropic" else {"Authorization":f"Bearer {key}"}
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
                    rows=body.get("data",[])
                    if not isinstance(rows,list): raise ValueError("Invalid catalog")
                    for raw in rows:
                        if not isinstance(raw,dict): raise ValueError("Invalid catalog entry")
                        identifier=raw.get("id")
                        if not isinstance(identifier,str) or not registry.MODEL_ID.fullmatch(identifier): continue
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
LOCAL_UNIDENTIFIED = ("Ollama did not say which version of this model is installed, so it cannot be approved. Check that Ollama is "
                      "running, then refresh the model list.")
MESSAGES = {
    "configuration": "Provider configuration is missing or invalid. Review the local setup guide.",
    "configuration_changed": "Provider configuration changed. Preview and approve the request again.",
    "authentication": "Provider rejected the credential. Check the configured key, or sign in again for a subscription route.",
    "rate_limit": "The provider's rate or account limit is reached. Nothing was sent to another provider.",
    "unavailable": "Provider is unavailable. Retry deliberately; no other provider was called.",
    "invalid_request": "Provider rejected this model or request. Review configuration and account access, or try again with web search off.",
    "timeout": "Generation timed out. Any partial reply is incomplete and excluded from history.",
    "incomplete": "Generation ended before a complete reply. Any partial reply is excluded from history.",
    "refusal": "The provider declined to complete this reply. Partial text was discarded and excluded from history.",
    "output_limit": "Generation exceeded the local output limit. Partial text is excluded from history.",
    "search_limit": "A searcher made more searches than Sovereign allows, so it was ended.",
    "withdrawn": "Something this reply was written from was forgotten, removed or restricted to this device meanwhile, so nothing more was sent and the reply ended.",
    "local_only": local.REFUSED,
    "local_unavailable": "Ollama is not running on this computer. Open the Ollama app, or run: ollama serve. No other provider was called.",
    "local_model_missing": "This model is not installed on this computer. Install it with: ollama pull, or choose another model.",
    "local_cloud_on": "Ollama's own cloud features are on, so local-only mode will not use it. Run: python3 scripts/local_model.py setup, then restart Ollama.",
    "context_limit": "This message, with its history and memory, is longer than the local model can hold at once. Nothing was shortened silently. Start a new conversation, send less, or raise SOVEREIGN_LOCAL_CONTEXT.",
    "protocol": "Provider returned an unsupported or malformed response. Partial text is excluded from history.",
}


# OpenAI's documented reasons on the ChatGPT plan route (errors-and-recovery, read 2026-12-31).
PLAN_REASONS = {
    "subscription_sharing_usage_limit_exceeded": "Your ChatGPT plan's usage limit for apps like this one is reached for now. Web searches use more of it. See chatgpt.com/settings/usage. Nothing was sent to another provider.",
    "subscription_sharing_usage_unavailable": "OpenAI could not check your ChatGPT plan's usage just now. Try again in a few minutes.",
    "subscription_sharing_user_not_eligible": "OpenAI does not allow plan usage from apps for this ChatGPT account or workspace.",
    "subscription_sharing_unsupported_capability": "OpenAI does not accept part of this request on a ChatGPT plan. Try another model, or turn web search off.",
    "subscription_sharing_user_unavailable": "OpenAI could not read your ChatGPT account just now. Try again in a few minutes.",
}


class ProviderError(Exception):
    """`reason` is the provider's own machine-readable code, already reduced to a short identifier; its free text is
    never relayed."""
    def __init__(self, code: str, reason: str | None = None, retry: int | None = None):
        self.code = code if code in MESSAGES else "unavailable"
        said = " ".join(filter(None, (f"The provider's reason: {reason}." if reason and reason not in PLAN_REASONS else "",
                                      f"It asks to wait {retry} seconds." if retry else "")))
        super().__init__(" ".join(filter(None, (PLAN_REASONS.get(reason) or MESSAGES[self.code], said))))

    def event(self):
        return {"type": "error", "code": self.code, "message": str(self), "complete": False}


def _reason(value) -> str | None:
    """The short code of a provider's error object, or None. Never its message, which can quote the request."""
    error = value.get("error") if isinstance(value, dict) else None
    for code in (error.get("code"), error.get("type")) if isinstance(error, dict) else ():
        if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{2,79}", code):
            return code
    return None


async def _refusal(response) -> ProviderError:
    status = response.status_code
    code = ("authentication" if status in {401, 403} else "rate_limit" if status == 429
            else "invalid_request" if 400 <= status < 500 else "unavailable")
    body = bytearray()
    try:
        async for chunk in response.aiter_bytes():
            body.extend(chunk[:65_536 - len(body)])
            if len(body) >= 65_536:
                break
        reason = _reason(json.loads(body))
    except (ValueError, httpx.HTTPError):
        reason = None
    wait = response.headers.get("retry-after", "")
    return ProviderError(code, reason, int(wait) if re.fullmatch(r"[1-9][0-9]{0,5}", wait) else None)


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
    if provider == "openrouter" and any("online" in m.lower().split(":")[1:] for m in models):
        raise ValueError("OpenRouter models ending in :online search the web and are excluded.")
    discovered=cached(provider).get("models",{})
    models=list(dict.fromkeys([*models,*discovered]))
    if provider == "openrouter":            # discovered names too: this suffix searches the web
        models = [m for m in models if "online" not in m.lower().split(":")[1:]]
    if len(models)>2500 or any(not registry.MODEL_ID.fullmatch(m) for m in models):
        raise ValueError("Invalid model configuration")
    if provider=="ollama" and any(re.search(r"[-:]cloud(?:$|:)",m) for m in models):
        raise ValueError("Cloud Ollama models are excluded from local inference")
    if provider=="ollama" and any(m.lower().endswith(":local") for m in models):
        raise ValueError("Name a local model without the :local ending; Sovereign adds it")
    if provider == "grok-subscription" and any(not grok.MODEL.fullmatch(m) for m in models):
        raise ValueError("Only xAI's own grok- models can use the Grok plan route")
    return config, default or None, models


def resolve_profile(provider: str, model: str | None = None, stream: bool = False, options: dict | None = None, visuals: bool = False, web: bool = False, research: bool = False) -> dict | None:
    """Local configuration and cached discovery only; never performs discovery or generation. `web` gives this one call
    the search tool. `research` (ADR-0031) gives it none, and lets it ask for separate calls that have it."""
    if web and research:
        raise ValueError("One call cannot both hold private context and search.")
    if provider == "local":
        if model is not None or stream or options or visuals or web or research:
            raise ValueError("Local evidence has no model or streaming generation.")
        return None
    if (web or research) and provider not in websearch.PROVIDERS:
        raise ValueError("Web search is not available on this connection. Turn it off, or choose Claude or ChatGPT.")
    if provider in PROVIDERS and _refused(provider):
        raise ValueError(local.REFUSED)
    config, default, models = _configuration(provider)
    selected = model if model is not None else default
    if model is not None and model not in models:
        raise ValueError("Selected model is not in the configured provider allowlist.")
    metadata=cached(provider).get("models",{}).get(selected) or (registry.model(provider,selected) if selected else None)
    configuration = json.dumps({"default": default, "models": models,"selected_metadata":metadata}, sort_keys=True, separators=(",", ":"))
    bounds = {"max_output_tokens": MAX_OUTPUT_TOKENS, "timeout_seconds": websearch.TIMEOUT_SECONDS if web else TIMEOUT_SECONDS}
    if (web or research) and not os.getenv("SOVEREIGN_MAX_OUTPUT_TOKENS"):
        bounds["max_output_tokens"] = max(MAX_OUTPUT_TOKENS, websearch.OUTPUT_TOKENS)
    if provider == "ollama":
        context_tokens = _local_context(metadata)
        if not isinstance((metadata or {}).get("digest"), str) or not metadata["digest"]:
            raise ValueError(LOCAL_UNIDENTIFIED)         # an approval names exact weights, and nothing says which these are
        bounds = {"max_output_tokens": min(MAX_OUTPUT_TOKENS, context_tokens // 2), "timeout_seconds": LOCAL_TIMEOUT_SECONDS,
                  "context_tokens": context_tokens, "local_only": local.active(), "model_digest": (metadata or {}).get("digest")}
    return {"version": VERSION, "provider": provider, "model": selected, "transport": config["transport"],
            "endpoint": config["endpoint"], "stream": stream, **bounds,
            "max_output_chars": MAX_OUTPUT_CHARS,
            "credential_sha256": credential_fingerprint(provider),
            "history": provider != "kimi" or selected is None,
            "options": registry.options(provider, selected, options, metadata), "visuals": visuals, "web": web, **({"today": date.today().isoformat()} if web or research else {}),
            **({"research": {"version": researching.VERSION, "text_sha256": researching.TEXT_SHA256, "rounds": list(researching.ROUNDS), "parallel": researching.PARALLEL,
                             "searcher": resolve_profile(provider, selected, True, options, False, True)}} if research else {}), "registry_version": registry.VERSION,
            "configuration_sha256": hashlib.sha256(configuration.encode()).hexdigest()}


def available() -> list[dict]:
    options = [{"id": "local", "name": "Local evidence (no AI)", "cloud": False, "ready": True,
                "configured": True, "verified": False, "status": "local_evidence", "default_model": None, "models": []}]
    for provider, config in PROVIDERS.items():
        if _refused(provider):        # nothing about the route is looked up, so nothing can be requested for it
            options.append({"id": provider, "name": config["name"], "cloud": True, "ready": False, "configured": False,
                            "verified": False, "default_model": None, "status": "off_local_only", "error": local.REFUSED,
                            "local_inference": False, "billing": "subscription" if provider in SUBSCRIPTIONS else "api",
                            "discovery": {"fetched_at": None, "generation_verified": False}, "models": []})
            continue
        error = None
        try:
            _, default, models = _configuration(provider)
        except ValueError as exc:
            default, models, error = None, [], str(exc)
        # Presence only. This never verifies an account or makes a billable request.
        has_key = (os.getenv(config["api_key"]) == "1") if provider in FLAG_ENABLED else bool(os.getenv(config["api_key"]))
        if provider == "claude-subscription" and has_key and not subscription.available():
            error = "The Claude Agent SDK is not installed (pip install 'sovereign-os[subscriptions]')."
        elif provider == "claude-subscription" and has_key:
            error = error or subscription.redirected()
        if provider == "chatgpt-subscription" and has_key and not error and not chatgpt.identity():
            error = "Not signed in with ChatGPT. Run: python -m sovereign.chatgpt login"
        if provider == "ollama" and local.active() and cached(provider).get("cloud_disabled") is False:
            error = MESSAGES["local_cloud_on"]
        if provider == "grok-subscription" and has_key and not error:
            error = grok.problem()
        ready = bool(has_key and models and not error)
        options.append({"id": provider, "name": config["name"], "cloud": True, "ready": ready,
                        "configured": ready, "verified": False, "default_model": default,
                        "status": "invalid_configuration" if error else "configured_unverified" if ready else "awaiting_credentials",
                        "error": error or CATALOG_ERRORS.get(provider), "local_inference":provider=="ollama",
                        "web_search": provider in websearch.PROVIDERS,
                        "billing": "subscription" if provider in SUBSCRIPTIONS else "local" if provider == "ollama" else "api",
                        "discovery": {"fetched_at":cached(provider).get("fetched_at"),"generation_verified":False},
                        "models": [{**cached(provider).get("models",{}).get(m,registry.model(provider,m)), "ready":ready} for m in models]})
    return options


def _blocks(message: dict, style: str) -> dict:
    """One message on the wire. Page pictures (ADR-0025) follow its text, each announced by its label and page."""
    if not message.get("images"):
        return {"role": message["role"], "content": message["content"]}
    text = "text" if style == "anthropic" else "input_text"
    content = [{"type": text, "text": message["content"]}]
    for image in message["images"]:
        content.append({"type": text, "text": f"[{image['label']}] page {image['page']}:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image["data"]}}
                       if style == "anthropic" else
                       {"type": "input_image", "image_url": f"data:image/jpeg;base64,{image['data']}", "detail": "high"})
    return {"role": message["role"], "content": content}


def payload(profile: dict, messages: list[dict]) -> dict:
    """Deterministic HTTP body, including optional UI instructions, exposed and token-bound."""
    if profile.get("visuals"):
        from .visuals import PROMPT
        messages=[dict(m) for m in messages]
        messages[0]={**messages[0],"content":messages[0]["content"]+"\n\n"+PROMPT}
    if profile.get("web"):
        messages=[dict(m) for m in messages]
        messages[0]={**messages[0],"content":messages[0]["content"]+f"\n\nToday is {profile['today']}. "+websearch.PROMPT}
    if profile.get("research"):
        messages=[dict(m) for m in messages]
        messages[0]={**messages[0],"content":messages[0]["content"]+f"\n\nToday is {profile['today']}. "+researching.LEAD}
    if profile["transport"] in RUNTIMES:
        body = subscription.payload(profile, messages)
        if not isinstance(body["prompt"], str) and profile["transport"] == grok.TRANSPORT:
            raise ValueError("This connection does not accept pictures.")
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
                "input": [_blocks(m, "openai") for m in messages[1:]], "store": False,
                "stream": True, **({"tools": [{"type": "web_search"}]} if profile.get("web") else {}), **({"reasoning": {"effort": settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    if profile["provider"] == "ollama":
        if any(m.get("images") for m in messages):
            raise ValueError("This connection does not accept pictures.")
        # `:local` makes Ollama itself refuse a model that runs elsewhere, even one renamed to look local. Without
        # truncate and shift it would drop the start of a long prompt and answer as if nothing were missing.
        effort = settings.get("reasoning_effort")
        return {"model": f"{profile['model']}:local", "messages": messages, "stream": profile["stream"],
                "truncate": False, "shift": False,
                "options": {"num_ctx": profile["context_tokens"], "num_predict": profile["max_output_tokens"]},
                **({"think": {"none": False, "on": True}.get(effort, effort)} if effort else {})}
    common = {"model": profile["model"], "stream": profile["stream"]}
    if profile["provider"] == "openai":
        if profile.get("web"):
            common = {**common, "tools": [{"type": "web_search"}], "max_tool_calls": websearch.MAX_TOOL_CALLS}
        return {**common, "input": [_blocks(m, "openai") for m in messages], "max_output_tokens": profile["max_output_tokens"], "store": False, **({"reasoning":{"effort":settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    if profile["provider"] == "anthropic":
        if not messages or messages[0]["role"] != "system":
            raise ValueError("Claude requires the compiler's system message.")
        if profile.get("web"):       # the basic version: searches only, no code execution on the provider's side
            common = {**common, "tools": [{"type": "web_search_20250305", "name": "web_search",
                                           "max_uses": websearch.API_SEARCHES}]}
        return {**common, "system": messages[0]["content"], "messages": [_blocks(m, "anthropic") for m in messages[1:]],
                "max_tokens": profile["max_output_tokens"], **({"output_config":{"effort":settings["reasoning_effort"]}} if "reasoning_effort" in settings else {})}
    if any(m.get("images") for m in messages):
        raise ValueError("This connection does not accept pictures.")
    if not profile["history"] and any(m["role"] == "assistant" for m in messages):
        raise ValueError("Kimi K3 continuation requires a separately approved reasoning-state contract. Start a new conversation.")
    result = {**common, "messages": messages, "max_completion_tokens": profile["max_output_tokens"]}
    if profile["provider"]=="kimi": result["reasoning_effort"]=settings.get("reasoning_effort","low")
    if profile["provider"]=="openrouter": result["provider"]={"only":[settings["upstream"]],"allow_fallbacks":False,"require_parameters":True}
    if profile["stream"]:
        result["stream_options"] = {"include_usage": True}
    return result


def _integer(value):
    return value if type(value) is int and 0 <= value <= 10**10 else None


def _usage(raw: dict | None, provider: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {"input_tokens": _integer(raw.get("prompt_tokens" if provider in {"kimi","openrouter"} else "input_tokens")),
            "output_tokens": _integer(raw.get("completion_tokens" if provider in {"kimi","openrouter"} else "output_tokens")),
            "total_tokens": _integer(raw.get("total_tokens")), "cost_usd": None}


def _identifier(value):
    # Provider headers are untrusted; never relay arbitrary values or secret-bearing error objects.
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", value) else None


def _delta(text):
    if not isinstance(text, str):
        raise ProviderError("protocol")
    return {"type": "delta", "text": text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")}


def _searching(query=None):
    """Tell the interface a search is running. The query is the model's own text: display only."""
    return {"type": "tool", "tool": "web_search", **({"query": query} if query else {})}


def _openai_item(item: dict, trail) -> str | None:
    """Record a Responses output item's searches and cited pages. Returns the latest query, if it is a search."""
    latest = None
    if item.get("type") == "web_search_call":
        action = item.get("action") if isinstance(item.get("action"), dict) else {}
        queries = action.get("queries") if isinstance(action.get("queries"), list) else [action.get("query")]
        for query in queries:
            latest = trail.query(query) or latest
        if action.get("type") == "open_page":
            latest = trail.opened(action.get("url")) or latest
    for block in item.get("content") or []:
        for note in (block.get("annotations") or []) if isinstance(block, dict) else []:
            if isinstance(note, dict) and note.get("type") == "url_citation":
                trail.page(note.get("url"), note.get("title"), cited=True)
    return latest


def _anthropic_results(block: dict, trail) -> None:
    found = block.get("content")         # a list of pages, or one error object: a failed search has no page
    for page in found if isinstance(found, list) else []:
        if isinstance(page, dict) and page.get("type") == "web_search_result":
            trail.page(page.get("url"), page.get("title"))


def _anthropic_citations(notes, trail) -> str:
    """Claude sends citations beside the text; put them in it, so they travel with the reply and stay visible."""
    urls = dict.fromkeys(trail.page(n.get("url"), n.get("title"), cited=True) for n in notes
                         if isinstance(n, dict) and n.get("type") == "web_search_result_location")
    links = [trail.link(u) for u in urls if u]
    return f" ({', '.join(links)})" if links else ""


async def _sse(response, factor: int = 1) -> AsyncIterator[dict | str]:
    """Bound wire bytes, event bytes and event count before parsing provider SSE."""
    max_stream, max_event, max_events = MAX_STREAM_BYTES * factor, MAX_EVENT_BYTES * factor, MAX_EVENTS * factor
    buffer = b""
    data = []
    size = total = events = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > max_stream:
            raise ProviderError("output_limit")
        *whole, buffer = (buffer + chunk).split(b"\n")
        for line in whole:
            line = line.rstrip(b"\r")
            size += len(line)
            if size > max_event:
                raise ProviderError("output_limit")
            if not line:
                if data:
                    events += 1
                    if events > max_events:
                        raise ProviderError("output_limit")
                    raw = b"\n".join(data).decode("utf-8")
                    item = "[DONE]" if raw == "[DONE]" else json.loads(raw)
                    if not isinstance(item, (dict, str)) or (isinstance(item, str) and item != "[DONE]"):
                        raise ProviderError("protocol")
                    yield item
                data, size = [], 0
            elif line.startswith(b"data:"):
                data.append(line[5:].lstrip(b" "))
        if len(buffer) + size > max_event:
            raise ProviderError("output_limit")
    if buffer or data:
        raise ProviderError("incomplete")


def _complete_nonstream(data: dict, provider: str, trail=None):
    if provider == "openai":
        if data.get("status") != "completed":
            raise ProviderError("incomplete")
        texts, gap = [], False
        for item in data.get("output", []):
            if item.get("type") == "reasoning":
                continue
            if trail is not None:
                _openai_item(item, trail)
                if item.get("type") == "web_search_call":
                    gap = True
                    continue
            if item.get("type") != "message":
                raise ProviderError("protocol")
            if gap and texts:
                texts.append("\n\n")
            gap = False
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
        texts, gap = [], False
        for block in data.get("content", []):
            if block.get("type") == "text":
                if gap and texts:
                    texts.append("\n\n")
                gap = False
                texts.append(block["text"])
                if trail is not None:
                    texts.append(_anthropic_citations(block.get("citations") or [], trail))
            elif trail is not None and block.get("type") == "server_tool_use" and block.get("name") == "web_search":
                gap = True
                trail.query((block.get("input") or {}).get("query"))
            elif trail is not None and block.get("type") == "web_search_tool_result":
                _anthropic_results(block, trail)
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


async def _stream_events(response, provider: str, trail=None):
    """One reply as events. `trail` is given only when web search was approved; without it any tool is refused."""
    gap = wrote = False     # text written before a search is a separate paragraph from what follows it
    blocks = {}             # Claude's open content blocks: index -> partial query text or citations
    usage, reason = _usage(None, provider), None
    terminal = False
    reported_model = reported_provider = None
    async for event in _sse(response, WEB_FACTOR if trail is not None else 1):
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
        if provider in {"kimi","openrouter"}:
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
            reason = _reason({"error": failure})
            raise ProviderError("rate_limit" if reason in ("subscription_sharing_usage_limit_exceeded", "rate_limit_exceeded", "rate_limit_error")
                                else "unavailable", reason)
        if provider == "openai":
            if kind in {"response.output_text.delta", "response.refusal.delta"}:
                yield _delta(("\n\n" if gap and wrote else "") + event["delta"])
                gap, wrote = False, True
            elif kind == "response.completed":
                if event.get("response", {}).get("status") != "completed":
                    raise ProviderError("incomplete")
                usage = _usage(event["response"].get("usage"), provider)
                if trail is not None:
                    for item in event["response"].get("output") or []:
                        _openai_item(item, trail)
                reason, terminal = "completed", True
                break
            elif kind in {"response.incomplete", "response.cancelled"}:
                raise ProviderError("incomplete")
            elif trail is not None and kind == "response.output_text.annotation.added":
                _openai_item({"content": [{"annotations": [event.get("annotation")]}]}, trail)
            elif trail is not None and kind == "response.output_item.done" and event.get("item", {}).get("type") == "web_search_call":
                yield _searching(_openai_item(event["item"], trail))
            elif kind == "response.output_item.added" and event.get("item", {}).get("type") not in {"message", "reasoning"}:
                if trail is None or event.get("item", {}).get("type") != "web_search_call":
                    raise ProviderError("protocol")
                gap = True
                yield _searching()
        else:
            if kind == "message_start":
                usage = _usage(event.get("message", {}).get("usage"), provider)
            elif kind == "content_block_start" and event.get("content_block", {}).get("type") not in {"text", "thinking", "redacted_thinking"}:
                block = event.get("content_block", {})
                if trail is not None and block.get("type") == "server_tool_use" and block.get("name") == "web_search":
                    blocks[event.get("index")] = ""
                    gap = True
                    yield _searching()
                elif trail is not None and block.get("type") == "web_search_tool_result":
                    _anthropic_results(block, trail)
                else:
                    raise ProviderError("protocol")
            elif kind == "content_block_delta" and isinstance(blocks.get(event.get("index")), str) and event.get("delta", {}).get("type") == "input_json_delta":
                blocks[event["index"]] += event["delta"]["partial_json"]
            elif trail is not None and kind == "content_block_delta" and event.get("delta", {}).get("type") == "citations_delta":
                blocks.setdefault(event.get("index"), []).append(event["delta"].get("citation"))
            elif kind == "content_block_stop" and event.get("index") in blocks:
                held = blocks.pop(event["index"])
                if isinstance(held, str):
                    query = json.loads(held or "{}")
                    yield _searching(trail.query(query.get("query") if isinstance(query, dict) else None))
                elif _anthropic_citations(held, trail):
                    yield _delta(_anthropic_citations(held, trail))
            elif kind == "content_block_delta" and event.get("delta", {}).get("type") == "text_delta":
                yield _delta(("\n\n" if gap and wrote else "") + event["delta"]["text"])
                gap, wrote = False, True
            elif kind == "message_delta":
                reason = event.get("delta", {}).get("stop_reason") or reason
                if event.get("usage"):
                    usage["output_tokens"] = _integer(event["usage"].get("output_tokens"))
                    if trail is not None:       # pages a search returned are read as input after the reply began
                        usage["input_tokens"] = _integer(event["usage"].get("input_tokens")) or usage["input_tokens"]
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


def _undated(profile: dict) -> dict:
    out = {k: v for k, v in profile.items() if k != "today"}
    return {**out, "research": {**out["research"], "searcher": _undated(out["research"]["searcher"])}} if out.get("research") else out


async def _local_events(response, model: str):
    """Ollama's reply: one JSON object per line, or a single object when not streaming. Reasoning is not relayed."""
    buffer, total, events = b"", 0, 0

    def read(line):
        nonlocal events
        events += 1
        if events > MAX_LOCAL_EVENTS:
            raise ProviderError("output_limit")
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ProviderError("protocol")
        if "error" in event:
            raise ProviderError("unavailable")
        message = event.get("message") or {}
        # A model running elsewhere names its host. It must never appear here; if it does, this is not a local reply.
        if event.get("remote_host") or event.get("remote_model") or message.get("tool_calls") or event.get("model") != model:
            raise ProviderError("protocol")
        return event, message.get("content") or ""

    async def lines():
        nonlocal buffer, total
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > MAX_LOCAL_STREAM_BYTES:
                raise ProviderError("output_limit")
            *whole, buffer = (buffer + chunk).split(b"\n")
            for line in whole:
                if line.strip():
                    yield line
            if len(buffer) > MAX_EVENT_BYTES * 4:
                raise ProviderError("output_limit")
        if buffer.strip():
            yield buffer

    done = None
    async for line in lines():
        if done is not None:
            raise ProviderError("protocol")
        event, text = read(line)
        if text:
            yield _delta(text)
        if event.get("done") is True:
            if event.get("done_reason") != "stop":
                raise ProviderError("incomplete")
            sent, received = _integer(event.get("prompt_eval_count")), _integer(event.get("eval_count"))
            done = {"type": "done", "finish_reason": "stop", "complete": True, "reported_upstream": None,
                    "reported_model": model.removesuffix(":local"),
                    "usage": {"input_tokens": sent, "output_tokens": received, "cost_usd": None,
                              "total_tokens": sent + received if sent is not None and received is not None else None}}
    if done is None:
        raise ProviderError("incomplete")
    yield done


async def _execute_local(profile: dict, body: dict):
    """The one request to Ollama on this computer. In local-only mode it is first asked whether its cloud is off."""
    chars = 0
    try:
        async with asyncio.timeout(profile["timeout_seconds"]):
            async with httpx.AsyncClient(timeout=httpx.Timeout(LOCAL_READ_TIMEOUT_SECONDS, connect=5.0),
                                         follow_redirects=False, trust_env=False) as client:
                if local.active() and not await _cloud_disabled(client):
                    raise ProviderError("local_cloud_on")
                # The approval names exact weights. The list may be older than a model replaced under the same name.
                rows = (await _small_json(client, "GET", "/api/tags")).get("models")
                now = {r.get("name"): r.get("digest") for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
                if profile["model"] not in now:
                    raise ProviderError("local_model_missing")
                if not profile["model_digest"] or now[profile["model"]] != profile["model_digest"]:
                    await _discover_local()              # so that the next preview shows the new weights
                    raise ProviderError("configuration_changed")
                async with client.stream("POST", profile["endpoint"], json=body) as response:
                    if response.status_code != 200:
                        raise ProviderError(await _local_refusal(response))
                    async for event in _local_events(response, body["model"]):
                        if event["type"] == "delta":
                            chars += len(event["text"])
                            if chars > profile["max_output_chars"]:
                                raise ProviderError("output_limit")
                            yield event
                        else:
                            if not chars:
                                raise ProviderError("incomplete")
                            yield {**event, "provider": profile["provider"], "model": profile["model"], "request_id": None,
                                   "configuration": profile.get("options", {}), "transport": profile["transport"]}
    except httpx.ConnectError:
        raise ProviderError("local_unavailable") from None
    except (TimeoutError, httpx.TimeoutException):
        raise ProviderError("timeout") from None
    except httpx.HTTPError:
        raise ProviderError("unavailable") from None
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        raise ProviderError("protocol") from None


async def _local_refusal(response) -> str:
    """Which fixed message fits. Ollama's own words are read to choose it and are never relayed."""
    detail = b""
    async for chunk in response.aiter_bytes():
        detail = (detail + chunk)[:4096]
        if len(detail) == 4096:
            break
    if response.status_code == 404:
        return "local_model_missing"
    if response.status_code == 400:
        return "context_limit" if b"context length" in detail else "invalid_request"
    return "invalid_request" if response.status_code < 500 else "unavailable"


async def _execute(provider: str, messages: list[dict], profile: dict):
    if _refused(provider):
        raise ProviderError("local_only")
    # Compare immediately before egress, including allowlist/default changes. Never consult a new model silently.
    try:
        current = resolve_profile(provider, profile.get("model"), profile.get("stream", False), profile.get("options"), profile.get("visuals",False), profile.get("web",False), bool(profile.get("research")))
    except ValueError:
        raise ProviderError("configuration_changed") from None
    if _undated(current) != _undated(profile):          # an approved reply that is still running at midnight goes on
        raise ProviderError("configuration_changed")
    if profile["transport"] in RUNTIMES:
        if os.getenv(PROVIDERS[provider]["api_key"]) != "1" or not profile["model"]:
            raise ProviderError("configuration")
        try:
            async with asyncio.timeout(profile["timeout_seconds"]):
                async for event in RUNTIMES[profile["transport"]].execute(profile, payload(profile, messages), ProviderError, _delta):
                    yield event if event["type"] in ("delta", "tool") else {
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
            key = await asyncio.to_thread(chatgpt.access_token)        # renewed first when about to expire; never an API key
        except chatgpt.SignInError:
            raise ProviderError("authentication") from None
        parser = "openai"                       # the same Responses stream
    body = payload(profile, messages)
    if provider == "ollama":
        if key != "1":
            raise ProviderError("configuration")
        async for event in _execute_local(profile, body):
            yield event
        return
    headers = {"content-type": "application/json"}
    if provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = f"Bearer {key}"
    chars, reply = 0, []
    trail = websearch.Trail() if profile.get("web") else None
    try:
        async with asyncio.timeout(profile["timeout_seconds"]):
            async with httpx.AsyncClient(timeout=httpx.Timeout((websearch.READ_TIMEOUT_SECONDS if profile["stream"] else profile["timeout_seconds"]) if trail else READ_TIMEOUT_SECONDS, connect=10.0), follow_redirects=False, trust_env=False) as client:
                async with client.stream("POST", profile["endpoint"], headers=headers, json=body) as response:
                    if response.status_code != 200:
                        raise await _refusal(response)
                    request_id = _identifier(response.headers.get("x-request-id") or response.headers.get("request-id"))
                    if profile["stream"]:
                        async for event in _stream_events(response, parser, trail):
                            if event["type"] == "delta":
                                chars += len(event["text"])
                                if chars > profile["max_output_chars"]:
                                    raise ProviderError("output_limit")
                                reply.append(event["text"])
                                yield event
                            elif event["type"] == "tool":
                                yield event
                            else:
                                if not chars:
                                    raise ProviderError("incomplete")
                                yield {**event, **({"web": trail.finish("".join(reply))} if trail else {}), "provider": provider, "model": profile["model"], "request_id": request_id, "configuration":profile.get("options",{}), "transport":profile["transport"]}
                    else:
                        chunks = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(chunks) + len(chunk) > MAX_STREAM_BYTES * (WEB_FACTOR if trail else 1):
                                raise ProviderError("output_limit")
                            chunks.extend(chunk)
                        data=json.loads(chunks)
                        text, usage, reason = _complete_nonstream(data, provider, trail)
                        event = _delta(text)
                        if not event["text"]:
                            raise ProviderError("incomplete")
                        if len(event["text"]) > profile["max_output_chars"]:
                            raise ProviderError("output_limit")
                        yield event
                        yield {"type": "done", **({"web": trail.finish(event["text"])} if trail else {}), "provider": provider, "model": profile["model"], "request_id": request_id,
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


# What runs a reply returned in one piece, if its caller wants to be able to end it (`replies.Whole.run`).
RUNNER: ContextVar = ContextVar("runner", default=None)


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


def generate(provider: str, messages: list[dict], *, profile: dict, stream: bool = False, standing=None):
    """The one reviewed dispatch. Caller supplies only approved messages and the bound profile. `standing`, if given, says
    whether what the request was written from is still in the vault; it is asked before each call of a researched reply.

    Streaming returns an async generator that must be closed by the caller on cancellation.
    Legacy /api/ask runs this synchronous collector in FastAPI's worker thread.
    """
    if profile.get("provider") != provider or profile.get("stream") is not stream:
        raise ProviderError("configuration_changed")
    if profile.get("research"):         # several calls for one approved message, all to this provider and model (ADR-0031)
        async def call(m, p):
            if standing is not None and not await asyncio.to_thread(standing):
                raise ProviderError("withdrawn")
            async with contextlib.aclosing(_execute(provider, m, p)) as events:
                async for event in events:
                    yield event
        events = researching.run(call, messages, profile, ProviderError)
    else:
        events = _execute(provider, messages, profile)
    return events if stream else (RUNNER.get() or asyncio.run)(_collect(events))
