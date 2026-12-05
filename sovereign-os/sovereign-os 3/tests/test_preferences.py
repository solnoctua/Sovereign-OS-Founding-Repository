"""VELA appearance preference (founder decision 2026-12-04): kept by the server beside the vault, never in the browser."""
import json
import stat

from fastapi.testclient import TestClient

from sovereign.app import create_app


def test_theme_is_validated_kept_owner_only_and_published(tmp_path):
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    assert client.get("/api/status").json()["preferences"] == {"theme": "system"}
    assert client.put("/api/preferences", json={"theme": "dark"}).json() == {"theme": "dark"}
    stored = tmp_path / "ui-preferences.json"
    assert json.loads(stored.read_text()) == {"theme": "dark"}
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600
    assert client.get("/api/status").json()["preferences"] == {"theme": "dark"}
    for bad in ({"theme": "sepia"}, {"theme": "dark", "note": "anything else"}, {}):
        assert client.put("/api/preferences", json=bad).status_code == 422      # nothing else can be stored this way
    assert json.loads(stored.read_text()) == {"theme": "dark"}
    denied = client.put("/api/preferences", json={"theme": "light"}, headers={"Origin": "http://evil.example"})
    assert denied.status_code == 403 and json.loads(stored.read_text()) == {"theme": "dark"}
    stored.write_text("not json")                                                # a damaged file falls back safely
    assert client.get("/api/status").json()["preferences"] == {"theme": "system"}
