"""Forget deletes what used the item and what repeats it, and keeps the rest (founder's direction of 2026-12-31, ADR-0015
decision 6). Synthetic data only."""
import json
import re
import sqlite3
import time

import pytest

from sovereign import context, store
from sovereign.store import Vault

LIMIT = context.POLICY.max_lineage_depth


@pytest.fixture
def vault(tmp_path):
    return Vault(str(tmp_path / "vault.db"))


def turn(vault, conv, turn_id, message="And then?", reply="Fine.", *, used=(), quotes=(), kind="cloud"):
    items = [{"id": i, "type": "source", "role": "evidence", "label": "E1", "pinned": False} for i in used]
    saved = vault.record_turn(conv, turn_id, kind=kind, message=message, reply=reply, provider="anthropic", model="m",
                              reported_model=None, usage=None, items=items,
                              recalled=[{"turn_id": q, "label": "C1"} for q in quotes])
    assert saved["stored"], saved


def ids(vault, conv="c"):
    return [t["id"] for t in vault.get_conversation(conv)["turns"]]


def restricted(vault):
    with vault.connection() as db:
        return vault._restricted(db, LIMIT)


def refs(vault, item):
    with sqlite3.connect(vault.path) as db:
        return db.execute("SELECT count(*) FROM conversation_turn_refs WHERE item_id=?", (item,)).fetchone()[0]


def scenario(vault):
    item = vault.add("The lantern code is amber 4417.")
    turn(vault, "c", "before", "Which database?", "SQLite.")
    turn(vault, "c", "used", "What is the code?", "It is in your note.", used=[item["id"]])
    turn(vault, "c", "repeats", "Say it again", "Amber, as before.")
    turn(vault, "c", "number", "And the digits?", "4417.")
    turn(vault, "c", "other", "Now plan my garden", "Plant beans in May.")
    turn(vault, "d", "quotes", "Compare the garden plan", "Beans need sun.", quotes=["used"])
    turn(vault, "d", "tells", "What was that word", "The word was AMBER!")
    turn(vault, "e", "apart", "Tell me about bridges", "They span rivers.")
    return item["id"]


@pytest.mark.parametrize("everything", [False, True])
def test_only_what_used_or_repeats_the_item_goes(vault, everything):
    item = scenario(vault)
    plan = vault.forget_preview(item, everything)
    gone = {"used", "repeats", "number", "tells"} | ({"other", "quotes"} if everything else set())
    assert set(plan["exchange_ids"]) == gone and plan["exchanges_kept"] == (0 if everything else 2)
    result = vault.delete(item, plan["impact_token"], everything)
    assert set(result["exchange_ids"]) == gone and result["exchanges_kept"] == plan["exchanges_kept"]
    assert (ids(vault), ids(vault, "d"), ids(vault, "e")) == (
        (["before"], [], ["apart"]) if everything else (["before", "other"], ["quotes"], ["apart"]))
    assert restricted(vault) == set() and refs(vault, item) == 0           # what stays can still be continued and quoted
    with sqlite3.connect(vault.path) as db:
        dump = "\n".join(db.iterdump()).lower()
    dump = re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "", dump)   # a random id can hold these digits too
    assert "amber" not in dump and "4417" not in dump
    restored = Vault(vault.path + ".restored")
    restored.restore_trusted(json.loads(json.dumps(vault.export())))
    assert ids(restored) == ids(vault) and ids(restored, "d") == ids(vault, "d")


def test_the_two_choices_have_different_tokens_and_a_changed_effect_is_refused(vault):
    item = scenario(vault)
    needed, everything = vault.forget_preview(item), vault.forget_preview(item, True)
    assert needed["impact_token"] != everything["impact_token"]
    with pytest.raises(store.ForgetImpactChanged):
        vault.delete(item, needed["impact_token"], everything=True)
    turn(vault, "c", "later", "More on the garden", "Water it.")            # one more would be kept: the person is told again
    with pytest.raises(store.ForgetImpactChanged):
        vault.delete(item, needed["impact_token"])


def test_a_claim_and_a_record_that_a_claim_came_from_follow_the_same_rule(vault):
    record = vault.add("Marta prefers trains.")
    claim = vault.add_claim("Marta travels by railway.", [record["id"]])
    vault.transition_claim(claim["id"], "approved", "ok")
    vault.record_turn("c", "used", kind="cloud", message="How does she travel?", reply="As noted.", provider="anthropic", model="m",
                      reported_model=None, usage=None, items=[{"id": claim["id"], "type": "claim", "role": "memory", "label": "M1", "pinned": False}])
    turn(vault, "c", "claim-word", "Again?", "By railway.")
    turn(vault, "c", "record-word", "Again?", "Trains.")
    turn(vault, "c", "other", "Thanks. Next: dinner", "Soup.")
    assert vault.claim_forget_preview(claim["id"])["exchange_ids"] == ["claim-word", "used"]
    assert vault.forget_preview(record["id"])["exchange_ids"] == ["claim-word", "record-word", "used"]
    assert vault.delete_claim(claim["id"]) and ids(vault) == ["record-word", "other"]


def test_a_common_word_is_no_sign_and_half_of_the_words_is(vault):
    for n in range(store.COMMON):
        vault.add(f"Lantern budget note {n}")
    item = vault.add("Lantern budget note")                                 # no word of its own
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "one", "Lantern?", "Yes.")
    turn(vault, "c", "two", "Lantern budget?", "Yes.")
    assert vault.forget_preview(item["id"])["exchange_ids"] == ["two", "used"]


@pytest.mark.parametrize("text", ["…", "灯笼的密码是琥珀", "รหัสโคมไฟ"])
def test_a_text_that_cannot_be_compared_takes_everything_that_rests_on_it(vault, text):
    item = vault.add(text)
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "after", "Garden", "Beans.")
    assert vault.forget_preview(item["id"])["exchange_ids"] == ["after", "used"]


@pytest.mark.parametrize("sensitive", [False, True])
def test_what_was_kept_on_this_device_stays_there(vault, sensitive):
    """Forgetting the item that restricted an exchange must not free the exchange for a cloud model."""
    item = vault.add("Clinic visit on Tuesday.")
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "after", "Garden", "Beans.")
    turn(vault, "d", "quotes", "Roof", "Tiles.", quotes=["after"])
    if sensitive:
        with sqlite3.connect(vault.path) as db:
            db.execute("DROP TRIGGER IF EXISTS records_immutable")
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='records'").fetchall():
                db.execute(f'DROP TRIGGER "{name}"')
            db.execute("UPDATE records SET sensitivity='sensitive' WHERE id=?", (item["id"],))
        vault = Vault(vault.path)
    assert restricted(vault) == ({"used", "after", "quotes"} if sensitive else set())
    vault.delete(item["id"])
    assert ids(vault) == ["after"] and restricted(vault) == ({"after", "quotes"} if sensitive else set())


def test_another_item_still_reaches_what_a_forget_kept(vault):
    """The kept exchange rests on a second item through the deleted one; forgetting that one still reaches it."""
    first, second = vault.add("Harbor uses copper."), vault.add("Beacon uses zinc.")
    turn(vault, "c", "both", used=[first["id"], second["id"]])
    turn(vault, "c", "zinc", "Metal?", "Zinc.")
    vault.delete(first["id"])
    assert ids(vault) == ["zinc"]
    assert vault.forget_preview(second["id"])["exchange_ids"] == ["zinc"]


def test_references_that_no_longer_fit_never_block_a_forget(vault, monkeypatch):
    """With no room for links an exchange takes the references of everything behind it, the forgotten item's included."""
    item = vault.add("The lantern code is amber.")
    for n in range(6):
        turn(vault, f"q{n}", f"used{n}", used=[item["id"]])
    turn(vault, "c", "wide", "Garden", "Beans.", quotes=[f"used{n}" for n in range(6)])
    turn(vault, "c", "after", "Roof", "Tiles.")
    monkeypatch.setattr(store, "MAX_ITEMS", 60)
    vault.delete(item["id"])
    assert ids(vault) == ["wide", "after"] and refs(vault, item["id"]) == 0


def test_a_large_vault_answers_quickly(vault):
    item = vault.add("The lantern code is amber.")
    turn(vault, "c0", "t0", used=[item["id"]])
    with vault.connection(write=True) as db:
        for n in range(1, 4000):
            conv = f"c{n // 20}"
            db.execute("INSERT OR IGNORE INTO conversations(id, created_at, updated_at) VALUES (?,?,?)", (conv, "2026-01-01", "2026-01-01"))
            quoted = [{"id": f"t{max(0, n - 25)}", "type": "recall", "label": "C1"}] if n % 3 == 0 else []
            db.execute("""INSERT INTO conversation_turns(id, conversation_id, seq, kind, message, reply, provider, model, items, created_at)
                          VALUES (?,?,?,'cloud',?,?,'anthropic','m',?,'2026-01-01')""",
                       (f"t{n}", conv, n + 1, f"Question {n}", "Some words about gardens and roofs. " * 40, json.dumps(quoted)))
    started = time.perf_counter()
    plan = vault.forget_preview(item["id"])
    vault.delete(item["id"], plan["impact_token"])
    assert plan["exchanges_forgotten"] == 1 and plan["exchanges_kept"] > 1000 and time.perf_counter() - started < 20


@pytest.mark.parametrize("item, reply", [
    ("The lantern code is amber 4417.", r) for r in ("_amber_", "__4417__", "amber_9", "amber4417", "密码是amber。", "コードはamberです",
        "4,417", "It is 4 4 1 7", "４４１７", "ａｍｂｅｒ", "am\u00adber", "٤٤١٧", "bright-AMBER!")] + [
    ("It cost 4,417 dollars", "$4417"), ("Budget 1200000", "1,200,000"), ("Call 555-867-5309", "5558675309"), ("Zoé", "Zoe\u0301"),
    ("Straße nach Köln", "STRASSE"), ("Trip to İstanbul", "istanbul"), ("Locker number 7", "It is 7."), ("호박", "호박입니다"),
    ("شمعة", "والشمعة"), ("ｱﾝﾊﾞｰ", "Beans."), ("Password x9k2", "x9k2"),
    ("Password: !@#$%^&*", "It is !@#$%^&*"), ("My passcode is 🐸🐍🦊", "🐸🐍🦊"), ("Take vitamin K daily", "K."), ("Learn C++", "C++, yes"),
    ("Code 5558675309", "555 - 867 - 5309"), ("Code 4417", "44_17"), ("Ask Bjørn", "Bjorn"), ("Ask Łukasz", "Lukasz"), ("Ask Æsop", "Aesop")])
def test_the_same_word_or_number_written_differently_is_a_repetition(vault, item, reply):
    item = vault.add(item)
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "after", "Well?", reply)
    assert vault.forget_preview(item["id"])["exchange_ids"] == ["after", "used"]


@pytest.mark.parametrize("item, reply", [("The lantern code is amber 4417.", "Order 44 tiles and 17 beans"), ("Meet on 2026-12-31", "Plant 3 beans")])
def test_part_of_a_word_or_number_is_no_repetition(vault, item, reply):
    item = vault.add(item)
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "after", "Garden?", reply)
    assert vault.forget_preview(item["id"])["exchanges_kept"] == 1


def test_a_long_run_of_digits_does_not_hold_the_vault(vault):
    item = vault.add("The lantern code is amber 4417.")
    turn(vault, "c", "used", used=[item["id"]])
    turn(vault, "c", "digits", "Pi?", "3" * 128_000)
    started = time.perf_counter()
    assert vault.forget_preview(item["id"])["exchanges_kept"] == 1 and time.perf_counter() - started < 2


def test_a_second_reason_that_ends_later_does_not_free_what_was_restricted(tmp_path):
    """`k` is limited to this device by a forgotten item's correction and by a quotation that a later restore brings back."""
    source, vault = Vault(str(tmp_path / "a.db")), Vault(str(tmp_path / "b.db"))
    first = source.add("Clinic visit Tuesday")
    second = source.add("Clinic visit Wednesday", supersedes_id=first["id"])
    turn(source, "x", "x1", "Rivers", "Bridges.")
    turn(source, "c", "used", used=[second["id"]])
    turn(source, "c", "k", "Garden", "Beans.", quotes=["x1"])
    backup = json.loads(json.dumps(source.export()))
    turn(vault, "x", "other", "Local", "Other.")                            # the same conversation, without x1
    vault.restore_trusted(backup)
    vault.delete(first["id"])
    vault.delete(second["id"])
    assert ids(vault) == ["k"] and restricted(vault) == {"k"}
    vault.delete_conversation("x")
    vault.restore_trusted(backup)
    assert "x1" in ids(vault, "x") and restricted(vault) == {"k"}


def test_a_title_that_repeats_the_item_goes_and_another_stays(vault):
    item = scenario(vault)
    turn(vault, "f", "far", "Roof", "Tiles.", quotes=["used"])
    vault.set_conversation("f", title="Amber 4417 follow-up")
    vault.set_conversation("e", title="Bridges")
    turn(vault, "g", "near", "Walls", "Bricks.", quotes=["used"])
    vault.set_conversation("g", title="House")
    vault.delete(item)
    assert [vault.get_conversation(c)["custom_title"] for c in "feg"] == [None, "Bridges", "House"]


def test_a_kept_exchange_does_not_count_as_having_used_what_it_inherited(vault):
    first, second = vault.add("Harbor uses copper."), vault.add("Beacon uses zinc.")
    turn(vault, "c", "both", used=[first["id"], second["id"]])
    turn(vault, "c", "k", "Garden", "Beans.")
    vault.delete(first["id"])
    plan = vault.forget_preview(second["id"])
    assert (plan["exchanges_forgotten"], plan["exchanges_kept"]) == (0, 1)
    assert set(vault.forget_preview(second["id"], True)["exchange_ids"]) == {"k"}
    vault.delete(second["id"], plan["impact_token"])
    assert ids(vault) == ["k"] and refs(vault, second["id"]) == 0 and restricted(vault) == set()


def test_the_token_names_what_stays(vault):
    item = scenario(vault)
    before = vault.forget_preview(item)
    vault.delete_turn("d", "quotes")
    turn(vault, "d", "instead", "And the roof?", "Tiles.")
    after = vault.forget_preview(item)
    assert before["exchanges_kept"] == after["exchanges_kept"] and before["impact_token"] != after["impact_token"]


def test_many_conversations_are_handled_in_one_pass(vault):
    item = vault.add("The lantern code is amber.")
    source = {"id": item["id"], "type": "source", "role": "evidence", "label": "E1", "pinned": False}
    with vault.connection(write=True) as db:
        for n in range(4000):
            conv, used = f"c{n // 20}", n % 10 == 0
            db.execute("INSERT OR IGNORE INTO conversations(id, created_at, updated_at) VALUES (?,?,?)", (conv, "2026-01-01", "2026-01-01"))
            quoted = [{"id": f"t{(n * k) % n}", "type": "recall", "label": f"C{k}"} for k in (7, 11)] if n else []
            db.execute("""INSERT INTO conversation_turns(id, conversation_id, seq, kind, message, reply, provider, model, items, created_at)
                          VALUES (?,?,?,'cloud',?,?,'anthropic','m',?,'2026-01-01')""",
                       (f"t{n}", conv, n % 20 + 1, "Question", "Some words about gardens and roofs. " * 40, json.dumps(quoted + [source] * used)))
            if used:
                db.execute("INSERT INTO conversation_turn_refs VALUES (?,'record',?)", (f"t{n}", item["id"]))
    started = time.perf_counter()
    result = vault.delete(item["id"])
    assert (result["exchanges_forgotten"], result["conversations_affected"], result["exchanges_kept"]) == (400, 200, 3600)
    assert time.perf_counter() - started < 8                                # a save waits ten seconds for the lock


def test_a_reply_being_written_from_what_a_forget_kept_is_not_saved_after_it(vault):
    item = scenario(vault)
    revision = vault.conversation_revision("e")
    recalled = [{"turn_id": "quotes", "label": "C1"}]
    fence = dict(items=[], recalled=recalled, rests_on=[], revision=revision)
    assert vault.reply_stands(conversation_id="e", **fence)
    vault.delete(item)
    assert "quotes" in ids(vault, "d") and not vault.reply_stands(conversation_id="e", **fence)
    saved = vault.record_turn("e", "late", kind="cloud", message="Say it", reply="Amber 4417.", provider="anthropic", model="m",
                              reported_model=None, usage=None, **fence)
    assert not saved["stored"] and ids(vault, "e") == ["apart"]


def test_a_reply_that_rests_on_nothing_a_forget_reached_is_saved_after_it(vault):
    item = scenario(vault)
    revision = vault.conversation_revision("e")
    vault.delete(item)
    saved = vault.record_turn("e", "late", kind="cloud", message="And tunnels?", reply="They pass under.", provider="anthropic",
                              model="m", reported_model=None, usage=None, items=[], recalled=[], rests_on=["apart"], revision=revision)
    assert saved["stored"] and ids(vault, "e") == ["apart", "late"]
    fence = dict(items=[], recalled=[{"turn_id": "quotes", "label": "C1"}], rests_on=[])
    assert vault.reply_stands(conversation_id="e", revision=vault.conversation_revision("e"), **fence)   # asked after the Forget


def test_a_reply_requested_while_a_forget_is_being_written_is_older_than_it(vault, monkeypatch):
    item, seen, remove = scenario(vault), [], vault._remove_turns

    def meanwhile(*args, **kwargs):
        seen.append(vault.conversation_revision("e"))                          # its own connection: the vault as it was
        return remove(*args, **kwargs)
    monkeypatch.setattr(vault, "_remove_turns", meanwhile)
    vault.delete(item)
    fence = dict(items=[], recalled=[{"turn_id": "quotes", "label": "C1"}], rests_on=[])
    assert seen and not vault.reply_stands(conversation_id="e", revision=seen[0], **fence)
    assert vault.reply_stands(conversation_id="e", revision=vault.conversation_revision("e"), **fence)
