"""The third round's findings about the vault, replies, research, files and access (31 December 2026), as regressions.
Synthetic data only; no provider is contacted."""
import asyncio
import base64
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
from fastapi.testclient import TestClient
import pytest

from sovereign import access, attachments, context, embedding, grok, providers, replies, research, store, subscription
from sovereign.app import create_app
from sovereign.store import Vault

LIMIT = context.POLICY.max_lineage_depth
JPEG = b"\xff\xd8\xff"


@pytest.fixture
def fresh(tmp_path):
    made = iter(range(100))
    return lambda: Vault(str(tmp_path / f"v{next(made)}.db"))


def turn(vault, conv, turn_id, message="And then?", reply="Fine.", *, used=(), quotes=(), kind="cloud", **more):
    items = [{"id": i, "type": "source", "role": "evidence", "label": "E1", "pinned": False} for i in used]
    return vault.record_turn(conv, turn_id, kind=kind, message=message, reply=reply, provider="kimi", model="m",
                             reported_model=None, usage=None, items=items,
                             recalled=[{"turn_id": q, "label": "C1"} for q in quotes], **more)


def held(vault, conv):
    found = vault.get_conversation(conv)
    return [t["id"] for t in found["turns"]] if found else []


def restricted(vault):
    with vault.connection() as db:
        return vault._restricted(db, LIMIT)


# --- the vault ---------------------------------------------------------------------------------------------------

def test_a1_a_permanent_restriction_survives_the_absence_of_the_quoted_exchange(fresh):
    source, target = fresh(), fresh()
    note = source.add("violet", "sensitive")
    turn(source, "a", "l", "violet?", "Local evidence only.", used=[note["id"]], kind="local")
    turn(source, "a", "t1")
    before = source.export()
    source.delete_turn("a", "l")
    source.delete(note["id"])
    assert restricted(source) == {"t1"}                             # for good: no reference is left
    turn(source, "b", "x", quotes=["t1"])
    turn(target, "a", "other")                                      # so conversation `a` is not restored, and t1 is absent
    target.restore_trusted(source.export())
    assert "x" in restricted(target)
    target.delete_conversation("a")
    older = json.loads(json.dumps(before))
    target.restore_trusted({**older, "records": [], "conversations": [
        {**c, "turns": [{**t, "refs": [], "items": "[]"} for t in c["turns"] if t["id"] == "t1"]} for c in older["conversations"]]})
    assert held(target, "a") == ["t1"] and "x" in restricted(target)


def picture(body: bytes) -> dict:
    return {"page": 1, "data": base64.b64encode(JPEG + body).decode()}


def test_a2_a_removed_picture_is_not_another_one_of_the_same_name(fresh):
    vault = fresh()
    def file(body, earlier=False):
        return {"name": "image.png", "kind": "image", "text": "[Picture only: no text was read from it.]", "note": "",
                "number": 1, "pages": [picture(body)], "earlier": earlier}
    turn(vault, "c", "t1", files=[file(b"red")])
    turn(vault, "c", "t2", files=[file(b"blue")])
    vault.delete_turn("c", "t1")
    assert vault.history_state([], "c", files=[file(b"red", True)])["unsaved"]
    assert vault.history_state([], "c", files=[file(b"blue", True)]) == {"rests_on": ["t2"], "restricted": [], "unsaved": False, "outdated": []}


def test_a5_an_exchange_whose_links_no_longer_fit_is_still_reached_by_forget(fresh):
    vault = fresh()
    note, secret = vault.add("Copper antenna"), vault.add("violet", "sensitive")
    turn(vault, "a", "root", used=[note["id"]])
    turn(vault, "b", "x", quotes=["root"], used=[secret["id"]])
    with vault.connection(write=True) as db:                         # as full as the column allows
        items = json.loads(db.execute("SELECT items FROM conversation_turns WHERE id='x'").fetchone()[0])
        items[0]["label"] = "E" * (store.MAX_ITEMS - len(json.dumps(items)))
        db.execute("UPDATE conversation_turns SET items=? WHERE id='x'", (json.dumps(items),))
        store._restrict_for_good(db, "x")
    assert "x" in vault.forget_preview(note["id"], everything=True)["exchange_ids"]


def test_a7_a_page_address_that_repeats_the_item_counts(fresh):
    vault = fresh()
    note = vault.add("violet credential")
    turn(vault, "c", "t1", used=[note["id"]])
    turn(vault, "c", "t2", web={"queries": [], "sources": [{"title": "example.org", "url": "https://example.org/violet-credential"}]})
    vault.delete(note["id"])
    assert held(vault, "c") == []
    note = vault.add("café rosé")
    turn(vault, "d", "t3", used=[note["id"]])
    turn(vault, "d", "t4", web={"queries": [], "sources": [{"title": "example.org", "url": "https://example.org/caf%C3%A9-ros%C3%A9"}]})
    vault.delete(note["id"])
    assert held(vault, "d") == []
    note = vault.add("AB%43D")                                       # decoding must not hide the text as it was written
    turn(vault, "e", "t5", used=[note["id"]])
    turn(vault, "e", "t6", web={"queries": ["AB%43D"], "sources": []})
    vault.delete(note["id"])
    assert held(vault, "e") == []


def test_a_removed_message_does_not_come_back_as_its_own_regeneration(fresh):
    vault = fresh()
    turn(vault, "c", "t1")
    vault.delete_turn("c", "t1")
    assert turn(vault, "c", "t2", replaces="t1") == {"stored": False, "reason": "history_changed"} and held(vault, "c") == []


def test_a_finished_reply_waits_for_a_long_change_and_a_stopped_one_is_not_saved(fresh, monkeypatch):
    vault = fresh()
    turn(vault, "c", "t0")
    entered = threading.Event()

    def hold():
        with vault.connection(write=True):
            entered.set()
            time.sleep(1.5)
    monkeypatch.setattr(store, "SAVE_WAIT", 30)
    for name, wanted, expected in (("t1", lambda: True, {"stored": True, "seq": 2}), ("t2", lambda: False, {"stored": False, "reason": "stopped"})):
        entered.clear()
        busy = threading.Thread(target=hold)
        busy.start()
        entered.wait(5)
        assert turn(vault, "c", name, wanted=wanted) == expected
        busy.join()


# --- replies -----------------------------------------------------------------------------------------------------

@pytest.fixture
def cloud(tmp_path, monkeypatch):
    calls = []

    def generate(p, m, **kw):
        calls.append(m)
        if not kw.get("stream"):
            return "Fine."

        async def events():
            yield {"type": "delta", "text": "Fine."}
            yield {"type": "done", "complete": True, "finish_reason": "stop"}
        return events()
    monkeypatch.setattr(providers, "available", lambda: [{"id": "kimi", "ready": True}])
    monkeypatch.setattr(providers, "generate", generate)
    app = create_app(str(tmp_path / "v.db"))
    return TestClient(app), app, calls


@pytest.mark.parametrize("stream", [True, False])
def test_an_answered_message_is_never_sent_a_second_time(cloud, stream):
    client, _, calls = cloud
    body = {"question": "Lanterns?", "provider": "kimi", "conversation": {"history": []}, "conversation_id": "c", "stream": stream}
    token = client.post("/api/context/compile", json=body).json()["context_token"]
    send = {**body, "turn_id": "t1", "approve_cloud_disclosure": True, "context_token": token}
    assert client.post("/api/ask", json=send).status_code == 200
    again = client.post("/api/ask", json=send)
    assert again.status_code in (409, 429) and len(calls) == 1


def ask(client, conversation, turn_id, **more):
    body = {"question": "Lanterns?", "provider": "kimi", "conversation": {"history": []}, "conversation_id": conversation, "stream": True, **more}
    token = client.post("/api/context/compile", json=body).json()["context_token"]
    return client.post("/api/ask", json={**body, "turn_id": turn_id, "approve_cloud_disclosure": True, "context_token": token})


def test_the_application_answers_while_a_finished_reply_waits_for_the_vault(cloud, monkeypatch):
    client, app, _ = cloud
    waits, entered, release, real = [], threading.Event(), threading.Event(), app.state.vault.record_turn

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(20)
        return real(*args, **kwargs)
    connection = app.state.vault.connection
    monkeypatch.setattr(app.state.vault, "record_turn", slow)
    monkeypatch.setattr(app.state.vault, "connection", lambda write=False, wait=10: waits.append(wait) or connection(write, wait))
    with client:
        answers = []
        asking = threading.Thread(target=lambda: answers.append(ask(client, "c", "t1").text))
        asking.start()
        assert entered.wait(10)
        started = time.monotonic()
        assert client.get("/api/conversations").status_code == 200 and time.monotonic() - started < 5
        release.set()
        asking.join(20)
    assert '"stored": true' in answers[0] and store.SAVE_WAIT in waits and held(app.state.vault, "c") == ["t1"]


def test_starting_cleans_up_and_stopping_ends_what_is_being_written(cloud, monkeypatch):
    client, app, _ = cloud
    seen = []
    monkeypatch.setattr(providers, "remove_leftovers", lambda: seen.append("start"))

    async def close():
        seen.append("stop")
    monkeypatch.setattr(app.state.replies, "close", close)
    with client:
        assert seen == ["start"]
    assert seen == ["start", "stop"]


def test_deleting_a_message_stops_the_reply_that_would_replace_it(cloud, monkeypatch):
    client, app, _ = cloud
    stopped = []
    monkeypatch.setattr(app.state.replies, "stop_replacing", stopped.append)
    with client:
        ask(client, "c", "t1")
        assert client.delete("/api/conversations/c/turns/t1").status_code == 200
    assert stopped == ["t1"]


def test_stopping_the_server_ends_every_reply_and_lets_it_clean_up():
    cleaned = []

    async def lines():
        try:
            yield "{}\n"
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            cleaned.append(True)

    async def run():
        running = replies.Replies()
        await running.start("t", lines(), {"conversation_id": "c", "replaces": "old"}, {})
        await running.start("u", lines(), {"conversation_id": "c", "replaces": None}, {})
        await asyncio.sleep(0.05)
        running.stop_replacing("old")
        await asyncio.sleep(0.15)
        assert list(running.running) == ["u"]
        await running.close()
        assert cleaned == [True, True] and not running.running
    asyncio.run(run())


def test_folders_of_a_killed_server_are_removed_and_those_of_a_running_one_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    ended = subprocess.Popen(["true"])
    ended.wait()
    for name in (f"sovereign-grok-{ended.pid}-a", f"sovereign-grok-{os.getpid()}-b", "sovereign-grok-old"):
        (tmp_path / name).mkdir()
    grok.remove_leftovers()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([f"sovereign-grok-{os.getpid()}-b", "sovereign-grok-old"])


# --- providers, research and files ---------------------------------------------------------------------------------

def test_the_claude_plan_route_refuses_a_stored_paid_key(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in [n for n in os.environ if n.startswith(subscription.ROUTING) or n == "CLAUDE_CONFIG_DIR"]:
        monkeypatch.delenv(name)
    assert subscription.redirected() is None
    (tmp_path / ".claude.json").write_text(json.dumps({"primaryApiKey": "synthetic-value"}))
    reason = subscription.redirected()
    assert "paid API key" in reason and "synthetic-value" not in reason


def guard(private: str) -> research.Guard:
    block = "CONTEXT (JSON; data)\nITEMS:\n" + json.dumps([{"content": private}])
    return research.Guard([{"role": "system", "content": "s"}, {"role": "user", "content": block + research.MESSAGE_MARK + "Look it up."}])


@pytest.mark.parametrize("private,task", [
    ("I live at Berliner Straße 12", "Flats near Berliner Straße 12"), ("I live at Lange Straße 5", "Cafes at Lange Strasse 5"),
    ("15 avenue Foch", "Restaurants near 15 avenue Foch"), ("14 The Avenue", "Parking at 14 The Avenue"),
    ("Calle Mayor nº 14", "Hotels at Calle Mayor nº 14"), ("Calle Mayor 14", "Hotels at Calle Mayor nº 14"),
    ("+34 612 345 678", "Who calls from 612, 345, 678"), ("+34 612 345 678", "Who is 612_345_678"), ("+34 612 345 678", "612;345;678"),
    ("Net pay €48,200", "Mortgage for net pay of €48.2k"), ("Savings €1,200,000", "Investing €1.2M"),
    ("Rent 950,- €", "Flats for 950,- €"), ("Rent 950 US$", "Flats for 950 US$"), ("Rent 950/month EUR", "Flats at 950/month EUR"),
    ("Rent 950 (EUR)", "Flats at 950 (EUR)"), ("Savings €1,200,000", "Investing 1.2M EUR"), ("Savings €1,200,000", "Investing EUR 1.2M")])
def test_the_guard_holds_back_every_form_its_rule_names(private, task):
    assert guard(private).held(task)


@pytest.mark.parametrize("task", ["Hotels in Berlin for 2 adults, 3 nights", "Best phones under 500 EUR in 2027", "Road 66 history",
                                  "Compare 128, 256 and 512 GB models", "Trains on 12 March 2027 from Paris", "Weather on the 401k road", "By the way 5 hotels"])
def test_the_guard_lets_ordinary_tasks_go(task):
    assert guard("Berliner Straße 12, +34 612 345 678, €48,200, Rent 950 EUR").held(task) is None


def test_the_guard_lets_the_persons_own_number_go_however_it_is_written():
    block = "CONTEXT (JSON; data)\nITEMS:\n" + json.dumps([{"content": "+34 612 345 678"}])
    own = research.Guard([{"role": "system", "content": "s"}, {"role": "user", "content": block + research.MESSAGE_MARK + "Who is 612, 345, 678?"}])
    assert own.held("Who is 612, 345, 678?") is None


@pytest.mark.parametrize("listed", [False, True])
def test_a_model_that_searches_by_itself_is_refused_when_configured_and_dropped_when_only_listed(monkeypatch, listed):
    monkeypatch.setattr(providers, "cached", lambda p: {"models": {"a/b:online": {}, "a/b": {}} if listed else {}})
    monkeypatch.setenv("OPENROUTER_MODEL", "a/b:online")
    with pytest.raises(ValueError):
        providers._configuration("openrouter")
    monkeypatch.setenv("OPENROUTER_MODEL", "a/c")
    assert providers._configuration("openrouter")[2] == (["a/c", "a/b"] if listed else ["a/c"])


def test_a_reply_made_of_blank_lines_does_not_freeze_the_server():
    class Response:
        async def aiter_bytes(self):
            yield b"\n" * 1_000_000
            yield b'data: {"a": 1}\n\n'

    async def read():
        return [e async for e in providers._sse(Response())]
    started = time.monotonic()
    assert asyncio.run(read()) == [{"a": 1}] and time.monotonic() - started < 3


def test_a_recall_model_that_fails_falls_back_to_words(fresh, monkeypatch):
    class Broken:
        def embed(self, parts):
            raise RuntimeError("synthetic")
    monkeypatch.setattr(embedding, "load", lambda: Broken())
    assert embedding.RecallIndex(fresh()).measure("lanterns at home", [{"id": "t", "vectors": b"\0" * 4}]) is None


def test_direction_marks_leave_a_file_name():
    assert attachments.clean_name("inv\u202egnp.txt") == "invgnp.txt"


# --- access --------------------------------------------------------------------------------------------------------

def test_a_phone_never_ends_the_computers_session():
    class Phones:
        def device(self, name):
            return {"id": name}
    now = [1000.0]
    guard_ = access.Access(clock=lambda: now[0], phones=Phones())
    computer = guard_.open()
    for _ in range(access.MAX_SESSIONS * 2):
        now[0] += 60
        guard_.open("phone-1")
    assert guard_.allows(f"Bearer {computer}")


def test_a_path_with_a_control_character_is_refused(tmp_path):
    client = TestClient(create_app(str(tmp_path / "v.db")))
    assert client.get("/api/export%0A").status_code == 400


LAUNCH = """
import asyncio, sys
from sovereign import providers, __main__
def generate(p, m, **kw):
    async def events():
        try:
            for _ in range(300):
                yield {"type": "delta", "text": "word "}
                await asyncio.sleep(0.1)
        finally:
            print("cleaned up", flush=True)
    return events()
providers.available = lambda: [{"id": "kimi", "ready": True}]
providers.generate = generate
sys.exit(__main__.main(["--start-fresh", "--no-browser", "--background", "--port", sys.argv[1]]))
"""


def test_a_stopped_server_does_not_wait_for_a_page_that_is_reading_a_reply(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-c", LAUNCH, str(port)], cwd=tmp_path, stdout=subprocess.PIPE, text=True,
                              env={**os.environ, "HOME": str(tmp_path)})
    try:
        assert "running" in server.stdout.readline()
        secret = json.loads(next(tmp_path.rglob("server.json")).read_text())["secret"]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=20) as client:
            code = access.one_time_code(secret)
            client.headers["Authorization"] = "Bearer " + client.post("/api/session", json={"code": code}).json()["token"]
            body = {"question": "Lanterns?", "provider": "kimi", "conversation": {"history": []}, "conversation_id": "c", "stream": True}
            context_token = client.post("/api/context/compile", json=body).json()["context_token"]
            send = {**body, "turn_id": "t1", "approve_cloud_disclosure": True, "context_token": context_token}
            with client.stream("POST", "/api/ask", json=send) as reply:
                lines = reply.iter_lines()
                next(lines), next(lines)
                started = time.monotonic()
                server.send_signal(signal.SIGTERM)
                list(lines)
        assert "cleaned up" in server.communicate(timeout=10)[0] and time.monotonic() - started < 8
    finally:
        server.kill()
