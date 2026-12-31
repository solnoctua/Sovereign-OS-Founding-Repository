"""Synthetic mechanics for Benchmark 0003 external inputs; not a held-out retrieval oracle."""
import hashlib
import json
import sqlite3

import pytest

from evaluation.retrieval import harness
from evaluation.retrieval.__main__ import main, output_directory
from evaluation.retrieval.retrievers import Aliases
from sovereign import providers


def _fts5():
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        return True
    except sqlite3.OperationalError:
        return False


pytestmark = pytest.mark.skipif(not _fts5(), reason="this SQLite build has no FTS5")


@pytest.fixture(autouse=True)
def no_provider_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Retrieval evaluation called a model provider")
    monkeypatch.setattr(providers, "generate", forbidden)


def query(qid, question, expected=None):
    return {"id": qid, "question": question, "tags": ["synthetic-mechanics"], "acceptable": [],
            "expected": expected or [], **({"no_relevant_source": True} if expected is None else {})}


def fixture_data():
    corpus = {"records": [{"id": "r-code", "at": "2026-01-01", "text": "Alpha compiler parsing benchmark."}],
              "claims": [], "families": []}
    queries = {"queries": [
        query("answer", "Alpha compiler parsing?", [{"id": "r-code", "local": "evidence"}]),
        # Fictional satellite versus compiler: a deliberate lexical false-admission measurement.
        query("absent-overlap", "Alpha satellite trajectory?"),
        query("absent-unmatched", "Glacier snowfall?")]}
    return corpus, queries, {"groups": []}


def write_inputs(tmp_path, data=None):
    directory = tmp_path / "inputs"
    directory.mkdir()
    for name, item in zip(harness.INPUT_NAMES, data or fixture_data()):
        (directory / name).write_text(json.dumps(item), encoding="utf-8")
    return tuple(directory / name for name in harness.INPUT_NAMES)


def argv(paths, output, check=False):
    args = ["--corpus", str(paths[0]), "--queries", str(paths[1]), "--aliases", str(paths[2]),
            "--output-dir", str(output)]
    return args + (["--check"] if check else [])


def test_mixed_queries_report_recall_and_false_admissions_separately(tmp_path):
    inputs = harness.Inputs.read(*write_inputs(tmp_path))
    result = harness.evaluate(inputs)
    baseline = result["retrievers"]["baseline"]
    summary = baseline["summary"]
    assert summary["queries"] == 3 and summary["ranking_queries"] == 1
    assert summary["mrr"] == summary["recall_at"]["10"] == 1.0
    for boundary in harness.TARGETS:
        assert summary[boundary]["no_relevant_source"] == {
            "queries": 2, "false_admission_items": 1, "false_admission_queries": 1,
            "false_admission_rate": .5, "empty_context_rate": .5,
            "included_chars": len("Alpha compiler parsing benchmark.")}
    for qid in ("absent-overlap", "absent-unmatched"):
        assert baseline["queries"][qid]["reciprocal_rank"] is None
        assert set(baseline["queries"][qid]["recall"].values()) == {None}
    report = harness.report(result)
    assert "3 cloud plans" in report and "56 cloud plans" not in report
    assert "Alpha satellite trajectory?" in report and "touring bike" not in report
    assert "No relevant source (retrieval, not model-answer abstention)" in report


@pytest.mark.parametrize("empty_corpus", [False, True])
def test_all_no_source_zero_admissions_use_null_denominators(tmp_path, empty_corpus):
    corpus, queries, aliases = fixture_data()
    queries["queries"] = [queries["queries"][2]]
    if empty_corpus:
        corpus["records"] = []
    result = harness.evaluate(harness.Inputs.read(*write_inputs(tmp_path, (corpus, queries, aliases))))
    for r in result["retrievers"].values():
        summary = r["summary"]
        assert summary["mrr"] is None and set(summary["recall_at"].values()) == {None}
        assert r["by_tag"]["synthetic-mechanics"]["mrr"] is None
        for boundary in harness.TARGETS:
            assert summary[boundary]["governed_recall"] is None
            assert summary[boundary]["context_precision"] is None
            assert summary[boundary]["no_relevant_source"]["empty_context_rate"] == 1.0
            assert summary[boundary]["no_relevant_source"]["false_admission_rate"] == 0.0
    assert "N/A" in harness.report(result)
    assert "NaN" not in harness.to_json(result)


@pytest.mark.parametrize("mutation", ["accidental-empty", "acceptable", "expected", "not-bool", "unknown-id", "no-queries"])
def test_invalid_oracle_fails_without_creating_output(tmp_path, capsys, mutation):
    corpus, queries, aliases = fixture_data()
    q = queries["queries"][1]
    if mutation == "accidental-empty":
        q.pop("no_relevant_source")
    elif mutation == "acceptable":
        q["acceptable"] = ["r-code"]
    elif mutation == "expected":
        q["expected"] = [{"id": "r-code", "local": "evidence"}]
    elif mutation == "not-bool":
        q["no_relevant_source"] = 1
    elif mutation == "unknown-id":
        queries["queries"][0]["expected"][0]["id"] = "SHOULD_NOT_BE_LOGGED"
    else:
        queries["queries"] = []
    paths = write_inputs(tmp_path, (corpus, queries, aliases))
    output = tmp_path / "result"
    assert main(argv(paths, output)) == 2
    assert not output.exists()
    assert "SHOULD_NOT_BE_LOGGED" not in capsys.readouterr().err


def test_exact_input_snapshot_binds_fingerprint_and_report(tmp_path):
    paths = write_inputs(tmp_path)
    inputs = harness.Inputs.read(*paths)
    raw = tuple(path.read_bytes() for path in paths)
    for path in paths:
        path.write_text("changed after freeze", encoding="utf-8")
    result = harness.evaluate(inputs)
    digest = hashlib.sha256()
    for name, content in zip(harness.INPUT_NAMES, raw):
        digest.update(name.encode() + b"\0" + content + b"\0")
        assert result["input_files_sha256"][name] == hashlib.sha256(content).hexdigest()
    assert result["inputs_sha256"] == digest.hexdigest()
    assert "Alpha compiler parsing?" in harness.report(result)


def test_external_cli_writes_fresh_private_artifacts_and_checks_without_writing(tmp_path):
    paths = write_inputs(tmp_path)
    originals = {p: p.read_bytes() for p in paths}
    output = tmp_path / "run"
    assert main(argv(paths, output)) == 0
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in output.iterdir()}
    assert set(before) == {"results.json", "report.md"}
    assert output.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in output.iterdir())
    assert main(argv(paths, output, check=True)) == 0
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in output.iterdir()} == before
    assert {p: p.read_bytes() for p in paths} == originals
    assert main(argv(paths, output)) == 2
    (output / "report.md").write_text("stale", encoding="utf-8")
    assert main(argv(paths, output, check=True)) == 1
    assert (output / "report.md").read_text() == "stale"


def test_external_output_refuses_git_symlinks_and_missing_parent(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").write_text("gitdir: elsewhere")
    with pytest.raises(ValueError, match="outside a Git"):
        output_directory(repo / "out", False)
    link = tmp_path / "link"
    link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="symlinks"):
        output_directory(link / "out", False)
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="symlinks"):
        output_directory(dangling, False)
    with pytest.raises(FileNotFoundError):
        output_directory(tmp_path / "missing" / "out", False)


def test_check_never_follows_artifact_symlink(tmp_path):
    paths = write_inputs(tmp_path)
    output = tmp_path / "run"
    output.mkdir()
    (output / "report.md").write_text("report")
    (output / "results.json").symlink_to(paths[0])
    before = paths[0].read_bytes()
    assert main(argv(paths, output, check=True)) == 2
    assert paths[0].read_bytes() == before


def test_partial_arguments_and_input_bounds_fail(tmp_path, capsys, monkeypatch):
    paths = write_inputs(tmp_path)
    with pytest.raises(SystemExit) as e:
        main(["--corpus", str(paths[0])])
    assert e.value.code == 2
    monkeypatch.setattr(harness, "MAX_INPUT_BYTES", 10)
    assert main(argv(paths, tmp_path / "run")) == 2
    assert not (tmp_path / "run").exists()
    assert "Alpha" not in capsys.readouterr().err


def test_symlink_input_and_malformed_json_fail_without_raw_contents(tmp_path, capsys):
    paths = list(write_inputs(tmp_path))
    target = paths[0]
    link = tmp_path / "input-link"
    link.symlink_to(target)
    paths[0] = link
    assert main(argv(paths, tmp_path / "run")) == 2
    paths[0] = target
    target.write_text('{"PRIVATE_MARKER": invalid_json')
    assert main(argv(paths, tmp_path / "run")) == 2
    assert "PRIVATE_MARKER" not in capsys.readouterr().err
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("collision", ["question", "record-id", "record-text"])
def test_external_control_collision_is_unmeasured_not_false_stability(tmp_path, collision):
    corpus, queries, aliases = fixture_data()
    if collision == "question":
        queries["queries"].append(query("control-overlap", "Zebra quokka xylophone?"))
    else:
        field = "id" if collision == "record-id" else "text"
        corpus["records"][0][field] = harness.CONTROL_RECORD[field]
        if field == "id":
            queries["queries"][0]["expected"][0]["id"] = harness.CONTROL_RECORD[field]
    result = harness.evaluate(harness.Inputs.read(*write_inputs(tmp_path, (corpus, queries, aliases))))
    assert result["retrievers"]["baseline"]["summary"]["tokens_changed_by_unrelated_write"] is None
    assert "no stability claim" in harness.report(result)


def test_external_report_renders_untrusted_strings_as_inert_table_text(tmp_path):
    corpus, queries, aliases = fixture_data()
    q = queries["queries"][1]
    q["question"] = "![remote](https://invalid.example/a) <img src=x> |\n# forged"
    q["id"] = "bad|id"
    q["tags"] = ["<script>unsafe</script>"]
    result = harness.evaluate(harness.Inputs.read(*write_inputs(tmp_path, (corpus, queries, aliases))))
    report = harness.report(result)
    assert "![remote](" not in report and "<img" not in report and "<script>" not in report
    assert "\n# forged" not in report and "bad\\|id" in report
    assert result["query_manifest"][1]["question"] == q["question"]


def test_empty_aliases_are_identity_normalization_only():
    assert Aliases([])("Alpha COmpiler") == "alpha compiler"


@pytest.mark.parametrize("mutation", ["tags-string", "question-null", "expected-string", "aliases-string", "expansion-limit"])
def test_malformed_external_shapes_and_expansion_fail_closed(tmp_path, mutation):
    corpus, queries, aliases = fixture_data()
    if mutation == "tags-string":
        queries["queries"][0]["tags"] = "not-an-array"
    elif mutation == "question-null":
        queries["queries"][0]["question"] = None
    elif mutation == "expected-string":
        queries["queries"][0]["expected"] = "not-an-array"
    elif mutation == "aliases-string":
        aliases["groups"] = "not-an-array"
    else:
        corpus["families"] = [{"count": 10_001}]
    paths = write_inputs(tmp_path, (corpus, queries, aliases))
    assert main(argv(paths, tmp_path / "out")) == 2
    assert not (tmp_path / "out").exists()
