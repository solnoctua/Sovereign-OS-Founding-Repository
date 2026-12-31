"""Issue #15: malformed stored TEXT must never enter an error or a server log.

All vaults are disposable synthetic fixtures; no provider call is permitted.
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
import traceback
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi.testclient import TestClient
import pytest

from sovereign import context, providers, store
from sovereign.app import create_app

CANARY = "SYNTHETIC_UNREADABLE_CANARY_15"
BAD = (CANARY + "-").encode() + b"\xff"
T = "2026-12-01T00:00:00Z"
PROJECT = Path(__file__).resolve().parents[2]


def insert_bad_record(path, column="content"):
    values = {"id": "bad", "content": "Synthetic record", "source": "synthetic",
              "sensitivity": "private", "status": "active", "created_at": T,
              "supersedes_id": None, "legacy": 0}
    values[column] = BAD
    slots = ["CAST(? AS TEXT)" if key == column else "?" for key in values]
    with sqlite3.connect(path) as db:
        db.execute(f"INSERT INTO records({','.join(values)}) VALUES({','.join(slots)})", tuple(values.values()))


def raw_snapshot(path):
    """Compare canonical values without decoding the malformed text under test."""
    with sqlite3.connect(path) as db:
        db.text_factory = bytes
        return {table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                for table in ("records", "tombstones", "claims", "claim_sources", "claim_events",
                              "claim_evidence_sets", "claim_tombstones")}


def assert_content_free(exc):
    assert CANARY not in str(exc)
    assert CANARY not in repr(exc)
    assert CANARY not in "".join(traceback.format_exception(exc))
    assert exc.__cause__ is None
    assert exc.__context__ is None


@pytest.fixture
def corrupt(tmp_path):
    vault = store.Vault(str(tmp_path / "synthetic.db"))
    insert_bad_record(vault.path)
    return vault


@pytest.mark.parametrize("operation", ["list", "forget_preview", "delete", "context"])
def test_direct_failure_is_content_free_and_changes_nothing(corrupt, operation):
    before = raw_snapshot(corrupt.path)
    actions = {"list": lambda: corrupt.search(""), "forget_preview": lambda: corrupt.forget_preview("bad"),
               "delete": lambda: corrupt.delete("bad"),
               "context": lambda: context.compile_context(corrupt, "Synthetic", "local", [])}
    with pytest.raises(store.VaultTextUnreadable) as caught:
        actions[operation]()
    assert str(caught.value) == store.UNREADABLE_TEXT
    assert_content_free(caught.value)
    assert raw_snapshot(corrupt.path) == before


@pytest.mark.parametrize("column", ["id", "content", "source", "created_at", "supersedes_id"])
def test_record_metadata_uses_same_strict_decoder(tmp_path, column):
    vault = store.Vault(str(tmp_path / "metadata.db"))
    insert_bad_record(vault.path, column)
    with pytest.raises(store.VaultTextUnreadable) as caught:
        vault.search("")
    assert_content_free(caught.value)
    with pytest.raises(store.VaultStateInvalid) as exported:
        vault.export()
    assert exported.value.findings == {"unreadable_rows": 1}
    assert CANARY not in "".join(traceback.format_exception(exported.value))


@pytest.mark.parametrize("field", ["claim_text", "event_note", "tombstone_time", "claim_tombstone_time"])
def test_other_canonical_text_is_content_free(tmp_path, field):
    vault = store.Vault(str(tmp_path / "other.db"))
    with sqlite3.connect(vault.path) as db:
        if field == "claim_text":
            db.execute("INSERT INTO claims(id,text,origin,status,created_at) "
                       "VALUES('c',CAST(? AS TEXT),'human','proposed',?)",
                       (BAD, T))
        elif field == "event_note":
            record = vault.add("Synthetic claim evidence")
            claim = vault.add_claim("Synthetic claim", [record["id"]])
            db.execute("INSERT INTO claim_events(claim_id,from_status,to_status,actor,note,at) "
                       "VALUES(?,'proposed','contested','human',CAST(? AS TEXT),?)", (claim["id"], BAD, T))
        else:
            table = "tombstones" if field == "tombstone_time" else "claim_tombstones"
            db.execute(f"INSERT INTO {table}(id,deleted_at) VALUES('gone',CAST(? AS TEXT))", (BAD,))
    before = raw_snapshot(vault.path)
    if field in ("claim_text", "event_note"):
        with pytest.raises(store.VaultTextUnreadable) as caught:
            vault.list_claims()
        assert_content_free(caught.value)
    with pytest.raises(store.VaultStateInvalid) as caught:
        vault.export()
    assert caught.value.findings == {"unreadable_rows": 1}
    assert CANARY not in "".join(traceback.format_exception(caught.value))
    assert raw_snapshot(vault.path) == before


@pytest.mark.parametrize("method,path,payload", [
    ("GET", "/api/memories", None),
    ("GET", "/api/memories/bad/forget-preview", None),
    ("DELETE", "/api/memories/bad", None),
    ("GET", "/api/provenance/record/bad", None),
    ("POST", "/api/context/compile", {"question": "Synthetic", "provider": "local"}),
    ("POST", "/api/ask", {"question": "Synthetic", "provider": "local"}),
])
def test_http_refusal_has_fixed_body_and_no_provider_call(corrupt, monkeypatch, caplog, method, path, payload):
    def denied(*args, **kwargs):
        pytest.fail("Unreadable vault must never reach a provider")
    monkeypatch.setattr(providers, "generate", denied)
    before = raw_snapshot(corrupt.path)
    with TestClient(create_app(corrupt.path)) as client:
        result = client.request(method, path, json=payload) if payload else client.request(method, path)
    assert result.status_code == 409
    assert result.json() == {"detail": store.UNREADABLE_TEXT}
    assert result.headers["cache-control"] == "no-store"
    assert CANARY not in caplog.text
    assert raw_snapshot(corrupt.path) == before


def test_failed_read_rolls_back_prior_write_in_same_transaction(corrupt):
    before = raw_snapshot(corrupt.path)
    with pytest.raises(store.VaultTextUnreadable):
        with corrupt.connection(write=True) as db:
            db.execute("INSERT INTO records(id,content,source,sensitivity,status,created_at) "
                       "VALUES('would-be-new','Synthetic','synthetic','private','active',?)", (T,))
            db.execute("SELECT content FROM records WHERE id='bad'").fetchone()
    assert raw_snapshot(corrupt.path) == before


@pytest.mark.parametrize("provider", ["openai", "anthropic", "kimi"])
@pytest.mark.parametrize("route", ["/api/context/compile", "/api/ask"])
def test_cloud_request_fails_before_payload_or_provider(corrupt, monkeypatch, provider, route):
    # No credential inspection or provider configuration is needed to exercise this boundary.
    monkeypatch.setattr(providers, "resolve_profile", lambda *args, **kwargs: {"synthetic": True})
    def denied(*args, **kwargs):
        pytest.fail("Unreadable vault must never build a cloud payload or call a provider")
    monkeypatch.setattr(providers, "payload", denied)
    monkeypatch.setattr(providers, "generate", denied)
    with TestClient(create_app(corrupt.path)) as client:
        response = client.post(route, json={"question": "Synthetic", "provider": provider})
    assert response.status_code == 409
    assert response.json() == {"detail": store.UNREADABLE_TEXT}


def test_unaffected_forget_and_valid_unicode_keep_existing_contract(corrupt):
    content = "Synthetic valid Unicode: café, Ελληνικά, 中文, 👩🏽‍💻, e\u0301"
    clean = corrupt.add(content)
    plan = corrupt.forget_preview(clean["id"])
    assert plan["records"][0]["content"] == content
    result = corrupt.delete(clean["id"], plan["impact_token"])
    assert result["records_forgotten"] == 1
    assert corrupt.forget_preview(clean["id"]) is None
    with sqlite3.connect(corrupt.path) as db:
        assert db.execute("SELECT count(*) FROM records WHERE id='bad'").fetchone()[0] == 1


def test_migration_refuses_without_exposing_text_or_changing_database(tmp_path):
    path = tmp_path / "schema4.db"
    fixture = PROJECT / "tests/fixtures/v4/v4_clean.sql"
    with sqlite3.connect(path) as db:
        db.executescript(fixture.read_text())
    insert_bad_record(path)
    before = path.read_bytes()
    with pytest.raises(store.VaultStateInvalid) as caught:
        store.Vault(str(path))
    assert caught.value.findings == {"unreadable_rows": 1}
    assert CANARY not in "".join(traceback.format_exception(caught.value))
    assert path.read_bytes() == before
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4


def test_real_server_stderr_and_http_are_content_free(corrupt, tmp_path):
    # Pass only a synthetic DB and source import path, never inherit provider credentials.
    env = {"PATH": os.defpath, "PYTHONPATH": str(PROJECT / "src"), "SOVEREIGN_DB_PATH": corrupt.path}
    os.chmod(corrupt.path, 0o600)                       # start-up refuses a vault others can read (ADR-0019)
    secret = secrets.token_urlsafe(32)
    serve = ("import sys, uvicorn; from sovereign.app import create_app; "
             "uvicorn.run(create_app(secret=sys.stdin.readline().strip()), fd=int(sys.argv[1]), access_log=False)")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with (tmp_path / "server.log").open("w+") as log:
            process = subprocess.Popen([sys.executable, "-c", serve, str(listener.fileno())],
                                       cwd=PROJECT, env=env, pass_fds=(listener.fileno(),),
                                       stdin=subprocess.PIPE, stdout=log, stderr=log)
            try:
                with process.stdin:
                    process.stdin.write(secret.encode())
                deadline = time.monotonic() + 10
                while True:
                    assert process.poll() is None, "Synthetic server exited before readiness"
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/", timeout=0.2) as response:
                            assert response.status == 200
                        break
                    except (URLError, TimeoutError):
                        if time.monotonic() >= deadline:
                            pytest.fail("Synthetic server readiness timed out")
                        time.sleep(0.02)
                for method, path in (("GET", "/api/memories"), ("GET", "/api/memories/bad/forget-preview"),
                                     ("DELETE", "/api/memories/bad")):
                    with pytest.raises(HTTPError) as caught:
                        urlopen(Request(f"http://127.0.0.1:{port}{path}", method=method,
                                        headers={"Authorization": f"Bearer {secret}"}), timeout=3)
                    assert caught.value.code == 409
                    assert json.loads(caught.value.read()) == {"detail": store.UNREADABLE_TEXT}
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            log.seek(0)
            output = log.read()
            assert CANARY not in output
            assert "Could not decode to UTF-8" not in output
            assert "Traceback" not in output
