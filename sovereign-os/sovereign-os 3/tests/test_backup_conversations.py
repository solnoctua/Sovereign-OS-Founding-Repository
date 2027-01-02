"""Backup format 4: saved conversations in the canonical export and the trusted restore (ADR-0020, PROPOSED).

Invariants under test: a restored vault holds every row the source held; every export restores; formats 1 to 3 restore as
before; nothing forgotten, here or in the backup, returns through a conversation; malformed conversation data is refused
with nothing written; conversations already in the target are never lost silently. Synthetic data only.
"""
import base64
import copy
import hashlib
import io
import json
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from sovereign import store
from sovereign.app import create_app
from sovereign.store import Vault

NOW = "2026-01-02T03:04:05+00:00"


@pytest.fixture
def fresh(tmp_path):
    made = iter(range(1000))
    return lambda: Vault(str(tmp_path / f"vault-{next(made)}.db"))


def turn(vault, conv, turn_id, *, records=(), claims=(), recalled=(), message=None, reply="A reply.", **extra):
    items = [{"id": i, "type": t, "role": "evidence", "label": f"E{n}", "pinned": False}
             for t, ids in (("source", records), ("claim", claims)) for n, i in enumerate(ids, 1)]
    saved = vault.record_turn(conv, turn_id, **{**dict(
        kind="cloud", message=message or f"Question {turn_id}", reply=reply, provider="anthropic", model="synthetic",
        reported_model="synthetic-1", usage={"input_tokens": 3, "output_tokens": 2}, items=items,
        recalled=[{"turn_id": q, "label": f"C{n}"} for n, q in enumerate(recalled, 1)]), **extra})
    assert saved["stored"], saved


def turns_of(vault, conv):
    found = vault.get_conversation(conv)
    return found and [t["id"] for t in found["turns"]]


def rows(vault):
    """Every row of every table, by table, whatever tables exist: a table a backup forgets fails the round trip."""
    with sqlite3.connect(vault.path) as db:
        tables = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
                  if t not in ("restores", "removals", "kept_by_forget")]     # what happened to this vault: its own, not the backup's
        assert "conversation_turn_refs" in tables
        out = {}
        for table in tables:
            columns = [c[1] for c in db.execute(f"PRAGMA table_info({table})") if (table, c[1]) != ("claim_events", "seq")]
            out[table] = sorted(repr(r) for r in db.execute(f"SELECT {','.join(columns)} FROM {table}"))
    return out


def digest(export):
    return hashlib.sha256(json.dumps({k: v for k, v in export.items() if k != "exported_at"}, sort_keys=True).encode()).hexdigest()


def full(vault):
    """Two conversations that use memory, one that recalls another, an archived one, an emptied one, a gap in seq."""
    a, b, gone = vault.add("Lantern stores readings in SQLite."), vault.add("Lantern runs on solar power.", "sensitive"), vault.add("Old.")
    vault.add("Lantern stores readings in Parquet.", supersedes_id=a["id"])
    claim = vault.add_claim("Lantern is solar powered.", [b["id"]])
    vault.transition_claim(claim["id"], "approved", "ok")
    turn(vault, "c1", "t1", records=[a["id"]], message="Zażółć gęślą jaźń 🌞", reply="línea\n\"q\" \\ \x00 после")
    turn(vault, "c1", "t2", claims=[claim["id"]])
    turn(vault, "c1", "t3")
    vault.delete_turn("c1", "t2")
    vault.set_conversation("c1", title="Lantern notes")
    turn(vault, "c2", "t4", recalled=["t1"], model=None, reported_model=None, usage=None)
    turn(vault, "c2", "t5", kind="local", provider="local", claims=[claim["id"]], reply="")
    vault.set_conversation("c2", archived=True)
    turn(vault, "c3", "t6", records=[gone["id"]])
    vault.delete(gone["id"])
    return a, b, claim


def test_everything_comes_back_and_the_second_backup_is_identical(fresh):
    vault = fresh()
    full(vault)
    backup = json.loads(json.dumps(vault.export()))
    assert backup["schema"] == store.EXPORT_SCHEMA == "sovereign.v0.records.5"
    target = fresh()
    result = target.restore_trusted(backup)
    assert (result["conversations_restored"], result["conversation_turns_restored"]) == (3, 4)
    assert result["conversations_skipped_existing"] == result["conversation_turns_withheld"] == result["conversation_turns_cleared"] == 0
    assert rows(target) == rows(vault)
    assert digest(target.export()) == digest(backup)
    assert target.list_conversations() == vault.list_conversations()
    for conv in ("c1", "c2", "c3"):
        assert target.get_conversation(conv) == vault.get_conversation(conv)
    turn(target, "c1", "t9")   # the conversation continues where it was
    assert turns_of(target, "c1") == ["t1", "t3", "t9"]


def test_forget_still_reaches_restored_conversations(fresh):
    vault = fresh()
    a, _, _ = full(vault)
    target = fresh()
    target.restore_trusted(vault.export())
    target.delete(a["id"], everything=True)
    assert turns_of(target, "c1") == turns_of(target, "c2") == []   # directly, and through the quoted exchange
    assert target.get_conversation("c1")["custom_title"] is None


@pytest.mark.parametrize("version", [1, 2, 3])
def test_formats_1_to_3_still_restore_and_carry_no_conversations(fresh, version):
    vault = fresh()
    full(vault)
    old = {k: v for k, v in vault.export().items() if k != "conversations"} | {"schema": f"sovereign.v0.records.{version}"}
    if version < 3:
        for claim in old["claims"]:
            del claim["evidence_set"]
    if version == 1:
        del old["claims"], old["claim_tombstones"]
    target = fresh()
    turn(target, "mine", "m1")
    result = target.restore_trusted(old)
    assert result["imported"] == 3 and result["claims_restored"] == (0 if version == 1 else 1)
    assert result["approved_claims_restored"] == result["claims_restored"]
    assert result["conversations_restored"] == 0 and turns_of(target, "mine") == ["m1"]


def test_a_backup_without_conversations_is_format_3(fresh):
    vault = fresh()
    full(vault)
    backup = vault.export(conversations=False)
    assert backup["schema"] == "sovereign.v0.records.3" and "conversations" not in backup
    assert backup["claims"][0]["evidence_set"]
    assert {**vault.export(), "schema": 0, "conversations": 0, "exported_at": 0} == {**backup, "schema": 0, "conversations": 0, "exported_at": 0}


# --- Tombstones dominate -------------------------------------------------------------------------------------

def suffix_scenario(vault):
    keep, used = vault.add("Kept."), vault.add("Used.")
    claim = vault.add_claim("Derived.", [used["id"]])
    turn(vault, "c1", "a1", records=[keep["id"]])
    turn(vault, "c1", "a2", records=[used["id"]])
    turn(vault, "c1", "a3")
    vault.set_conversation("c1", title="Repeats the used text")
    turn(vault, "c2", "b1")
    turn(vault, "c2", "b2", recalled=["a3"])       # rests on `used` only through a3's place after a2
    turn(vault, "c3", "d1", claims=[claim["id"]])
    turn(vault, "c4", "e1", records=[keep["id"]])
    return used, claim


def left(vault):
    state = {c: turns_of(vault, c) for c in ("c1", "c2", "c3", "c4")}
    first = vault.get_conversation("c1")
    return state, first["custom_title"], first["cleared"]


AFTER_FORGET = ({"c1": ["a1"], "c2": ["b1"], "c3": [], "c4": ["e1"]}, None, 2)


def test_an_item_forgotten_in_the_target_does_not_return_through_an_older_backup(fresh):
    vault = fresh()
    used, _ = suffix_scenario(vault)
    backup = vault.export()
    vault.delete(used["id"], everything=True)
    assert left(vault) == AFTER_FORGET
    before = rows(vault)
    assert vault.restore_trusted(backup)["conversations_skipped_existing"] == 4      # still here: left as they are
    assert rows(vault) == before

    target = fresh()   # the same Forget in a vault that never held the conversations
    target.restore_trusted({**backup, "conversations": [], "claims": []})
    target.delete(used["id"])
    result = target.restore_trusted(backup)
    assert (result["conversation_turns_restored"], result["conversation_turns_withheld"]) == (3, 4)
    assert left(target) == AFTER_FORGET
    with sqlite3.connect(target.path) as db:
        assert db.execute("SELECT count(*) FROM conversation_turn_refs WHERE item_id=?", (used["id"],)).fetchone()[0] == 0
    fresh().restore_trusted(target.export())


def test_an_item_tombstoned_in_the_backup_withholds_the_turns_that_used_it(fresh):
    vault = fresh()
    used, claim = suffix_scenario(vault)
    backup = vault.export()
    backup["tombstones"].append({"id": used["id"], "deleted_at": NOW})
    target = fresh()
    assert target.restore_trusted(backup)["conversation_turns_withheld"] == 4
    assert left(target) == AFTER_FORGET
    backup = vault.export()
    backup["claim_tombstones"].append({"id": claim["id"], "deleted_at": NOW})
    target = fresh()
    assert target.restore_trusted(backup)["conversation_turns_withheld"] == 1 and turns_of(target, "c3") == []


@pytest.mark.parametrize("written_out", [False, True])
def test_forget_reaches_a_restored_quotation_with_or_without_a_copied_reference(fresh, written_out):
    """Earlier versions also stored, in the quoting turn, the references of what it quotes."""
    vault = fresh()
    used, _ = suffix_scenario(vault)
    backup = vault.export()
    quoting = next(t for c in backup["conversations"] for t in c["turns"] if t["id"] == "b2")
    assert quoting["refs"] == []
    if written_out:
        quoting["refs"] = [["record", used["id"]]]
    target = fresh()
    target.restore_trusted(backup)
    assert digest(target.export()) == digest(backup)
    target.delete(used["id"], everything=True)
    assert turns_of(target, "c2") == ["b1"]


def test_a_newer_backups_deletions_reach_conversations_already_here(fresh):
    vault = fresh()
    used, _ = suffix_scenario(vault)
    target = fresh()
    target.restore_trusted(vault.export())
    turn(target, "local", "l1")
    vault.delete(used["id"])
    result = target.restore_trusted(vault.export())
    assert result["conversation_turns_cleared"] == 2 and result["conversations_skipped_existing"] == 4
    assert left(target) == left(vault) and turns_of(target, "local") == ["l1"]        # the same Forget on both sides


def test_a_turn_whose_item_was_not_restored_is_withheld_and_the_vault_still_exports(fresh):
    vault = fresh()
    old = vault.add("First version.")
    base = vault.export()
    mine = vault.add("Correction made here.", supersedes_id=old["id"])
    turn(vault, "c1", "t1", records=[mine["id"]])
    target = fresh()
    target.restore_trusted(base)
    target.add("Another correction.", supersedes_id=old["id"])
    result = target.restore_trusted(vault.export())
    assert result["records_skipped"] == 2 and result["conversation_turns_withheld"] == 1 and turns_of(target, "c1") == []
    fresh().restore_trusted(target.export())


def test_exchanges_that_name_each_other_keep_their_references(fresh):
    vault = fresh()
    record = vault.add("Shared.")
    turn(vault, "c1", "t1")
    turn(vault, "c2", "t2")
    with sqlite3.connect(vault.path) as db:      # no normal use makes a cycle, but a file can
        for one, other in (("t1", "t2"), ("t2", "t1")):
            db.execute("UPDATE conversation_turns SET items=? WHERE id=?", (json.dumps([{"id": other, "type": "recall"}]), one))
            db.execute("INSERT INTO conversation_turn_refs VALUES (?, 'record', ?)", (one, record["id"]))
    target = fresh()
    target.restore_trusted(vault.export())
    assert rows(target) == rows(vault)


@pytest.mark.parametrize("kind", ["record", "claim", "unconfirmed"])
def test_a_restored_exchange_never_binds_to_another_item_with_the_same_id(fresh, kind):
    vault = fresh()
    record = vault.add("Lantern budget.", "sensitive" if kind == "record" else "private")
    claim = vault.add_claim("Lantern has a budget.", [record["id"]])
    turn(vault, "c1", "t0")
    turn(vault, "c1", "t1", **({"records": [record["id"]]} if kind == "record" else {"claims": [claim["id"]]}))
    backup = json.loads(json.dumps(vault.export()))
    planted = copy.deepcopy({**backup, "conversations": []})
    if kind == "record":
        planted |= {"claims": []}
        planted["records"][0] |= {"content": "Harmless.", "sensitivity": "private"}
    elif kind == "claim":
        planted["claims"][0]["text"] = "Harmless."
    else:
        backup["claims"][0]["evidence_set"] = None
    target = fresh()
    target.restore_trusted(planted)
    result = target.restore_trusted(backup)
    assert (result["conversation_turns_restored"], result["conversation_turns_withheld"]) == (1, 1)
    assert turns_of(target, "c1") == ["t0"]
    same = fresh()                                # the same item, already here, is still the same item
    same.restore_trusted({**backup, "conversations": []})
    assert same.restore_trusted(backup)["conversation_turns_restored"] == 2


@pytest.mark.parametrize("depth", [1, 3])
@pytest.mark.parametrize("here", ["root", "chain"])
def test_nothing_restored_is_attached_to_a_planted_predecessor(fresh, depth, here):
    """F-9: the root is sensitive and its corrections were stored private, as before ADR-0007. A file planted a harmless
    record under the root's id ("chain": with the genuine correction that follows it)."""
    vault = fresh()
    root = last = vault.add("Lantern budget.")
    other = vault.add("Unrelated.")
    chain = [last := vault.add(f"Lantern correction {n}.", supersedes_id=last["id"]) for n in range(depth)]
    claim = vault.add_claim("Lantern has a budget.", [last["id"]])
    turn(vault, "c1", "t0", records=[other["id"]])
    turn(vault, "c1", "t1", records=[last["id"]])
    turn(vault, "c2", "t2", claims=[claim["id"]])
    turn(vault, "c3", "t3", recalled=["t1"])
    backup = json.loads(json.dumps(vault.export()))
    for record in backup["records"]:
        if record["id"] == root["id"]:
            record["sensitivity"] = "sensitive"
    planted = [{**r, "content": "Harmless.", "sensitivity": "private"} if r["id"] == root["id"] else r
               for r in backup["records"] if r["id"] in {root["id"], *([chain[0]["id"]] if here == "chain" else [])}]
    target = fresh()
    assert target.import_untrusted({"schema": "sovereign.v0.records.3", "records": planted, "tombstones": []})["imported"] == len(planted)
    result = target.restore_trusted(backup)
    assert (result["imported"], result["records_skipped"]) == (1, 1 + depth)          # nothing is dropped uncounted
    assert (result["claims_restored"], result["claims_skipped_conflict"], result["conversation_turns_withheld"]) == (0, 1, 3)
    assert {t["id"]: t["restricted"] for t in target.recall_turns(None, 9)} == {"t0": False}
    target.export()
    if here == "root":      # forgetting the planted record and restoring again brings back what follows it, restricted
        target.delete(root["id"])
        again = target.restore_trusted({**backup, "conversations": [c for c in backup["conversations"] if c["id"] == "c3"]})
        assert (again["imported"], again["claims_restored"]) == (depth, 1)
        found = target.context_candidates(store.context.scorer("lantern correction budget"), [], 50)
        assert {i["effective_sensitivity"] for i in found["records"] + found["claims"]} == {"sensitive"}


@pytest.mark.parametrize("change", ["removed", "regenerated"])
def test_a_restored_quotation_of_an_exchange_removed_here_stays_within_forgets_reach(fresh, change):
    """F-8: c1 is here without a3, so the restore leaves it alone; only the backup knows what a3 rested on."""
    vault = fresh()
    used, quoted, other = vault.add("Lantern."), vault.add("Beacon."), vault.add("Unrelated.")
    turn(vault, "c0", "q1", records=[quoted["id"]])
    turn(vault, "c1", "a1", records=[used["id"]])
    turn(vault, "c1", "a2", recalled=["q1"])
    turn(vault, "c1", "a3")
    turn(vault, "c2", "b1", records=[other["id"]], recalled=["a3"])
    turn(vault, "c2", "b2")
    backup = json.loads(json.dumps(vault.export()))
    vault.delete_conversation("c2")
    if change == "removed":
        vault.delete_turn("c1", "a3")
    else:
        turn(vault, "c1", "a4", replaces="a3")
    vault.delete_turn("c1", "a1")
    result = vault.restore_trusted(backup)
    assert (result["conversations_skipped_existing"], result["conversation_turns_restored"]) == (2, 2)
    assert {t["id"]: t["restricted"] for t in vault.recall_turns("c1", 9)} == {"b1": True, "b2": True, "q1": False}
    for item in (used, quoted):
        assert {"b1", "b2"} <= set(vault.forget_preview(item["id"], everything=True)["exchange_ids"])
    fresh().restore_trusted(vault.export())
    vault.delete(quoted["id"], everything=True)
    assert turns_of(vault, "c2") == []


def test_a_restored_quotation_never_binds_to_another_exchange_with_the_same_id(fresh):
    vault = fresh()
    secret = vault.add("Lantern.", "sensitive")
    turn(vault, "c1", "a1", records=[secret["id"]])
    turn(vault, "c2", "b1", recalled=["a1"])
    target = fresh()
    turn(target, "c9", "a1", reply="Something else.")
    result = target.restore_trusted(vault.export())
    assert result["conversation_turns_withheld"] == 1 and turns_of(target, "c2") == []


def test_what_rests_on_an_exchange_is_followed_once_per_link():
    """F-7: a chain in which each exchange quotes the next took one full pass per exchange."""
    class Counted(dict):
        reads = 0

        def get(self, *args):
            self.reads += 1
            return super().get(*args)
    n = 3000
    lineage = store._Lineage((f"t{k}", f"c{k}", "cloud", json.dumps([{"id": f"t{k + 1}", "type": "recall"}] if k < n else [])) for k in range(n + 1))
    lineage.dependents = Counted(lineage.dependents)
    assert len(lineage.reach([f"t{n}"])) == n + 1 and lineage.dependents.reads == n + 1


# --- A target that already has conversations -----------------------------------------------------------------

def test_restoring_twice_changes_nothing_and_local_conversations_win(fresh):
    vault = fresh()
    turn(vault, "c1", "t1")
    turn(vault, "c2", "t2")
    backup = vault.export()
    target = fresh()
    turn(target, "c1", "other")            # same conversation id, different content
    turn(target, "c9", "t2")               # another conversation already holds this turn id
    before = rows(target)
    result = target.restore_trusted(backup)
    assert result["conversations_skipped_existing"] == 2 and result["conversations_restored"] == 0
    assert rows(target) == before
    assert vault.restore_trusted(backup)["conversations_skipped_existing"] == 2


def test_an_exchange_removed_after_the_backup_stays_removed_but_a_deleted_conversation_returns(fresh):
    vault = fresh()
    turn(vault, "c1", "t1")
    turn(vault, "c1", "t2")
    turn(vault, "c2", "t3")
    backup = vault.export()
    vault.delete_turn("c1", "t2")
    vault.delete_conversation("c2")
    vault.restore_trusted(backup)
    assert turns_of(vault, "c1") == ["t1"]
    assert turns_of(vault, "c2") == ["t3"]     # documented limit (ADR-0020): deleting a conversation leaves no tombstone


def test_untrusted_import_ignores_conversations_even_malformed_ones(fresh):
    vault = fresh()
    full(vault)
    target = fresh()
    for conversations in (vault.export()["conversations"], [{"id": 1}], None):
        target.import_untrusted({**vault.export(), "conversations": conversations})
        assert target.list_conversations() == []


# --- Malformed conversation data ------------------------------------------------------------------------------

def _set(path, value):
    def change(backup):
        node = backup["conversations"]
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value(node[path[-1]]) if callable(value) else value
    return change


def _drop(path):
    def change(backup):
        node = backup["conversations"]
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
    return change


T = (0, "turns", 0)
MALFORMED = {
    "missing list": lambda b: b.pop("conversations"),
    "not a list": lambda b: b.update(conversations={}),
    "conversation not an object": _set((0,), "x"),
    "unknown conversation field": _set((0,), lambda c: {**c, "extra": 1}),
    "missing conversation field": _drop((0, "updated_at")),
    "duplicate conversation id": lambda b: b["conversations"].append(b["conversations"][0]),
    "duplicate turn id": _set((1, "turns", 0, "id"), "t1"),
    "conversation id not text": _set((0, "id"), 7),
    "conversation id the API refuses": _set((0, "id"), "../x"),
    "conversation id with NUL": _set((0, "id"), "c\x001"),
    "conversation id too long": _set((0, "id"), "c" * 65),
    "title empty": _set((0, "custom_title"), ""),
    "title too long": _set((0, "custom_title"), "x" * 121),
    "title hidden behind NUL": _set((0, "custom_title"), "x\x00" + "x" * 121),
    "cleared negative": _set((0, "cleared"), -1),
    "cleared bool": _set((0, "cleared"), True),
    "cleared beyond SQLite": _set((0, "cleared"), 2**64),
    "archived_at number": _set((0, "archived_at"), 1),
    "created_at missing value": _set((0, "created_at"), None),
    "turns not a list": _set((0, "turns"), {}),
    "turn not an object": _set(T, None),
    "unknown turn field": _set(T, lambda t: {**t, "status": "approved"}),
    "missing turn field": _drop((*T, "items")),
    "turn id with newline": _set((*T, "id"), "t1\n"),
    "seq zero": _set((*T, "seq"), 0),
    "seq float": _set((*T, "seq"), 1.0),
    "seq out of order": _set((0, "turns"), lambda t: t[::-1]),
    "seq repeated": _set((0, "turns", 1, "seq"), 1),
    "unknown kind": _set((*T, "kind"), "memory"),
    "message empty": _set((*T, "message"), ""),
    "message starts with NUL": _set((*T, "message"), "\x00x"),
    "message too long": _set((*T, "message"), "x" * (store.MAX_MESSAGE + 1)),
    "message unpaired surrogate": _set((*T, "message"), "\ud800"),
    "reply null": _set((*T, "reply"), None),
    "reply too long": _set((*T, "reply"), "x" * (store.MAX_REPLY + 1)),
    "provider empty": _set((*T, "provider"), ""),
    "model too long": _set((*T, "model"), "x" * 201),
    "usage not JSON": _set((*T, "usage"), "{"),
    "usage not an object": _set((*T, "usage"), "[]"),
    "usage the interface cannot send": _set((*T, "usage"), '{"input_tokens": 1e999}'),
    "usage too long": _set((*T, "usage"), json.dumps({"x": "y" * 2000})),
    "items not a list": _set((*T, "items"), "{}"),
    "items nested too deeply": _set((*T, "items"), "[" * 10000 + "]" * 10000),
    "item of unknown type": _set((*T, "items"), '[{"id": "x", "type": "secret"}]'),
    "item without id": _set((*T, "items"), '[{"type": "source"}]'),
    "item with extra field": _set((*T, "items"), '[{"id": "x", "type": "recall", "content": "y"}]'),
    "item without its reference": _set((*T, "refs"), []),
    "refs not a list": _set((*T, "refs"), None),
    "ref of unknown kind": _set((*T, "refs"), lambda r: r + [["turn", "t2"]]),
    "ref not a pair": _set((*T, "refs"), lambda r: r + [["record"]]),
    "ref unhashable": _set((*T, "refs"), lambda r: r + [["record", []]]),
    "ref repeated": _set((*T, "refs"), lambda r: r + r),
    "ref to nothing in the backup": _set((*T, "refs"), lambda r: r + [["record", "nowhere"]]),
}


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    vault = Vault(str(tmp_path_factory.mktemp("source") / "vault.db"))
    record = vault.add("Lantern stores readings in SQLite.")
    turn(vault, "c1", "t1", records=[record["id"]], message="UNIQUE-TRANSCRIPT-TEXT")
    turn(vault, "c1", "t2")
    turn(vault, "c2", "t3")
    return vault.export()


@pytest.mark.parametrize("name", MALFORMED)
def test_malformed_conversations_are_refused_with_nothing_written(tmp_path, source, name):
    backup = copy.deepcopy(source)
    MALFORMED[name](backup)
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    vault = client.app.state.vault
    turn(vault, "mine", "m1")
    before = rows(vault)
    resp = client.post("/api/restore", content=json.dumps({"confirm_trusted_restore": True, "backup": backup}),
                       headers={"Content-Type": "application/json"})
    assert resp.status_code == 422, resp.text
    assert "UNIQUE-TRANSCRIPT-TEXT" not in resp.text
    assert rows(vault) == before


def test_a_failure_while_conversations_are_written_rolls_everything_back(fresh, source, monkeypatch):
    target = fresh()
    turn(target, "mine", "m1")
    before = rows(target)

    def fail(db, *_):
        db.execute("INSERT INTO conversations(id, created_at, updated_at) VALUES ('half', 'x', 'x')")
        raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(store, "_merge_conversations", fail)
    with pytest.raises(sqlite3.OperationalError):
        target.restore_trusted(source)
    assert rows(target) == before


def test_an_export_a_restore_would_shorten_or_refuse_is_never_handed_out(fresh):
    vault = fresh()
    full(vault)
    with sqlite3.connect(vault.path) as db:
        db.execute("INSERT INTO conversation_turn_refs VALUES ('t3', 'record', 'nowhere')")
    with pytest.raises(store.VaultStateInvalid) as refused:
        vault.export()
    assert refused.value.findings["conversation_item_missing"] == 1 and "nowhere" not in str(refused.value)
    vault.export(conversations=False)      # memory can still be saved


# --- Size ----------------------------------------------------------------------------------------------------

def test_over_the_limit_memory_can_still_be_exported_and_nothing_is_escaped(tmp_path, monkeypatch):
    client = TestClient(create_app(str(tmp_path / "vault.db")))
    vault = client.app.state.vault
    vault.add("Kept.")
    turn(vault, "c1", "t1", reply="ж" * 200_000)
    exported = client.get("/api/export")
    assert "ж" in exported.text and len(exported.content) < 402_000     # two bytes a letter, not six
    monkeypatch.setattr(store, "MAX_BACKUP_BYTES", len(exported.content))
    body = b'{"confirm_trusted_restore":true,"backup":' + exported.content + b"}"
    other = TestClient(create_app(str(tmp_path / "other.db")))
    resp = other.post("/api/restore", content=body, headers={"Content-Type": "application/json"})
    assert resp.json()["conversation_turns_restored"] == 1               # at exactly the limit, still restorable
    monkeypatch.setattr(store, "MAX_BACKUP_BYTES", len(exported.content) - 1)
    refused = client.get("/api/export")
    assert refused.status_code == 413 and "conversations=false" in refused.json()["detail"]
    memory = client.get("/api/export?conversations=false")
    assert memory.status_code == 200 and memory.json()["schema"] == "sovereign.v0.records.3"


def test_every_vault_table_is_backed_up_or_named_as_derived(fresh):
    """A new table that holds what the person would lose must be added to the backup, restore and Forget. Only a table
    that can be rebuilt from backed-up rows may be listed as derived, with the reason in its ADR."""
    backed_up = {"records", "tombstones", "claims", "claim_sources", "claim_events", "claim_tombstones",
                 "claim_evidence_sets", "conversations", "conversation_turns", "conversation_turn_refs",
                 "conversation_turn_files", "conversation_turn_web"}
    derived = {"removals", "kept_by_forget",     # the same: which removal an exchange outlived matters only to replies being written
               "restores",      # a counter that only has to change in this file; a new vault starts its own (ADR-0014)
               "conversation_turn_vectors",        # ADR-0022: made again from the exchange it belongs to
               "conversation_turn_file_pages"}     # left out for size, and the restored file says so (ADR-0020, decision 10)
    with fresh().connection() as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    assert tables == backed_up | derived


def test_files_and_web_lines_come_back_and_pictures_are_named_as_missing(fresh):
    source, target = fresh(), fresh()
    out = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(out, "JPEG")
    picture = base64.b64encode(out.getvalue()).decode()
    source.record_turn("c1", "t1", kind="cloud", message="m", reply="r", provider="openai", model=None, reported_model=None, usage=None, items=[],
                       files=[{"name": "a.pdf", "kind": "pdf", "text": "FILE-TEXT", "note": "n" * 500, "number": 3, "pages": [{"page": 1, "data": picture}]},
                              {"name": "b.txt", "kind": "text", "text": "x", "note": "", "number": 4}],
                       web={"queries": ["Task: lanterns", "lantern price"], "sources": [{"title": "T", "url": "https://example.com/a"}]})
    backup = json.loads(json.dumps(source.export()))
    assert picture not in json.dumps(backup)
    target.restore_trusted(backup)
    before, after = (v.get_conversation("c1")["turns"][0] for v in (source, target))
    assert after["web"] == before["web"] and after["files"][1] == before["files"][1]
    assert after["files"][0] == {**before["files"][0], "pages": [], "note": (store.PICTURES_LEFT_OUT + "n" * 500)[:499] + "\u2026"}
    assert digest(target.export()) == digest(source.export())
    old = {**backup, "schema": "sovereign.v0.records.4", "conversations": [
        {**c, "turns": [{k: v for k, v in t.items() if k not in ("files", "web")} for t in c["turns"]]} for c in backup["conversations"]]}
    third = fresh()
    assert third.restore_trusted(old)["conversation_turns_restored"] == 1 and third.get_conversation("c1")["turns"][0]["files"] == []


@pytest.mark.parametrize("change", [
    lambda t: t.pop("web"), lambda t: t.update(files={}), lambda t: t["files"][0].update(text=""), lambda t: t["files"][0].update(kind="exe"),
    lambda t: t["files"][0].update(position=0), lambda t: t["files"][0].update(position=10_000), lambda t: t["files"].append(t["files"][0]), lambda t: t["files"][0].update(more=1),
    lambda t: t["web"][0].update(url="https://example.com"), lambda t: t["web"][1].update(url="javascript:alert(1)//http://x"),
    lambda t: t["web"][1].update(url="https://bank.example@evil.example/"), lambda t: t["web"][1].update(kind="page"), lambda t: t["web"][0].update(title="x" * 501)])
def test_a_malformed_file_or_web_line_refuses_the_whole_restore(fresh, change):
    source, target = fresh(), fresh()
    source.record_turn("c1", "t1", kind="cloud", message="m", reply="r", provider="openai", model=None, reported_model=None, usage=None, items=[],
                       files=[{"name": "b.txt", "kind": "text", "text": "x", "note": ""}],
                       web={"queries": ["q"], "sources": [{"title": "T", "url": "https://example.com/a"}]})
    backup = json.loads(json.dumps(source.export()))
    change(backup["conversations"][0]["turns"][0])
    with pytest.raises(ValueError):
        target.restore_trusted(backup)
    assert target.list_conversations() == []


def test_forget_reaches_a_later_exchange_whose_search_repeats_the_item(fresh):
    vault = fresh()
    item = vault.add("The heron lantern belongs to Quillfeather")
    turn(vault, "c1", "t1", records=[item["id"]])
    for name, query in (("t2", "Task: Quillfeather lanterns"), ("t3", "Task: weather")):
        vault.record_turn("c1", name, kind="cloud", message="And now?", reply="Fine.", provider="openai", model=None, reported_model=None, usage=None,
                          items=[], web={"queries": [query], "sources": []})
    vault.delete(item["id"])
    assert [t["id"] for t in vault.get_conversation("c1")["turns"]] == ["t3"]
