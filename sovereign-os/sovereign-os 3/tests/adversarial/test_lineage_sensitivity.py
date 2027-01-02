"""Lineage sensitivity (ADR-0007, D15): the acceptance matrix of its §15 and §15.1. Synthetic data only.

`reference` below is an independent transcription of the normative §4.4 definition. Everything the application
derives, on every path that reads it, must equal it. Providers are mocked and record every call.
"""
from contextlib import contextmanager
import json
import random
import sqlite3

from fastapi.testclient import TestClient
import pytest

from sovereign import claims as rules
from sovereign import context, providers, store
from sovereign.app import create_app
from sovereign.store import Vault, evidence_hash, evidence_set_digest

T = "2026-10-01T00:00:00+00:00"
Q = "What about the Kestrel ledger?"
OK, OWN, EVIDENCE = ("private", None), ("sensitive", "own"), ("sensitive", "evidence")
ACTIVE, LINEAGE, UNRESOLVED = (("sensitive", b) for b in ("active_with_correction", "lineage", "lineage_unresolved"))
L = context.POLICY.max_lineage_depth


# --- The normative reference (§4.4) ---------------------------------------------------------------------

def reference(kind, items, item_id, limit):
    """`items`: id -> {"own": bool, "pointer": stored value, "active": bool}."""
    def active_with_correction(i):
        return kind == "record" and items[i]["active"] and any(
            isinstance(o["pointer"], str) and o["pointer"] == i and other != i for other, o in items.items())
    x = items[item_id]
    if not x["own"]:
        return "sensitive", "own" if kind == "record" else "evidence"
    if active_with_correction(item_id):
        return ACTIVE
    visited, walked, ending, current = {item_id}, [], "root", x
    while current["pointer"] is not None:
        pointer = current["pointer"]
        if not isinstance(pointer, str) or len(walked) == limit or pointer not in items or pointer in visited:
            ending = "unresolved"
            break
        visited.add(pointer)
        walked.append(pointer)
        current = items[pointer]
    if any(not items[p]["own"] or active_with_correction(p) for p in walked):
        return LINEAGE
    return UNRESOLVED if ending == "unresolved" else OK


def vault_reference(vault, limit=L):
    """The reference pair of every record and claim, read straight from the tables."""
    db = sqlite3.connect(vault.path)
    db.row_factory = sqlite3.Row
    rows = {r["id"]: r for r in db.execute("SELECT * FROM records")}
    records = {i: {"own": r["sensitivity"] == "private", "pointer": r["supersedes_id"], "active": r["status"] == "active"}
               for i, r in rows.items()}
    pairs = {("record", i): reference("record", records, i, limit) for i in records}
    sets = {r["claim_id"]: (r["link_count"], r["digest"]) for r in db.execute("SELECT * FROM claim_evidence_sets")}
    claims = {}
    for c in db.execute("SELECT * FROM claims").fetchall():
        links = {r["record_id"]: r["evidence_sha256"] for r in
                 db.execute("SELECT * FROM claim_sources WHERE claim_id=?", (c["id"],))}
        own = bool(links) and sets.get(c["id"]) == (len(links), evidence_set_digest(c["id"], links)) and all(
            rid in rows and rows[rid]["status"] in ("active", "superseded") and evidence_hash(rows[rid]) == pinned
            and pairs["record", rid] == OK for rid, pinned in links.items())
        claims[c["id"]] = {"own": own, "pointer": c["supersedes_id"], "active": False}
    pairs.update({("claim", i): reference("claim", claims, i, limit) for i in claims})
    db.close()
    return pairs


# --- Fixtures -------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "vault.db")))


@pytest.fixture
def vault(client):
    return client.app.state.vault


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(providers, "available", lambda: [{"id": "local", "ready": True}, {"id": "kimi", "ready": True}])
    monkeypatch.setattr(providers, "generate", lambda p, m, **kw: seen.append(m) or "Mocked answer")
    return seen


def rec(rid, label="private", supersedes=None, status="active", legacy=0, text=None):
    return {"id": rid, "content": text or f"Kestrel ledger note {rid}", "source": "manual", "sensitivity": label,
            "status": status, "created_at": T, "supersedes_id": supersedes, "legacy": bool(legacy)}


def cl(cid, sources, supersedes=None, status="approved", text=None):
    path = {"approved": ["proposed", "approved"], "proposed": ["proposed"],
            "superseded": ["proposed", "approved", "superseded"]}[status]
    hashes = {r["id"]: evidence_hash(r) for r in sources}
    return {"id": cid, "text": text or f"Kestrel ledger claim {cid}", "origin": "human", "status": status, "created_at": T,
            "supersedes_id": supersedes, "source_ids": list(hashes), "source_hashes": hashes,
            "history": [{"from_status": path[n - 1] if n else None, "to_status": s, "actor": "human", "note": None, "at": T}
                        for n, s in enumerate(path)],
            "evidence_set": {"link_count": len(hashes), "digest": evidence_set_digest(cid, hashes), "basis": "creation",
                             "note": None, "at": T}}


def restore(vault, records, claims=(), schema=store.MEMORY_EXPORT_SCHEMA):
    out = vault.restore_trusted({"schema": schema, "records": list(records), "tombstones": [], "claims": list(claims),
                                 "claim_tombstones": []})
    assert (out["imported"], out["records_skipped"]) == (len(records), 0), out
    assert out["claims_restored"] == len(claims), out
    return out


@contextmanager
def raw(vault, *pragmas):
    db = sqlite3.connect(vault.path, isolation_level=None)
    for pragma in pragmas:
        db.execute(f"PRAGMA {pragma}")
    try:
        yield db
    finally:
        db.close()


CHECKS_OFF = "ignore_check_constraints=ON"


def raw_record(db, r, legacy=0):
    db.execute("INSERT INTO records(id,content,source,sensitivity,status,created_at,supersedes_id,legacy) VALUES (?,?,?,?,?,?,?,?)",
               (*(r[k] for k in ("id", "content", "source", "sensitivity", "status", "created_at", "supersedes_id")), legacy))


def pairs(vault, limit=L):
    """Every item's pair on the compile path."""
    facts = vault.context_candidates(lambda text: (1, ()), [], 10**6, limit)
    return {(kind, i["id"]): (i["effective_sensitivity"], i["sensitivity_basis"])
            for kind, items in (("record", facts["records"]), ("claim", facts["claims"])) for i in items}


def check(vault, expected, limit=L):
    """The compile path gives `expected`, equals the reference, and so do the other access paths."""
    got = pairs(vault, limit)
    assert got == vault_reference(vault, limit)
    for key, want in expected.items():
        kind, item = key.split(":")
        assert got[kind, item] == want, key
    with vault.connection() as db:
        batch = store._Sensitivity(db, limit)
        assert batch.records([i for k, i in got if k == "record"]) == {i: p for (k, i), p in got.items() if k == "record"}
        assert batch.claims([i for k, i in got if k == "claim"]) == {i: p for (k, i), p in got.items() if k == "claim"}
        for (kind, item), want in got.items():     # one at a time, as the correction check asks
            one = store._Sensitivity(db, limit)
            assert (one.records if kind == "record" else one.claims)([item])[item] == want


def note(client, text="Kestrel ledger note", label="private"):
    r = client.post("/api/memories", json={"content": text, "sensitivity": label})
    assert r.status_code == 201, r.text
    return r.json()


def correct(client, rid, text="Kestrel ledger note, corrected", **body):
    return client.post(f"/api/memories/{rid}/correct", json={"content": text, **body})


def approve(client, sources, text="Kestrel ledger claim"):
    c = client.post("/api/claims", json={"text": text, "source_ids": [s["id"] for s in sources]}).json()
    r = client.post(f"/api/claims/{c['id']}/approve", json={"confirm": True, "expected_status": "proposed"})
    assert r.status_code == 200, r.text
    return r.json()


def supersede(client, cid, sources, text="Kestrel ledger claim, replaced"):
    r = client.post(f"/api/claims/{cid}/supersede", json={"confirm": True, "expected_status": "approved", "text": text,
                                                         "source_ids": [s["id"] for s in sources]})
    assert r.status_code == 200, r.text
    new = r.json()["replacement"]
    return client.post(f"/api/claims/{new['id']}/approve", json={"confirm": True, "expected_status": "proposed"}).json()


def preview(client, provider="kimi", pins=(), question=Q):
    r = client.post("/api/context/compile", json={"question": question, "provider": provider, "source_ids": list(pins)})
    assert r.status_code == 200, r.text
    return r.json()


def ask(client, plan, provider="kimi", pins=(), question=Q):
    return client.post("/api/ask", json={"question": question, "provider": provider, "source_ids": list(pins),
                                         "approve_cloud_disclosure": True, "context_token": plan["context_token"]})


def ids(plan, part="included"):
    return {i["id"] for i in plan[part]}


def cloud_excludes(client, calls, *denied):
    """Cloud plans exclude these as `sensitive_cloud`, local ones include them, and pinning a record is refused."""
    plan = preview(client)
    why = {e["id"]: e for e in plan["excluded"]}
    assert not ids(plan) & set(denied) and all("sensitive_cloud" in why[d]["reasons"] for d in denied)
    assert all(i["sensitivity"] == "private" for i in plan["included"] + plan["outbound"]["items"])
    before = len(calls)
    for d in denied:
        if why[d]["type"] == "source":
            pinned = preview(client, pins=[d])
            assert pinned["disclosure"]["blocked"]["code"] == "sensitive_selected"
            refused = ask(client, pinned, pins=[d])
            assert refused.status_code == 403 and refused.json()["detail"] == context.SENSITIVE_SELECTED
    assert len(calls) == before


# --- A1: one resolver, equal to the reference ------------------------------------------------------------

def random_items(rng, n):
    names = [f"n{i}" for i in range(n)]
    shape = rng.random()
    items = {}
    for i, name in enumerate(names):
        roll = rng.random()
        pointer = (None if roll < .12 else "absent" if roll < .17 else rng.choice([b"n1", 7, 1.5]) if roll < .22
                   else names[i - 1] if i and shape < .6 else rng.choice(names))
        items[name] = {"own": rng.random() > .15, "pointer": pointer, "active": rng.random() < .15}
    return items


@pytest.mark.parametrize("kind", ["record", "claim"])
def test_a1_the_shared_resolver_equals_the_reference_on_random_graphs(kind):
    rng = random.Random(f"d15-{kind}")
    for _ in range(1500):
        items, limit = random_items(rng, rng.randint(1, 24)), rng.choice([0, 1, 2, 3, 5, 8, 30])
        if kind == "claim":
            for i in items.values():
                i["active"] = False
        nodes = {i: context.LineageNode(v["own"], v["pointer"], v["active"]) for i, v in items.items()}
        corrected = {v["pointer"] for i, v in items.items() if isinstance(v["pointer"], str) and v["pointer"] != i}
        resolver = context.SensitivityResolver("own" if kind == "record" else "evidence", nodes.get, corrected, limit)
        order = list(items) * 2
        rng.shuffle(order)
        for i in order:
            assert resolver.resolve(i) == reference(kind, items, i, limit), (items, i, limit)


def scrambled(vault, rng):
    """A vault holding arbitrary lineage no writer that respects the triggers could make (they are dropped)."""
    with raw(vault, CHECKS_OFF) as db:
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            db.execute(f"DROP TRIGGER {name}")
        records, claims = random_items(rng, rng.randint(2, 16)), random_items(rng, rng.randint(1, 12))
        rows = []
        for i, v in rng.sample(list(records.items()), len(records)):
            pointer = v["pointer"] if isinstance(v["pointer"], (str, type(None))) else "absent"
            r = rec(i, "private" if v["own"] else "sensitive", pointer, "active" if v["active"] else "superseded")
            raw_record(db, r)
            rows.append(r)
        good = rec("clean")
        raw_record(db, good)
        for i, v in rng.sample(list(claims.items()), len(claims)):
            pointer = v["pointer"] if isinstance(v["pointer"], (str, bytes, type(None))) else b"\x00\x01"
            sources = {r["id"]: evidence_hash(r) for r in ([good] if v["own"] else rng.sample(rows, 1))}
            if rng.random() < .1:
                sources["gone"] = None
            db.execute("INSERT INTO claims(id,text,origin,status,created_at,supersedes_id) VALUES (?,?,'human',?,?,?)",
                       (i, "claim " + i, rng.choice(rules.STATUSES), T, pointer))
            db.executemany("INSERT INTO claim_sources VALUES (?,?,?)", [(i, r, h) for r, h in sources.items()])
            if rng.random() > .15:
                digest = evidence_set_digest(i, sources) if rng.random() > .1 else "0" * 64
                db.execute("INSERT INTO claim_evidence_sets VALUES (?,?,?,'creation',NULL,?)", (i, len(sources), digest, T))


def test_a1_every_access_path_equals_the_reference_on_random_vaults(tmp_path):
    rng = random.Random("d15-vaults")
    for n in range(40):
        vault = Vault(str(tmp_path / f"{n}.db"))
        scrambled(vault, rng)
        for limit in (2, 5, L):
            check(vault, {}, limit)
        listed = {r["id"]: (r["effective_sensitivity"], r["sensitivity_basis"]) for r in vault.search("", 100)}
        want = vault_reference(vault)
        assert listed and all(want["record", i] == p for i, p in listed.items())


@pytest.mark.parametrize("length,expected", [(L - 1, OK), (L, OK), (L + 1, UNRESOLVED)])
@pytest.mark.parametrize("sensitive_root", [False, True])
def test_row8_the_bound_is_exact(vault, length, expected, sensitive_root):
    chain = [rec(f"r{n:05}", "sensitive" if sensitive_root and n == 0 else "private", f"r{n - 1:05}" if n else None,
                 "active" if n == length else "superseded") for n in range(length + 1)]
    restore(vault, chain)
    got = pairs(vault)
    # Reached at exactly L, a sensitive root restricts by name; one step further it is out of reach, still restricted.
    assert got["record", chain[-1]["id"]] == (LINEAGE if sensitive_root and length <= L else expected)
    assert vault.search("", 60)[0]["sensitivity_basis"] == got["record", chain[-1]["id"]][1]


# --- Rows 1 to 6: correction and supersession --------------------------------------------------------------

def test_row1_a_correction_never_lowers_the_restriction(client, vault):
    a = note(client, label="sensitive")
    before = vault.export()["records"]
    refused = correct(client, a["id"], sensitivity="private")
    assert (refused.status_code, refused.json()["detail"]) == (422, store.CORRECTION_RESTRICTED)
    assert a["id"] not in refused.text and vault.export()["records"] == before and vault.get(a["id"])
    b = correct(client, a["id"]).json()                                             # omitted: inherited
    assert b["sensitivity"] == "sensitive"
    assert correct(client, b["id"], sensitivity="sensitive").json()["sensitivity"] == "sensitive"
    for body, stored in (({}, "private"), ({"sensitivity": "private"}, "private"), ({"sensitivity": "sensitive"}, "sensitive")):
        p = note(client)
        assert correct(client, p["id"], **body).json()["sensitivity"] == stored
    assert correct(client, note(client)["id"], sensitivity="public").status_code == 422
    assert correct(client, "absent").status_code == 404


def test_rows2_3_and_11_a_stored_downgrade_stays_restricted_through_the_chain(client, vault, calls):
    a = note(client, label="sensitive")
    with raw(vault) as db:                                   # what a pre-D15 API stored
        raw_record(db, rec("b", supersedes=a["id"]))
        check(vault, {"record:b": LINEAGE})
        cloud_excludes(client, calls, "b")
        raw_record(db, rec("c", supersedes="b"))
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0] == 44 + 2 + 3   # + ADR-0014's and ADR-0022's
    check(vault, {"record:b": LINEAGE, "record:c": LINEAGE})
    cloud_excludes(client, calls, "c")
    assert "c" in ids(preview(client, "local")) and "c" in ids(preview(client, "local", pins=["c"]))
    assert ask(client, preview(client, "local"), "local").status_code == 200 and not calls
    assert correct(client, "c", sensitivity="private").status_code == 422
    assert correct(client, "c").json()["sensitivity"] == "sensitive"
    listed = client.get("/api/memories").json()["records"][0]                       # A3
    assert (listed["sensitivity"], listed["effective_sensitivity"], listed["sensitivity_basis"]) == ("sensitive", "sensitive", "own")


def test_a_correction_of_an_empty_legacy_id_is_never_an_unlinked_note(client, vault):
    restore(vault, [rec("", "sensitive", legacy=1)])
    refused = client.post("/api/memories//correct", json={"content": "restated", "sensitivity": "private"})
    assert refused.status_code == 422 and len(vault.export()["records"]) == 1


def test_rows4_5_supersession_never_erases_a_claims_restriction(client, vault, calls):
    secret, clean = note(client, "Kestrel ledger secret", "sensitive"), note(client, "Kestrel ledger clean")
    a = approve(client, [secret], "Kestrel ledger A")
    b = supersede(client, a["id"], [clean], "Kestrel ledger B")
    check(vault, {f"claim:{a['id']}": EVIDENCE, f"claim:{b['id']}": LINEAGE})
    assert b["authoritative"] and b["id"] in ids(preview(client, "local"))
    c = supersede(client, b["id"], [clean], "Kestrel ledger C")
    check(vault, {f"claim:{c['id']}": LINEAGE})
    cloud_excludes(client, calls, c["id"])
    local = {i["id"]: i for i in preview(client, "local")["included"]}
    assert local[c["id"]]["role"] == "approved_memory" and local[c["id"]]["sensitivity_basis"] == "lineage"


@pytest.mark.parametrize("own", ["private", "sensitive"])
@pytest.mark.parametrize("before", ["private", "sensitive", "missing"])
def test_row6_own_and_lineage_combine_with_the_adr_precedence(vault, own, before):
    old = [] if before == "missing" else [rec("a", before, status="superseded")]
    b = rec("b", own, "a")
    good, bad, x = rec("good"), rec("bad", "sensitive"), rec("x")
    old_claim = [] if before == "missing" else [cl("ca", [good if before == "private" else bad], status="superseded")]
    restore(vault, old + [b, good, bad, x],
            old_claim + [cl("cb", [good if own == "private" else bad], "ca"), cl("laundered", [b, x])])
    lineage = {"private": OK, "sensitive": LINEAGE, "missing": UNRESOLVED}[before]
    want = lineage if own == "private" else OWN
    check(vault, {"record:b": want, "claim:cb": lineage if own == "private" else EVIDENCE,
                  "claim:laundered": OK if want == OK else EVIDENCE})               # G7


# --- Rows 7 to 9: missing, malformed and imported lineage -------------------------------------------------

def test_row7_a_missing_predecessor_fails_closed_and_the_stored_label_stays(client, vault):
    old, clean = note(client, "Kestrel ledger old"), note(client, "Kestrel ledger clean")
    a = approve(client, [old], "Kestrel ledger A")
    b = supersede(client, a["id"], [clean], "Kestrel ledger B")
    check(vault, {f"claim:{b['id']}": OK})
    assert client.delete(f"/api/memories/{old['id']}").status_code == 200           # (a) forgets A with its evidence
    check(vault, {f"claim:{b['id']}": UNRESOLVED})
    c = supersede(client, b["id"], [clean], "Kestrel ledger C")
    d = supersede(client, c["id"], [clean], "Kestrel ledger D")
    fresh = approve(client, [clean], "Kestrel ledger E")
    f = supersede(client, fresh["id"], [clean], "Kestrel ledger F")
    assert client.delete(f"/api/claims/{fresh['id']}").status_code == 200           # (b)
    check(vault, {f"claim:{d['id']}": UNRESOLVED, f"claim:{f['id']}": UNRESOLVED})
    r1 = note(client, "Kestrel ledger r1")
    r2 = correct(client, r1["id"]).json()
    vault.delete(r1["id"])                                                          # (c) an older revision
    restore(vault, [rec("dangling", supersedes="never-seen")])                      # (d)
    with raw(vault) as db:
        raw_record(db, rec("raw-dangling", supersedes="nothing"))                   # (e)
        raw_record(db, rec("near", "sensitive", "nothing-2", "superseded"))
        raw_record(db, rec("beyond", supersedes="near"))                            # companion: a reached one wins
        raw_record(db, rec("itself", "sensitive", "nothing-3"))
    check(vault, {f"record:{r2['id']}": UNRESOLVED, "record:dangling": UNRESOLVED, "record:raw-dangling": UNRESOLVED,
                  "record:beyond": LINEAGE, "record:itself": OWN})
    assert {r["id"]: r["sensitivity"] for r in vault.export()["records"]}["dangling"] == "private"


@pytest.mark.parametrize("sensitive_member", [False, True])
def test_row8_malformed_lineage_ends_and_fails_closed(vault, sensitive_member):
    label = "sensitive" if sensitive_member else "private"
    reached = LINEAGE if sensitive_member else UNRESOLVED
    old = dict(status="superseded", legacy=1)
    restore(vault, [rec("self", supersedes="self", **old),
                    rec("c1", label, "c3", **old), rec("c2", supersedes="c1", **old), rec("c3", supersedes="c2", **old),
                    rec("into", supersedes="c2", **old), rec("plain")])
    with raw(vault, CHECKS_OFF) as db:
        raw_record(db, rec("after-self", supersedes="self"), legacy=1)
        raw_record(db, rec("current", supersedes="into"))
        digest = evidence_hash(rec("plain"))
        for cid, pointer in (("loop", "loop"), ("blob", b"\xff\x01")):
            db.execute("INSERT INTO claims VALUES (?,?,'human','proposed',?,?)", (cid, "Kestrel " + cid, T, pointer))
            db.execute("INSERT INTO claim_sources VALUES (?,'plain',?)", (cid, digest))
            db.execute("INSERT INTO claim_evidence_sets VALUES (?,1,?,'creation',NULL,?)",
                       (cid, evidence_set_digest(cid, {"plain": digest}), T))
    check(vault, {"record:self": UNRESOLVED, "record:after-self": UNRESOLVED, "record:c1": OWN if sensitive_member else UNRESOLVED,
                  "record:c2": reached, "record:c3": reached, "record:into": reached, "record:current": reached, "record:plain": OK,
                  "claim:loop": UNRESOLVED, "claim:blob": UNRESOLVED})


def test_row9_an_untrusted_file_keeps_its_lineage_and_a_conflict_never_aborts(vault, tmp_path):
    secret, plain = rec("s", "sensitive", status="superseded"), rec("p")
    lone = rec("lone", supersedes="not-in-file")
    file = {"schema": store.MEMORY_EXPORT_SCHEMA, "records": [secret, rec("s2", supersedes="s"), lone, plain], "tombstones": [],
            "claims": [cl("old", [plain], status="superseded"), cl("new", [plain], "old"), cl("first", [plain]),
                       cl("on-live", [plain], "first"), cl("one", [plain], "shared"), cl("two", [plain], "shared")],
            "claim_tombstones": []}
    out = vault.import_untrusted(file)
    assert (out["imported"], out["claims_imported_as_proposed"], out["claims_skipped"]) == (4, 3, 3), out
    name = lambda i: str(store.uuid5(store.IMPORT_NAMESPACE, i))
    claims = {c["id"]: c for c in vault.list_claims()}
    assert set(claims) == {name("new"), name("first"), name("one")}
    assert claims[name("new")]["supersedes_id"] == name("old")
    assert all(c["status"] == "proposed" and c["origin"] == "imported" for c in claims.values())
    check(vault, {"record:s2": LINEAGE, "record:lone": UNRESOLVED, "record:p": OK, f"claim:{name('new')}": UNRESOLVED,
                  f"claim:{name('first')}": OK, f"claim:{name('one')}": UNRESOLVED})
    assert vault.import_untrusted(file)["claims_imported_as_proposed"] == 0          # repeatable
    again = Vault(str(tmp_path / "again.db"))                                        # a backup of it restores
    again.restore_trusted(vault.export())
    assert pairs(again) == pairs(vault)


# --- Rows 10, 12 to 16 and A2 to A7 -----------------------------------------------------------------------

def test_row10_no_cloud_plan_ever_includes_an_effectively_sensitive_item(tmp_path):
    rng, included = random.Random("d15-plans"), 0
    for n in range(25):
        vault = Vault(str(tmp_path / f"{n}.db"))
        scrambled(vault, rng)
        want = vault_reference(vault)
        for question in ("Kestrel ledger note", "claim n1 n2 n3"):
            plan = context.compile_context(vault, question, "openai", [])
            for i in plan.included:
                assert want["record" if i.candidate.type == "source" else "claim", i.candidate.id] == OK
                included += 1
    assert included > 25                                                             # the check is not vacuous


def forget_record_ancestor(client, vault):
    a = note(client, "Unrelated ancestor text")
    b = correct(client, a["id"], "Kestrel ledger b").json()
    return b, lambda: vault.delete(a["id"])


def forget_claim_ancestor(client, vault):
    clean = note(client, "Unrelated evidence text")
    a = approve(client, [clean], "Unrelated claim text")
    b = supersede(client, a["id"], [clean], "Kestrel ledger b")
    return b, lambda: vault.delete_claim(a["id"])


def forget_ancestors_evidence(client, vault):
    old, clean = note(client, "Unrelated old evidence"), note(client, "Unrelated evidence text")
    a = approve(client, [old], "Unrelated claim text")
    b = supersede(client, a["id"], [clean], "Kestrel ledger b")
    return b, lambda: vault.delete(old["id"])


@pytest.mark.parametrize("change", [forget_record_ancestor, forget_claim_ancestor, forget_ancestors_evidence])
@pytest.mark.parametrize("below_cutoff", [False, True])
def test_rows12_13_a_lineage_change_refuses_the_old_approval(client, vault, calls, change, below_cutoff):
    item, act = change(client, vault)
    if below_cutoff:                                       # 60 better matches of each kind
        filler = [rec(f"f{n:02}", text=f"Kestrel ledger what about filler {n}") for n in range(60)]
        restore(vault, filler, [cl(f"k{n:02}", [filler[n]], text=f"Kestrel ledger what about memory {n}") for n in range(60)])
    question = "Kestrel ledger filler memory" if below_cutoff else Q
    plan = preview(client, question=question)
    assert (item["id"] in ids(plan)) is not below_cutoff
    unrelated = note(client, "Nothing in common")
    assert preview(client, question=question)["context_token"] == plan["context_token"]          # control
    vault.delete(unrelated["id"])
    act()
    fresh = preview(client, question=question)
    assert (fresh["outbound"]["messages"] == plan["outbound"]["messages"]) is below_cutoff
    stale = ask(client, plan, question=question)
    assert (stale.status_code, stale.json()["detail"]) == (409, context.CHANGED) and not calls
    assert ask(client, fresh, question=question).status_code == 200 and len(calls) == 1


def test_row12_pins_the_policy_version_and_a_change_beyond_a_nearer_restriction(client, vault, calls):
    b, act = forget_record_ancestor(client, vault)
    plan = preview(client, pins=[b["id"]])
    act()
    assert ask(client, plan, pins=[b["id"]]).status_code == 403
    v0 = context.compile_context(vault, Q, "kimi", [], context.ContextPolicy(version="sovereign.context.v0"))
    assert client.post("/api/ask", json={"question": Q, "provider": "kimi", "approve_cloud_disclosure": True,
                                         "context_token": v0.context_token}).status_code == 409
    assert v0.context_token != context.compile_context(vault, Q, "kimi", []).context_token
    restore(vault, [rec("far", status="superseded", text="Unrelated"), rec("near", "sensitive", "far", "superseded", text="Unrelated 2"),
                    rec("tip", supersedes="near")])
    plan = preview(client)
    vault.delete("far")
    check(vault, {"record:tip": LINEAGE})
    assert preview(client)["context_token"] == plan["context_token"]                 # the same pair: still valid
    refused = {client.post("/api/ask", json={"question": Q, "provider": "kimi", **body}).status_code
               for body in ({}, {"approve_cloud_disclosure": True})}
    assert refused == {403, 428} and not calls


def test_row15_authority_and_support_are_untouched(client, vault):
    a = note(client, label="sensitive")
    c = approve(client, [a])
    with raw(vault) as db:
        raw_record(db, rec("b", supersedes=a["id"]))
    for x in vault.list_claims():
        states = [s["state"] for s in x["sources"]]
        assert x["support"] == rules.support_of(states) == "stale"
        assert x["authoritative"] == rules.is_authoritative(x["status"], x["support"], x["integrity"])
        assert "effective_sensitivity" not in x
    assert set(vault.forget_preview("b")) == {"record_id", "impact_token", "records_forgotten", "claims_forgotten", "records", "claims",
                                              "exchanges_forgotten", "conversations_affected", "exchange_ids", "exchanges_kept",
                                              "exchanges_kept_similar", "titles_cleared"}
    assert vault.forget_preview("b")["claims"][0]["id"] == c["id"]


def test_row16_forget_keeps_nothing_and_releases_nothing(client, vault):
    with raw(vault) as db:
        schema = sorted(db.execute("SELECT type, name, sql FROM sqlite_master").fetchall(), key=str)
    a = note(client, "CANARY-7F3 private wording")
    b = correct(client, a["id"], "Kestrel ledger b").json()
    vault.delete(a["id"])
    with raw(vault) as db:
        assert sorted(db.execute("SELECT type, name, sql FROM sqlite_master").fetchall(), key=str) == schema
        assert "CANARY-7F3" not in "\n".join(db.iterdump())
    assert "CANARY-7F3" not in json.dumps(vault.export())
    check(vault, {f"record:{b['id']}": UNRESOLVED})


def test_a2_the_basis_stays_local(client, vault, calls):
    restore(vault, [rec("anc", "sensitive", status="superseded"), rec("tip", supersedes="anc"), rec("gap", supersedes="ghost-id"),
                    rec("fine")])
    plan = preview(client)
    assert ids(plan) == {"fine"} and {e["sensitivity_basis"] for e in plan["excluded"]} == {"own", "lineage", "lineage_unresolved"}
    assert ask(client, plan).status_code == 200
    sent = json.dumps([plan["outbound"], calls])
    for word in (*context.SENSITIVITY_BASES[2:], "sensitivity_basis", "anc", "tip", "ghost-id"):
        assert f'"{word}"' not in sent and f" {word} " not in sent
    for fixed in (context.SENSITIVE_SELECTED, store.CORRECTION_RESTRICTED, context.RESTRICTED_HISTORY):
        assert "ghost" not in fixed and not any(b in fixed for b in context.SENSITIVITY_BASES[2:])


def test_a4_an_unlinked_restatement_is_residual_r1_not_declassification(client, vault):
    note(client, "Kestrel ledger total is 12", "sensitive")
    copy = note(client, "Kestrel ledger total is 12")
    assert ids(preview(client)) == {copy["id"]}                                      # documented limitation


def test_a5_an_unconfirmed_predecessor_cannot_vouch(vault, tmp_path):
    good = rec("good")
    chain = [cl("a", [good], status="superseded"), cl("b", [good], "a")]
    restore(vault, [good], chain)
    check(vault, {"claim:a": OK, "claim:b": OK})
    older = Vault(str(tmp_path / "older.db"))
    restore(older, [good], [{k: v for k, v in c.items() if k != "evidence_set"} for c in chain], "sovereign.v0.records.2")
    good_id = next(c for c in older.list_claims() if c["id"] == "b")
    older.revalidate_claim("b", [{"id": "good", "evidence_sha256": good_id["source_hashes"]["good"]}])
    check(older, {"claim:a": EVIDENCE, "claim:b": LINEAGE})


@pytest.mark.parametrize("linked", [False, True])
def test_a7_evidence_set_integrity_is_bound_below_the_cutoff(client, vault, calls, linked):
    source = rec("src", text="Kestrel ledger source")
    claims = [cl(f"k{n:02}", [source], text=("Unrelated words" if linked else "Kestrel ledger memory") + f" {n}") for n in range(60)]
    low = cl("z-low", [source], text="Unrelated words" if linked else "Kestrel")
    restore(vault, [source], [{k: v for k, v in low.items() if k != "evidence_set"}], "sovereign.v0.records.2")
    vault.restore_trusted({"schema": store.MEMORY_EXPORT_SCHEMA, "records": [], "tombstones": [], "claims": claims, "claim_tombstones": []})
    plan = preview(client)
    assert "z-low" not in ids(plan) | ids(plan, "excluded")
    with raw(vault) as db:
        db.execute("INSERT INTO claim_evidence_sets VALUES ('z-low',1,?,'revalidation',NULL,?)", ("0" * 64, T))
    assert next(c for c in vault.list_claims() if c["id"] == "z-low")["integrity"] == "mismatch"
    fresh = preview(client)
    assert fresh["outbound"]["messages"] == plan["outbound"]["messages"]
    assert ask(client, plan).status_code == 409 and not calls
    assert ask(client, fresh).status_code == 200


# --- A8, A9 and §15.1: an active record with a stored correction ------------------------------------------

def e1(label_b="private"):
    return [rec("a", legacy=1), rec("b", label_b, "a", legacy=1)]


def e3a(legacy=0):
    return [rec("a", legacy=1), rec("b", supersedes="a", status="superseded", legacy=1),
            rec("c", supersedes="b", status="superseded", legacy=legacy), rec("d", supersedes="c", legacy=legacy)]


def e4():
    return [rec("a", legacy=1), rec("s1", "sensitive", "a", legacy=1), rec("s2", supersedes="a", legacy=1)]


SCENARIOS = {
    "E1": (e1(), {"record:a": ACTIVE, "record:b": LINEAGE}, ["a", "b"]),
    "A8": (e1("sensitive"), {"record:a": ACTIVE, "record:b": OWN}, ["a", "b"]),
    "E3-A": (e3a(), {"record:a": ACTIVE, "record:b": LINEAGE, "record:c": LINEAGE, "record:d": LINEAGE}, ["a", "d"]),
    "E3-A all legacy": (e3a(1), {"record:a": ACTIVE, "record:b": LINEAGE, "record:c": LINEAGE, "record:d": LINEAGE}, ["a", "d"]),
    "E4": (e4(), {"record:a": ACTIVE, "record:s1": OWN, "record:s2": LINEAGE}, ["a", "s1", "s2"]),
    "E5": ([rec("a", status="superseded"), rec("b", supersedes="a", status="superseded"), rec("c", supersedes="b")],
           {"record:a": OK, "record:b": OK, "record:c": OK}, []),
    "E5 legacy": ([rec("a", status="superseded", legacy=1), rec("b", supersedes="a", legacy=1)], {"record:a": OK, "record:b": OK}, []),
    "E6": ([rec("a", status="superseded"), rec("b", "sensitive", "a")], {"record:a": OK, "record:b": OWN}, ["b"]),
}


@pytest.mark.parametrize("name", SCENARIOS)
def test_e_scenarios_in_every_build_order_with_a_claim_on_each_record(name, tmp_path, calls):
    records, expected, denied = SCENARIOS[name]
    rng = random.Random(name)
    for order in (records, records[::-1], rng.sample(records, len(records))):         # E7(a), E12
        client = TestClient(create_app(str(tmp_path / f"{rng.random()}.db")))
        vault = client.app.state.vault
        extra = rec("unrelated", text="Kestrel ledger unrelated evidence")
        restore(vault, [*order, extra], [cl("x-" + r["id"], [r]) for r in records])  # E2, E8
        check(vault, {**expected, **{f"claim:x-{key[7:]}": OK if want == OK else EVIDENCE for key, want in expected.items()}})
        assert {r["id"]: (r["status"], r["sensitivity"]) for r in vault.export()["records"] if r["id"] != "unrelated"} == \
            {r["id"]: (r["status"], r["sensitivity"]) for r in records}
        live = {r["id"] for r in records if r["status"] == "active"}
        local = preview(client, "local")
        assert live | {"x-" + i for i in live} <= ids(local)                         # E11: authority and local use
        assert {c["id"] for c in vault.list_claims() if c["authoritative"]} == {"x-" + i for i in live}
        cloud_excludes(client, calls, *denied, *("x-" + d for d in denied))
        assert live - set(denied) <= ids(preview(client))
        if name.startswith("E1"):
            z = supersede(client, "x-a", [extra], "Kestrel ledger Z")
            check(vault, {f"claim:{z['id']}": LINEAGE})                              # E8
        if name == "E3-A":
            assert correct(client, "d", sensitivity="private").status_code == 422
    assert not calls


def test_e3b_api_corrections_of_an_anomalous_record_are_stored_sensitive(client, vault, calls):
    restore(vault, e1())
    assert correct(client, "a").status_code == 422                                   # unchanged: already corrected
    refused = correct(client, "b", sensitivity="private")
    assert (refused.status_code, refused.json()["detail"]) == (422, store.CORRECTION_RESTRICTED) and vault.get("b")
    c = correct(client, "b", "Kestrel ledger C").json()
    on_c = approve(client, [c], "Kestrel ledger on C")
    d = correct(client, c["id"], "Kestrel ledger D", sensitivity="sensitive").json()
    on_d = approve(client, [d], "Kestrel ledger on D")
    assert c["sensitivity"] == d["sensitivity"] == "sensitive" and correct(client, "b").status_code == 404
    check(vault, {f"record:{c['id']}": OWN, f"record:{d['id']}": OWN, f"claim:{on_c['id']}": EVIDENCE, f"claim:{on_d['id']}": EVIDENCE})
    assert {x["id"]: x["support"] for x in vault.list_claims()} == {on_c["id"]: "stale", on_d["id"]: "supported"}
    cloud_excludes(client, calls, d["id"], on_d["id"])


def test_e7_import_refuses_the_shape_and_a_forged_legacy_flag_does_not_hide_it(client, vault):
    payload = {"schema": store.MEMORY_EXPORT_SCHEMA, "records": [{**r, "legacy": False} for r in e1()], "tombstones": [], "claims": [],
               "claim_tombstones": []}
    assert client.post("/api/import", json=payload).status_code == 422 and not vault.export()["records"]
    a = note(client)
    with raw(vault, CHECKS_OFF) as db:
        raw_record(db, rec("b", supersedes=a["id"]), legacy=2)
    assert vault.get(a["id"])["status"] == "active"
    check(vault, {f"record:{a['id']}": ACTIVE, "record:b": LINEAGE})


def test_e9_the_anomaly_is_bound_below_the_cutoff_and_blocks_a_pin(client, vault, calls):
    base = rec("base", legacy=1, text="Kestrel")
    filler = [rec(f"f{n:02}", text=f"Kestrel ledger filler {n}") for n in range(60)]
    restore(vault, [base, *filler], [cl("on-base", [base], text="Kestrel"),
                                     *(cl(f"k{n:02}", [filler[n]], text=f"Kestrel ledger memory {n}") for n in range(60))])
    plan, pinned = preview(client), preview(client, pins=["base"])
    assert not {"base", "on-base"} & (ids(plan) | ids(plan, "excluded"))
    restore(vault, [rec("late", supersedes="base", legacy=1, text="Unrelated")])
    fresh = preview(client)
    assert fresh["outbound"]["messages"] == plan["outbound"]["messages"]
    assert ask(client, plan).status_code == 409 and ask(client, pinned, pins=["base"]).status_code == 403 and not calls
    assert ask(client, fresh).status_code == 200
    check(vault, {"record:base": ACTIVE, "claim:on-base": EVIDENCE, "record:late": LINEAGE})
    with raw(vault) as db:
        db.execute("UPDATE records SET status='superseded' WHERE id='base'")          # the history becomes consistent
    check(vault, {"record:base": OK, "record:late": OK, "claim:on-base": OK})
    assert ask(client, fresh).status_code == 409


# --- P1 to P5: bounded, set-oriented reads ------------------------------------------------------------------

@contextmanager
def statements(vault, monkeypatch):
    seen, original = [], vault.connection

    @contextmanager
    def traced(write=False):
        with original(write) as db:
            db.set_trace_callback(seen.append)
            yield db
    monkeypatch.setattr(vault, "connection", traced)
    yield seen
    monkeypatch.setattr(vault, "connection", original)


def compile_cost(tmp_path, name, records, monkeypatch, claims=()):
    vault = Vault(str(tmp_path / f"{name}.db"))
    restore(vault, records, claims)
    with statements(vault, monkeypatch) as seen:
        context.compile_context(vault, Q, "openai", [])
    return vault, seen


def test_p1_p5_e12_lineage_adds_no_statement_to_a_compile(tmp_path, monkeypatch):
    n = 1000
    flat = [rec(f"r{i:04}") for i in range(n)]
    chain = [rec(f"r{i:04}", supersedes=f"r{i - 1:04}" if i else None, status="active" if i == n - 1 else "superseded") for i in range(n)]
    fan = [rec("r0000", legacy=1)] + [rec(f"r{i:04}", supersedes="r0000", legacy=1) for i in range(1, n)]
    under = [rec("r0000", legacy=1), rec("r0001", supersedes="r0000", status="superseded", legacy=1)] + [
        rec(f"r{i:04}", supersedes=f"r{i - 1:04}", status="active" if i == n - 1 else "superseded") for i in range(2, n)]
    costs = {}
    for name, records in (("flat", flat), ("chain", chain), ("fan", fan), ("under", under)):
        vault, seen = compile_cost(tmp_path, name, records, monkeypatch)
        costs[name] = len(seen)
        got = pairs(vault)
        if name in ("fan", "under"):
            assert got["record", "r0000"] == ACTIVE and all(got["record", r["id"]] == LINEAGE for r in records[1:])
    assert len(set(costs.values())) == 1, costs


def test_p2_shared_claim_ancestors_are_read_once(tmp_path, monkeypatch):
    # 50 relevant claims cannot share a direct predecessor (claims are linear), so their one chain is shared instead.
    good = rec("good", text="Unrelated evidence")
    chain = [cl(f"c{i:04}", [good], f"c{i - 1:04}" if i else None, "approved" if i == 349 else "superseded",
                "Unrelated" if i < 300 else None) for i in range(350)]
    vault, seen = compile_cost(tmp_path, "shared", [good], monkeypatch, chain)
    batched = [s for s in seen if "FROM claim_sources WHERE claim_id IN" in s]
    assert len(batched) == 1 and not any("claim_events" in s and "c0100" in s for s in seen)
    assert pairs(vault)["claim", "c0349"] == OK


def test_p3_no_walk_examines_more_than_the_bound():
    nodes = {str(i): context.LineageNode(True, str(i - 1) if i else None) for i in range(L + 500)}
    looked = []
    resolver = context.SensitivityResolver("own", lambda i: looked.append(i) or nodes.get(i))
    assert resolver.resolve(str(L + 499)) == UNRESOLVED
    assert len(set(looked)) <= L + 2                         # the item itself and at most L + 1 predecessors
    looked.clear()
    for i in reversed(range(L + 499)):                       # every other item, newest first: linear, not quadratic
        assert resolver.resolve(str(i)) == (OK if i <= L else UNRESOLVED)
    assert len(looked) < 12 * len(nodes)


@pytest.mark.parametrize("sensitive_root", [False, True])
def test_p4_the_correction_check_is_bounded(client, vault, monkeypatch, sensitive_root):
    chain = [rec(f"r{n:05}", "sensitive" if sensitive_root and n == 0 else "private", f"r{n - 1:05}" if n else None,
                 "active" if n == L else "superseded") for n in range(L + 1)]
    restore(vault, chain)
    with statements(vault, monkeypatch) as seen:
        assert correct(client, chain[-1]["id"], sensitivity="private").status_code == (422 if sensitive_root else 200)
    assert sum("SELECT id, supersedes_id, sensitivity, status" in s for s in seen) <= L + 1


# --- Saved conversations: recall and history carry what replies were written from -------------------------

def turn(vault, conversation, tid, items=(), message=None, reply=None, **extra):
    out = vault.record_turn(conversation, tid, kind=extra.pop("kind", "cloud"), message=message or f"Kestrel ledger asked {tid}",
                            reply=reply or f"Kestrel ledger answered {tid}", provider="kimi", model="m", reported_model=None,
                            usage=None, items=[{"id": i, "type": t, "role": None, "label": None, "pinned": False} for t, i in items], **extra)
    assert out["stored"], out


def restricted(vault, exclude=None):
    return {t["id"]: t["restricted"] for t in vault.recall_turns(exclude, 100)}


def test_recall_uses_the_same_effective_rule_as_the_compiler(client, vault, tmp_path):
    good, secret = rec("good"), rec("secret", "sensitive", status="superseded")
    down, gap = rec("down", supersedes="secret"), rec("gap", supersedes="ghost")
    records = [good, secret, down, gap, *e1()]
    claims = [cl("fine", [good]), cl("launders", [down]), cl("old", [secret], status="superseded"), cl("heir", [good], "old"),
              cl("lost", [good]), cl("unproven", [good])]
    del claims[-1]["evidence_set"]
    restore(vault, records, claims)
    assert next(c for c in vault.list_claims() if c["id"] == "unproven")["integrity"] == "unconfirmed"
    want = vault_reference(vault)
    for kind, item in want:
        turn(vault, f"conv-{kind}-{item}", f"t-{kind}-{item}", [("claim" if kind == "claim" else "source", item)])
    turn(vault, "conv-none", "t-none")
    got = restricted(vault)
    assert got.pop("t-none") is False
    assert got == {f"t-{kind}-{item}": pair != OK for (kind, item), pair in want.items()}
    assert not got["t-claim-fine"] and got["t-claim-heir"] and got["t-claim-launders"] and got["t-claim-unproven"]
    shown = vault.get_conversation("conv-claim-heir")["turns"][0]["included"][0]     # _hydrate: never a default label
    assert (shown["sensitivity"], shown["sensitivity_basis"]) == LINEAGE
    plan = client.post("/api/context/compile", json={"question": "Kestrel ledger asked answered", "provider": "kimi",
                                                     "conversation": {"history": []}, "conversation_id": "new"}).json()
    assert {r["turn_id"] for r in plan["recall"]["included"]} <= {t for t, r in got.items() if not r} | {"t-none"}
    assert {r["reason"] for r in plan["recall"]["excluded"] if got.get(r["turn_id"])} == {"sensitive_cloud"}


def test_a_claim_that_loses_a_committed_link_restricts_its_exchange(vault):
    good = rec("good")
    restore(vault, [good, rec("two")], [cl("c", [good, rec("two")])])
    turn(vault, "one", "t1", [("claim", "c")])
    assert restricted(vault) == {"t1": False}
    with raw(vault) as db:
        db.execute("DROP TRIGGER claim_sources_fixed_delete")
        db.execute("DELETE FROM claim_sources WHERE claim_id='c' AND record_id='two'")
    assert restricted(vault) == {"t1": True}                                         # integrity mismatch


def test_later_and_quoting_exchanges_inherit_the_restriction(vault):
    restore(vault, [rec("old", status="superseded", text="Unrelated"), rec("item", supersedes="old")])
    turn(vault, "one", "t0")
    turn(vault, "one", "t1", [("source", "item")])
    turn(vault, "one", "t2")                                                          # written with t1 in its history
    turn(vault, "two", "u1", recalled=[{"turn_id": "t2", "label": "C1"}])             # quotes t2
    turn(vault, "local", "v1", [("source", "item")], kind="local")
    turn(vault, "local", "v2")
    assert not any(restricted(vault).values())
    vault.delete_turn("one", "t1")                                                    # t2 still rests on `item`
    vault.delete("old")
    assert restricted(vault) == {"t0": False, "t2": True, "u1": True, "v2": False}
    vault.delete("item")                                                              # and Forget reaches all of it
    assert restricted(vault) == {"t0": False}


def test_exchanges_saved_before_the_references_were_inherited_are_restricted_by_position(vault):
    restore(vault, [rec("item", supersedes="ghost")])
    turn(vault, "one", "t1", [("source", "item")])
    turn(vault, "one", "t2")
    with raw(vault) as db:
        db.execute("DELETE FROM conversation_turn_refs WHERE turn_id='t2'")
    assert restricted(vault) == {"t1": True, "t2": True}


@pytest.mark.parametrize("named", [True, False])
def test_a_restricted_reply_is_never_sent_again_as_history(client, vault, calls, named):
    a = note(client, "Unrelated ancestor text")
    b = correct(client, a["id"], "Kestrel ledger b").json()
    reply = "Kestrel ledger answer. " * 900                                          # over 16,000: shortened when resent
    turn(vault, "chat", "t1", [("source", b["id"])], "Kestrel ledger?", reply)
    history = [{"role": "user", "content": "Kestrel ledger?"}, {"role": "assistant", "content": reply[:15_000], "provider": "kimi"}]
    body = {"question": "And then?", "provider": "kimi", "conversation": {"history": history}, **({"conversation_id": "chat"} if named else {})}
    plan = client.post("/api/context/compile", json=body).json()
    assert (plan["disclosure"]["blocked"] or {}).get("code") == (None if named else "unsaved_history")
    vault.delete(a["id"])
    blocked = client.post("/api/context/compile", json=body).json()["disclosure"]["blocked"]
    assert blocked == {"code": "restricted_history", "ids": ["t1"], "detail": context.RESTRICTED_HISTORY}
    refused = client.post("/api/ask", json={**body, "approve_cloud_disclosure": True, "context_token": plan["context_token"]})
    assert (refused.status_code, refused.json()["detail"]) == (403, context.RESTRICTED_HISTORY) and not calls
    local = client.post("/api/context/compile", json={**body, "provider": "local"}).json()
    assert local["disclosure"]["blocked"] is None
    other = {**body, "conversation": {"history": [{"role": "user", "content": "Kestrel ledger?"},
                                                  {"role": "assistant", "content": "Another answer", "provider": "kimi"}]}}
    blocked = client.post("/api/context/compile", json=other).json()["disclosure"]["blocked"]
    assert blocked["code"] == "unsaved_history"         # nothing says what it was written from


def rests_on(turns, bad, forget=False):
    """Independent reference: `turns` is id -> (conversation, cloud, quoted ids), in the order they were saved."""
    def restricted(t):
        conversation, _, quoted = turns[t]
        before = [o for o in list(turns)[:list(turns).index(t)] if turns[o][0] == conversation and (turns[o][1] or forget)]
        return t in bad or any(restricted(q) for q in quoted) or ((turns[t][1] or forget) and bool(before) and restricted(before[-1]))
    return {t: restricted(t) for t in turns if turns[t][1] or forget}


@pytest.mark.parametrize("seed", range(25))
def test_deleting_exchanges_neither_frees_nor_restricts_what_rested_on_them(vault, seed):
    rng = random.Random(seed)
    restore(vault, [rec("old", status="superseded", text="Unrelated"), rec("item", supersedes="old"), rec("fine")])
    turns, bad = {}, set()
    for n in range(16):
        t, conversation, cloud = f"t{n}", f"c{rng.randrange(4)}", rng.random() < .8
        quoted = [q for q in turns if cloud and turns[q][0] != conversation and turns[q][1] and rng.random() < .15]
        uses = cloud and rng.random() < .2
        turn(vault, conversation, t, [("source", "item" if uses else "fine")], kind="cloud" if cloud else "local",
             recalled=[{"turn_id": q, "label": "C1"} for q in quoted])
        turns[t] = (conversation, cloud, quoted)
        bad |= {t} if uses else set()
    gone = {t for t in turns if rng.random() < .3}
    for t in gone:
        assert vault.delete_turn(turns[t][0], t)
    whole = f"c{rng.randrange(4)}"
    vault.delete_conversation(whole)
    survivors = {t for t in turns if turns[t][0] != whole} - gone
    assert not any(restricted(vault).values())                                        # deleting made nothing worse
    assert json.loads(json.dumps(vault.export()))["conversations"] is not None        # and the vault still backs up
    vault.delete("old")                                                               # `item` is now unverifiable
    assert restricted(vault) == {t: r for t, r in rests_on(turns, bad).items() if t in survivors}
    plan, expected = vault.forget_preview("item", everything=True), {t for t, r in rests_on(turns, bad, forget=True).items() if r and t in survivors}
    assert set(plan["exchange_ids"]) == expected and plan["exchanges_forgotten"] == len(expected)    # Forget's reach is kept
    shown = [q["turn_id"] for c in vault.list_conversations() for t in vault.get_conversation(c["id"])["turns"] for q in t["recalled"]]
    assert set(shown) <= {q for _, _, quoted in turns.values() for q in quoted}       # what was handed on is not shown as quoted


def test_removing_a_local_exchange_keeps_what_follows_within_forgets_reach_and_fails_closed(vault):
    restore(vault, [rec("secret", "sensitive")])
    turn(vault, "one", "t1", [("source", "secret")], kind="local")
    turn(vault, "one", "t2")
    assert restricted(vault) == {"t2": False}             # a local answer never travels, so it restricts nothing
    vault.delete_turn("one", "t1")
    assert restricted(vault) == {"t2": True}              # t2 now holds the reference for Forget, and that restricts it
    assert vault.forget_preview("secret")["exchanges_forgotten"] == 1


def test_restriction_follows_quotations_across_conversations_and_blocks_their_history(client, vault, calls):
    restore(vault, [rec("old", status="superseded", text="Unrelated"), rec("item", supersedes="old")])
    turn(vault, "one", "a1", [("source", "item")])
    turn(vault, "one", "a2")
    turn(vault, "two", "b1", recalled=[{"turn_id": "a2", "label": "C1"}])             # holds no reference to `item`
    turn(vault, "two", "b2")
    turn(vault, "three", "c1", recalled=[{"turn_id": "b2", "label": "C1"}])
    turn(vault, "four", "d1")
    with raw(vault) as db:
        assert db.execute("SELECT turn_id FROM conversation_turn_refs").fetchall() == [("a1",)]
    assert not any(restricted(vault).values())
    vault.delete("old")
    assert restricted(vault) == {"a1": True, "a2": True, "b1": True, "b2": True, "c1": True, "d1": False}
    for conversation, tid, expected in (("three", "c1", "restricted_history"), ("four", "d1", None)):
        history = [{"role": "user", "content": f"Kestrel ledger asked {tid}"},
                   {"role": "assistant", "content": f"Kestrel ledger answered {tid}", "provider": "kimi"}]
        plan = client.post("/api/context/compile", json={"question": "And?", "provider": "kimi", "conversation_id": conversation,
                                                         "conversation": {"history": history}}).json()
        assert (plan["disclosure"]["blocked"] or {}).get("code") == expected


@pytest.mark.parametrize("damage", ["DELETE FROM conversation_turns WHERE id='a1'",
                                    "UPDATE conversation_turns SET items='[' WHERE id='b1'",
                                    "UPDATE conversation_turns SET items='[1]' WHERE id='b1'",
                                    "UPDATE conversation_turns SET items='{}' WHERE id='a1'"])
def test_a_link_that_cannot_be_followed_restricts(vault, damage):
    turn(vault, "one", "a1")
    turn(vault, "two", "b1", recalled=[{"turn_id": "a1", "label": "C1"}])
    turn(vault, "two", "b2")
    with raw(vault, "foreign_keys=ON") as db:
        db.execute(damage)
    if "{}" in damage:
        assert not any(restricted(vault).values())       # readable, and it names nothing
    else:
        assert restricted(vault)["b1"] and restricted(vault)["b2"]
        vault.delete_turn("two", "b1")                   # deleting the damaged one does not free the next
        assert restricted(vault)["b2"]


@pytest.mark.parametrize("entry", ['{"id": ["x"], "type": "recall"}', '{"id": {}, "type": "recall"}', '{"id": 5, "type": "source"}',
                                   '{"id": "\\ud800", "type": "recall"}', '{"id": "x", "type": []}', '{"type": "recall"}', "7"])
def test_a_malformed_entry_restricts_its_exchange_and_breaks_nothing_else(client, vault, entry):
    """F-11: an id that was not text made every recall and Forget raise."""
    a, b = note(client), note(client)
    turn(vault, "one", "a1", [("source", a["id"])])
    turn(vault, "two", "b1", [("source", b["id"])])
    with raw(vault) as db:
        db.execute("UPDATE conversation_turns SET items=? WHERE id='a1'", (f"[{entry}]",))
    assert restricted(vault) == {"a1": True, "b1": False}
    assert [t["id"] for t in client.get("/api/conversations/one").json()["turns"]] == ["a1"]
    assert vault.forget_preview(b["id"])["exchange_ids"] == ["b1"]
    turn(vault, "three", "c1", recalled=[{"turn_id": "a1", "label": "C1"}])
    assert vault.delete_turn("one", "a1") and restricted(vault) == {"b1": False, "c1": True}
    assert vault.forget_preview(a["id"])["exchange_ids"] == ["c1"]
    vault.delete(a["id"])
    assert restricted(vault) == {"b1": False}


@pytest.mark.parametrize("lost", [False, True])
def test_a_quotation_with_too_many_links_to_hand_on_keeps_its_rules(client, vault, lost):
    """F-10: deleting a long conversation left one unknown name: restricted for good, and out of Forget's reach."""
    a, own = note(client), note(client)
    ids = [f"{n:08d}-0000-4000-8000-000000000000" for n in range(360)]
    for n, tid in enumerate(ids):
        turn(vault, f"s{n % 40}", tid, [("source", a["id"])] if n == 0 else ())
    for n in range(60):
        turn(vault, "long", f"l{n}", recalled=[{"turn_id": t, "label": "C1"} for t in ids[n * 6:n * 6 + 6]])
    turn(vault, "keep", "k1")
    turn(vault, "quoting", "q1", [("source", own["id"])], recalled=[{"turn_id": "l59", "label": "C1"}, {"turn_id": "k1", "label": "C2"}])
    turn(vault, "quoting", "q2")
    if lost:
        with raw(vault) as db:      # something behind them could not be followed before either
            db.execute("UPDATE conversation_turns SET items='[' WHERE id=?", (ids[200],))
    vault.delete_conversation("long")
    assert {t["restricted"] for t in vault.recall_turns(None, 999, refs=False) if t["id"] in ("q1", "q2")} == {lost}
    shown = client.get("/api/conversations/quoting").json()["turns"][0]
    assert [i["id"] for i in shown["included"]] == [own["id"]] and [r["turn_id"] for r in shown["recalled"]] == ["k1"]
    if not lost:
        vault.restore_trusted(vault.export())
    plan = vault.forget_preview(a["id"])
    assert {"q1", "q2"} <= set(plan["exchange_ids"])
    vault.delete(a["id"], plan["impact_token"])
    assert client.get("/api/conversations/quoting").json()["turns"] == []


@pytest.mark.parametrize("kind", ["record", "claim"])
@pytest.mark.parametrize("how", ["forget", "restore"])
def test_forget_removes_everything_that_rests_on_the_item_and_nothing_else(client, vault, kind, how):
    a, other = note(client), note(client, "Unrelated")
    item = approve(client, [a]) if kind == "claim" else a
    turn(vault, "one", "a0", [("source", other["id"])])
    turn(vault, "one", "a1", [("claim" if kind == "claim" else "source", item["id"])], kind="local")
    turn(vault, "one", "a2")
    turn(vault, "two", "b1", recalled=[{"turn_id": "a2", "label": "C1"}])
    turn(vault, "two", "b2")
    turn(vault, "three", "c0", recalled=[{"turn_id": "a0", "label": "C1"}])           # quotes what stays
    turn(vault, "three", "c1", recalled=[{"turn_id": "b2", "label": "C1"}])
    vault.set_conversation("three", title="May repeat it")
    with raw(vault) as db:
        assert db.execute("SELECT count(*) FROM conversation_turn_refs").fetchone()[0] == 2      # no copies
    url = f"/api/{'claims' if kind == 'claim' else 'memories'}/{item['id']}"
    before = client.get(url + "/forget-preview").json()
    turn(vault, "three", "c2")                                                        # the effect changed since the preview
    assert client.delete(url, params={"expected_impact": before["impact_token"]}).status_code == 409
    plan = client.get(url + "/forget-preview").json()
    assert (before["exchanges_forgotten"], plan["exchanges_forgotten"], plan["conversations_affected"]) == (5, 6, 3)
    assert plan["exchange_ids"] == ["a1", "a2", "b1", "b2", "c1", "c2"]
    if how == "forget":
        assert client.delete(url, params={"expected_impact": plan["impact_token"]}).status_code == 200
    else:
        tombs = [{"id": item["id"], "deleted_at": T}]
        result = vault.restore_trusted({"schema": store.MEMORY_EXPORT_SCHEMA, "records": [], "claims": [],
                                        "tombstones": tombs if kind == "record" else [], "claim_tombstones": tombs if kind == "claim" else []})
        assert result["conversation_turns_cleared"] == 6
    assert restricted(vault) == {"a0": False, "c0": False}
    found = {c["id"]: (c["turns"], c["cleared"], c["custom_title"]) for c in vault.list_conversations()}
    assert found == {"one": (1, 2, None), "two": (0, 2, None), "three": (1, 2, None)}


def test_forgetting_a_record_reaches_what_rests_on_a_claim_made_from_it(client, vault):
    a = note(client)
    c = approve(client, [a])
    turn(vault, "one", "a1", [("claim", c["id"])])
    turn(vault, "two", "b1", recalled=[{"turn_id": "a1", "label": "C1"}])
    backup = {"schema": store.MEMORY_EXPORT_SCHEMA, "records": [], "claims": [], "claim_tombstones": [],
              "tombstones": [{"id": a["id"], "deleted_at": T}]}
    assert vault.forget_preview(a["id"])["exchange_ids"] == ["a1", "b1"]
    assert vault.restore_trusted(backup)["conversation_turns_cleared"] == 2 and restricted(vault) == {}


# --- History is what was saved, and stays so until the reply is saved ------------------------------------

def converse(client, tid, history=(), conversation="chat", during=None, **extra):
    body = {"question": f"Kestrel ledger asked {tid}", "provider": "kimi", "conversation": {"history": list(history)},
            "conversation_id": conversation, **extra}
    plan = client.post("/api/context/compile", json=body).json()
    r = client.post("/api/ask", json={**body, "turn_id": tid, "approve_cloud_disclosure": True, "context_token": plan["context_token"]})
    if r.status_code == 502:
        return {"stored": False, "reason": r.json()["detail"]["code"]}, None
    if r.status_code != 200:
        return plan["disclosure"]["blocked"]["code"], None
    lines = [json.loads(line) for line in r.text.splitlines()] if extra.get("stream") else [r.json()]
    return lines[-1]["saved"], [{"role": "user", "content": body["question"]},
                                {"role": "assistant", "content": "Mocked answer", "provider": "kimi"}]


@pytest.fixture
def slow(monkeypatch, calls):
    """A provider during whose reply `act` runs once: whatever the person does meanwhile."""
    state = {"act": lambda: None}

    async def events():
        yield {"type": "delta", "text": "Mocked answer"}
        state["act"]()
        yield {"type": "done", "provider": "kimi", "model": "m", "complete": True, "usage": None}

    def generate(provider, messages, *, profile, stream):
        if stream:
            return events()
        state["act"]()
        return "Mocked answer"
    monkeypatch.setattr(providers, "generate", generate)
    return state


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("change", ["forget", "remove", "delete", "restore"])
def test_nothing_is_saved_when_the_history_a_reply_was_written_from_is_gone(client, vault, slow, stream, change):
    item = note(client)
    saved, first = converse(client, "t1", source_ids=[item["id"]], stream=stream)
    assert saved["stored"]
    vault_backup = {**vault.export(conversations=False), "records": [], "tombstones": [{"id": item["id"], "deleted_at": T}]}
    act = {"forget": lambda: vault.delete(item["id"]), "remove": lambda: vault.delete_turn("chat", "t1"),
           "delete": lambda: vault.delete_conversation("chat"), "restore": lambda: vault.restore_trusted(vault_backup)}[change]
    slow["act"] = act
    saved, _ = converse(client, "t2", first, stream=stream, question="And then?")
    assert saved == {"stored": False, "reason": "history_changed" if change == "remove" else "forgotten"} if stream else {"stored": False, "reason": "withdrawn"}
    assert restricted(vault) == {}
    slow["act"] = lambda: None
    assert converse(client, "t3", first, stream=stream)[0] == "unsaved_history"            # the old text does not travel either


def test_history_must_be_what_the_named_conversation_holds(client, vault, slow):
    saved, first = converse(client, "t1")
    assert saved["stored"] and converse(client, "t2", first)[0]["stored"]
    for altered in ([{**first[0], "content": first[0]["content"] + " "}, first[1]], [first[0], {**first[1], "content": "Mocked answer "}]):
        assert converse(client, "x", altered)[0] == "unsaved_history"
    assert converse(client, "x", first, conversation="another")[0] == "unsaved_history"     # saved, but not there
    local = client.post("/api/context/compile", json={"question": "?", "provider": "local", "conversation_id": "another",
                                                      "conversation": {"history": first}}).json()
    assert local["disclosure"]["blocked"] is None


def test_one_reply_that_was_not_saved_does_not_block_its_conversation(client, vault, slow, monkeypatch):
    _, first = converse(client, "t1")
    with monkeypatch.context() as m:
        m.setattr(vault, "record_turn", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")))
        saved, second = converse(client, "t2", first)
    assert saved == {"stored": False, "reason": "storage_error"}
    assert converse(client, "t3", first + second)[0] == "unsaved_history"
    assert converse(client, "t3", first)[0]["stored"]                                      # what the interface sends: only saved ones
