"""Saved conversations (ADR-0014, schema 6; founder decision 2026-12-05). Synthetic data only.

The invariants under test: only the server records a turn, from the bundle it compiled; every tombstone (Forget,
claim deletion, trusted restore) removes in the same transaction the earliest turn that used the forgotten item and
everything after it, with the manual title; nothing incomplete is stored; backups never carry conversation text.
"""
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from sovereign import providers, store
from sovereign.app import create_app

SECRET = "UNIQUE-TRANSCRIPT-TEXT"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "vault.db")))


@pytest.fixture
def cloud(monkeypatch):
    """A configured Anthropic profile whose provider streams a fixed reply, or fails when asked to."""
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-synthetic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-test-key")
    monkeypatch.delenv("ANTHROPIC_MODELS", raising=False)
    state = {"fail": False}

    async def events(provider, messages, profile):
        yield {"type": "delta", "text": "Streamed "}
        if state["fail"]:
            raise providers.ProviderError("unavailable")
        yield {"type": "delta", "text": "reply."}
        yield {"type": "done", "provider": provider, "model": profile["model"], "reported_model": "claude-reported",
               "complete": True, "usage": {"input_tokens": 3, "output_tokens": 2}, "request_id": "r",
               "finish_reason": "stop"}
    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(p, m, profile))
    return state


def note(client, text):
    resp = client.post("/api/memories", json={"content": text, "sensitivity": "private"})
    assert resp.status_code == 201, resp.text
    return resp.json()


def ask_local(client, question, conv="c1", turn=None, pins=()):
    resp = client.post("/api/ask", json={"question": question, "provider": "local", "source_ids": list(pins),
                                         "conversation_id": conv, "turn_id": turn or f"t-{abs(hash(question))}"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def ask_cloud(client, question, conv="c1", turn="cloud-1", **extra):
    body = {"question": question, "provider": "anthropic", "stream": True}
    plan = client.post("/api/context/compile", json=body).json()
    resp = client.post("/api/ask", json={**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True,
                                         "conversation_id": conv, "turn_id": turn, **extra})
    return [json.loads(line) for line in resp.text.splitlines()]


def turns(client, conv="c1"):
    found = client.get(f"/api/conversations/{conv}")
    return [] if found.status_code == 404 else [t["id"] for t in found.json()["turns"]]


def test_completed_local_turns_are_saved_in_order_and_reopen_with_their_items(client):
    rec = note(client, "Lantern stores readings in SQLite.")
    first = ask_local(client, "Where does Lantern store readings?", turn="t1")
    assert first["saved"] == {"stored": True, "seq": 1}
    ask_local(client, "Anything about harbors?", turn="t2")
    listing = client.get("/api/conversations").json()["conversations"]
    assert [(c["id"], c["turns"], c["first_message"]) for c in listing] == [("c1", 2, "Where does Lantern store readings?")]
    saved = client.get("/api/conversations/c1").json()
    assert [t["id"] for t in saved["turns"]] == ["t1", "t2"]
    assert saved["turns"][0]["included"][0]["id"] == rec["id"]
    assert saved["turns"][0]["included"][0]["content"] == "Lantern stores readings in SQLite."   # read from the vault now


def test_a_request_without_a_conversation_saves_nothing(client):
    resp = client.post("/api/ask", json={"question": "Nothing to keep", "provider": "local"})
    assert resp.json()["saved"] == {"stored": False, "reason": "not_requested"}
    assert client.get("/api/conversations").json() == {"conversations": []}


def test_forget_removes_the_dependent_suffix_and_the_manual_title_atomically(client):
    keep = note(client, "Harbor syncs every five minutes.")
    gone = note(client, "Lantern stores readings in SQLite.")
    ask_local(client, "When does Harbor sync?", turn="t1")
    ask_local(client, "Where does Lantern store readings?", turn="t2")
    ask_local(client, f"Follow-up {SECRET}", turn="t3")                    # uses nothing, but follows t2
    assert client.patch("/api/conversations/c1", json={"title": "Lantern notes"}).status_code == 200
    assert client.request("DELETE", f"/api/memories/{gone['id']}").status_code == 200
    saved = client.get("/api/conversations/c1").json()
    assert [t["id"] for t in saved["turns"]] == ["t1"] and saved["custom_title"] is None and saved["cleared"] == 2
    assert saved["turns"][0]["included"][0]["id"] == keep["id"]


def test_claim_deletion_reaches_saved_turns_too(client):
    rec = note(client, "Lantern stores readings in SQLite.")
    claim = client.post("/api/claims", json={"text": "Lantern uses SQLite.", "source_ids": [rec["id"]]}).json()
    client.post(f"/api/claims/{claim['id']}/approve", json={"confirm": True, "expected_status": "proposed"})
    out = ask_local(client, "Does Lantern use SQLite?", turn="t1")
    assert any(i["type"] == "claim" for i in out["context"]["included"])
    assert client.request("DELETE", f"/api/claims/{claim['id']}").status_code in (200, 204)
    assert turns(client) == []


def test_a_turn_whose_memory_was_forgotten_during_the_call_is_not_saved(client, tmp_path):
    rec = note(client, "Lantern stores readings in SQLite.")
    vault = client.app.state.vault
    vault.delete(rec["id"])                                                # forgotten while the reply was written
    out = vault.record_turn("c1", "late", kind="cloud", message="Where?", reply="In SQLite", provider="anthropic",
                            model="m", reported_model=None, usage=None,
                            items=[{"id": rec["id"], "type": "record", "role": "evidence", "label": "E1"}])
    assert out == {"stored": False, "reason": "forgotten"} and turns(client) == []


def test_streamed_replies_are_saved_only_when_complete(client, cloud):
    events = ask_cloud(client, "Explain a square.", turn="ok")
    assert events[-1]["type"] == "done" and events[-1]["saved"]["stored"] is True
    turn = client.get("/api/conversations/c1").json()["turns"][0]
    assert (turn["reply"], turn["provider"], turn["model"], turn["reported_model"]) == (
        "Streamed reply.", "anthropic", "claude-synthetic", "claude-reported")
    cloud["fail"] = True
    failed = ask_cloud(client, "Explain a circle.", turn="broken")
    assert failed[-1]["type"] == "error" and turns(client) == ["ok"]      # a failed reply is never stored


def test_regeneration_replaces_the_saved_turn(client, cloud):
    ask_cloud(client, "Explain a square.", turn="first")
    ask_cloud(client, "Explain a square.", turn="second", replaces="first")
    assert turns(client) == ["second"]


def test_title_archive_remove_and_delete(client):
    ask_local(client, "First question", turn="t1")
    ask_local(client, "Second question", turn="t2")
    assert client.patch("/api/conversations/c1", json={"title": "x" * 121}).status_code == 422
    assert client.patch("/api/conversations/c1", json={"title": "Kept", "archived": True}).json()["archived_at"]
    assert client.patch("/api/conversations/c1", json={"archived": False}).json()["archived_at"] is None
    assert client.request("DELETE", "/api/conversations/c1/turns/t1").status_code == 200
    saved = client.get("/api/conversations/c1").json()
    assert [t["id"] for t in saved["turns"]] == ["t2"] and saved["custom_title"] is None   # Remove clears the title
    assert client.patch("/api/conversations/missing", json={"archived": True}).status_code == 404
    assert client.request("DELETE", "/api/conversations/c1").status_code == 200
    assert client.get("/api/conversations/c1").status_code == 404
    with sqlite3.connect(client.app.state.vault.path) as db:
        assert db.execute("SELECT count(*) FROM conversation_turns").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM conversation_turn_refs").fetchone()[0] == 0


def test_identifiers_are_validated_and_nothing_is_echoed(client):
    bad = client.post("/api/ask", json={"question": "Q", "provider": "local", "conversation_id": "../x", "turn_id": "t"})
    assert bad.status_code == 422 and "../x" not in bad.text
    assert client.patch("/api/conversations/c1", json={"title": "T", "extra": 1}).status_code == 422


def test_backups_never_carry_conversations_and_a_trusted_restore_clears_them(client):
    note(client, "Lantern stores readings in SQLite.")
    ask_local(client, f"Where does Lantern store readings? {SECRET}", turn="t1")
    vault = client.app.state.vault
    backup = vault.export()
    assert SECRET not in json.dumps(backup)
    assert vault.restore_trusted(backup)["conversations_cleared"] == 1
    assert client.get("/api/conversations").json() == {"conversations": []}


def test_schema_5_vault_migrates_additively_to_7(tmp_path):
    path = tmp_path / "v5.db"
    vault = store.Vault(str(path))
    rec = vault.add("Lantern stores readings in SQLite.")
    with sqlite3.connect(path) as db:                                      # reconstruct a schema 5 vault
        for name in ("conversations_forget_record", "conversations_forget_claim"):
            db.execute(f"DROP TRIGGER {name}")
        for name in ("conversation_turn_web", "conversation_turn_files", "conversation_turn_refs", "conversation_turns", "conversations"):
            db.execute(f"DROP TABLE {name}")
        db.execute("PRAGMA user_version = 5")
    before = sqlite3.connect(path).execute("SELECT name, sql FROM sqlite_master WHERE tbl_name NOT LIKE 'conversation%' AND name NOT LIKE 'conversation%' ORDER BY name").fetchall()
    store.Vault(str(path))
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        after = db.execute("SELECT name, sql FROM sqlite_master WHERE tbl_name NOT LIKE 'conversation%' AND name NOT LIKE 'conversation%' ORDER BY name").fetchall()
    assert after == before                                                 # nothing that existed changed
    assert store.Vault(str(path)).get(rec["id"])["content"] == "Lantern stores readings in SQLite."
