"""Local-only operation (ADR-0028, PROPOSED). Synthetic data; every Ollama answer comes from an in-process stand-in
whose shapes were recorded from Ollama 0.40.26."""
import asyncio
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from sovereign import chatgpt, local, providers, subscription
from sovereign.app import create_app

PROJECT = Path(__file__).resolve().parents[1]
CLOUD = [p for p in providers.PROVIDERS if p not in local.ROUTES]
DIGEST = "e3fa28929259b52ab1679e8afab714fc9f47286a91a0dca02baaedb098c59e71"
REAL_CLIENT = httpx.AsyncClient


class Ollama:
    """Answers like Ollama and records what it was asked."""
    def __init__(self):
        self.asked, self.cloud, self.chat, self.digest = [], {"cloud": {"disabled": True, "source": "config"}}, None, DIGEST

    def __call__(self, request):
        path = request.url.path
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        assert "authorization" not in request.headers
        body = json.loads(request.content) if request.content else None
        self.asked.append((path, body))
        if path == "/api/status":
            return httpx.Response(200, json=self.cloud) if self.cloud else httpx.Response(404)
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "small:1b", "digest": self.digest, "capabilities": ["completion", "thinking"], "details": {"context_length": 8192}},
                {"name": "embedder:1b", "digest": DIGEST, "capabilities": ["embedding"], "details": {}},
                {"name": "renamed:8b", "remote_model": "gpt-oss:20b", "remote_host": "https://ollama.com:443", "digest": DIGEST},
                {"name": "big:120b-cloud", "digest": DIGEST}, {"name": "tagged:local", "digest": DIGEST}]})
        if path == "/api/show":
            return httpx.Response(200, json={"thinking": {"values": [False, "low", "high"], "default": "high"}})
        assert path == "/api/chat"
        return self.chat(body) if self.chat else reply(body)


def reply(body, *texts, reason="stop", **extra):
    rows = [{"model": body["model"], "message": {"role": "assistant", "content": t}, "done": False} for t in texts or ("Hel", "lo.")]
    rows.insert(0, {"model": body["model"], "message": {"role": "assistant", "content": "", "thinking": "PRIVATE-REASONING"}, "done": False})
    rows.append({"model": body["model"], "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": reason,
                 "prompt_eval_count": 21, "eval_count": 3, **extra})
    if not body["stream"]:
        rows = [{**rows[-1], "message": {"role": "assistant", "content": "".join(texts or ("Hello.",))}}]
    return httpx.Response(200, text="\n".join(json.dumps(r) for r in rows))


@pytest.fixture
def ollama(monkeypatch):
    fake = Ollama()
    monkeypatch.setenv("SOVEREIGN_OLLAMA_ENABLED", "1")
    monkeypatch.setattr(providers, "CATALOGS", {})
    monkeypatch.setattr(providers, "CATALOG_ERRORS", {})
    monkeypatch.setattr(providers, "_local_attempt", -1e9)
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(fake), **kw))
    return fake


@pytest.fixture
def only(monkeypatch):
    """The mode, without the audit hook: a hook cannot be removed, so its tests run in a child process below."""
    monkeypatch.setattr(local, "_active", True)


def request(client, save=None, **over):
    body = {"question": "Synthetic question?", "provider": "ollama", "model": "small:1b", "stream": True, **over}
    plan = client.post("/api/context/compile", json=body)
    if plan.status_code != 200:
        return plan, None
    plan = plan.json()
    answer = client.post("/api/ask", json={**body, **(save or {}), "approve_cloud_disclosure": True, "context_token": plan["context_token"]})
    return answer, plan


def last(answer):
    return json.loads(answer.text.splitlines()[-1])


# --- The cloud cannot be reached ---------------------------------------------------------------

@pytest.mark.parametrize("provider", CLOUD)
def test_every_cloud_route_is_refused_at_every_entrance(provider, ollama, only, monkeypatch, tmp_path):
    config = providers.PROVIDERS[provider]
    monkeypatch.setenv(config["api_key"], "1" if provider in providers.FLAG_ENABLED else "synthetic-key")
    monkeypatch.setenv(config["model"], "synthetic-model")
    touched = lambda *a, **k: pytest.fail("a cloud helper was reached")   # noqa: E731
    for module, name in ((chatgpt, "identity"), (chatgpt, "models"), (chatgpt, "access_token"), (subscription, "execute"), (subscription, "available")):
        monkeypatch.setattr(module, name, touched)
    client = TestClient(create_app(str(tmp_path / "v.db")))
    listed = {p["id"]: p for p in client.get("/api/status").json()["providers"]}[provider]
    assert (listed["ready"], listed["status"], listed["models"]) == (False, "off_local_only", [])
    ask = {"question": "Synthetic?", "provider": provider, "model": "synthetic-model"}
    assert client.post("/api/context/compile", json=ask).json()["detail"] == local.REFUSED
    refused = client.post("/api/ask", json={**ask, "approve_cloud_disclosure": True, "context_token": "x"})
    assert refused.status_code == 422 and refused.json()["detail"] == local.REFUSED
    assert client.post(f"/api/models/{provider}/refresh", json={}).status_code == 422
    # The dispatch itself refuses, even for a profile prepared before the mode was on.
    with pytest.raises(providers.ProviderError) as refusal:
        providers.generate(provider, [], profile={"provider": provider, "stream": False})
    assert refusal.value.code == "local_only"


def test_a_failed_local_reply_calls_nothing_else(ollama, only, tmp_path):
    ollama.chat = lambda body: httpx.Response(500, json={"error": "synthetic"})
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    answer, _ = request(client)
    assert last(answer)["code"] == "unavailable"
    assert [p for p, _ in ollama.asked].count("/api/chat") == 1      # no retry, and the stand-in refuses other hosts


CHILD = """
import asyncio, os, socket, subprocess, sys, tempfile
import httpx
os.environ["SOVEREIGN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "v.db")
from sovereign import local, providers
from sovereign.app import create_app
create_app()
assert "OPENAI_API_KEY" not in os.environ and "SOVEREIGN_CLAUDE_SUBSCRIPTION" not in os.environ
assert os.environ["SOVEREIGN_OLLAMA_ENABLED"] == "1"
def refused(action):
    try: action()
    except local.NetworkRefused: return
    raise SystemExit("not refused: " + repr(action))
def connect(family, address): return lambda: socket.socket(family, socket.SOCK_STREAM).connect(address)
refused(connect(socket.AF_INET, ("192.0.2.1", 443)))
refused(connect(socket.AF_INET, ("0.0.0.0", 443)))
refused(lambda: local.guard("socket.connect", (None, ("2001:db8::1", 443, 0, 0))))     # a machine may have no IPv6
refused(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.0.2.1", 53)))
refused(lambda: socket.getaddrinfo("example.invalid", 443))
refused(lambda: socket.gethostbyname("example.invalid"))
refused(lambda: socket.getnameinfo(("192.0.2.1", 443), 0))
refused(lambda: subprocess.Popen([sys.argv[1]]))
refused(lambda: os.posix_spawn(sys.argv[1], [sys.argv[1]], {}))
refused(lambda: os.system("true"))
assert "ANTHROPIC_AUTH_TOKEN" not in os.environ and "CLAUDE_CODE_OAUTH_TOKEN" not in os.environ
async def http():
    async with httpx.AsyncClient(trust_env=False) as client: await client.get("https://192.0.2.1/")
try: asyncio.run(http())
except (httpx.ConnectError, local.NetworkRefused): pass
else: raise SystemExit("httpx was not refused")
# The environment cannot turn it off again, and this computer stays reachable.
del os.environ["SOVEREIGN_LOCAL_ONLY"]
assert local.active()
refused(connect(socket.AF_INET, ("192.0.2.1", 443)))
server = socket.create_server(("127.0.0.1", 0))
socket.create_connection(("localhost", server.getsockname()[1])).close()
subprocess.run(["/bin/echo"], check=True, stdout=subprocess.DEVNULL)
# Sovereign's own file reader still runs (it opens no connection), and nothing else of this Python does.
from sovereign import attachments
assert attachments.extract("note.csv", b"a,b\\n1,2")["text"]
import base64, io, zipfile
held = io.BytesIO()
with zipfile.ZipFile(held, "w") as z: z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>READ-HERE</w:t></w:r></w:p></w:body></w:document>')
assert "READ-HERE" in attachments.extract("a.docx", held.getvalue())["text"]
refused(lambda: subprocess.run([sys.executable, "-c", "pass"]))
refused(lambda: subprocess.run([sys.executable, "-I", attachments.__file__, "read", "extra"]))
print(local.describe())
"""


@pytest.mark.parametrize("value", ["1", "yes", "false"])     # only unset, empty and 0 leave it off
def test_the_process_cannot_open_a_connection_that_leaves_this_computer(value, tmp_path):
    vendor = tmp_path / "vendor-runtime"
    vendor.write_text("#!/bin/sh\n")
    vendor.chmod(0o755)
    env = {**os.environ, "PYTHONPATH": str(PROJECT / "src"), "SOVEREIGN_LOCAL_ONLY": value, "OPENAI_API_KEY": "synthetic-key",
           "SOVEREIGN_CLAUDE_SUBSCRIPTION": "1", "ANTHROPIC_AUTH_TOKEN": "synthetic-token",
           "CLAUDE_CODE_OAUTH_TOKEN": "synthetic-token"}
    done = subprocess.run([sys.executable, "-c", CHILD, str(vendor)], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "{'enabled': True, 'network_guard': True}"


def test_system_programs_are_known_by_their_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(local.os.path, "realpath", lambda path, **k: "/usr/lib/multi-call/coreutils")   # as on some Linux
    assert local._system_program("/bin/echo")
    for outside in ("/usr/bin/../local/bin/tool", str(tmp_path / "tool"), "./usr/bin/tool", "", None):
        assert not local._system_program(outside)


def test_off_by_default(monkeypatch):
    for value in (None, "", "0"):
        monkeypatch.delenv(local.FLAG, raising=False) if value is None else monkeypatch.setenv(local.FLAG, value)
        assert not local.active()


# --- Only a model on this computer ---------------------------------------------------------------

def test_the_list_holds_local_chat_models_only_and_refreshes_itself(ollama, tmp_path):
    client = TestClient(create_app(str(tmp_path / "v.db")))
    found = {p["id"]: p for p in client.get("/api/status").json()["providers"]}["ollama"]
    assert [m["id"] for m in found["models"]] == ["small:1b"] and found["ready"]
    model = found["models"][0]
    assert model["digest"] == DIGEST and model["context_window"] == 8192
    assert model["capabilities"]["reasoning_efforts"] == ["none", "low", "high"]


def test_the_request_demands_a_local_copy_and_an_unshortened_prompt(ollama, only, tmp_path):
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    answer, plan = request(client, options={"reasoning_effort": "none"})
    sent = [body for path, body in ollama.asked if path == "/api/chat"]
    assert sent == [plan["outbound"]["request"]]                       # exactly what was previewed
    assert sent[0]["model"] == "small:1b:local"                        # Ollama refuses a remote model under this name
    assert sent[0]["truncate"] is False and sent[0]["shift"] is False and sent[0]["think"] is False
    assert sent[0]["options"] == {"num_ctx": 8192, "num_predict": 4096}
    done = last(answer)
    assert done["type"] == "done" and done["reported_model"] == "small:1b"
    assert done["usage"] == {"input_tokens": 21, "output_tokens": 3, "total_tokens": 24, "cost_usd": None}
    assert "PRIVATE-REASONING" not in answer.text
    whole, _ = request(client, stream=False)
    assert whole.json()["answer"] == "Hello."


@pytest.mark.parametrize("cloud", [{"cloud": {"disabled": False, "source": "none"}}, {"cloud": {}}, None])
def test_local_only_refuses_ollama_while_its_own_cloud_is_on_or_unknown(cloud, ollama, only, tmp_path):
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    ollama.cloud = cloud                                   # turned on after the page loaded
    answer, _ = request(client)
    assert last(answer)["code"] == "local_cloud_on"
    assert "/api/chat" not in [p for p, _ in ollama.asked]
    providers._local_attempt = -1e9
    listed = {p["id"]: p for p in client.get("/api/status").json()["providers"]}["ollama"]
    assert not listed["ready"] and "cloud features are on" in listed["error"]


def test_a_reply_that_names_another_host_is_not_accepted(ollama, tmp_path):
    ollama.chat = lambda body: reply(body, remote_host="https://ollama.com:443", remote_model="gpt-oss:20b")
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    assert last(request(client)[0])["code"] == "protocol"


def test_replacing_the_weights_needs_a_new_approval(ollama, tmp_path):
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    body = {"question": "Synthetic?", "provider": "ollama", "model": "small:1b", "stream": True}
    token = client.post("/api/context/compile", json=body).json()["context_token"]
    ollama.digest = "a" * 64
    send = lambda: client.post("/api/ask", json={**body, "approve_cloud_disclosure": True, "context_token": token})   # noqa: E731
    assert last(send())["code"] == "configuration_changed"          # noticed at dispatch, with the page still open
    assert "/api/chat" not in [p for p, _ in ollama.asked]
    assert send().status_code == 409                                 # and the next preview shows the new weights


@pytest.mark.parametrize("answer,code", [
    (lambda b: httpx.Response(404, json={"error": "model 'x' not found"}), "local_model_missing"),
    (lambda b: httpx.Response(400, json={"error": "the prompt is longer than the context length currently available to the model"}), "context_limit"),
    (lambda b: httpx.Response(400, json={"error": "SECRET-DETAIL"}), "invalid_request"),
    (lambda b: reply(b, reason="length"), "incomplete"),
    (lambda b: httpx.Response(200, text=json.dumps({"model": b["model"], "message": {"content": "cut"}, "done": False}) + "\n"), "incomplete"),
    (lambda b: httpx.Response(200, text="not json\n"), "protocol"),
])
def test_failures_are_named_and_never_stored_or_relayed(answer, code, ollama, tmp_path):
    ollama.chat = answer
    client = TestClient(create_app(str(tmp_path / "v.db")))
    client.get("/api/status")
    got, _ = request(client, save={"conversation_id": "c1", "turn_id": "t1"})
    assert last(got)["code"] == code and "SECRET-DETAIL" not in got.text
    assert client.get("/api/conversations").json()["conversations"] == []


def test_ollama_not_running_is_said_plainly(ollama, monkeypatch, tmp_path):
    def down(request):
        raise httpx.ConnectError("synthetic")
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(down), **kw))
    listed = {p["id"]: p for p in TestClient(create_app(str(tmp_path / "v.db"))).get("/api/status").json()["providers"]}["ollama"]
    assert not listed["ready"] and "not running" in listed["error"]


def test_the_context_size_is_bounded(ollama, monkeypatch):
    asyncio.run(providers.discover("ollama"))
    size = lambda: providers.resolve_profile("ollama", "small:1b")["context_tokens"]   # noqa: E731
    for raw, expected in (("4096", 4096), ("999999", 8192), ("12", 8192), ("x", 8192)):
        monkeypatch.setenv("SOVEREIGN_LOCAL_CONTEXT", raw)
        assert size() == expected


# --- The setup script and the launcher -----------------------------------------------------------

def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), PROJECT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_setup_changes_one_setting_and_keeps_the_rest(tmp_path):
    script, path = load("local_model"), tmp_path / ".ollama/server.json"
    assert script.turn_cloud_off(path) and json.loads(path.read_text()) == {"disable_ollama_cloud": True}
    path.write_text('{"other": 1, "disable_ollama_cloud": false}')
    assert script.turn_cloud_off(path) and json.loads(path.read_text()) == {"other": 1, "disable_ollama_cloud": True}
    assert not script.turn_cloud_off(path)
    path.write_text("{broken")
    with pytest.raises(script.Failed):
        script.turn_cloud_off(path)
    assert path.read_text() == "{broken" and [p.name for p in path.parent.iterdir()] == ["server.json"]


def test_the_canary_notices_anything_that_is_not_loopback():
    script = load("local_model")
    seen = script.parse_connections("p10\nf3\nn127.0.0.1:11434\nf5\nn127.0.0.1:11434->127.0.0.1:50000\nn[::1]:1->[::1]:2\n"
                                    "p11\nn*:11434\nn192.168.1.5:50001->203.0.113.9:443\n")
    assert [(c["pid"], c["local"]) for c in script.violations(seen)] == [(11, "*:11434"), (11, "192.168.1.5:50001")]
    assert [script.suggestion(gb)[1] for gb in (8, 16, 24, 36, 64)] == [
        "qwen3.5:4b", "qwen3.5:9b", "gpt-oss:20b", "gemma4:26b", "qwen4:35b-a3b"]


def test_the_canary_never_passes_without_an_observation(monkeypatch):
    script = load("local_model")
    monkeypatch.setattr(script, "processes", lambda: {10: "ollama"})
    for nothing in ("", "p10\nn127.0.0.1:5000\n"):         # lsof failed, or could not see the listener
        monkeypatch.setattr(script, "run", lambda *a: nothing)
        with pytest.raises(script.Failed):
            script.connections()


def test_the_canary_counts_a_model_that_only_reasoned_and_names_a_failure(monkeypatch):
    script = load("local_model")
    replies = [({"message": {"content": "", "thinking": "..."}, "eval_count": 512, "done_reason": "length"}, "answered"),
               ({"message": {"content": "OK"}}, "answered"), ({"message": {"content": ""}, "eval_count": 1}, "failed: the model produced nothing")]
    for reply_, expected in replies:
        monkeypatch.setattr(script, "call", lambda *a: reply_)
        assert script.outcome({}) == expected

    def refused(*a):
        raise script.urllib.error.HTTPError("http://127.0.0.1", 500, "x", {}, io.BytesIO(b"out of memory"))
    monkeypatch.setattr(script, "call", refused)
    assert script.outcome({}) == "failed: HTTP 500 out of memory"


def test_a_second_page_waits_for_the_model_list(ollama, monkeypatch):
    calls = []

    async def slow():
        calls.append(1)
        await asyncio.sleep(0.3)
    monkeypatch.setattr(providers, "_discover_local", slow)
    first = threading.Thread(target=providers.refresh_local)
    first.start()
    time.sleep(0.05)
    started = time.monotonic()
    providers.refresh_local()
    assert calls == [1] and time.monotonic() - started > 0.15
    first.join()


def test_local_only_refuses_an_event_loop_the_guard_cannot_see(monkeypatch):
    monkeypatch.setitem(sys.modules, "uvloop", object())
    with pytest.raises(RuntimeError):
        local.activate({})
    assert not local._active


def test_the_launcher_never_drops_the_request_for_local_only(monkeypatch):
    launcher = load("sovereign-dev")
    monkeypatch.setenv("SOVEREIGN_LOCAL_ONLY", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    env = launcher.base_environment()
    assert env["SOVEREIGN_LOCAL_ONLY"] == "1" and "OPENAI_API_KEY" not in env
