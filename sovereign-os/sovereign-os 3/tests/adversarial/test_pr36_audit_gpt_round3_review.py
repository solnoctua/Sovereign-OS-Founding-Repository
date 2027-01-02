"""What a fresh review found in the repairs of the third GPT audit (2 January 2027), as regressions. Synthetic data only."""
import asyncio
import json
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]

from sovereign import providers, replies, research, store                    # noqa: E402
from test_pr36_audit_gpt_round3 import guard                                 # noqa: E402
from test_pr36_audit_round2 import restricted, turn                          # noqa: E402
from test_replies import MODEL, asked, call, live, start                     # noqa: E402,F401
from test_research import block                                               # noqa: E402

real_generate = providers.generate


def forget(live, record):
    plan = asked(live, "GET", "/api/memories/forget-preview?id=" + record)[1]
    assert asked(live, "DELETE", f"/api/memories?id={record}&expected_impact={plan['impact_token']}")[0] == 200


def approved(live, stream):
    body = {"question": "Lanterns?", "provider": "openai", "model": MODEL, "stream": stream, "conversation": {"history": []},
            "conversation_id": "chat-1"}
    status, plan = asked(live, "POST", "/api/context/compile", body)
    assert status == 200 and plan["included"]
    return {**body, "approve_cloud_disclosure": True, "context_token": plan["context_token"]}


def test_a_stream_that_is_not_saved_ends_with_a_forget_too(live):
    record = live.state.vault.add("Lanterns sell for six coins")["id"]
    connection, response = call(live, "POST", "/api/ask", approved(live, True))
    response.readline(), response.readline()
    assert asked(live, "GET", "/api/replies")[1] == {"replies": []}                      # no other page may join it
    forget(live, record)
    live.upstream.go.set()
    rest = response.read()
    connection.close()
    assert b"Second part" not in rest and b'"withdrawn"' in rest


@pytest.mark.parametrize("when", ["before the call", "during the call", "in a double"])
def test_a_reply_in_one_piece_obeys_a_forget_before_and_while_it_is_written(live, monkeypatch, when):
    record = live.state.vault.add("Lanterns sell for six coins")["id"]
    entered, release, calls, available = threading.Event(), threading.Event(), [], providers.available

    async def execute(provider, messages, profile):
        calls.append(1)
        entered.set()
        await asyncio.sleep(20)
        yield {"type": "done", "complete": True}

    def double(provider, messages, **_):
        calls.append(1)
        entered.set()
        release.wait(5)
        return "six coins said"
    body, out = approved(live, False), {}
    if when == "before the call":
        monkeypatch.setattr(providers, "available", lambda: (available(), entered.set(), release.wait(5))[0])
    monkeypatch.setattr(providers, "_execute", execute)
    monkeypatch.setattr(providers, "generate", double if when == "in a double" else real_generate)
    asking = threading.Thread(target=lambda: out.update(answer=asked(live, "POST", "/api/ask", {**body, "turn_id": "t9"})))
    asking.start()
    assert entered.wait(5)
    started = time.monotonic()
    if when == "in a double":                       # it cannot be stopped, so what it says is dropped
        monkeypatch.setattr(replies, "END_WAIT", .2)
    forget(live, record)
    assert time.monotonic() - started < 3
    release.set()
    asking.join(5)
    assert out["answer"][0] == 502 and out["answer"][1]["detail"]["code"] == "withdrawn" and "six coins" not in str(out)
    assert len(calls) == (0 if when == "before the call" else 1) and not live.state.vault.get_conversation("chat-1")


def test_a_reader_that_is_behind_gets_nothing_more_once_the_reply_was_ended():
    async def check():
        running = replies.Replies()

        async def lines():
            for n in range(5):
                yield f"secret {n}\n"
            await asyncio.sleep(30)
        reader = (await running.start("t", lines(), {"conversation_id": "c"}, {})).read()
        await reader.__anext__()
        await asyncio.sleep(.05)
        await running.end(["t"])
        return [line async for line in reader]
    after = asyncio.run(check())
    assert len(after) == 1 and "withdrawn" in after[0]


def test_research_ends_when_what_it_quotes_may_no_longer_leave_this_device(live, monkeypatch):
    vault = live.state.vault
    note = vault.add("zzz note", "sensitive")["id"]
    turn(vault, "src", "base", "Base?", "Local.", used=[note], kind="local")
    turn(vault, "src", "q1", "question about lanterns", "ORCHID lanterns budget is synthetic")
    entered, release, calls = threading.Event(), threading.Event(), []

    async def dispatch(provider, messages, profile):
        calls.append(("searcher" if profile.get("web") else "lead", "ORCHID" in str(messages)))
        if profile.get("web"):
            entered.set()
            while not release.is_set():
                await asyncio.sleep(.01)
        elif len(calls) == 1:
            yield {"type": "delta", "text": "Look.\n" + block("Find public lantern catalogs")}
        yield {"type": "done", "provider": provider, "model": profile["model"], "complete": True}
    monkeypatch.setattr(providers, "_execute", dispatch)
    monkeypatch.setattr(providers, "generate", real_generate)
    connection, response, _ = start(live, web=True)
    assert entered.wait(4) and calls[0] == ("lead", True)
    assert asked(live, "DELETE", "/api/conversations/src/turns/base") == (200, {"deleted": True, "restricted": True})
    assert restricted(vault) == {"q1"}
    release.set()
    response.read()
    connection.close()
    assert calls == [("lead", True), ("searcher", False)]


def test_which_corrections_make_an_answer_the_old_version(tmp_path):
    def outdated(vault):
        with vault.connection() as db:
            return store._outdated(db, vault._lineage(db))
    for how in ("evidence", "claim"):
        vault = store.Vault(str(tmp_path / f"{how}.db"))
        record = vault.add("Shop opens at ten")["id"]
        claim = vault.add_claim("Opens at ten", [record])["id"]
        vault.transition_claim(claim, "approved")
        vault.record_turn("b", "t", kind="cloud", message="q", reply="ten", provider="kimi", model="m", reported_model=None, usage=None,
                          items=[{"id": claim, "type": "claim", "role": "claim", "label": "M1", "pinned": False}])
        assert outdated(vault) == set()
        if how == "evidence":
            vault.add("Shop opens at noon", supersedes_id=record)
            assert outdated(vault) == {"t"}
        else:
            new = vault.supersede_claim(claim, "Opens at noon", [record])["replacement"]["id"]
            assert outdated(vault) == {"t"}
            vault.transition_claim(new, "rejected")
            assert outdated(vault) == set()


def test_deleting_what_was_never_saved_is_no_removal(tmp_path):
    vault = store.Vault(str(tmp_path / "v.db"))
    assert not vault.delete_conversation("none") and not vault.delete_turn("none", "none") and vault.changes() == 0


@pytest.mark.parametrize("private, task", [
    ("My house is at 27 Rosewood", "Broadband at 27 Rosewood"), ("Chaussée de Waterloo 14", "Bar Chaussée de Waterloo 14"),
    ("ul. Marszałkowska 14", "Parking ul. Marszałkowska 14"), ("tel 91 2020 2021", "Who is 91 2020 2021"), ("tel 2020 1999", "Who is 2020-1999"),
    ("Call (555) 2027", "Who is 555 2027"), ("Flat 3, 14 Elm Road", "Flats 14, Elm Road"), ("Home: Manchester M3 8GB", "Parking M3 8GB"), ("phone number is 91 2020 2021", "Who is 91 2020 2021"), ("Address: Flat 3, Rosewood 14", "Broadband Rosewood 14")])
def test_more_private_numbers_and_addresses_are_held(private, task):
    assert guard(private).held(task)


@pytest.mark.parametrize("private, task", [
    ("Living with Type 2 Diabetes", "Type 2 diabetes diet"), ("Lives with Covid 19", "Covid 19 vaccine"), ("House: Windows 11", "Windows 11 upgrade"),
    ("home office: Macbook 16", "Macbook 16 price"), ("Home insurance: Golf 7", "Golf 7 insurance cost"), ("home: PlayStation 5", "PlayStation 5 price"),
    ("Deliver Galaxy S 24", "Galaxy S 24 price"), ("located: Hall 5 Ifema", "Ifema hall 5 map"), ("Top 10 Green Park cafes", "Green Park 10 cafes"),
    ("BMW X5 3DR", "BMW X5 3dr price"), ("My home is in Madrid. 2 Adults", "Madrid 2 adults"), ("PS5 2TB", "PS5 2TB price"), ("MacBook Air M3 8GB", "MacBook Air M3 8GB price"), ("Galaxy S24 8GB", "Galaxy S24 8GB review"),
    ("Call for papers 2026-2027", "Grant calls 2026-2027"), ("Regulation number 2016/679", "Regulation 2016/679 text"),
    ("phone plan 2026-2027", "prices 2026-2027"), ("Number of visitors 2025-2026", "visitors 2025-2026"), ("Call 2026-2027", "calls 2026-2027")])
def test_products_and_illnesses_are_not_addresses(private, task):
    assert guard(private).held(task) is None


def test_a_long_list_of_addresses_and_a_long_question_do_not_hold_the_reply_up():
    private = "\n".join(f"{n} Elm{n} Road" for n in range(1, 6001))
    started = time.monotonic()
    made = guard(private, " ".join(f"word{n % 50} {n % 400}" for n in range(1500)))
    assert time.monotonic() - started < 6 and made.held("Flats at 77 Elm77 Road") and isinstance(made, research.Guard)


def held_save(live, monkeypatch, after):
    entered, release, real = threading.Event(), threading.Event(), live.state.vault.record_turn

    def record(*args, **named):
        saved = real(*args, **named) if after else None
        entered.set()
        release.wait(8)
        return saved or real(*args, **named)
    monkeypatch.setattr(live.state.vault, "record_turn", record)
    return entered, release


def test_a_finished_reply_is_not_called_withdrawn_because_of_something_else(live, monkeypatch):
    turn(live.state.vault, "other", "o1")
    entered, release = held_save(live, monkeypatch, True)
    connection, response, _ = start(live)
    live.upstream.go.set()
    assert entered.wait(5)
    assert asked(live, "DELETE", "/api/conversations/other/turns/o1")[0] == 200
    release.set()
    assert json.loads(response.read().splitlines()[-1])["type"] == "done"
    connection.close()


def test_a_reply_in_one_piece_is_not_given_when_the_forget_lands_during_its_save(live, monkeypatch):
    record, out = live.state.vault.add("Lanterns sell for six coins")["id"], {}
    monkeypatch.setattr(providers, "generate", lambda *a, **k: "six coins said")
    entered, release = held_save(live, monkeypatch, False)
    body = {**approved(live, False), "turn_id": "t9"}
    asking = threading.Thread(target=lambda: out.update(answer=asked(live, "POST", "/api/ask", body)))
    asking.start()
    assert entered.wait(5)
    forget(live, record)
    release.set()
    asking.join(5)
    assert out["answer"][0] == 502 and "six coins" not in str(out)


@pytest.mark.parametrize("how", ["stop_conversation", "stop_replacing"])
def test_a_reader_that_is_behind_gets_nothing_more_once_its_conversation_is_deleted(how):
    async def check():
        running = replies.Replies()

        async def lines():
            for n in range(4):
                yield f"secret {n}\n"
            await asyncio.sleep(30)
        reader = (await running.start("t", lines(), {"conversation_id": "c", "replaces": "c"}, {})).read()
        await reader.__anext__()
        await asyncio.sleep(.02)
        getattr(running, how)("c")
        return [line async for line in reader]
    after = asyncio.run(check())
    assert len(after) == 1 and '"stopped"' in after[0]


def test_an_unsaved_reply_nobody_reads_makes_no_call(monkeypatch):
    monkeypatch.setattr(replies, "READER_WAIT", .05)

    async def check():
        running, ran = replies.Replies(), []

        async def lines():
            ran.append(1)
            yield "a"
        await running.once(lines(), {"conversation_id": None}, {})
        await asyncio.sleep(.15)
        return ran, running.running
    assert asyncio.run(check()) == ([], {})
