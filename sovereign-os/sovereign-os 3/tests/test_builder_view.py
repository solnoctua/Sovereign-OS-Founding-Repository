"""Read-only Builder ledger view (VELA, founder decision 2026-12-04). Synthetic ledgers only."""
import json
import sqlite3

from fastapi.testclient import TestClient

from sovereign import builder_view
from sovereign.app import create_app
from sovereign_builder.ledger import Ledger


def contract(id, **changes):
    value = {"id": id, "objective": f"Synthetic task {id}", "repo": "/synthetic/repo", "baseline": "a" * 40,
             "write_scopes": [id + ".py"], "locks": [], "dependencies": [], "max_attempts": 3, "max_seconds": 300,
             "lease_seconds": 60, "acceptance": "Synthetic fixtures pass", "protected_paths": ["tests"],
             "skills": ["synthetic-task-v1"], "hold": None}
    value.update(changes)
    return value


def make_ledger(path):
    db = Ledger(path)
    db.intake([contract("A"), contract("B", dependencies=["A"]), contract("C", hold="choose a runtime")],
              "synthetic approval APPROVAL-TEXT")
    token = db.start("A", "synthetic:builder")
    db.workspace("A", token, "/synthetic/WORKSPACE-PATH")
    db.close()
    return token


def snapshot(path):
    # SQLite's own WAL index files may appear beside a WAL-mode ledger when it is read; the Builder creates the same
    # files itself. Anything else, or any change to the database bytes, fails.
    sidecars = {path.name + "-wal", path.name + "-shm"}
    return path.read_bytes(), sorted(p.name for p in path.parent.iterdir() if p.name not in sidecars)


def test_unconfigured_view_says_so_and_creates_nothing(tmp_path):
    assert builder_view.read(None, "")["configured"] is False
    missing = tmp_path / "builder" / "ledger.sqlite3"
    out = builder_view.read(None, str(missing))
    assert out == {"configured": True, "available": False, "read_only": True,
                   "reason": "No Builder ledger exists yet at the configured location."}
    assert not missing.parent.exists()                       # no directory and no database were created
    assert builder_view.read(None, "relative/ledger.sqlite3")["available"] is False


def test_a_ledger_is_shown_without_tokens_paths_or_event_bodies(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    token = make_ledger(path)
    before = snapshot(path)
    out = builder_view.read(None, str(path))
    assert out["available"] and out["read_only"] and out["merge_authorized"] is False
    text = json.dumps(out)
    for secret in (token, "WORKSPACE-PATH", "/synthetic/repo", "APPROVAL-TEXT", "Synthetic fixtures pass"):
        assert secret not in text                            # lease capability, paths, event bodies, acceptance
    tasks = {t["id"]: t for t in out["tasks"]}
    assert tasks["A"]["phase"] == "RUNNING" and tasks["A"]["attempts"] == 1 and tasks["A"]["max_attempts"] == 3
    assert tasks["B"]["waiting_on"] == ["A"] and tasks["C"]["hold"] == "choose a runtime"
    assert {"token", "expires", "workspace", "repo", "contract"}.isdisjoint(tasks["A"])
    assert [e["kind"] for e in out["events"]][:2] == ["workspace", "worker_admitted"]   # newest first
    assert all(set(e) == {"seq", "at", "task", "kind"} for e in out["events"]) and out["event_count"] == 5
    assert snapshot(path) == before                          # read-only: the database bytes are unchanged
    wal = path.with_name(path.name + "-wal")
    assert not wal.exists() or wal.stat().st_size == 0       # nothing was written through the log either


def test_other_databases_and_the_vault_are_refused_untouched(tmp_path):
    other = tmp_path / "other.sqlite3"
    with sqlite3.connect(other) as db:
        db.execute("CREATE TABLE notes (text TEXT)")
        db.execute("INSERT INTO notes VALUES ('PRIVATE NOTE')")
    before = snapshot(other)
    out = builder_view.read(None, str(other))
    assert out["available"] is False and "not a Builder ledger" in out["reason"] and "PRIVATE" not in json.dumps(out)
    assert snapshot(other) == before
    ledger = tmp_path / "ledger.sqlite3"
    make_ledger(ledger)
    assert "personal vault" in builder_view.read(str(ledger), str(ledger))["reason"]   # even a valid ledger
    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_bytes(b"not a database")
    assert builder_view.read(None, str(garbage))["available"] is False


def test_endpoint_reads_only_server_configuration(tmp_path, monkeypatch):
    path = tmp_path / "ledger.sqlite3"
    make_ledger(path)
    monkeypatch.setenv(builder_view.ENV, str(path))
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    body = client.get("/api/builder").json()
    assert body["available"] and len(body["tasks"]) == 3
    assert client.get("/api/builder", params={"path": str(tmp_path / "vault.db")}).json() == body   # no client path
    for method in ("post", "put", "delete"):
        assert getattr(client, method)("/api/builder").status_code >= 400                           # nothing acts


def test_a_ledger_in_a_folder_with_spaces_is_read(tmp_path):
    # The launcher's real path is ~/Library/Application Support/VELA Candidate/builder/ledger.sqlite3.
    path = tmp_path / "Application Support" / "VELA Candidate" / "builder" / "ledger.sqlite3"
    make_ledger(path)
    out = builder_view.read(None, str(path))
    assert out["available"] and [t["id"] for t in out["tasks"]] == ["A", "B", "C"]
