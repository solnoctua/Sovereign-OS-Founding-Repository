"""Grok through the person's own Grok plan (ADR-0030, PROPOSED).

The request runs in xAI's own program, Grok Build (`grok`), signed in by the person with `grok login`. xAI documents its
headless mode for "integration into other apps". Sovereign never opens the sign-in file: it only tells the program where
that file is, and never calls an xAI endpoint with a plan credential from its own HTTP client.

The program is a coding agent, so it is reduced to a text model: a throwaway home folder (none of the person's Grok
settings, rules, hooks, plugins, MCP servers or memory), an empty working folder, every tool removed, one turn. The
throwaway home also holds the only transcript the program writes, and is deleted when the request ends.

A cloud route: everything in the approved payload leaves the device for xAI, under the plan's consumer terms.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import tempfile

TRANSPORT = "grok_build"
ENDPOINT = "grok: xAI's Grok Build program on this computer, signed in with your Grok plan"
MODEL = re.compile(r"grok-[A-Za-z0-9._-]{1,60}\Z")     # the program can also reach other vendors' models; not from here
MAX_BYTES = 4 * 1024 * 1024
# What the program sends besides the approved text, observed with 1.0.122. Shown in the review, because Sovereign cannot
# turn it off.
ADDS = ("Grok's program adds a short note of its own (operating system, shell, a temporary folder path, today's date and "
        "one writing-style rule) and also sends the prompt to xAI once more to name its temporary session.")
AGENT = "---\nname: sovereign\ndescription: Text only\ntools: []\n---\nFollow the system prompt.\n"
# `--tools` with a name the program does not know leaves every tool on, so one real tool is allowed and then removed.
# The deny rules and `dontAsk` are a second barrier if a later version offers a tool anyway.
FLAGS = ("--verbatim", "--output-format", "streaming-messages-json", "--include-partial-messages", "--max-turns", "1",
         "--tools", "todo_write", "--disallowed-tools", "todo_write,search_tool,use_tool", "--permission-mode", "dontAsk",
         *(part for tool in ("Bash", "Read", "Edit", "Write", "Grep", "WebFetch", "MCPTool") for part in ("--deny", tool)),
         "--disable-web-search", "--no-memory", "--no-plan", "--no-subagents", "--no-auto-update")
# The program starts from this environment, not the shell's: an inherited XAI_API_KEY would bill an API account and an
# inherited GROK_* setting could send the request to another endpoint.
KEPT = ("PATH", "LANG", "LC_ALL", "TZ", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "PATHEXT", "COMSPEC", "SSL_CERT_FILE", "SSL_CERT_DIR")
SETTINGS = {"GROK_TELEMETRY_ENABLED": "false", "GROK_TELEMETRY_TRACE_UPLOAD": "false", "DISABLE_TELEMETRY": "1",
            "DISABLE_ERROR_REPORTING": "1", "GROK_FEEDBACK_ENABLED": "0", "GROK_MEMORY": "0", "GROK_WORKFLOWS": "0",
            "GROK_TURN_SUMMARY": "0", "GROK_SESSION_RECAP": "0", "GROK_TITLE_REFRESH": "0", "GROK_PROMPT_SUGGESTIONS": "0",
            "GROK_MAX_RETRIES": "0"}
_ERRORS = (("authentication", r"not (?:signed in|authenticated|logged in)|grok login|\b40[13]\b|unauthori[sz]ed"),
           ("rate_limit", r"\b(?:402|429)\b|rate.?limit|usage limit|out of credits|quota"),
           ("invalid_request", r"unknown model|\b4(?:00|04|22)\b"))


def program() -> str | None:
    installed = Path.home() / ".grok" / "bin" / "grok"
    return shutil.which("grok") or (str(installed) if os.access(installed, os.X_OK) else None)


def sign_in_file() -> Path:
    """Where the person's own `grok login` keeps the sign-in. Only its presence is checked; it is never opened."""
    return Path(os.getenv("GROK_AUTH_PATH") or Path(os.getenv("GROK_HOME") or Path.home() / ".grok") / "auth.json").absolute()


def problem() -> str | None:
    if not program():
        return "xAI's Grok program is not installed (npm install -g @xai-official/grok)."
    if not sign_in_file().is_file():
        return "Not signed in to Grok. Run: grok login"
    return None


def payload(profile: dict, base: dict) -> dict:
    """The exact, previewed request. Like Claude's runtime, the program takes one user turn, so `base` is that route's
    system prompt and prompt, with earlier turns as the same transcript."""
    effort = profile.get("options", {}).get("reasoning_effort")
    return {"runtime": TRANSPORT, "model": profile["model"], "system_prompt": base["system_prompt"], "prompt": base["prompt"],
            "tools": [], "mcp_servers": {}, "session_persistence": False, "max_turns": 1, "added_by_the_program": ADDS,
            **({"effort": effort} if effort else {})}


def _environment(home: Path) -> dict:
    return {**{name: os.environ[name] for name in KEPT if name in os.environ}, **SETTINGS, "HOME": str(home),
            "USERPROFILE": str(home), "GROK_HOME": str(home / ".grok"), "GROK_AUTH_PATH": str(sign_in_file())}


def _failure(text: str) -> str:
    return next((code for code, pattern in _ERRORS if re.search(pattern, text, re.I)), "unavailable")


def _stop(process) -> None:
    """End the program and anything it started; it runs in its own process group."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        elif process.returncode is None:
            process.kill()


def remove_leftovers() -> None:
    """Folders of a Sovereign that was killed: they hold a private prompt. The name carries that process's number."""
    for folder in Path(tempfile.gettempdir()).glob("sovereign-grok-*"):
        owner = folder.name.split("-")[2]
        with contextlib.suppress(OSError):
            if not owner.isdigit() or folder.is_symlink() or folder.stat().st_uid != os.getuid():
                continue
            try:
                os.kill(int(owner), 0)
            except ProcessLookupError:
                shutil.rmtree(folder, ignore_errors=True)


async def execute(profile: dict, body: dict, error, delta):
    """Yield the provider events of one reply, with the same contract as subscription.execute."""
    executable = program()
    if not executable or problem() or not MODEL.fullmatch(body["model"]):
        raise error("configuration")
    root = Path(tempfile.mkdtemp(prefix=f"sovereign-grok-{os.getpid()}-"))           # mode 0700
    process = None
    try:
        home, work = root / "home", root / "work"
        home.mkdir()
        work.mkdir()
        # Files, not arguments: other accounts on the computer can read a process's arguments.
        for name, text in (("system", body["system_prompt"]), ("prompt", body["prompt"]), ("agent.md", AGENT)):
            (root / name).write_text(text, encoding="utf-8")
        with open(root / "stderr", "wb") as stderr:
            process = await asyncio.create_subprocess_exec(
                executable, "--prompt-file", str(root / "prompt"), "--system-prompt-file", str(root / "system"),
                "--agent", str(root / "agent.md"), "--cwd", str(work), "-m", body["model"], *FLAGS,
                *(("--effort", body["effort"]) if body.get("effort") else ()),
                cwd=work, env=_environment(home), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=stderr, limit=MAX_BYTES, start_new_session=True)
        started, total, chars, model, final = False, 0, 0, None, None
        while line := await process.stdout.readline():
            total += len(line)
            if total > MAX_BYTES:
                raise error("output_limit")
            if not line.startswith(b"{"):
                continue
            message = json.loads(line)
            kind = message.get("type")
            if kind == "system" and message.get("subtype") == "init":
                # Before any text is accepted the program itself must report no tool, no MCP server and the plan sign-in.
                if message.get("tools") != [] or message.get("mcp_servers") != []:
                    raise error("protocol")
                if message.get("apiKeySource") != "oauth":
                    raise error("authentication")
                started = True
            elif kind == "stream_event":
                event = message["event"]
                if event["type"] == "content_block_start" and event["content_block"]["type"] not in ("text", "thinking", "redacted_thinking"):
                    raise error("protocol")                           # a tool call: end the program before it goes on
                if event["type"] == "message_start":
                    model = event["message"].get("model")
                if event["type"] == "content_block_delta" and event["delta"]["type"] == "text_delta":
                    if not started:
                        raise error("protocol")
                    piece = delta(event["delta"]["text"])
                    chars += len(piece["text"])
                    if chars > profile["max_output_chars"]:
                        raise error("output_limit")
                    yield piece
            elif kind == "result":
                final = message
        await process.wait()
        if final is None and not process.returncode:
            raise error("incomplete")
        if final is None or final.get("is_error") or process.returncode:
            told = json.dumps((final or {}).get("errors", "")) + (root / "stderr").read_bytes()[:8192].decode("utf-8", "replace")
            raise error(_failure(told))                               # classified only; its text is never shown or kept
        if final.get("stop_reason") == "refusal":
            raise error("refusal")
        if not started or not chars or final.get("stop_reason") != "end_turn":
            raise error("incomplete")
        yield {"type": "done", "usage": _usage(final.get("usage")), "finish_reason": "end_turn", "complete": True,
               "reported_model": model if isinstance(model, str) and MODEL.fullmatch(model) else None,
               "reported_upstream": None, "billing": "grok_subscription", "credential_source": "oauth"}
    except OSError:
        raise error("configuration") from None
    finally:
        if process is not None:
            _stop(process)
            with contextlib.suppress(asyncio.CancelledError):
                await process.wait()
        shutil.rmtree(root, ignore_errors=True)


def _usage(raw) -> dict:
    """The program counts cached input apart, and reports all zeros when it does not know."""
    raw = raw if isinstance(raw, dict) else {}
    count = lambda key: raw[key] if type(raw.get(key)) is int and raw[key] >= 0 else 0   # noqa: E731
    sent = count("input_tokens") + count("cache_read_input_tokens") + count("cache_creation_input_tokens")
    received = count("output_tokens")
    return {"input_tokens": sent or None, "output_tokens": received or None}
