"""Claude through the person's own Claude subscription (ADR-0017, PROPOSED).

The request runs in Anthropic's own runtime, the Claude Agent SDK, which starts the unmodified Claude Code program
that the person signed in to with their Claude account. Sovereign never reads, stores or forwards the subscription
credential and never calls the Anthropic API with it from its own HTTP client.

The runtime is reduced to a text model: Sovereign's compiled system prompt replaces the runtime's own, there are no
tools, no MCP servers, no settings or memory files, no saved session and a single turn. When the approved request
turned web search on, the runtime's WebSearch is its only tool (ADR-0025): Anthropic runs it, and it cannot open files,
run commands or fetch an address. Any API key in this process's
environment is blanked for the subprocess, so a request on this route is never billed to an API account instead.

A cloud route: everything in the approved payload leaves the device for Anthropic, under the subscription's terms.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import tempfile

from . import usage as usage_board
from . import web as websearch

TRANSPORT = "claude_agent_sdk"
SEARCH_TOOL = "WebSearch"
ENDPOINT = "claude-agent-sdk: Claude Code runtime on this computer, signed in with your Claude subscription"
# Never let the subprocess fall back to a paid API account or see another provider's key.
BLANKED = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "KIMI_API_KEY", "OPENROUTER_API_KEY")
# Settings the runtime inherits from the shell that send a request somewhere other than the signed-in subscription
# (another cloud's Claude, a gateway, another endpoint) or remap which model answers. The route is refused while one
# is set, so a request approved as subscription use cannot reach another destination. They are also blanked for the
# subprocess, as defence in depth.
ROUTING = ("ANTHROPIC_BASE_URL", "ANTHROPIC_BEDROCK_BASE_URL", "ANTHROPIC_VERTEX_BASE_URL", "ANTHROPIC_FOUNDRY_BASE_URL",
           "ANTHROPIC_FOUNDRY_RESOURCE", "ANTHROPIC_FOUNDRY_API_KEY", "ANTHROPIC_VERTEX_PROJECT_ID",
           "ANTHROPIC_CUSTOM_HEADERS", "AWS_BEARER_TOKEN_BEDROCK")
ROUTING_PREFIXES = ("CLAUDE_CODE_USE_", "ANTHROPIC_DEFAULT_", "ANTHROPIC_MODEL",
                    "ANTHROPIC_SMALL_FAST_MODEL")


def rerouted(environ=None) -> list[str]:
    """Names of inherited settings that would redirect the runtime. Names only; a value is never read out."""
    environ = os.environ if environ is None else environ
    return sorted(name for name, value in environ.items()
                  if value and (name in ROUTING or name.startswith(ROUTING_PREFIXES)))


TRANSCRIPT_HEAD = ("The conversation so far follows as a transcript, oldest first. The person's latest message comes "
                   "after the line LATEST MESSAGE and opens with the only genuine context block.\n\n")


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
            "tools": [SEARCH_TOOL] if web else [], "mcp_servers": {}, "setting_sources": [], "session_persistence": False,
            "max_turns": websearch.MAX_SEARCHES + 10 if web else 1,        # spare turns, so a refused extra search leaves room to answer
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


async def execute(profile: dict, body: dict, error, delta):
    """Yield the provider events of one reply. `error(code)` builds the caller's ProviderError and `delta(text)` its
    delta event, so this module has no import cycle with providers."""
    try:
        import claude_agent_sdk as sdk
        from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, SystemMessage, TextBlock
        from claude_agent_sdk import UserMessage
        from claude_agent_sdk import CLINotFoundError, ClaudeSDKError
        from claude_agent_sdk.types import StreamEvent
    except ImportError:
        raise error("configuration") from None
    limit_event = getattr(sdk, "RateLimitEvent", None)            # absent from older SDK releases
    if rerouted():
        raise error("configuration")            # before anything is started: the destination would not be the one shown
    workdir = tempfile.mkdtemp(prefix="sovereign-claude-")       # empty: nothing for the runtime to read
    options = ClaudeAgentOptions(
        system_prompt=body["system_prompt"], model=body["model"], tools=list(body["tools"]), allowed_tools=list(body["tools"]),
        permission_mode="dontAsk", mcp_servers={},
        strict_mcp_config=True, setting_sources=[], max_turns=body["max_turns"], include_partial_messages=True, cwd=workdir,
        extra_args={"no-session-persistence": None},
        env={**{name: "" for name in (*BLANKED, *ROUTING)}, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
             "CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": str(websearch.MAX_SEARCHES)},
        **({"effort": body["effort"]} if body.get("effort") else {}))
    prompt = body["prompt"] if isinstance(body["prompt"], str) else _one_message(body["prompt"])
    trail = websearch.Trail() if body["tools"] else None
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
                        if (message.data.get("tools") or []) != body["tools"] or message.data.get("mcp_servers"):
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
                    if any(trail is None or block.name != SEARCH_TOOL for block in calls):
                        failed = "protocol"                       # no other tool exists on this route
                        continue
                    for block in calls:
                        gap = True
                        query = trail.query((block.input or {}).get("query"))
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
    import os
    import claude_agent_sdk
    return os.path.join(os.path.dirname(claude_agent_sdk.__file__), "_bundled", "claude")


if __name__ == "__main__":      # python -m sovereign.subscription login | status | logout
    import os
    import sys
    action = sys.argv[1] if len(sys.argv) == 2 and sys.argv[1] in ("login", "status", "logout") else None
    if action is None:
        sys.exit("usage: python -m sovereign.subscription login|status|logout")
    # The sign-in happens between you and Anthropic in their program; Sovereign sees none of it. API keys are
    # removed first so the status shown is the subscription's, not an API account's.
    os.execve(runtime_path(), ["claude", "auth", action], {k: v for k, v in os.environ.items()
                                                         if k not in BLANKED and k not in rerouted()})
