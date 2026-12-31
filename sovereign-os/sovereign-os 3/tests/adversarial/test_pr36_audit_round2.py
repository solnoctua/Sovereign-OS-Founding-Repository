"""The storage findings of the second independent audit of PR #36 (R1, R7-R10, F-04, F-08), as regressions.
Synthetic data only."""
import json
import os
import sqlite3
import subprocess
import sys
import time

from fastapi.testclient import TestClient
import pytest

from sovereign import context, providers, store
from sovereign.app import create_app
from sovereign.store import Vault

LIMIT = context.POLICY.max_lineage_depth


@pytest.fixture
def fresh(tmp_path):
    made = iter(range(100))
    return lambda: Vault(str(tmp_path / f"v{next(made)}.db"))


@pytest.fixture
def vault(fresh):
    return fresh()


def turn(vault, conv, turn_id, message="And then?", reply="Fine.", *, used=(), quotes=(), kind="cloud", revision=None):
    items = [{"id": i, "type": "source", "role": "evidence", "label": "E1", "pinned": False} for i in used]
    return vault.record_turn(conv, turn_id, kind=kind, message=message, reply=reply, provider="kimi", model="m",
                             reported_model=None, usage=None, items=items, revision=revision,
                             recalled=[{"turn_id": q, "label": "C1"} for q in quotes])


def held(vault, conv):
    found = vault.get_conversation(conv)
    return found and [t["id"] for t in found["turns"]]


def restricted(vault):
    with vault.connection() as db:
        return vault._restricted(db, LIMIT)


# --- R1: a restore never releases what the backup restricts -------------------------------------------------------

def test_r1_a_newer_backup_never_frees_a_restricted_quotation(fresh, monkeypatch):
    calls = []
    monkeypatch.setattr(providers, "available", lambda: [{"id": "kimi", "ready": True}])
    monkeypatch.setattr(providers, "generate", lambda p, m, **kw: calls.append(json.dumps(m)) or "Fine.")
    source, target = fresh(), fresh()
    note = source.add("violet credential", "sensitive")
    turn(source, "a", "lookup", "violet credential", "Local evidence only.", used=[note["id"]], kind="local")
    turn(source, "a", "t1", "quartz horizon", "The quartz horizon is wide.")
    target.restore_trusted(source.export())
    assert held(target, "a") == ["lookup", "t1"] and "t1" not in restricted(target)
    turn(source, "b", "t2", "quartz horizon synthesis", "quartz horizon CANDYMARK", quotes=["t1"])
    assert not restricted(source) & {"t1", "t2"}
    source.delete_turn("a", "lookup")
    assert {"t1", "t2"} <= restricted(source)
    result = target.restore_trusted(json.loads(json.dumps(source.export())))
    assert result["conversation_turns_withheld"] == 0 and held(target, "b") == ["t2"] and "t2" in restricted(target) and held(target, "a") == ["lookup", "t1"]
    client = TestClient(create_app(target.path))
    body = {"question": "quartz horizon", "provider": "kimi", "conversation": {"history": []}, "conversation_id": "new"}
    plan = client.post("/api/context/compile", json=body).json()
    asked = client.post("/api/ask", json={**body, "approve_cloud_disclosure": True, "context_token": plan["context_token"]})
    assert asked.status_code == 200 and calls and "CANDYMARK" not in calls[0]


def test_r1_a_quotation_keeps_every_reference_forget_needs(fresh):
    """The same exchange, by id and text, that used a record there and not here."""
    source, target = fresh(), fresh()
    note = source.add("Copper antenna plan.")
    turn(source, "a", "t1", "Which antenna?", "The usual one.", used=[note["id"]])
    turn(source, "b", "t2", "Again?", "As before.", quotes=["t1"])
    turn(target, "a", "t1", "Which antenna?", "The usual one.")
    result = target.restore_trusted(source.export())
    assert (held(target, "b"), result["conversation_turns_withheld"]) == (["t2"], 0) and not restricted(target)
    target.delete(note["id"], everything=True)
    assert held(target, "b") == [] and held(target, "a") == ["t1"]     # nothing here says t1 used it


def test_r1_a_lost_link_in_the_backup_restricts_the_quotation(fresh):
    source, target = fresh(), fresh()
    turn(source, "z", "t0")
    turn(source, "a", "t1", quotes=["t0"])
    turn(source, "b", "t2", "Again?", "As before.", quotes=["t1"])
    backup = source.export()
    backup["conversations"] = [c for c in backup["conversations"] if c["id"] != "z"]
    turn(target, "z", "t0")
    turn(target, "a", "t1", quotes=["t0"])
    target.restore_trusted(backup)
    assert held(target, "b") == ["t2"] and restricted(target) == {"t2"}


def test_r1_harmless_conversations_come_back(fresh):
    """Everything is private; only a local lookup was removed after the first backup."""
    source, target = fresh(), fresh()
    note = source.add("Copper antenna plan.")
    turn(source, "a", "l", "antenna", "Local evidence only.", used=[note["id"]], kind="local")
    turn(source, "a", "t1")
    target.restore_trusted(source.export())
    source.delete_turn("a", "l")
    turn(source, "b", "t2", quotes=["t1"])
    turn(source, "b", "t3")
    turn(source, "e", "t4", quotes=["t3"])
    assert target.restore_trusted(source.export())["conversation_turns_withheld"] == 0
    assert (held(target, "b"), held(target, "e")) == (["t2", "t3"], ["t4"]) and not restricted(target)
    target.delete(note["id"], everything=True)
    assert held(target, "b") == held(target, "e") == []


def test_r1_a_newer_backup_over_a_large_vault_stays_fast(fresh):
    source, target = fresh(), fresh()
    notes = [source.add(f"Synthetic note {n}")["id"] for n in range(50)]

    def fill(start, end):
        with source.connection(write=True) as db:
            for n in range(start, end):
                if n % 10 == 0:
                    db.execute("INSERT INTO conversations(id, created_at, updated_at) VALUES (?,?,?)", (f"c{n // 10}", "t", "t"))
                items = [{"id": notes[n % 50], "type": "source"}] + [{"id": f"t{n - back}", "type": "recall"} for back in (25, 50, 75) if n >= back]
                db.execute("INSERT INTO conversation_turns(id, conversation_id, seq, kind, message, reply, provider, items, created_at) "
                           "VALUES (?,?,?,'cloud','m','r','kimi',?,'t')", (f"t{n}", f"c{n // 10}", n % 10 + 1, json.dumps(items)))
                db.execute("INSERT INTO conversation_turn_refs VALUES (?,'record',?)", (f"t{n}", notes[n % 50]))

    fill(0, 6000)
    target.restore_trusted(source.export())
    fill(6000, 9000)
    backup, started = source.export(), time.monotonic()
    assert target.restore_trusted(backup)["conversation_turns_restored"] == 3000
    assert time.monotonic() - started < 10                         # it took about 20 s when every quotation was walked anew


def test_r1_an_exchange_resting_on_as_much_here_is_still_quoted(fresh):
    """No false alarm: an unrelated exchange deleted here handed its reference on, so nothing is lost behind the link."""
    source, target = fresh(), fresh()
    note = source.add("Copper antenna plan.")
    turn(source, "a", "t0", "Which antenna?", "The usual one.", used=[note["id"]])
    turn(source, "a", "t1", "And where?", "On the roof.")
    target.restore_trusted(source.export())
    target.delete_turn("a", "t0")
    turn(source, "b", "t2", "Again?", "As before.", quotes=["t1"])
    result = target.restore_trusted(source.export())
    assert held(target, "b") == ["t2"] and result["conversation_turns_withheld"] == 0
    target.delete(note["id"], everything=True)
    assert held(target, "a") == held(target, "b") == []


# --- R7: a literal repetition goes, however common its words are ---------------------------------------------------

@pytest.mark.parametrize("item,reply,goes", [
    ("445566", "445566", True), ("445566", "It is 445,566 now.", True), ("4455", "The code was 4455.", True),
    ("Door code 445566 for the north gate of the old warehouse", "Use 445566.", True),
    ("9:30", "9:30 10:15", True), ("12/5", "On 12/5/2026.", True), ("1.5", "Use v1.5.2.", True), ("1,234", "It is 1234.", True),
    ("#@!", "Password: #@!.", True), ("1.5", "It is 11.52.", False), ("the garden plan", "So the garden plan it is.", True), ("Room 12", "There were 12 of them.", False),
    ("445566", "Nothing of the kind.", False)])
def test_r7_a_common_literal_value_goes_with_the_item(vault, item, reply, goes):
    note = vault.add(item)
    for n in range(4):
        vault.add(f"{item} entry {n}")
        vault.add(f"12 garden plan {n}")
    turn(vault, "c", "x", "What is it?", "Noted.", used=[note["id"]])
    turn(vault, "c", "y", "Say it again?", reply)
    vault.delete(note["id"])
    assert held(vault, "c") == ([] if goes else ["y"])
    assert len(vault.export()["records"]) == 8                        # the unrelated records stay


def test_r7_a_borderline_match_is_reported_before_it_is_kept(vault):
    note = vault.add("The stable cobalt glacier violet garden planet zephyr quasar saffron yellow enamel sandy marble pebble stipple")
    turn(vault, "c", "x", "What is it?", "Noted.", used=[note["id"]])
    turn(vault, "c", "y", "One word?", "quasar")
    turn(vault, "c", "z", "Lunch?", "Beans.")
    plan = vault.forget_preview(note["id"])
    assert (plan["exchanges_forgotten"], plan["exchanges_kept"], plan["exchanges_kept_similar"]) == (1, 2, 1)
    assert vault.delete(note["id"], plan["impact_token"])["exchanges_kept_similar"] == 1


# --- R8: the confirmation covers titles and the choice made --------------------------------------------------------

@pytest.mark.parametrize("kind", ["record", "claim"])
def test_r8_a_title_that_would_go_is_shown_and_bound(vault, kind):
    note = vault.add("TANGERINE")
    item = note["id"]
    if kind == "claim":
        item = vault.add_claim("TANGERINE", [vault.add("Unrelated evidence.")["id"]])["id"]
        vault.record_turn("a", "x", kind="cloud", message="What?", reply="TANGERINE", provider="kimi", model="m", reported_model=None,
                          usage=None, items=[{"id": item, "type": "claim", "role": "approved_memory", "label": "M1", "pinned": False}])
    else:
        turn(vault, "a", "x", "What?", "TANGERINE", used=[item])
    turn(vault, "b", "y", "And lunch?", "Beans.", quotes=["x"])
    preview, delete = (vault.forget_preview, vault.delete) if kind == "record" else (vault.claim_forget_preview, vault.delete_claim)
    before = preview(item)
    assert (before["conversations_affected"], before["titles_cleared"]) == (1, 0)
    vault.set_conversation("b", title="TANGERINE")
    after = preview(item)
    assert (after["conversations_affected"], after["titles_cleared"], after["exchanges_forgotten"]) == (2, 1, 1)
    with pytest.raises(store.ForgetImpactChanged):
        delete(item, before["impact_token"])
    vault.set_conversation("b", title="TANGERINE two")            # another title that would go
    with pytest.raises(store.ForgetImpactChanged):
        delete(item, after["impact_token"])
    vault.set_conversation("a", title="Mine")                     # cleared because its exchange goes
    final = preview(item)
    assert final["titles_cleared"] == 2
    assert delete(item, final["impact_token"])
    assert vault.get_conversation("b")["custom_title"] is None and held(vault, "b") == ["y"]


def test_r8_a_token_is_for_one_of_the_two_choices(vault):
    note = vault.add("TANGERINE")
    turn(vault, "a", "x", "What?", "TANGERINE", used=[note["id"]])
    assert vault.forget_preview(note["id"])["exchange_ids"] == vault.forget_preview(note["id"], everything=True)["exchange_ids"]
    with pytest.raises(store.ForgetImpactChanged):
        vault.delete(note["id"], vault.forget_preview(note["id"])["impact_token"], everything=True)


# --- R9: a permanent restriction is not a use ----------------------------------------------------------------------

def test_r9_a_second_forget_keeps_an_unrelated_exchange_restricted(vault):
    secret, plain = vault.add("violet", "sensitive"), vault.add("Copper antenna")
    turn(vault, "c", "local", "violet?", "Local evidence only.", used=[secret["id"]], kind="local")
    turn(vault, "c", "used", "Antenna?", "violet", used=[plain["id"]])
    turn(vault, "c", "garden", "Garden", "Beans")
    vault.delete_turn("c", "local")
    vault.delete(secret["id"])
    assert held(vault, "c") == ["garden"] and "garden" in restricted(vault)
    plan = vault.forget_preview(plain["id"])
    assert (plan["exchanges_forgotten"], plan["exchanges_kept"]) == (0, 1)
    vault.delete(plain["id"])
    assert held(vault, "c") == ["garden"] and "garden" in restricted(vault)


def test_r9_an_exchange_whose_own_items_no_longer_fit_still_counts_as_a_use(vault):
    secret = vault.add("violet", "sensitive")
    used = [vault.add(f"Copper antenna {n}")["id"] for n in range(8)]
    turn(vault, "c", "local", "violet?", "Local evidence only.", used=[secret["id"]])
    turn(vault, "c", "used", "Antenna?", "Neutral.", used=used)
    turn(vault, "c", "after", "Garden", "Beans")
    with vault.connection(write=True) as db:                       # as full as the column allows
        items = json.loads(db.execute("SELECT items FROM conversation_turns WHERE id='used'").fetchone()[0])
        items[0]["label"] = "E" * (store.MAX_ITEMS - len(json.dumps(items)))
        db.execute("UPDATE conversation_turns SET items=? WHERE id='used'", (json.dumps(items),))
    vault.delete(secret["id"])
    assert held(vault, "c") == ["used", "after"] and {"used", "after"} <= restricted(vault)
    vault.delete(used[3])
    assert held(vault, "c") == ["after"] and "after" in restricted(vault)     # `used` had it in view, `after` did not


# --- R10: whatever a backup may hold, the next backup works ----------------------------------------------------------

@pytest.mark.parametrize("field", ["seq", "cleared"])
def test_r10_an_extreme_counter_never_breaks_the_next_backup(fresh, field):
    source, target = fresh(), fresh()
    note = source.add("Tangerine")
    turn(source, "c", "t1")
    turn(source, "c", "t2", "Fruit?", "Tangerine", used=[note["id"]])
    backup = source.export()
    conv = backup["conversations"][0]
    (conv["turns"][1] if field == "seq" else conv)[field] = 2**53 - 1
    target.restore_trusted(backup)
    assert held(target, "c") == ["t1", "t2"]
    turn(target, "c", "t3")
    assert held(target, "c") == ["t1", "t2", "t3"]
    target.delete(note["id"])                                      # `cleared` grows
    fresh().restore_trusted(json.loads(json.dumps(target.export())))


def test_r10_numbers_left_by_an_earlier_draft_are_repaired_when_the_vault_is_opened(vault):
    turn(vault, "c", "t1")
    turn(vault, "c", "t2")
    with sqlite3.connect(vault.path) as db:
        db.execute("UPDATE conversation_turns SET seq=? WHERE id='t2'", (2**53 - 1,))
        db.execute("UPDATE conversations SET cleared=?", (2**63 - 1,))
    vault = Vault(vault.path)
    assert turn(vault, "c", "t3") == {"stored": True, "seq": 3}
    assert held(vault, "c") == ["t1", "t2", "t3"]
    note = vault.add("Tangerine")
    turn(vault, "c", "t4", used=[note["id"]])
    vault.delete(note["id"])
    assert vault.export()["conversations"][0]["cleared"] == store.MAX_COUNTER + 1


# --- F-04 and F-08 ----------------------------------------------------------------------------------------------------

def test_f04_forgotten_history_is_refused_without_its_conversation_too(vault, monkeypatch):
    calls = []
    monkeypatch.setattr(providers, "available", lambda: [{"id": "kimi", "ready": True}])
    monkeypatch.setattr(providers, "generate", lambda p, m, **kw: calls.append(m) or "Fine.")
    client, note = TestClient(create_app(vault.path)), vault.add("HISTCANARY")
    turn(vault, "c", "t1", "What?", "HISTCANARY", used=[note["id"]])
    vault.delete(note["id"])
    history = [{"role": "user", "content": "What?"}, {"role": "assistant", "content": "HISTCANARY", "provider": "kimi"}]
    for named in ({}, {"conversation_id": "c"}, {"conversation_id": "other"}):
        body = {"question": "And?", "provider": "kimi", "conversation": {"history": history}, **named}
        plan = client.post("/api/context/compile", json=body).json()
        assert plan["disclosure"]["blocked"]["code"] == "unsaved_history", named
        asked = client.post("/api/ask", json={**body, "approve_cloud_disclosure": True, "context_token": plan["context_token"]})
        assert asked.status_code == 403 and not calls


def test_f08_a_restore_by_another_process_refuses_a_reply_in_flight(vault, tmp_path):
    turn(vault, "c", "t1")
    revision, unopened = vault.conversation_revision("c"), vault.conversation_revision("new")
    (tmp_path / "backup.json").write_text(json.dumps(vault.export()))
    script = ("import json, sys; from sovereign.store import Vault; "
              "Vault(sys.argv[1]).restore_trusted(json.load(open(sys.argv[2])))")
    subprocess.run([sys.executable, "-c", script, vault.path, str(tmp_path / "backup.json")], check=True, env=os.environ, timeout=60)
    assert turn(vault, "c", "t2", revision=revision) == turn(vault, "new", "n1", revision=unopened) == {"stored": False, "reason": "forgotten"}
    assert turn(vault, "c", "t2", revision=vault.conversation_revision("c"))["stored"]


def test_f08_a_vault_made_by_an_earlier_draft_gets_the_counter_when_opened(vault):
    turn(vault, "c", "t1")
    with sqlite3.connect(vault.path) as db:
        db.execute("DROP TABLE restores")
    again = Vault(vault.path)
    before = again.conversation_revision("c")
    again.restore_trusted(again.export())
    assert held(again, "c") == ["t1"] and again.conversation_revision("c") != before
