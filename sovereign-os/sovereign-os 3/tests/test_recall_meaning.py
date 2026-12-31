"""Recall by meaning (ADR-0022, PROPOSED). Synthetic data only.

Most tests use a stand-in for the model (a text's vector says which of a few topics it mentions), so they run anywhere
and test Sovereign's own rules. The last ones use the real model and are skipped where it is not installed
(scripts/recall_model.py).

The invariants: a vector never outlives the exchange it was made from, whatever removes it; it is never exported; the
question is never stored; meaning changes only what is found, never what may leave the device; the preview, the token
and the payload stay one plan; and without the model everything works as before, and says so.
"""
import importlib.util
import io
import json
from pathlib import Path
import socket
import sqlite3
import tarfile

from fastapi.testclient import TestClient
import numpy
import pytest

from conftest import INSTALLED_RECALL_MODEL
from evaluation.retrieval.conversations import __main__ as evaluation
from sovereign import context, embedding, recall, store
from sovereign.app import create_app
from test_conversation_recall import hold, models, note, preview, say, turn_body  # noqa: F401 (models is a fixture)

TOPICS = {"rental": 0, "leasing": 0, "accelerators": 0, "loaf": 1, "bread": 1, "tenant": 2, "flat": 2, "pads": 3, "launchpad": 3}


class StandIn:
    """Texts on one topic point the same way. Counts what it was asked to embed."""
    def __init__(self):
        self.seen = []

    def embed(self, texts):
        self.seen += texts
        out = numpy.zeros((len(texts), embedding.DIMENSIONS), dtype="<f4")
        for n, text in enumerate(texts):
            for word in text.lower().replace("?", " ").replace(".", " ").split():
                if word in TOPICS:
                    out[n, TOPICS[word]] = 1
            out[n, 100] = 0.2                    # never the zero vector
            out[n] /= numpy.linalg.norm(out[n])
        return out


@pytest.fixture
def stand_in(monkeypatch):
    model = StandIn()
    monkeypatch.setattr(embedding, "load", lambda: model)
    return model


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "vault.db")


@pytest.fixture
def client(path):
    return TestClient(create_app(path))


EARLIER = [("How do rental prices for GPUs behave?", "Hourly prices fell as supply caught up.")]
BREAD = [("When can I slice the loaf?", "Wait an hour so the crumb sets.")]
REWORDED = "Is leasing out accelerators profitable?"         # shares no term with EARLIER


def vectors(path):
    db = sqlite3.connect(path)
    try:
        return [r[0] for r in db.execute("SELECT turn_id FROM conversation_turn_vectors ORDER BY turn_id")]
    finally:
        db.close()


def test_a_reworded_question_finds_the_earlier_conversation_and_nothing_unrelated(client, models, stand_in, path):
    hold(client, models, EARLIER, "anthropic", "gpu")
    hold(client, models, BREAD, "anthropic", "bread")
    assert not set(context.terms_of(REWORDED)) & set(context.terms_of(" ".join(EARLIER[0])))
    plan, events = say(client, REWORDED, "openai", "new", "new-0")
    found = plan["recall"]
    assert found["search"] == "words_and_meaning"
    assert [(r["conversation_id"], r["via"], r["matched_terms"]) for r in found["included"]] == [("gpu", "meaning", [])]
    sent = models["calls"][-1]["messages"][-1]["content"]
    assert "Hourly prices fell" in sent and "crumb" not in sent
    assert events[-1]["saved"]["stored"] is True
    # The question of a preview is compared and dropped: only saved exchanges have vectors.
    preview(client, "Tell me about bread that nobody saved", "openai", "other")
    assert set(vectors(path)) <= {"gpu-0", "bread-0", "new-0"}


def test_without_the_model_recall_is_by_words_and_says_so(client, models, path):
    hold(client, models, EARLIER, "anthropic", "gpu")
    assert preview(client, REWORDED, "openai", "new")["recall"]["included"] == []
    by_words = preview(client, "Do rental prices for GPUs behave?", "openai", "new")["recall"]
    assert by_words["search"] == "words" and [r["via"] for r in by_words["included"]] == ["words"]
    assert by_words["included"][0]["similarity"] is None and vectors(path) == []


def test_the_token_binds_what_meaning_found(client, models, stand_in):
    hold(client, models, EARLIER, "anthropic", "gpu")
    plan = preview(client, REWORDED, "openai", "new")
    assert plan["context_token"] == preview(client, REWORDED, "openai", "new")["context_token"]
    assert client.delete("/api/conversations/gpu").status_code == 200
    calls = len(models["calls"])
    resp = client.post("/api/ask", json={**turn_body(REWORDED, "openai", "new"), "turn_id": "x",
                                         "context_token": plan["context_token"], "approve_cloud_disclosure": True})
    assert resp.status_code == 409 and len(models["calls"]) == calls


def index(client):
    assert client.app.state.recall_index.ready() is True


def test_deleting_an_exchange_or_a_conversation_deletes_its_vectors(client, models, stand_in, path):
    hold(client, models, EARLIER + BREAD, "anthropic", "a")
    hold(client, models, BREAD, "anthropic", "b")
    index(client)
    assert vectors(path) == ["a-0", "a-1", "b-0"]
    assert client.delete("/api/conversations/a/turns/a-0").status_code == 200
    assert vectors(path) == ["a-1", "b-0"]
    assert client.delete("/api/conversations/b").status_code == 200
    assert vectors(path) == ["a-1"]


def test_forget_deletes_the_vectors_of_every_exchange_it_reaches(client, models, stand_in, path):
    record = note(client, "Helios Orbital leases its pads from the port authority.")
    hold(client, models, [("Who owns the Helios Orbital pads?", "The port authority owns the pads.")], "anthropic", "first")
    # The second conversation reaches the first by meaning alone, and depends on the record only through it.
    plan, _ = say(client, "Which launchpad would a rival rent?", "openai", "second", "second-0")
    assert [(r["conversation_id"], r["via"]) for r in plan["recall"]["included"]] == [("first", "meaning")]
    hold(client, models, BREAD, "anthropic", "bread")
    index(client)
    assert vectors(path) == ["bread-0", "first-0", "second-0"]
    impact = client.get(f"/api/memories/{record}/forget-preview?everything=true").json()["impact_token"]
    assert client.delete(f"/api/memories/{record}", params={"expected_impact": impact, "everything": True}).status_code == 200
    assert vectors(path) == ["bread-0"]


def test_a_trusted_restore_that_forgets_deletes_the_vectors(client, models, stand_in, path, tmp_path):
    record = note(client, "Helios Orbital leases its pads from the port authority.")
    hold(client, models, [("Who owns the Helios Orbital pads?", "The port authority owns the pads.")], "anthropic", "first")
    index(client)
    backup = client.get("/api/export").json()
    other = TestClient(create_app(str(tmp_path / "other.db")))
    assert other.post("/api/restore", json={"confirm_trusted_restore": True, "backup": backup}).status_code == 200
    impact = other.get(f"/api/memories/{record}/forget-preview").json()["impact_token"]
    other.delete(f"/api/memories/{record}", params={"expected_impact": impact})
    after = other.get("/api/export").json()
    assert vectors(path) == ["first-0"]
    assert client.post("/api/restore", json={"confirm_trusted_restore": True, "backup": after}).status_code == 200
    assert vectors(path) == []


def test_storage_removes_a_vector_even_when_foreign_keys_are_off(client, models, stand_in, path):
    hold(client, models, EARLIER, "anthropic", "gpu")
    index(client)
    db = sqlite3.connect(path, isolation_level=None)      # sqlite's default: foreign keys not enforced
    db.execute("DELETE FROM conversation_turns WHERE id = 'gpu-0'")
    db.close()
    assert vectors(path) == []


@pytest.mark.parametrize("change", ["UPDATE conversation_turns SET reply = 'other text'",
                                    "REPLACE INTO conversation_turns SELECT id, conversation_id, seq, kind, message, 'other text', "
                                    "provider, model, reported_model, usage, items, created_at FROM conversation_turns"])
def test_storage_drops_a_vector_whose_text_is_replaced(client, models, stand_in, path, change):
    hold(client, models, EARLIER, "anthropic", "gpu")
    index(client)
    db = sqlite3.connect(path, isolation_level=None)
    db.execute(change)
    db.close()
    assert vectors(path) == []


def test_a_blank_exchange_does_not_hold_up_recall(client, models, stand_in):
    hold(client, models, EARLIER, "anthropic", "gpu")
    client.app.state.vault.record_turn("blank", "blank-0", kind="cloud", message=" ", reply=" ", provider="openai", model="m",
                                       reported_model=None, usage=None, items=[])
    assert [r["conversation_id"] for r in preview(client, REWORDED, "openai", "new")["recall"]["included"]] == ["gpu"]


def test_vectors_are_refused_once_their_text_is_gone_or_different(client, models, stand_in, path):
    hold(client, models, EARLIER, "anthropic", "gpu")
    vault, blob = client.app.state.vault, bytes(embedding.DIMENSIONS * 4)
    client.delete("/api/conversations/gpu")                # forgotten while its vector was being made
    assert vault.save_vectors("gpu-0", embedding.INDEX_VERSION, *EARLIER[0], blob) is False
    client.app.state.replies.restored()                    # a deleted conversation's id is otherwise refused (ADR-0032)
    hold(client, models, BREAD, "anthropic", "gpu")        # the same id now names other text
    assert vault.save_vectors("gpu-0", embedding.INDEX_VERSION, *EARLIER[0], blob) is False
    with pytest.raises(sqlite3.IntegrityError):
        vault.save_vectors("gpu-0", embedding.INDEX_VERSION, *BREAD[0], b"short")


def test_a_backup_holds_no_vector_and_still_restores(client, models, stand_in, path):
    note(client, "A plain note.")
    hold(client, models, EARLIER, "anthropic", "gpu")
    index(client)
    exported = client.get("/api/export")
    assert exported.status_code == 200 and "vector" not in exported.text


def test_vectors_of_another_model_are_never_compared_and_are_made_again(client, models, stand_in, path):
    hold(client, models, EARLIER, "anthropic", "gpu")
    index(client)
    db = sqlite3.connect(path)
    db.execute("UPDATE conversation_turn_vectors SET index_version = 'older-model'")
    db.commit()
    db.close()
    vault = client.app.state.vault
    turns = vault.recall_turns(None, 10, index_version=embedding.INDEX_VERSION)
    assert turns[0]["vectors"] is None and client.app.state.recall_index.measure(REWORDED, turns) is None
    assert [r["via"] for r in preview(client, REWORDED, "openai", "new")["recall"]["included"]] == ["meaning"]
    assert vault.unembedded_turns(embedding.INDEX_VERSION, 10) == []


def test_a_long_backlog_is_worked_off_in_the_background_and_words_are_used_until_then(client, models, stand_in, monkeypatch, path):
    for n in range(4):
        hold(client, models, EARLIER, "anthropic", f"c{n}")
    db = sqlite3.connect(path)
    db.execute("DELETE FROM conversation_turn_vectors")      # as if they were saved before the model was installed
    db.commit()
    db.close()
    monkeypatch.setattr(embedding.RecallIndex, "INLINE", 3)
    assert preview(client, REWORDED, "openai", "new")["recall"]["search"] == "words"
    monkeypatch.setattr(embedding.RecallIndex, "INLINE", 8)
    monkeypatch.setattr(embedding.RecallIndex, "INLINE_CHARS", 100)      # few exchanges, but too long to wait for
    assert preview(client, REWORDED, "openai", "new")["recall"]["search"] == "words"
    client.app.state.recall_index._work()
    assert preview(client, REWORDED, "openai", "new")["recall"]["search"] == "words_and_meaning"


def exchange(n, message, reply, restricted=False):
    return {"id": f"t{n}", "conversation_id": f"c{n}", "title": message, "message": message, "reply": reply, "provider": "p",
            "model": "m", "created_at": "2026-12-29T10:00:00+00:00", "restricted": restricted, "refs": []}


def choose(question, turns, meaning, boundary="cloud"):
    return recall.select(context.terms_of(question), turns, context.terms_of, boundary, meaning=meaning)


def test_meaning_never_lets_a_restricted_exchange_leave_the_device():
    turns = [exchange(1, "Alpha", "Beta", restricted=True)]
    found = choose("Unrelated wording", turns, {"t1": (0.9, 0.9)})
    assert found["included"] == [] and [r["reason"] for r in found["excluded"]] == ["sensitive_cloud"]
    assert "excerpt" not in found["excluded"][0]
    assert [r["turn_id"] for r in choose("Unrelated wording", turns, {"t1": (0.9, 0.9)}, "local")["included"]] == ["t1"]


def test_a_restricted_exchange_does_not_crowd_out_one_that_may_be_sent():
    turns = [exchange(1, "Alpha", "Beta", restricted=True), exchange(2, "Gamma", "Delta")]
    near = {"t1": (0.9, 0.9), "t2": (0.4, 0.4)}
    assert [r["turn_id"] for r in choose("Unrelated wording", turns, near)["included"]] == ["t2"]
    assert [r["turn_id"] for r in choose("Unrelated wording", turns, near, "local")["included"]] == ["t1"]


def test_an_exchange_must_be_near_and_near_the_best_or_share_most_of_the_words():
    turns = [exchange(n, f"m{n}", "Common words appear in this reply.") for n in range(4)]
    found = choose("Zebra quartz violin common words", turns,
                   {"t0": (0.8, 0.1), "t1": (0.5, 0.1), "t2": (0.29, 0.1), "t3": (0.1, 0.1)})
    assert [r["turn_id"] for r in found["included"]] == ["t0"]      # t1: far behind the best; t2, t3: a few common words
    assert choose("Zebra quartz", turns, {t["id"]: (0.29, 0.29) for t in turns})["matched"] == 0
    assert choose("common words", turns, {t["id"]: (0.2, 0.2) for t in turns})["matched"] == 4     # shares them all
    assert choose("common words", turns, {t["id"]: (0.1, 0.1) for t in turns})["matched"] == 0     # but another subject
    assert choose("Ok?", turns, {t["id"]: (0.1, 0.1) for t in turns})["matched"] == 0


def test_the_passage_closest_in_meaning_is_the_one_quoted():
    reply = "\n\n".join(f"Paragraph {n}. " + "filler " * 80 for n in range(6))
    turn = exchange(1, "Something", reply)
    parts = recall.chunks(turn["message"], reply)
    near = tuple(0.7 if owner == 4 else 0.05 for owner, _ in parts)
    assert choose("Other wording entirely", [turn], {"t1": near})["included"][0]["excerpt"].startswith("Paragraph 4.")


def test_every_part_of_a_long_exchange_gets_a_vector_up_to_the_limit():
    text = "word " * 1000
    assert all(len(w) <= recall.CHUNK_CHARS for w in recall.windows(text))
    assert " ".join(recall.windows(text)).split() == text.split()
    assert recall.windows("x" * 2000) == ["x" * 800, "x" * 800, "x" * 400] and recall.windows("  ") == []
    assert len(recall.chunks("m", "\n\n".join(["y" * 599] * 500))) == recall.MAX_CHUNKS


def test_schema_6_gains_an_empty_vector_table_and_keeps_its_conversations(path, models, monkeypatch):
    client = TestClient(create_app(path))
    hold(client, models, EARLIER, "anthropic", "gpu")
    db = sqlite3.connect(path)
    db.executescript("DROP TRIGGER conversation_turn_vectors_forget; DROP TRIGGER conversation_turn_vectors_new_turn; "
                     "DROP TRIGGER conversation_turn_vectors_new_text; DROP TABLE conversation_turn_vectors; DROP TABLE conversation_turn_web; DROP TABLE conversation_turn_file_pages; "
                     "DROP TABLE conversation_turn_files; PRAGMA user_version = 6;")
    db.close()
    again = TestClient(create_app(path))
    assert again.get("/api/conversations/gpu").json()["turns"][0]["reply"] == EARLIER[0][1]
    assert vectors(path) == []
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION == 8
    db.execute("DROP TABLE conversation_turn_vectors")
    db.close()
    with pytest.raises(RuntimeError, match="recall vectors"):
        store.Vault(path)


def test_a_vault_of_the_first_draft_of_schema_8_gains_the_attachment_tables(path, models):
    """PR 38 alone made schema 8 without schema 7's tables. Nothing in such a vault is lost or guessed: they are only missing."""
    client = TestClient(create_app(path))
    hold(client, models, EARLIER, "anthropic", "gpu")
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE conversation_turn_web; DROP TABLE conversation_turn_file_pages; DROP TABLE conversation_turn_files;")
    db.close()
    turn = TestClient(create_app(path)).get("/api/conversations/gpu").json()["turns"][0]
    assert turn["reply"] == EARLIER[0][1] and turn["files"] == [] and turn["web"] is None


def test_a_model_file_that_is_not_the_pinned_one_is_refused(tmp_path, monkeypatch):
    for name in embedding.FILES:
        (tmp_path / name).write_bytes(b"something else")
    monkeypatch.setenv(embedding.ENV, str(tmp_path))
    assert embedding.load() is None
    monkeypatch.setenv(embedding.ENV, "")
    assert embedding.load() is None and embedding.directory() is None


def test_the_installer_keeps_nothing_from_an_unexpected_download():
    spec = importlib.util.spec_from_file_location("recall_model", Path(__file__).parents[1] / "scripts/recall_model.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    with pytest.raises(installer.InstallError):
        installer.unpack(b"not the archive")
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w:gz") as tar:
        for name in embedding.FILES:
            info = tarfile.TarInfo(f"onnx/{name}")
            info.size = 3
            tar.addfile(info, io.BytesIO(b"bad"))
    installer.ARCHIVE_SHA256 = installer.hashlib.sha256(made.getvalue()).hexdigest()
    with pytest.raises(installer.InstallError):
        installer.unpack(made.getvalue())


def test_word_pieces():
    tokens = embedding.WordPiece(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "rent", "##al", "cafe", "!", "东"])
    assert tokens("Rental CAFÉ!") == [2, 4, 5, 6, 7, 3]
    assert tokens("rentx 东rent") == [2, 1, 8, 4, 3] and tokens("") == [2, 3]
    assert len(tokens("rent " * 900)) == embedding.MAX_TOKENS


# --- With the real model ---------------------------------------------------------------------

@pytest.fixture
def real(monkeypatch):
    monkeypatch.setenv(embedding.ENV, INSTALLED_RECALL_MODEL)
    model = embedding.load()
    if model is None:
        pytest.skip("the recall model is not installed (scripts/recall_model.py)")
    return model


def test_real_model_tokens_match_the_reference_tokenizer(real):
    # Reference output of Hugging Face `tokenizers` for the same vocabulary, recorded 2026-12-31.
    for text, ids in REFERENCE.items():
        assert real._tokens(text) == ids, text


def test_real_model_works_with_every_connection_refused(real, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("recall opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    owned, owner, bread = real.embed(["Who owns the data centres?", "Ownership of server buildings", "Rye bread"])
    assert owned @ owner > 0.4 > 0.2 > owned @ bread


def test_acceptance_nvidia_research_reaches_a_spacex_question_that_shares_no_words(client, models, real):
    from test_conversation_recall import DISTRACTORS, NVIDIA_RESEARCH
    hold(client, models, NVIDIA_RESEARCH, "anthropic", "nvidia")
    hold(client, models, DISTRACTORS[:1], "anthropic", "bread")
    hold(client, models, DISTRACTORS[1:], "openai", "property")
    question = "Is it better for a rocket company to hold its own physical assets, as chip designers avoid doing?"
    assert len(set(context.terms_of(question)) & set(context.terms_of(str(NVIDIA_RESEARCH)))) < 2
    assert {r["conversation_id"] for r in preview(client, question, "openai", "spacex")["recall"]["included"]} == {"nvidia"}
    founder = "How does SpaceX compare to NVIDIA in terms of infrastructure ownership and long-term competitive advantage?"
    assert {r["conversation_id"] for r in preview(client, founder, "openai", "spacex")["recall"]["included"]} == {"nvidia"}


def test_meaning_beats_words_on_the_blind_set(real):
    data = json.loads((evaluation.HERE / "heldout.json").read_text(encoding="utf-8"))
    data["turns"] = evaluation.with_vectors(evaluation.turns_of(data), real)
    words = evaluation.score(data)["kinds"]
    both = evaluation.score(data, embedding.RecallIndex(None).measure)["kinds"]

    def total(kinds, key):
        return sum(k[key] for k in kinds.values())
    # Recorded 2026-12-31: found 24 -> 33 of 39, noise 126 -> 51. A change that loses this needs an explanation.
    assert total(both, "found") >= 33 > total(words, "found")
    assert total(both, "noise") <= 51 < total(words, "noise")


REFERENCE = {
    "NVIDIA's H100: $2.50/hr, 70%!":
        [101, 1050, 17258, 2401, 1005, 1055, 1044, 18613, 1024, 1002, 1016, 1012, 2753, 1013, 17850, 1010, 3963, 1003, 999, 102],
    'Café Zürich naïve':
        [101, 7668, 10204, 15743, 102],
    '東京 hello':
        [101, 1879, 1755, 7592, 102],
    'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx ok':
        [101, 100, 7929, 102],
    '∫ f(x) dx ≤ ε':
        [101, 100, 1042, 1006, 1060, 1007, 1040, 2595, 1608, 1159, 102],
}
