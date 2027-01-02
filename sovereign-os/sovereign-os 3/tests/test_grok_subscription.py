"""Grok through the person's own plan (ADR-0030, PROPOSED). Synthetic data only.

A small stand-in program plays xAI's `grok` and records exactly how it was started. `test_the_real_program_*` runs the
real one, when it is installed, against a stand-in server on this computer; nothing reaches xAI.
"""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time

from fastapi.testclient import TestClient
import pytest

from sovereign import grok, providers, usage
from stand_in import PYTHON
from sovereign.app import create_app

ROUTE = "grok-subscription"
MESSAGES = [{"role": "system", "content": "SYSTEM-FROM-COMPILER"}, {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "first answer"}, {"role": "user", "content": "/help MESSAGE:\nsecond"}]
PROGRAM = '''#!%s
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
arg = lambda name: sys.argv[sys.argv.index(name) + 1]
json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.listdir("."), "home": os.listdir(os.environ["HOME"]),
           "root": os.path.dirname(arg("--prompt-file")), "pid": os.getpid(),
           "prompt": open(arg("--prompt-file")).read(), "system": open(arg("--system-prompt-file")).read()},
          open(os.path.join(here, "seen.json"), "w"))
script = json.load(open(os.path.join(here, "script.json")))
for line in script["lines"]:
    print(json.dumps(line), flush=True)
sys.stderr.write(script["stderr"])
time.sleep(script["sleep"])
sys.exit(script["exit"])
'''


def init(**data):
    return {"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "apiKeySource": "oauth", **data}


def event(**data):
    return {"type": "stream_event", "event": data}


def text(piece):
    return event(type="content_block_delta", index=0, delta={"type": "text_delta", "text": piece})


def result(**data):
    return {"type": "result", "subtype": "success", "is_error": False, "stop_reason": "end_turn",
            "usage": {"input_tokens": 7, "cache_read_input_tokens": 5, "output_tokens": 3}, **data}


START = event(type="message_start", message={"model": "grok-4.7"})
TOOL = event(type="content_block_start", index=0, content_block={"type": "tool_use", "name": "read_file"})
GOOD = [init(), START, text("Hello "), text("there."), {"type": "assistant", "message": {"content": "Hello there."}}, result()]


@pytest.fixture
def signed_in(monkeypatch, tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text("PLAN-CREDENTIAL")
    monkeypatch.setenv("SOVEREIGN_GROK_SUBSCRIPTION", "1")
    monkeypatch.setenv("GROK_AUTH_PATH", str(auth))
    for name in ("GROK_SUBSCRIPTION_MODEL", "GROK_SUBSCRIPTION_MODELS", "GROK_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-api-key-that-must-never-be-used")
    monkeypatch.setenv("GROK_XAI_API_BASE_URL", "https://elsewhere.invalid")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-another-vendor")


@pytest.fixture
def play(monkeypatch, tmp_path, signed_in):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "grok").write_text(PROGRAM % PYTHON)
    (folder / "grok").chmod(0o755)
    monkeypatch.setattr(grok, "program", lambda: str(folder / "grok"))

    def script(lines, stderr="", exit=0, sleep=0):
        (folder / "script.json").write_text(json.dumps({"lines": lines, "stderr": stderr, "exit": exit, "sleep": sleep}))
        return lambda: json.loads((folder / "seen.json").read_text())
    return script


def run(messages=MESSAGES, options=None):
    profile = providers.resolve_profile(ROUTE, None, True, options or {}, False)

    async def collect():
        return [e async for e in providers.generate(ROUTE, messages, profile=profile, stream=True)]
    return profile, asyncio.run(collect())


def entry():
    return next(p for p in providers.available() if p["id"] == ROUTE)


def test_the_route_is_off_until_enabled_installed_and_signed_in(monkeypatch, play):
    route = entry()
    assert route["ready"] and route["billing"] == "subscription" and route["default_model"] == "grok-4.7"
    assert route["models"][0]["capabilities"]["reasoning_efforts"] == ["low", "medium", "high", "xhigh"]
    monkeypatch.setenv("GROK_AUTH_PATH", "/nowhere/auth.json")
    assert not entry()["ready"] and "grok login" in entry()["error"]
    monkeypatch.setattr(grok, "program", lambda: None)
    assert not entry()["ready"] and "not installed" in entry()["error"]
    monkeypatch.delenv("SOVEREIGN_GROK_SUBSCRIPTION")
    assert not entry()["ready"] and entry()["error"] is None


def test_the_program_gets_the_previewed_text_and_nothing_else(play):
    seen = play(GOOD)
    profile, events = run(options={"reasoning_effort": "xhigh"})
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "Hello there."      # streamed once, not twice
    done = events[-1]
    assert done["type"] == "done" and done["reported_model"] == "grok-4.7" and done["billing"] == "grok_subscription"
    assert done["usage"] == {"input_tokens": 12, "output_tokens": 3}
    seen, body = seen(), providers.payload(profile, MESSAGES)
    assert seen["prompt"] == body["prompt"] and seen["system"] == body["system_prompt"] == "SYSTEM-FROM-COMPILER"
    assert "[PERSON]\nfirst question\n\n[ASSISTANT]\nfirst answer" in body["prompt"]
    argv = seen["argv"]
    assert not any("second" in a or "SYSTEM-FROM" in a for a in argv)          # never visible in a process list
    assert argv[argv.index("-m") + 1] == "grok-4.7" and argv[argv.index("--effort") + 1] == "xhigh"
    assert argv[argv.index("--max-turns") + 1] == "1" and "--verbatim" in argv
    assert seen["cwd"] == [] and seen["home"] == []                             # nothing to read, no personal settings
    assert not Path(seen["root"]).exists()                                      # the program's own transcript goes too


def test_no_api_key_redirect_or_other_secret_reaches_the_program(play):
    seen = play(GOOD)
    run()
    env = seen()["env"]
    assert not {"XAI_API_KEY", "OPENAI_API_KEY", "GROK_XAI_API_BASE_URL"} & set(env)
    assert env["GROK_TELEMETRY_TRACE_UPLOAD"] == "false" and env["GROK_AUTH_PATH"] == os.environ["GROK_AUTH_PATH"]


@pytest.mark.parametrize("lines, stderr, exit, code", [
    ([init(tools=["run_terminal_command"]), text("x"), result()], "", 0, "protocol"),        # a tool exists: refuse
    ([init(mcp_servers=[{"name": "x"}]), text("x"), result()], "", 0, "protocol"),
    ([{"type": "system", "subtype": "init", "apiKeySource": "oauth"}, text("x"), result()], "", 0, "protocol"),
    ([init(apiKeySource="user"), text("x"), result()], "", 0, "authentication"),             # an API account: refuse
    ([text("before the start-up report"), result()], "", 0, "protocol"),
    ([init(), START, TOOL, text("x"), result()], "", 0, "protocol"),
    ([init(), text("partial")], "", 0, "incomplete"),                                        # no result: never complete
    ([init(), text("partial"), result(stop_reason="max_tokens")], "", 0, "incomplete"),
    ([init(), text("partial"), result(stop_reason="refusal")], "", 0, "refusal"),
    ([init(), result()], "", 0, "incomplete"),
    ([init(), result(is_error=True, errors=["Couldn't set model: unknown model id"])], "", 1, "invalid_request"),
    ([init(), result(is_error=True, errors=["API error (status 429): usage limit"])], "", 1, "rate_limit"),
    ([], "You are not signed in. Run `grok login`", 1, "authentication"),
    ([init(), result(is_error=True, errors=["SECRET-DETAIL"])], "", 1, "unavailable"),
])
def test_failures_are_refused_with_fixed_messages(play, lines, stderr, exit, code):
    seen = play(lines, stderr, exit)
    with pytest.raises(providers.ProviderError) as raised:
        run()
    assert raised.value.code == code
    assert "SECRET-DETAIL" not in str(raised.value) and not Path(seen()["root"]).exists()


def test_stopping_a_reply_ends_the_program_and_removes_its_files(play):
    seen = play([init(), START, text("Hello ")], sleep=60)
    profile = providers.resolve_profile(ROUTE, None, True, {}, False)

    async def first_piece():
        stream = providers.generate(ROUTE, MESSAGES, profile=profile, stream=True)
        assert (await anext(stream))["text"] == "Hello "
        await stream.aclose()
    began = time.monotonic()
    asyncio.run(first_piece())
    assert time.monotonic() - began < 30 and not Path(seen()["root"]).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(seen()["pid"], 0)


def test_only_xai_models_can_be_configured(monkeypatch, play):
    monkeypatch.setenv("GROK_SUBSCRIPTION_MODELS", "grok-4.7,claude-opus-5-6")         # the program can reach others
    assert not entry()["ready"]
    with pytest.raises(ValueError):
        providers.resolve_profile(ROUTE, None, True, {}, False)


def test_the_preview_shows_the_exact_request_and_what_the_program_adds(play, tmp_path):
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    plan = client.post("/api/context/compile", json={"question": "Explain a square.", "provider": ROUTE, "stream": True,
                                                     "conversation": {"history": []}}).json()
    request = plan["outbound"]["request"]
    assert request["runtime"] == "grok_build" and request["tools"] == [] and request["prompt"].endswith("MESSAGE:\nExplain a square.")
    assert "today's date" in request["added_by_the_program"]
    assert "PLAN-CREDENTIAL" not in json.dumps(plan) and "xai-api-key" not in json.dumps(plan)


def test_the_usage_view_lists_grok_and_links_its_own_page(play):
    (account,) = [a for a in usage.board([], providers.available())["accounts"] if a["id"] == ROUTE]
    assert account["vendor_figure"] == "not_read" and account["manage_url"] == "https://grok.com/dashboard/usage"


def test_the_real_program_offers_no_tool_and_sends_only_the_approved_text(monkeypatch, tmp_path, signed_in):
    """The stand-in sign-in is the program's own external-sign-in format, so the program treats it as a plan session."""
    if not grok.program():
        pytest.skip("xAI's grok program is not installed here")
    requests = []

    class Server(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.reply("application/json", json.dumps({"object": "list", "data": [{"id": "grok-4.7", "object": "model"}]}))

        def do_POST(self):
            requests.append((self.path, self.headers.get("authorization"),
                             json.loads(self.rfile.read(int(self.headers["content-length"])))))
            if self.path.endswith("/chat/completions"):
                chunk = {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "grok-4.7"}
                lines = [{**chunk, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hi."}, "finish_reason": None}]},
                         {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13}}]
                return self.reply("text/event-stream", "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n")
            item = {"id": "m", "type": "message", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": "Hi.", "annotations": []}]}
            answer = {"id": "r", "object": "response", "created_at": 1, "model": "grok-4.7", "output": [], "tools": [],
                      "parallel_tool_calls": True, "tool_choice": "auto", "status": "in_progress"}
            lines = [{"type": "response.created", "response": answer},
                     {"type": "response.output_item.added", "output_index": 0, "item": {**item, "status": "in_progress", "content": []}},
                     {"type": "response.output_text.delta", "item_id": "m", "output_index": 0, "content_index": 0, "delta": "Hi."},
                     {"type": "response.output_item.done", "output_index": 0, "item": item},
                     {"type": "response.completed", "response": {**answer, "status": "completed", "output": [item], "usage": {
                         "input_tokens": 10, "output_tokens": 3, "total_tokens": 13,
                         "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}}}]
            self.reply("text/event-stream", "".join(f"data: {json.dumps({**x, 'sequence_number': n})}\n\n" for n, x in enumerate(lines)))

        def reply(self, kind, body):
            self.send_response(200)
            self.send_header("content-type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_port}/v1"
    Path(os.environ["GROK_AUTH_PATH"]).write_text(json.dumps({"https://auth.x.ai::b1a00492-073a-47ea-816f-4c329264a828": {
        "key": "STAND-IN-PLAN-TOKEN", "auth_mode": "external", "create_time": "2099-01-01T00:00:00Z", "user_id": "", "email": None}}))
    clean = grok._environment
    monkeypatch.setattr(grok, "_environment", lambda home: {**clean(home), "GROK_XAI_API_BASE_URL": here,
                                                            "GROK_CLI_CHAT_PROXY_BASE_URL": here})
    try:
        _, events = run()
    finally:
        server.shutdown()
    assert events[-1]["complete"] and "".join(e["text"] for e in events if e["type"] == "delta") == "Hi."
    assert {auth for _, auth, _ in requests} == {"Bearer STAND-IN-PLAN-TOKEN"}               # never the API key
    turns = [body.get("input") or body["messages"] for _, _, body in requests]
    (answer,) = [(body, turn) for (_, _, body), turn in zip(requests, turns) if "SYSTEM-FROM-COMPILER" in json.dumps(turn[0])]
    assert not answer[0].get("tools") and answer[1][-1]["content"] == providers.payload(
        providers.resolve_profile(ROUTE, None, True, {}, False), MESSAGES)["prompt"]
    assert len(requests) <= 2                                                                 # the answer and the session title
