"""Benchmark 0003 D0 inputs (evaluation/retrieval/d0): structure, labels and policy consistency of the oracle.

These tests check that the D0 fixture is well formed and honestly labelled. They do not check retrieval
quality, and they pin no result: the D0 oracle is PENDING INDEPENDENT ORACLE REVIEW and nothing may be tuned
against it.
"""
import json
import re
import sqlite3
import tempfile

import pytest

from evaluation.retrieval import harness
from evaluation.retrieval.retrievers import documents
from sovereign.context import terms_of

D0 = harness.HERE / "d0"
GROUPS = ("cross_project", "framework", "revision", "contradiction", "stale_fact", "jargon", "archive_episode",
          "no_answer")
WORDING = ("owner_vocabulary", "paraphrase", "synonym")


def _fts5() -> bool:
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='porter unicode61')")
        return True
    except sqlite3.OperationalError:
        return False


@pytest.fixture(scope="module")
def d0():
    inputs = harness.Inputs.read(D0 / "corpus.json", D0 / "queries.json", harness.HERE / "aliases.json")
    corpus, queries, _ = inputs.load()
    return corpus, queries


def _texts(corpus):
    texts = {r["id"]: r["text"] for r in harness.expand_records(corpus)}
    texts.update({c["id"]: c["text"] for c in corpus["claims"]})
    return texts


def test_oracle_is_marked_pending_independent_review(d0):
    _, queries = d0
    raw = json.loads((D0 / "queries.json").read_text("utf-8"))
    assert raw["oracle_status"] == "PENDING INDEPENDENT ORACLE REVIEW"
    assert "PENDING INDEPENDENT ORACLE REVIEW" in queries["about"]


def test_every_query_has_one_group_and_one_wording(d0):
    _, queries = d0
    counts = dict.fromkeys(GROUPS, 0)
    for q in queries["queries"]:
        assert q["id"].startswith("d0-")
        groups = [t for t in q["tags"] if t in GROUPS]
        wording = [t for t in q["tags"] if t in WORDING]
        assert len(groups) == 1, q["id"]
        assert set(q["tags"]) <= set(GROUPS) | set(WORDING), q["id"]
        counts[groups[0]] += 1
        if groups[0] == "no_answer":
            assert q.get("no_relevant_source") is True and not q["expected"] and not q["acceptable"], q["id"]
            assert not wording, q["id"]
        else:
            assert "no_relevant_source" not in q and q["expected"], q["id"]
            assert len(wording) == 1, q["id"]
    assert all(n >= 4 for n in counts.values()), counts


def test_wording_labels_match_term_overlap(d0):
    """`paraphrase` shares no production term with any expected item; the other wordings share at least one."""
    corpus, queries = d0
    texts = _texts(corpus)
    for q in queries["queries"]:
        if not q["expected"]:
            continue
        asked = set(terms_of(q["question"]))
        overlap = any(asked & set(terms_of(texts[e["id"]])) for e in q["expected"])
        assert overlap == ("paraphrase" not in q["tags"]), q["id"]


def test_corpus_is_synthetic_and_contact_free(d0):
    corpus, queries = d0
    content = " ".join(list(_texts(corpus).values()) + [q["question"] for q in queries["queries"]])
    # As the bundled corpus test, except that ISO dates (written into some D0 texts) are not phone numbers.
    assert not re.search(r"@|https?://|www\.|\+?\d[\d ()]{8,}\d", content), "synthetic notes carry no contact details"
    assert all(r.get("sensitivity", "private") == "private" for r in corpus["records"])


def test_d0_ids_do_not_collide_with_bundled_corpus(d0):
    corpus, queries = d0
    bundled_corpus, bundled_queries, _ = harness.load()
    assert not set(_texts(corpus)) & set(_texts(bundled_corpus))
    assert not {q["id"] for q in queries["queries"]} & {q["id"] for q in bundled_queries["queries"]}


@pytest.mark.skipif(not _fts5(), reason="this SQLite build has no FTS5")
def test_d0_oracle_agrees_with_production_policy(d0):
    """Every expected outcome is what the production policy gives that item once relevant; ids exist; texts unique."""
    corpus, queries = d0
    with tempfile.TemporaryDirectory(prefix="sovereign-benchmark-0003-d0-test-") as directory:
        vault = harness.build_vault(directory, corpus)
        assert harness.validate(queries, documents(vault.export()), vault) == []
