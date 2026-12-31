"""ADR-0032 (PROPOSED): a reply goes on without the page that asked for it, and stops when told to. Synthetic only."""
import http.client
import json
import threading
import time

import pytest
import uvicorn

from sovereign import providers
from sovereign.app import create_app

SECRET = "synthetic-server-secret-" + "x" * 20
MODEL = "synthetic-model"


class Upstream:
    def __init__(self):
        self.go, self.closed, self.calls = threading.Event(), threading.Event(), 0


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setenv("OPENAI_MODEL", MODEL)
    upstream = Upstream()

    async def events(profile):
        import asyncio
        upstream.calls += 1
        try:
            yield {"type": "delta", "text": "First part. "}
            while not upstream.go.is_set():
                await asyncio.sleep(0.01)
            yield {"type": "delta", "text": "Second part."}
            yield {"type": "done", "provider": "openai", "model": profile["model"], "complete": True}
        finally:
            upstream.closed.set()
    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(profile))
    app = create_app(str(tmp_path / "vault.db"), secret=SECRET)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    app.port, app.upstream = server.servers[0].sockets[0].getsockname()[1], upstream
    yield app
    upstream.go.set()
    server.should_exit = True
    thread.join(10)


def call(app, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    connection.request(method, path, None if body is None else json.dumps(body),
                       {"Authorization": f"Bearer {SECRET}", "Content-Type": "application/json"})
    return connection, connection.getresponse()


def asked(app, method, path, body=None):
    connection, response = call(app, method, path, body)
    data = json.loads(response.read())
    connection.close()
    return response.status, data


def start(app, turn="turn-1", question="A synthetic question about lanterns", **extra):
    """Approve and send; returns the open connection after the first words arrived."""
    body = {"question": question, "provider": "openai", "model": MODEL, "stream": True, "conversation": {"history": []},
            "conversation_id": "chat-1", **extra}
    status, plan = asked(app, "POST", "/api/context/compile", body)
    assert status == 200, plan
    connection, response = call(app, "POST", "/api/ask", {**body, "turn_id": turn, "approve_cloud_disclosure": True,
                                                          "context_token": plan["context_token"]})
    assert response.status == 200, response.read()
    start.last = json.loads(response.readline())
    first = [start.last["type"]]
    if first == ["start"]:
        first.append(json.loads(response.readline())["type"])
    return connection, response, first


def until(check):
    deadline = time.time() + 5
    while not (found := check()):
        assert time.time() < deadline
        time.sleep(0.02)
    return found


def test_a_reply_finishes_and_is_saved_after_its_page_is_gone(live):
    connection, _, _ = start(live)
    connection.sock.close() if connection.sock else None
    connection.close()
    time.sleep(0.2)
    assert not live.upstream.closed.is_set()
    status, listed = asked(live, "GET", "/api/replies")
    assert [r["turn_id"] for r in listed["replies"]] == ["turn-1"] and listed["replies"][0]["message"].startswith("A synthetic")
    live.upstream.go.set()
    saved = until(lambda: live.state.vault.get_conversation("chat-1"))
    assert saved["turns"][0]["reply"] == "First part. Second part."
    assert until(lambda: not live.state.replies.running)
    assert asked(live, "GET", "/api/replies/turn-1")[0] == 404 and live.upstream.calls == 1


def test_a_second_page_gets_the_whole_reply_from_its_first_word(live):
    first, response, _ = start(live)
    second, joined = call(live, "GET", "/api/replies/turn-1")
    live.upstream.go.set()
    for r, skip in ((response, 2), (joined, 0)):
        events = [json.loads(line) for line in r.read().splitlines()]
        assert [e["type"] for e in events] == ["start", "delta", "delta", "done"][skip:]
        assert events[-1]["saved"]["stored"] is True
    first.close(), second.close()


def test_stop_closes_the_provider_and_saves_nothing(live):
    connection, response, _ = start(live)
    assert asked(live, "DELETE", "/api/replies/turn-1") == (200, {"stopped": True})
    assert live.upstream.closed.wait(5)
    assert json.loads(response.read().splitlines()[-1])["code"] == "stopped"
    assert live.state.vault.get_conversation("chat-1") is None and not live.state.replies.running
    connection.close()


def test_a_stop_that_arrives_first_means_nothing_is_sent(live):
    assert asked(live, "DELETE", "/api/replies/turn-1") == (200, {"stopped": False})
    connection, response, first = start(live)
    assert first == ["error"] and live.upstream.calls == 0
    connection.close()


def test_a_running_reply_is_not_shown_again_after_what_it_rests_on_is_forgotten(live):
    record = live.state.vault.add("Synthetic lanterns note about lanterns")
    connection, _, _ = start(live)
    connection.close()
    assert len(asked(live, "GET", "/api/replies")[1]["replies"]) == 1
    assert live.state.vault.delete(record["id"])
    assert asked(live, "GET", "/api/replies")[1] == {"replies": []}
    assert asked(live, "GET", "/api/replies/turn-1")[0] == 404
    live.upstream.go.set()
    until(lambda: not live.state.replies.running)
    assert live.state.vault.get_conversation("chat-1") is None


def test_a_page_that_joins_later_does_not_get_what_was_only_considered_and_then_forgotten(live):
    secret_note = live.state.vault.add("Synthetic private lanterns detail", sensitivity="sensitive")
    kept = live.state.vault.add("Another synthetic private lanterns detail", sensitivity="sensitive")
    connection, _, _ = start(live)
    assert secret_note["id"] in {e["id"] for e in start.last["context"]["excluded"]}       # listed, never sent
    connection.close()
    assert live.state.vault.delete(secret_note["id"])
    connection, response = call(live, "GET", "/api/replies/turn-1")
    line = response.readline()
    connection.close()
    context = json.loads(line)["context"]
    assert response.status == 200 and secret_note["content"].encode() not in line
    assert [e["id"] for e in context["excluded"]] == [kept["id"]] and context["removed"] == 1


def test_a_page_that_joins_later_sees_earlier_conversations_as_they_are_now(live):
    vault = live.state.vault
    for conversation, turn, message in (("a", "a1", "Removed synthetic words"), ("a", "a2", "Kept"), ("b", "b1", "Gone")):
        vault.record_turn(conversation, turn, kind="cloud", message=message, reply="A reply", provider="openai",
                          model=MODEL, reported_model=None, usage=None, items=[])
    described = {"excluded": [], "recall": {"included": [{"turn_id": "a2", "title": "Removed synthetic words"}],
                                            "excluded": [{"turn_id": "b1", "title": "Gone"}]}}
    assert vault.without_forgotten(described)["recall"] == described["recall"]
    vault.delete_turn("a", "a1")
    vault.delete_conversation("b")
    assert vault.without_forgotten(described)["recall"] == {"included": [{"turn_id": "a2", "title": "Kept"}], "excluded": []}


def test_running_replies_are_bounded_and_unique(live):
    from sovereign import replies
    open_ones = [start(live, turn=f"t{n}", conversation_id=f"c{n}")[0] for n in range(replies.MAX_RUNNING)]
    for turn in ("one-more", "t0"):
        body = {"question": "Another synthetic question", "provider": "openai", "model": MODEL, "stream": True,
                "conversation": {"history": []}, "conversation_id": "x"}
        token = asked(live, "POST", "/api/context/compile", body)[1]["context_token"]
        assert asked(live, "POST", "/api/ask", {**body, "turn_id": turn, "approve_cloud_disclosure": True,
                                                "context_token": token})[0] == 429
    assert live.upstream.calls == replies.MAX_RUNNING
    for c in open_ones:
        c.close()


def test_deleting_the_conversation_or_message_stops_its_first_reply_for_good(live):
    for path in ("/api/conversations/chat-1", "/api/conversations/chat-1/turns/turn-1"):
        connection, response, _ = start(live)
        assert asked(live, "DELETE", path)[0] == 404                     # nothing saved yet, and nothing will be
        assert json.loads(response.read().splitlines()[-1])["code"] == "stopped"
        connection.close()
        live.state.replies._stops.clear()
        live.state.replies._deleted.clear()
    assert asked(live, "DELETE", "/api/conversations/chat-1")[0] == 404
    before = live.upstream.calls
    connection, _, first = start(live, turn="turn-2")                    # a request that was still on its way
    assert first == ["error"] and live.upstream.calls == before
    live.upstream.go.set()
    time.sleep(0.1)
    assert live.state.vault.list_conversations() == []
    connection.close()
    backup = asked(live, "GET", "/api/export")[1]            # a restore can bring the conversation back
    status, detail = asked(live, "POST", "/api/restore", {"backup": backup, "confirm_trusted_restore": True})
    assert status == 200, detail
    connection, _, first = start(live, turn="turn-3")
    assert first != ["error"]
    connection.close()


def test_a_failed_deletion_leaves_the_conversation_usable_and_a_done_one_says_why(live, monkeypatch):
    def fails(conversation_id):
        raise RuntimeError("synthetic")
    with monkeypatch.context() as broken:
        broken.setattr(live.state.vault, "delete_conversation", fails)
        connection, response = call(live, "DELETE", "/api/conversations/chat-1")
        assert response.status == 500
        connection.close()
    connection, _, first = start(live)
    assert first != ["error"]
    connection.close()
    asked(live, "DELETE", "/api/conversations/chat-1")
    connection, response, _ = start(live, turn="turn-9")
    assert response.read() == b"" and start.last["code"] == "deleted"
    connection.close()
