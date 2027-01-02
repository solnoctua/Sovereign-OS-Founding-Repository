"""The independent GPT audit's own regression cases (round 3, PR 36 at `fdcc9d7`), kept as it wrote them apart from their
layout; the ones for the page are in `tests/browser/test_gpt_round3_ui.py`. They describe the wanted behaviour. Synthetic
data only; no provider is contacted."""
import asyncio
import base64
import json
from pathlib import Path
import random
import sqlite3
import sys
from threading import Event

from fastapi.testclient import TestClient
import httpx
import pytest

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]

from sovereign import access, context, embedding, local, providers, research, store, web                                       # noqa: E402
from sovereign.app import create_app                                                     # noqa: E402
from test_attachments import photo                                                       # noqa: E402
from test_claude_subscription import enabled, init, result, run, scripted, text          # noqa: E402,F401
from test_gate import Mac, world                                                         # noqa: E402,F401
from test_local_only import REAL_CLIENT, Ollama                                          # noqa: E402
from test_pr36_audit_round2 import held, restricted, turn                                # noqa: E402
from test_replies import MODEL, asked, call, live, start                                 # noqa: E402,F401
from test_research import Stand, block, go, request as research_request                  # noqa: E402

actual_generate = providers.generate


@pytest.fixture(autouse=True)
def offline_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SOVEREIGN_RECALL_MODEL", "")
    monkeypatch.setenv("SOVEREIGN_STATE_DIR", str(tmp_path / "state"))
    for config in providers.PROVIDERS.values():
        for field in ("api_key", "model", "models"):
            monkeypatch.delenv(config[field], raising=False)


def vault(p, n):
    return store.Vault(str(p / (n + ".db")))


def client(v):
    app = create_app(v.path)
    return TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + app.state.access.secret})


def fake(mp):
    calls = []
    mp.setattr(providers, "available", lambda: [{"id": "kimi", "ready": True}, {"id": "openai", "ready": True}])
    mp.setattr(providers, "generate", lambda p, m, **kw: calls.append((p, m)) or "Quasar marker from synthetic desk.")
    return calls


def mapped(c, q="quasar", conv="new", **kw):
    body = {"provider": "kimi", "conversation_id": conv, "conversation": {"history": []}, "question": q, **kw}
    r = c.post("/api/context/compile", json=body)
    assert r.status_code == 200, r.text[:220]
    plan = r.json()
    return plan, {**body, "context_token": plan["context_token"], "approve_cloud_disclosure": True}


def test_restore_inherits_missing_references_through_four_turns(tmp_path):
    a = vault(tmp_path, "a")
    note = a.add("violet restricted", "sensitive")["id"]
    turn(a, "a", "lookup", used=[note], kind="local")
    turn(a, "a", "first")
    old = a.export()
    turn(a, "b", "second", quotes=["first"])
    turn(a, "c", "third", quotes=["second"])
    turn(a, "d", "fourth", quotes=["third"])
    a.delete_turn("a", "lookup")
    new = a.export()
    for i, order in enumerate([[old, new], [new, old], [old, new, old, new]]):
        v = vault(tmp_path, str(i))
        for b in order:
            v.restore_trusted(b)
        assert {"second", "third", "fourth"} <= restricted(v)
        v.delete(note, everything=True)
        assert all(not held(v, x) for x in "bcd")


def test_missing_quotation_stays_restricted_after_a_second_restore(tmp_path, monkeypatch):
    calls = fake(monkeypatch)
    a, b, c = (vault(tmp_path, n) for n in "abc")
    turn(a, "start", "t1", "starting survey", "common topic")
    old = a.export()
    b.restore_trusted(old)
    b.delete_turn("start", "t1")
    turn(a, "middle", "t2", "quasar voyage", "quasar coral beacon", quotes=["t1"])
    turn(a, "end", "t3", "quasar update", "quasar amber bell", quotes=["t2"])
    b.restore_trusted(a.export())
    assert {"t2", "t3"} <= restricted(b)
    intermediate = b.export()
    c.restore_trusted(old)
    c.restore_trusted(intermediate)
    with client(c) as cl:
        p, body = mapped(cl)
        r = cl.post("/api/ask", json=body)
        assert r.status_code == 200
        assert "coral beacon" not in str(calls) and "amber bell" not in str(calls)
    kept = set((held(c, "middle") or []) + (held(c, "end") or []))
    assert kept <= restricted(c)


def test_documented_short_number_is_kept_and_counted(tmp_path):
    v = vault(tmp_path, "tiny")
    for x in ["seats", "lights", "bags"]:
        v.add("4382 " + x)
    rec = v.add("quartz packing code 4382")["id"]
    turn(v, "a", "one", used=[rec])
    turn(v, "a", "two", reply="It was 4382.")
    plan = v.forget_preview(rec)
    assert plan["exchanges_kept_similar"] == 1
    v.delete(rec)
    assert held(v, "a") == ["two"]


def test_completed_turn_is_not_sent_twice(live):
    live.upstream.go.set()
    payload = dict(question="How many lanterns?", provider="openai", model=MODEL, stream=True,
                   conversation={"history": []}, conversation_id="chat-1")
    status, plan = asked(live, "POST", "/api/context/compile", payload)
    assert status == 200
    body = dict(payload, turn_id="turn-1", approve_cloud_disclosure=True, context_token=plan["context_token"])
    for i in range(2):
        conn, response = call(live, "POST", "/api/ask", body)
        data = response.read()
        conn.close()
        if i == 0:
            assert response.status == 200 and json.loads(data.splitlines()[-1])["saved"]["stored"]
    assert live.upstream.calls == 1


def test_forget_reaches_a_pending_quote_across_two_vault_handles(tmp_path):
    v = vault(tmp_path, "w")
    rec = v.add("zirconium biplane")["id"]
    turn(v, "a", "x", used=[rec])
    turn(v, "b", "y", quotes=["x"])
    r = v.conversation_revision("c")
    store.Vault(v.path).delete(rec)
    assert held(v, "b") == ["y"]
    response = turn(v, "c", "z", reply="zirconium biplane", quotes=["y"], revision=r)
    assert not response["stored"]


def test_forget_compares_the_saved_source_url(tmp_path):
    v = vault(tmp_path, "url")
    rec = v.add("zirconium")["id"]
    turn(v, "a", "x", used=[rec])
    saved = v.record_turn("a", "y", kind="cloud", message="How about that?", reply="See the source.", provider="kimi",
                          model="m", reported_model=None, usage=None, items=[],
                          web={"sources": [{"title": "Catalogue", "url": "https://example.org/zirconium"}]})
    assert saved["stored"]
    v.delete(rec)
    assert "zirconium" not in str(v.export())


def test_same_name_photos(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "synthetic-model")
    calls = fake(monkeypatch)
    v = vault(tmp_path, "photos")
    files = []
    with client(v) as c:
        for i, size in [(1, (12, 12)), (2, (24, 12))]:
            out = c.post("/api/files/read", json={"name": "scan.png",
                                                  "data": base64.b64encode(photo(size=size)).decode()}).json()
            f = {k: out[k] for k in ["name", "kind", "text", "note", "pages"]}
            f["number"] = i
            files.append(f)
            plan, body = mapped(c, "inspect " + str(i), "a", files=[f], provider="openai")
            r = c.post("/api/ask", json={**body, "turn_id": "t" + str(i)})
            assert r.json()["saved"]["stored"]
        assert files[0]["pages"] != files[1]["pages"]
        assert v.delete_turn("a", "t1")
        plan, body = mapped(c, "recap", "a", files=[{**files[0], "earlier": True}], provider="openai")
        calls.clear()
        c.post("/api/ask", json=body)
        assert not calls


def test_research_does_not_resend_forgotten_context(live, monkeypatch):
    """Hold a public lookup until a second signed-in page has finished Forget."""
    entered, release = Event(), Event()
    calls = []
    marker = "Orchid notebook budget"
    record = live.state.vault.add("Lanterns: " + marker)

    async def dispatch(provider, messages, profile):
        role = "searcher" if profile.get("web") else "lead"
        calls.append((role, marker in str(messages)))
        if role == "searcher":
            entered.set()
            while not release.is_set():
                await asyncio.sleep(0.01)
            yield {"type": "delta", "text": "Catalog summary."}
        elif len(calls) == 1:
            yield {"type": "delta", "text": "Looking into it.\n" + block("Find public lantern catalogs")}
        else:
            yield {"type": "delta", "text": "Finished comparing."}
        yield {"type": "done", "provider": provider, "model": profile["model"], "complete": True}

    monkeypatch.setattr(providers, "_execute", dispatch)
    monkeypatch.setattr(providers, "generate", actual_generate)
    connection, response, _ = start(live, web=True)
    try:
        assert entered.wait(4)
        assert calls == [("lead", True), ("searcher", False)]
        url = "/api/memories?id=" + record["id"]
        status, plan = asked(live, "GET", "/api/memories/forget-preview?id=" + record["id"])
        assert status == 200
        assert asked(live, "DELETE", url + "&expected_impact=" + plan["impact_token"])[0] == 200
        release.set()
        response.read()
        assert not live.state.vault.get_conversation("chat-1")
        assert not any(included for _, included in calls[2:])
    finally:
        release.set()
        connection.close()


def test_existing_reader_stops_after_forget(live):
    v = live.state.vault
    rec = v.add("Lanterns sell for six coins")["id"]
    conn, res, ev = start(live)
    assert ev == ["start", "delta"]
    status, p = asked(live, "GET", "/api/memories/forget-preview?id=" + rec)
    assert status == 200
    status, d = asked(live, "DELETE", "/api/memories?id=" + rec + "&expected_impact=" + p["impact_token"])
    assert status == 200
    assert asked(live, "GET", "/api/replies/turn-1")[0] == 404
    live.upstream.go.set()
    lines = [json.loads(x) for x in res.read().splitlines()]
    conn.close()
    assert not any(e["type"] == "delta" for e in lines)


@pytest.mark.parametrize("events", [[text("Hello"), result()],
                                    [init(apiKeySource="ANTHROPIC_API_KEY"), text("Hi"), result()]])
def test_claude_report(monkeypatch, enabled, events):
    scripted(monkeypatch, events, {})
    with pytest.raises(providers.ProviderError):
        run()


def test_query_embedding_failure_falls_back_to_words(tmp_path, monkeypatch):
    fake(monkeypatch)
    v = vault(tmp_path, "recall")
    turn(v, "one", "t1", "quasar", "quasar tides")

    class Model:
        def embed(self, *args):
            raise RuntimeError("synthetic scoring failure")

    monkeypatch.setattr(embedding, "load", lambda: Model())
    assert v.save_vectors("t1", embedding.INDEX_VERSION, "quasar", "quasar tides", bytes(embedding.DIMENSIONS * 4))
    with client(v) as c:
        c._transport.raise_server_exceptions = False
        r = c.post("/api/context/compile", json={"provider": "kimi", "question": "quasar", "conversation": {"history": []},
                                                 "conversation_id": "b"})
        assert r.status_code == 200


def test_migration_rollback(tmp_path, monkeypatch):
    v = vault(tmp_path, "migrate")
    turn(v, "one", "t1")
    with sqlite3.connect(v.path) as db:
        for suffix in ("new_text", "new_turn", "forget"):
            db.execute("drop trigger conversation_turn_vectors_" + suffix)
        db.execute("drop table conversation_turn_vectors")
        db.execute("pragma user_version=7")

    def state():
        with sqlite3.connect(v.path) as db:
            return db.execute("pragma user_version").fetchone(), list(db.iterdump())

    before = state()
    migrate = store.Vault._migrate_to_8

    def fail(db):
        migrate(db)
        raise RuntimeError("synthetic interruption")

    with monkeypatch.context() as patch:
        patch.setattr(store.Vault, "_migrate_to_8", staticmethod(fail))
        with pytest.raises(RuntimeError, match="synthetic interruption"):
            store.Vault(v.path)
    assert before == state()
    assert held(store.Vault(v.path), "one") == ["t1"]


def test_restored_correction_and_approved_claim_inherit_sensitivity(tmp_path, monkeypatch):
    v = vault(tmp_path, "r")
    sid = v.add("Amber peaks original", "sensitive")["id"]
    s2 = v.add("Amber peaks update", supersedes_id=sid)["id"]
    cc = v.add_claim("Amber peaks later", [s2])
    v.transition_claim(cc["id"], "approved")
    other = vault(tmp_path, "r2")
    other.restore_trusted(v.export())
    with client(other) as c:
        p, b = mapped(c, "Amber peaks")
        assert not p["included"]
        p, b = mapped(c, "Amber peaks", source_ids=[s2])
        assert p["disclosure"]["blocked"]


def test_time_machine_exclusion_names_exact_directory(world):
    other = world.folder.with_name(world.folder.name + " ")
    other.mkdir()
    assert not other.samefile(world.folder)
    found = world.check("time-machine", runner=Mac(isexcluded="[Excluded] " + str(other) + "\n"))
    assert found.status == "UNKNOWN"


def test_long_number():
    value = "000-555-2027"
    msgs = research_request(memory="Workshop call reference " + value)
    msgs[-1].pop("images")
    s = Stand([block("Check reference " + value), "Done."])
    go(s, msgs)
    assert not s.searchers()


def test_guard_address():
    address = "14 The Crescent"
    msgs = research_request(memory="Workshop location: " + address)
    msgs[-1].pop("images")
    script = Stand([block("Find " + address), "Done."])
    go(script, msgs)
    assert not script.searchers()


def test_local_approval_requires_a_known_digest(tmp_path, monkeypatch):
    local_model = Ollama()
    local_model.digest = None
    monkeypatch.setenv("SOVEREIGN_OLLAMA_ENABLED", "1")
    monkeypatch.setattr(local, "_active", True)     # not the variable: its network guard could never be taken off again
    monkeypatch.setattr(providers, "CATALOGS", {})
    monkeypatch.setattr(providers, "CATALOG_ERRORS", {})
    monkeypatch.setattr(providers, "_local_attempt", -1e9)
    monkeypatch.setattr(providers.httpx, "AsyncClient",
                        lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(local_model), **kw))
    with client(vault(tmp_path, "local")) as c:
        c.get("/api/status")
        body = dict(question="Synthetic?", provider="ollama", model="small:1b", stream=True)
        preview = c.post("/api/context/compile", json=body)
        if preview.status_code == 200:
            local_model.digest = "a" * 64
            grant = dict(approve_cloud_disclosure=True, context_token=preview.json()["context_token"])
            c.post("/api/ask", json={**body, **grant})
        paths = [path for path, _ in local_model.asked]
        assert "/api/tags" in paths
        assert "/api/chat" not in paths


# --- the same findings, wider than the audit's own cases ------------------------------------------------------------

def guard(private: str, question: str = "Look it up."):
    messages = research_request(question, memory=private)
    messages[-1].pop("images")
    return research.Guard(messages)


@pytest.mark.parametrize("private, task", [
    ("Call 000-555-2027", "Who has 000 555 2027"), ("Call 000-555-2027", "Who has 0005552027"), ("Call 000.1999.555", "Who has 000-1999-555"),
    ("Call 555-2027", "Who has 555-2027"), ("Call +1 (212) 555-1985", "Who calls from 212 555 1985"),
    ("14 The Crescent", "Flats near The Crescent 14"), ("14 The Crescent", "Flats near 14 Crescent"),
    ("Calle de la Princesa 14", "Pisos en Princesa 14"), ("Calle de la Princesa, 14", "Pisos en calle Princesa núm. 14"),
    ("We live at 9 Station Place", "Cafes near 9 Station Place"), ("27 Martin Luther King Boulevard", "Parking 27 Martin Luther King Blvd"),
    ("14 Elm Road", "Flats at 14 Elm Rd"), ("14 Elm Road", "Flats in Elm Road, house 14"), ("2027 Ocean Parkway", "Parking near 2027 Ocean Parkway"),
    ("Passeig de Gràcia 92", "Parking Passeig de Gracia 92"), ("Plaça Reial 3", "Cafes Plaça Reial 3"), ("Unter den Linden 14", "Hotel Unter den Linden 14"),
    ("Prinsengracht 263", "Parking Prinsengracht 263"), ("Torstraße 14b", "Cafes Torstraße 14"), ("I live at Princesa 14, 3º B", "Pisos en Princesa 14"),
    ("My address: 14 Rosewood", "Broadband at 14 Rosewood"), ("PO Box 12", "Who rents PO box 12"), ("Corso Buenos Aires 14", "Parcheggio Corso Buenos Aires 14"),
    ("Home: SW1A 2AB", "Schools near sw1a2ab"), ("Home: M5V 3L9", "Schools near M5V3L9")])
def test_a_private_number_or_address_is_held_however_it_is_written(private, task):
    assert guard(private).held(task)
    assert guard(private, f"Please look this up: {private}").held(task) is None          # the person asked for it


@pytest.mark.parametrize("task", [
    "Weather in Rome on 14 March 2027", "Trips 14-21 March 2027", "Regulation (EU) 2016/679", "Prices 2025-2026", "Hotels in Madrid for 3 people",
    "Best phones of 2027", "iPhone 14 battery", "3 day walk in the park", "Peugeot 208 2024 reliability", "Flights from Madrid on 14 March 2027, 2 adults",
    "5 star hotels near the station", "Boeing 737 safety", "The 7 wonders", "Top 10 places to walk", "24 hour pharmacy", "Route 66 drive"])
def test_ordinary_words_and_dates_are_not_taken_for_an_address(task):
    assert guard(f"{task}. We live in Madrid and want to go out.").held(task) in (None, *[r for r in [guard(task).held(task)] if r and r.startswith("it copies")])
    assert guard("We live at 14 Elm Road in Madrid. Call 000-555-2027.").held(task) is None


def test_research_that_ended_makes_no_further_call_and_says_so(tmp_path):
    with pytest.raises(providers.ProviderError, match="was forgotten, removed"):
        asyncio.run(providers._collect(providers.generate(
            "openai", [{"role": "user", "content": "x"}], stream=True, standing=lambda: False,
            profile={"provider": "openai", "stream": True, "research": {"searcher": {}, "rounds": (1,)}, "model": "m"})))


def test_a_restore_never_frees_a_restricted_exchange_whatever_the_order(tmp_path):
    """Random vaults that restore each other's backups and lose exchanges: nothing restricted before a restore is free after."""
    for seed in range(12):
        rng = random.Random(seed)
        vaults = [vault(tmp_path, f"{seed}-{n}") for n in range(3)]
        backups, count = [], 0
        for _ in range(40):
            v = rng.choice(vaults)
            known = [t for c in "abcd" for t in (held(v, c) or [])]
            step = rng.random()
            if step < 0.45:
                count += 1
                used = [v.add(f"note {seed} {count}", "sensitive")["id"]] if rng.random() < 0.2 else []
                turn(v, rng.choice("abcd"), f"t{count}", used=used, kind="local" if used else "cloud",
                     quotes=rng.sample(known, min(len(known), rng.randint(0, 2))) if not used else [])
            elif step < 0.6 and known:
                gone = rng.choice(known)
                v.delete_turn(next(c for c in "abcd" if gone in (held(v, c) or [])), gone)
            elif step < 0.8:
                backups.append((v.export(), restricted(v)))
            elif backups:
                backup, theirs = rng.choice(backups)
                before, here = restricted(v), set(known)
                v.restore_trusted(backup)
                now = {t for c in "abcd" for t in (held(v, c) or [])}
                assert (before | theirs - here) & now <= restricted(v), seed


def test_an_answer_older_than_a_correction_is_marked_as_the_old_version(tmp_path, monkeypatch):
    """Ten was corrected to noon. The old answer may still travel, in a quotation or as history, but never as current."""
    calls = fake(monkeypatch)
    v = vault(tmp_path, "workshop")
    ten = v.add("The quasar workshop starts at ten.")["id"]
    turn(v, "old", "t1", "When is the quasar workshop?", "It starts at ten.", used=[ten])
    turn(v, "old", "t2", "And where is the quasar workshop?", "In the hall.")
    before = mapped_recall(v)
    assert before and not any(r["outdated"] for r in before)
    noon = v.add("The quasar workshop starts at noon.", supersedes_id=ten)["id"]
    after = mapped_recall(v)
    assert {r["turn_id"] for r in after if r["outdated"]} == {"t1", "t2"}                    # t2 rests on t1
    monkeypatch.setattr(store, "stamp", lambda: "2099-01-01T00:00:00+00:00")                 # not within the same second
    turn(v, "old", "t3", "Is the quasar workshop at noon?", "Yes, at noon.", used=[noon])
    with client(v) as c:
        plan, body = mapped(c, "When does the quasar workshop start?", "other", recall=True)
        sent = plan["outbound"]["messages"][-1]["content"]
        assert "starts at noon" in sent and "corrected_since" in sent
        history = [{"role": r, "content": x, **({"provider": "kimi"} if r == "assistant" else {})} for r, x in (
            ("user", "When is the quasar workshop?"), ("assistant", "It starts at ten."), ("user", "And where is the quasar workshop?"),
            ("assistant", "In the hall."), ("user", "Is the quasar workshop at noon?"), ("assistant", "Yes, at noon."))]
        plan, body = mapped(c, "So when is it?", "old", conversation={"history": history})
        replies = [m["content"] for m in plan["outbound"]["messages"] if m["role"] == "assistant"]
        assert [context.OUTDATED_REPLY in r for r in replies] == [True, True, False]
        assert c.post("/api/ask", json=body).status_code == 200 and context.OUTDATED_REPLY in str(calls[-1])


def mapped_recall(v):
    with client(v) as c:
        return mapped(c, "When does the quasar workshop start?", "other", recall=True)[0]["recall"]["included"]


@pytest.mark.parametrize("with_files", [True, False])
def test_an_exchange_that_may_not_leave_is_not_written_again_by_a_cloud_model(tmp_path, monkeypatch, with_files):
    calls = fake(monkeypatch)
    v = vault(tmp_path, "again")
    note = v.add("indigo tulip", "sensitive")["id"]
    turn(v, "a", "l", used=[note], kind="local")
    from test_pr36_audit_round3 import turn as turn_with
    f = {"name": "agenda.txt", "kind": "text", "text": "morrow fieldtrip", "note": "", "number": 1}
    turn_with(v, "a", "t", "Summarize", "Agenda.", files=[f])
    v.delete_turn("a", "l")
    assert restricted(v) == {"t"}
    with client(v) as c:
        plan, body = mapped(c, "Summarize", "a", replaces="t", **({"files": [f]} if with_files else {}))
        assert plan["disclosure"]["blocked"]["code"] == "restricted_history"
        assert c.post("/api/ask", json={**body, "turn_id": "n"}).status_code == 403
        plan, _ = mapped(c, "Summarize", "a", files=[f])                                     # the same file, sent as new
        assert plan["disclosure"]["blocked"]["code"] == "restricted_history"
        assert c.delete("/api/conversations/a/turns/t").json() == {"deleted": True, "restricted": True}
        plan, _ = mapped(c, "Summarize", "a", replaces="t")                                  # removed meanwhile
        assert plan["disclosure"]["blocked"]["code"] == "unsaved_history" and not calls


def test_every_removal_is_counted_once_for_other_pages_and_named_to_the_one_that_made_it(tmp_path):
    v = vault(tmp_path, "count")
    note = v.add("zirconium")["id"]
    for n in range(4):
        turn(v, f"c{n}", f"t{n}", used=[note] if n == 3 else ())
    with client(v) as c:
        assert c.get("/api/changes").json() == {"changes": 0}
        answers = [c.delete("/api/conversations/c0"), c.delete("/api/conversations/c1/turns/t1"), c.delete(f"/api/memories/{note}")]
        assert [(a.status_code, a.headers["x-sovereign-changes"]) for a in answers] == [(200, "1"), (200, "2"), (200, "3")]
        store.Vault(v.path).delete_turn("c2", "t2")                                          # another program
        assert c.get("/api/changes").json() == {"changes": 4}
        assert "x-sovereign-changes" not in c.delete("/api/conversations/none").headers
        assert TestClient(c.app, base_url="http://127.0.0.1", headers={}).get("/api/changes", headers={"Authorization": ""}).status_code == 401


def test_asking_for_changes_does_not_keep_a_session_open():
    now = [0.0]
    a = access.Access("s" * 40, clock=lambda: now[0])
    token = "Bearer " + a.open()
    now[0] = access.IDLE_SECONDS - 1
    assert a.allows(token, use=False)
    now[0] += 2
    assert not a.allows(token, use=False) and not a.allows(token)


def test_a_searcher_without_a_limit_of_its_own_is_ended_and_every_query_is_listed():
    found = []

    async def call(messages, profile):
        if profile.get("web"):
            for n in range(100):
                found.append(n)
                yield {"type": "tool", "query": f"query {n}"}
        elif len(messages[-1]["content"]) < 10_000 and "RESEARCH FINDINGS" not in messages[-1]["content"]:
            yield {"type": "delta", "text": block("Everything")}
        yield {"type": "done", "complete": True}

    async def read():
        return [e async for e in research.run(call, research_request(), {"research": {"rounds": [1], "searcher": {"web": True}}},
                                              providers.ProviderError)]
    with pytest.raises(providers.ProviderError, match="more searches than"):
        asyncio.run(read())
    assert len(found) == web.MAX_TOOL_CALLS + 1
    tasks = [{"title": "t", "task": f"Part {n}", "state": "done", "queries": [f"{n}-{i}" for i in range(web.MAX_TOOL_CALLS)]} for n in range(9)]
    lines = research._listed(tasks)
    assert len(lines) == 9 * (web.MAX_TOOL_CALLS + 1) <= web.MAX_QUERIES and not any(x.startswith("Not listed") for x in lines)
