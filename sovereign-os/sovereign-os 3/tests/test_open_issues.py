"""The small open issues closed together: #14 claim history size, #16 restore time, #17 oversized times, #23 dot ids.
Synthetic data only."""

from fastapi.testclient import TestClient
import pytest

from sovereign import store
from sovereign.app import create_app

T = "2026-01-01T00:00:00+00:00"
IDS = [".", "..", "...", "a/b", "a%2Fb", "%", "%2e%2e", "?", "#", "x?id=y&hops=2", " ", "ñ/雪", "correct", "forget-preview"]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "v.db")), base_url="http://127.0.0.1")


def record(ident, **extra):
    return {"id": ident, "content": f"Note {ident}", "source": "import", "sensitivity": "private", "status": "active",
            "created_at": T, "supersedes_id": None, **extra}


def backup(records):
    return {"schema": store.MEMORY_EXPORT_SCHEMA, "exported_at": T, "records": records, "tombstones": [], "claims": [],
            "claim_tombstones": []}


# --- 14 ---------------------------------------------------------------------------------------------------------

def test_listed_claims_carry_a_bounded_history_and_every_backup_the_whole_one(client):
    vault = client.app.state.vault
    note = vault.add("Evidence", "private")
    short = client.post("/api/claims", json={"text": "Short", "source_ids": [note["id"]]}).json()
    long = client.post("/api/claims", json={"text": "Long", "source_ids": [note["id"]]}).json()
    for n in range(store.HISTORY_SHOWN + 10):
        vault.transition_claim(long["id"], "approved" if n % 2 == 0 else "contested", note=f"decision {n}")
    listed = {c["id"]: c for c in client.get("/api/claims").json()["claims"]}
    assert listed[short["id"]]["history_complete"] and len(listed[short["id"]]["history"]) == 1
    assert not listed[long["id"]]["history_complete"] and len(listed[long["id"]]["history"]) == store.HISTORY_SHOWN
    assert listed[long["id"]]["history"][-1]["note"] == f"decision {store.HISTORY_SHOWN + 9}"
    exported = next(c for c in client.get("/api/export").json()["claims"] if c["id"] == long["id"])
    assert len(exported["history"]) == store.HISTORY_SHOWN + 11 and "history_complete" not in exported


# --- 16 ---------------------------------------------------------------------------------------------------------

def test_restoring_many_legacy_records_of_one_predecessor_is_not_quadratic(tmp_path):
    def rows(count):
        return backup([record("root", legacy=1)] + [record(f"r{n}", legacy=1, supersedes_id="root") for n in range(count)])
    steps = []
    for count in (500, 2_000):
        vault, seen = store.Vault(str(tmp_path / f"{count}.db")), [0]
        opened = vault.connection
        def counted(write=False, opened=opened, seen=seen):
            manager = opened(write)
            class Counting:
                def __enter__(self):
                    db = manager.__enter__()
                    db.set_progress_handler(lambda: seen.__setitem__(0, seen[0] + 1), 100)
                    return db
                def __exit__(self, *error):
                    return manager.__exit__(*error)
            return Counting()
        vault.connection = counted
        assert vault.restore_trusted(rows(count))["imported"] == count + 1
        steps.append(seen[0])
    assert steps[1] < 6 * steps[0]            # four times the rows; quadratic would be sixteen times the work


def test_a_legacy_record_still_never_joins_a_lineage_that_was_here_before(tmp_path):
    vault = store.Vault(str(tmp_path / "v.db"))
    vault.restore_trusted(backup([record("root", status="superseded"), record("current", supersedes_id="root")]))
    report = vault.restore_trusted(backup([record(f"r{n}", legacy=1, supersedes_id="root") for n in range(3)]))
    assert (report["imported"], report["records_skipped"]) == (0, 3)


# --- 17 ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("place", ["record", "tombstone", "claim", "decision"])
def test_an_ordinary_import_refuses_an_oversized_time_and_stores_nothing(client, place):
    long, body = "2" * (store.MAX_TIME + 1), backup([record("r")])
    if place == "record":
        body["records"][0]["created_at"] = long
    elif place == "tombstone":
        body["tombstones"] = [{"id": "t", "deleted_at": long}]
    else:
        body["claims"] = [{"id": "c", "text": "t", "origin": "human", "status": "proposed", "created_at": long if place == "claim" else T,
                           "supersedes_id": None, "source_ids": ["r"],
                           "history": [{"from_status": None, "to_status": "proposed", "actor": "human", "note": None, "at": long}]}]
    refused = client.post("/api/import", json=body)
    assert refused.status_code == 422 and long not in refused.text
    assert client.get("/api/memories").json()["records"] == []


def test_a_vault_that_already_holds_an_oversized_time_still_has_a_usable_backup(client, tmp_path):
    client.app.state.vault.restore_trusted(backup([record("r", created_at=T + "0" * 1_000)]))
    exported = client.get("/api/export").json()
    assert store.Vault(str(tmp_path / "other.db")).restore_trusted(exported)["imported"] == 1


# --- 23 ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("ident", IDS)
def test_every_record_id_can_be_opened_corrected_and_forgotten_through_the_query(client, ident):
    assert client.post("/api/import", json=backup([record(ident), record("other")])).json()["imported"] == 2
    graph = client.get("/api/provenance/record", params={"id": ident, "hops": 2})
    assert graph.status_code == 200 and graph.json()["nodes"][0]["id"] == ident
    assert client.get("/api/provenance/claim", params={"id": ident}).status_code == 404
    fixed = client.post("/api/memories/correct", params={"id": ident}, json={"content": "Corrected"})
    assert fixed.status_code == 200 and fixed.json()["supersedes_id"] == ident
    plan = client.get("/api/memories/forget-preview", params={"id": ident}).json()
    assert plan["record_id"] == ident
    done = client.delete("/api/memories", params={"id": ident, "expected_impact": plan["impact_token"]})
    assert done.status_code == 200 and client.get("/api/provenance/record", params={"id": ident}).status_code == 404
    assert client.get("/api/provenance/record", params={"id": "other"}).status_code == 200


def test_the_query_routes_need_an_id(client):
    for method, path in (("GET", "/api/provenance/record"), ("GET", "/api/memories/forget-preview"), ("DELETE", "/api/memories")):
        assert client.request(method, path).status_code == 422
