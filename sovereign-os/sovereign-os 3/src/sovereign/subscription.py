"""Claude through the person's own Claude subscription (ADR-0017, PROPOSED).

The request runs in Anthropic's own runtime, the Claude Agent SDK, which starts the unmodified Claude Code program
that the person signed in to with their Claude account. Sovereign never reads, stores or forwards the subscription
credential and never calls the Anthropic API with it from its own HTTP client.

The runtime is reduced to a text model: Sovereign's compiled system prompt replaces the runtime's own, there are no
tools, no MCP servers, no settings or memory files, no saved session and a single turn. When the approved request
turned web search on, a searcher has the runtime's WebSearch, which Anthropic runs, and its WebFetch, which opens a public
page from this computer (ADR-0033). It cannot open files, run commands or reach this computer or its network. The runtime gets an allowlisted environment, so an API key, another address, a proxy
or telemetry set for this process does not reach it.

A cloud route: everything in the approved payload leaves the device for Anthropic, under the subscription's terms.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from . import live
from . import usage as usage_board
from . import web as websearch

TRANSPORT = "claude_agent_sdk"
SEARCH_TOOL, FETCH_TOOL = "WebSearch", "WebFetch"
TOOLS = [FETCH_TOOL, SEARCH_TOOL]             # of a searcher only: it holds nothing but its task
ENDPOINT = "claude-agent-sdk: Claude Code runtime on this computer, signed in with your Claude subscription"
# Everything the runtime may see of this process's environment: where the person's home and sign-in are, and how to
# write text. Nothing else reaches it, so no setting made for another purpose can choose where the approved text goes
# (base address, Bedrock/Vertex, proxy), copy it (telemetry) or pay for it another way (an API key).
KEPT = frozenset({"HOME", "PATH", "USER", "LOGNAME", "SHELL", "TMPDIR", "TZ", "LANG", "LC_ALL", "LC_CTYPE",
                  "__CF_USER_TEXT_ENCODING", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"})
# Names that start like these mean the shell sends Claude to another destination (another cloud, a gateway).
# The allowlist already keeps them from the runtime; the route is still refused, because the person set them on purpose
# and would not get what they chose.
ROUTING = ("CLAUDE_CODE_USE_", "ANTHROPIC_BASE_URL", "ANTHROPIC_BEDROCK_", "ANTHROPIC_VERTEX_", "ANTHROPIC_FOUNDRY_",
           "ANTHROPIC_CUSTOM_HEADERS", "AWS_BEARER_TOKEN_BEDROCK")
# Settings that only change which model a name means are not in that list. `ANTHROPIC_MODEL` is also how Sovereign's
# own API route is configured, so it must not switch this route off; the allowlist keeps all of them from the runtime,
# which is given its model by name.
MANAGED = (Path("/Library/Application Support/ClaudeCode"), Path("/etc/claude-code"))
TRANSCRIPT_HEAD = ("The conversation so far follows as a transcript, oldest first. The person's latest message comes "
                   "after the line LATEST MESSAGE and opens with the only genuine context block.\n\n")


def runtime_environment() -> dict[str, str]:
    """The SDK merges this over the whole of `os.environ`, so a variable can be blanked but not left out. The bundled
    runtime was observed to treat a blank base address, proxy and telemetry setting as unset (ADR-0017)."""
    return {**{name: "" for name in os.environ if name not in KEPT},
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def redirected() -> str | None:
    """Why this shell or the runtime's own files could send a request somewhere the review does not show, or None.

    `setting_sources=[]` keeps settings.json out, but the runtime still applies an `env` block in its global file and
    an administrator's managed settings. Only the presence of these is read; a message may name a setting, never its value."""
    names = sorted(name for name, value in os.environ.items() if value and name.startswith(ROUTING))
    if names:
        return ("This shell redirects Claude away from your subscription (" + ", ".join(names[:4])
                + "). Unset it and restart to use this route.")
    own = os.getenv("CLAUDE_CONFIG_DIR")
    home = Path(os.getenv("HOME") or Path.home())
    folder = Path(own) if own else home / ".claude"
    for path in (folder / ".config.json", (Path(own) if own else home) / ".claude.json"):
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError):
            return "Claude Code's own settings file could not be read, so where a message would go is unknown."
        try:
            settings = json.loads(text) if text.strip() else {}
        except ValueError:
            settings = None
        if not isinstance(settings, dict) or settings.get("env"):
            return ("Claude Code's own settings file sets environment variables (or is damaged), which can change where a "
                    f"message goes. Remove its \"env\" block: {path}")
    for managed in MANAGED:
        if os.path.lexists(managed / "managed-settings.json") or os.path.lexists(managed / "managed-settings.d"):
            return ("An administrator's Claude Code settings are installed on this computer. They can change where a "
                    "message goes, so this route is off.")
    return None


def available() -> bool:
    try:
        import claude_agent_sdk  # noqa: F401
    except ImportError:
        return False
    return True


def payload(profile: dict, messages: list[dict]) -> dict:
    """The exact, previewed request: Sovereign's system prompt and one prompt. The runtime accepts a single user
    turn, so earlier turns travel as a transcript inside it, in the order and wording the compiler approved."""
    if not messages or messages[0]["role"] != "system" or messages[-1]["role"] != "user":
        raise ValueError("The subscription route requires the compiler's system message and a final user message.")
    earlier, latest = messages[1:-1], messages[-1]["content"]
    if earlier:
        turns = "\n\n".join(f"[{'PERSON' if m['role'] == 'user' else 'ASSISTANT'}]\n{m['content']}" for m in earlier)
        prompt = f"{TRANSCRIPT_HEAD}{turns}\n\nLATEST MESSAGE\n{latest}"
    else:
        prompt = latest
    effort = profile.get("options", {}).get("reasoning_effort")
    web = bool(profile.get("web"))
    images = messages[-1].get("images") or []        # page pictures (ADR-0025), after the text they belong to
    if images:
        prompt = [{"type": "text", "text": prompt}]
        for image in images:
            prompt += [{"type": "text", "text": f"[{image['label']}] page {image['page']}:"},
                       {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image["data"]}}]
    return {"runtime": TRANSPORT, "model": profile["model"], "system_prompt": messages[0]["content"], "prompt": prompt,
            "tools": list(TOOLS) if web else [], "mcp_servers": {}, "setting_sources": [], "session_persistence": False,
            "max_turns": websearch.MAX_SEARCHES + websearch.MAX_OPENED + 10 if web else 1,        # spare turns, so a refused extra search leaves room to answer
            **({"effort": effort} if effort else {})}


async def _one_message(content: list):
    yield {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None, "session_id": "default"}


_ERRORS = {"authentication_failed": "authentication", "billing_error": "rate_limit", "rate_limit": "rate_limit",
           "invalid_request": "invalid_request", "server_error": "unavailable"}


def _pages(message, trail) -> None:
    """The pages a finished search gave the model, from the runtime's structured result."""
    result = getattr(message, "tool_use_result", None)
    for group in (result.get("results") or []) if isinstance(result, dict) else []:
        for page in (group.get("content") or []) if isinstance(group, dict) else []:
            if isinstance(page, dict):
                trail.page(page.get("url"), page.get("title"))


def _gatekeeper(trail):
    """Asked by the runtime before it opens a page. Only a public web address may be opened, and only so many. Only a page
    that may be opened becomes a source."""
    opened = 0

    async def check(data, tool_use_id, context) -> dict:
        nonlocal opened
        url = (data.get("tool_input") or {}).get("url") if isinstance(data, dict) else None
        opened += 1
        why = ("No more pages may be opened for this task. Answer with what you have." if opened > websearch.MAX_OPENED else
               None if await live.public(url) else "This address may not be opened. Use another page.")
        if why is None:
            trail.opened(url)
        elif isinstance(url, str):
            trail.query(f"Not opened: {url}")
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}} if why else {}
    return check


async def execute(profile: dict, body: dict, error, delta):
    """Yield the provider events of one reply. `error(code)` builds the caller's ProviderError and `delta(text)` its
    delta event, so this module has no import cycle with providers."""
    try:
        import claude_agent_sdk as sdk
        from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, HookMatcher, ResultMessage, SystemMessage, TextBlock
        from claude_agent_sdk import UserMessage
        from claude_agent_sdk import CLINotFoundError, ClaudeSDKError
        from claude_agent_sdk.types import StreamEvent
    except ImportError:
        raise error("configuration") from None
    if redirected():
        raise error("configuration")                             # `providers.available` shows the reason
    limit_event = getattr(sdk, "RateLimitEvent", None)            # absent from older SDK releases
    workdir = tempfile.mkdtemp(prefix="sovereign-claude-")       # empty: nothing for the runtime to read
    trail = websearch.Trail() if body["tools"] else None
    options = ClaudeAgentOptions(
        system_prompt=body["system_prompt"], model=body["model"], tools=list(body["tools"]), allowed_tools=list(body["tools"]),
        permission_mode="dontAsk", mcp_servers={},
        strict_mcp_config=True, setting_sources=[], max_turns=body["max_turns"], include_partial_messages=True, cwd=workdir,
        extra_args={"no-session-persistence": None},
        env={**runtime_environment(), "CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": str(websearch.MAX_SEARCHES)},
        **({"hooks": {"PreToolUse": [HookMatcher(matcher=FETCH_TOOL, hooks=[_gatekeeper(trail)])]}} if FETCH_TOOL in body["tools"] else {}),
        **({"effort": body["effort"]} if body.get("effort") else {}))
    prompt = body["prompt"] if isinstance(body["prompt"], str) else _one_message(body["prompt"])
    reply, gap = [], False          # `gap`: text written before a search is a separate paragraph from what follows it
    chars, streamed, model, usage, reason, finished, credential, failed = 0, False, None, None, None, False, None, None
    try:
        async with contextlib.aclosing(sdk.query(prompt=prompt, options=options)) as messages:
            async for message in messages:
                if failed:
                    continue        # let the runtime end its own turn: closing it mid-stream leaves its tasks running
                if isinstance(message, SystemMessage):
                    if message.subtype == "init":
                        # Fail closed before the request is made: the runtime itself must report that it holds no
                        # tool but the approved one and no MCP server. What it signed in with is reported back, never
                        # trusted.
                        if sorted(message.data.get("tools") or []) != sorted(body["tools"]) or message.data.get("mcp_servers"):
                            raise error("protocol")
                        source = message.data.get("apiKeySource")
                        credential = source if isinstance(source, str) and len(source) <= 40 else None
                elif isinstance(message, StreamEvent):
                    event = message.event
                    if (message.parent_tool_use_id is None and event.get("type") == "content_block_delta"
                            and event.get("delta", {}).get("type") == "text_delta"):
                        piece = delta(("\n\n" if gap and chars else "") + event["delta"].get("text", ""))
                        gap = False
                        chars += len(piece["text"])
                        if chars > profile["max_output_chars"]:
                            failed = "output_limit"
                            continue
                        streamed = True
                        reply.append(piece["text"])
                        yield piece
                elif isinstance(message, AssistantMessage):
                    if message.error:
                        failed = _ERRORS.get(message.error, "unavailable")
                        continue
                    model = message.model or model
                    calls = [block for block in message.content if type(block).__name__ == "ToolUseBlock"]
                    if any(trail is None or block.name not in body["tools"] for block in calls):
                        failed = "protocol"                       # no other tool exists on this route
                        continue
                    for block in calls:
                        gap = True
                        query = trail.query((block.input or {}).get("query")) if block.name == SEARCH_TOOL else None      # pages: _gatekeeper
                        yield {"type": "tool", "tool": "web_search", **({"query": query} if query else {})}
                    if not streamed:                              # a runtime that sent no partial events
                        for block in message.content:
                            if isinstance(block, TextBlock) and block.text:
                                piece = delta(("\n\n" if gap and chars else "") + block.text)
                                gap = False
                                chars += len(piece["text"])
                                if chars > profile["max_output_chars"]:
                                    failed = "output_limit"
                                    break
                                reply.append(piece["text"])
                                yield piece
                elif isinstance(message, UserMessage) and trail is not None:
                    _pages(message, trail)
                elif limit_event is not None and isinstance(message, limit_event):
                    # The runtime's own statement about the plan (window, state, reset). Shown as reported; no content.
                    info = message.rate_limit_info
                    usage_board.report("claude-subscription", info.rate_limit_type, info.status,
                                       info.utilization, info.resets_at)
                elif isinstance(message, ResultMessage):
                    if message.is_error:
                        failed = "incomplete" if message.subtype == "error_max_turns" else "unavailable"
                        continue
                    usage, reason, finished = message.usage or {}, message.stop_reason or "end_turn", True
    except CLINotFoundError:
        raise error("configuration") from None
    except ClaudeSDKError:
        raise error(failed or "unavailable") from None      # the runtime exits non-zero after reporting an error
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    if failed:
        raise error(failed)
    if not finished or not chars:
        raise error("incomplete")
    count = lambda key: usage.get(key) if isinstance(usage.get(key), int) else None   # noqa: E731
    yield {"type": "done", "usage": {"input_tokens": count("input_tokens"), "output_tokens": count("output_tokens")},
           "finish_reason": reason if isinstance(reason, str) else None, "complete": True,
           "reported_model": model if isinstance(model, str) else None, "reported_upstream": None,
           "billing": "claude_subscription", "credential_source": credential,
           **({"web": trail.finish("".join(reply))} if trail else {})}


def runtime_path() -> str:
    """The Claude Code program the SDK ships with (a separately installed `claude` signs in to the same account)."""
    import claude_agent_sdk
    return os.path.join(os.path.dirname(claude_agent_sdk.__file__), "_bundled", "claude")


if __name__ == "__main__":      # python -m sovereign.subscription login | status | logout
    import sys
    action = sys.argv[1] if len(sys.argv) == 2 and sys.argv[1] in ("login", "status", "logout") else None
    if action is None:
        sys.exit("usage: python -m sovereign.subscription login|status|logout")
    # The sign-in happens between you and Anthropic in their program; Sovereign sees none of it. It gets the same
    # environment as a request, so the status shown is the subscription's, plus what opens a browser and a terminal.
    if redirected():
        sys.exit(redirected())
    screen = {"TERM", "BROWSER", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"}
    os.execve(runtime_path(), ["claude", "auth", action], {k: v for k, v in os.environ.items() if k in KEPT | screen})
