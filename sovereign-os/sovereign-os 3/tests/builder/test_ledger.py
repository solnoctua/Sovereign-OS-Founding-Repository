import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from sovereign_builder.ledger import Ledger, Refused, digest
from sovereign_builder import runtime


@pytest.fixture
def clock():
    return [100.0]


@pytest.fixture
def ledger(tmp_path, clock):
    db = Ledger(tmp_path / "state" / "runs.sqlite", clock=lambda: clock[0])
    yield db
    db.close()


def contract(id="C", **changes):
    value = {"id": id, "objective": "Implement bounded synthetic function", "repo": "/synthetic/repo",
             "baseline": "a" * 40, "write_scopes": [id + ".py"], "locks": [], "dependencies": [],
             "max_attempts": 3, "max_seconds": 300, "lease_seconds": 60,
             "acceptance": "All pinned unittest fixtures pass", "protected_paths": ["tests"],
             "skills": ["synthetic-task-v1"], "hold": None}
    value.update(changes)
    return value


def candidate(db, task="C", head="b" * 40, passed=True, builder="codex:builder"):
    token = db.start(task, builder)
    db.workspace(task, token, "/synthetic/workspace")
    db.candidate(task, token, head, "external task receipt: stopped, code committed")
    db.tested(task, head, passed, {"command": ["synthetic verifier"], "exit_code": int(not passed)})
    return token


def report(head="b" * 40, findings=None, reviewer="independent:reviewer", **changes):
    r = {"candidate": head, "reviewer": reviewer, "verdict": "PASS", "findings": findings or [], "resolutions": []}
    r.update(changes)
    return r


def finding():
    return {"id": "F-1", "severity": "P1", "title": "Regression fails", "summary": "A real synthetic boundary fails.",
            "evidence": ["tests/test_clip.py:test_reversed"], "reproduction": "Run unittest; reversed interval accepted",
            "confidence": "confirmed", "status": "open", "builder_response": [], "independent_disposition": "pending"}


def test_two_workers_continue_while_founder_and_dependent_wait_and_restart(ledger):
    ledger.intake([contract("A", hold="Founder must approve changed contract"),
                   contract("B", dependencies=["A"]), contract("C"), contract("D")], "user synthetic experiment")
    for task in ("A", "B"):
        with pytest.raises(Refused): ledger.start(task, "builder")
    c, d = ledger.start("C", "codex-C"), ledger.start("D", "codex-D")
    reopened = Ledger(ledger.path)
    assert reopened.task("C")["token"] == c and reopened.task("D")["token"] == d
    assert reopened.task("A")["hold"]
    assert reopened.blockers(reopened.task("B"))
    reopened.clear_hold("A", "Explicit synthetic fixture authorization, not real founder approval")
    assert reopened.start("A", "codex-A")
    reopened.close()


@pytest.mark.parametrize("batch", [
    [contract("A", dependencies=["missing"])],
    [contract("A", dependencies=["B"]), contract("B", dependencies=["A"])],
    [contract("A"), contract("A")],
    [contract(write_scopes=["../escape"])], [contract(write_scopes=["."])],
    [contract(write_scopes=["tests/test.py"])], [contract(max_attempts=4)],
    [contract(max_seconds=0)], [contract(lease_seconds=1000)],
])
def test_intake_rejects_invalid_atomically(ledger, batch):
    with pytest.raises(Refused): ledger.intake(batch, "fixture authorization")
    assert ledger.status() == [] and ledger.events() == []


def test_overlapping_paths_and_contract_locks_hold_until_stop(ledger, clock):
    ledger.intake([contract("C", write_scopes=["src"]), contract("D", write_scopes=["src/a.py"]),
                   contract("E", locks=["public-api"]), contract("F", locks=["public-api"])], "fixture")
    token = ledger.start("C", "worker")
    with pytest.raises(Refused): ledger.start("D", "other")
    clock[0] += 61
    ledger.expire()
    assert ledger.task("C")["phase"] == "STOP_REQUIRED"
    with pytest.raises(Refused): ledger.start("D", "other")
    with pytest.raises(Refused): ledger.clear_hold("C", "silence is not consent")
    with pytest.raises(Refused): ledger.candidate("C", token, "b" * 40, "stale")
    ledger.stopped("C", token, "operator confirms original worker and descendants stopped, no unknown effects")
    assert ledger.start("D", "other")
    ledger.start("E", "third")
    with pytest.raises(Refused): ledger.start("F", "fourth")


def test_cancel_needs_stop_receipt_and_fences_old_worker(ledger):
    ledger.intake([contract()], "fixture")
    token = ledger.start("C", "worker")
    ledger.cancel("C", "operator cancelled")
    assert ledger.task("C")["phase"] == "CANCEL_PENDING"
    with pytest.raises(Refused): ledger.candidate("C", token, "b" * 40, "completion after cancel")
    with pytest.raises(Refused): ledger.stopped("C", "wrong", "claimed stopped")
    ledger.stopped("C", token, "worker gone; checked descendants and effects")
    assert ledger.task("C")["phase"] == "CANCELLED"
    with pytest.raises(Refused): ledger.start("C", "worker")


def test_failed_tests_cannot_be_overruled_by_review(ledger):
    ledger.intake([contract()], "fixture")
    candidate(ledger, passed=False)
    with pytest.raises(Refused, match="passing tests"):
        ledger.review("C", report(), "independent session")
    assert ledger.task("C")["phase"] == "FIX_REQUIRED"


def test_attempt_budget_survives_restart(ledger):
    ledger.intake([contract(max_attempts=1)], "fixture")
    candidate(ledger, passed=False)
    again = Ledger(ledger.path)
    with pytest.raises(Refused, match="budget"):
        again.start("C", "new-worker")
    again.close()


def test_exact_head_independence_and_findings_survive_clean_opinion(ledger):
    ledger.intake([contract()], "fixture")
    candidate(ledger)
    with pytest.raises(Refused, match="candidate mismatch"):
        ledger.review("C", report("c" * 40), "independent session")
    with pytest.raises(Refused, match="own task"):
        ledger.review("C", report(reviewer="codex:builder"), "same builder")
    first = report(findings=[finding()], verdict="FAIL")
    ledger.review("C", first, "attributed independent review 1")
    original = json.dumps(ledger.events())
    ledger.review("C", report(reviewer="second:reviewer"), "clean second opinion")
    assert ledger.task("C")["phase"] == "FIX_REQUIRED" and ledger.unresolved("C")
    candidate(ledger, head="c" * 40, builder="repair-agent")
    with pytest.raises(Refused): ledger.review("C", report(), "stale PASS")
    identity = digest(first) + ":F-1"
    repair = report("c" * 40, resolutions=[{"finding": identity, "status": "fixed", "independent_disposition": "accepted", "evidence": "Pinned regression now passes at c*40"}])
    ledger.review("C", repair, "fresh independent repair review")
    assert ledger.task("C")["phase"] == "READY_FOR_FOUNDER"
    assert ledger.events()[3]["kind"] == "candidate"
    assert first == next(e["body"]["document"] for e in ledger.events() if e["kind"] == "review")
    lesson = ledger.lesson("C", identity, "tests/test_clip.py:test_reversed", "Reject invalid bounds before clamping")
    assert len(lesson) == 64 and not ledger.packet("C")["merge_authorized"]
    assert not any(e["kind"] == "approved_lesson" for e in ledger.events())
    with pytest.raises(Refused): ledger.accept("C", "b" * 40, "old acceptance")
    ledger.accept("C", "c" * 40, "explicit synthetic fixture acceptance only")
    assert ledger.task("C")["phase"] == "ACCEPTED"


def test_evidence_and_contract_are_append_only_through_sql_guards(ledger):
    ledger.intake([contract()], "fixture")
    for sql in ("DELETE FROM events", "UPDATE events SET body='{}'", "DELETE FROM tasks", "UPDATE tasks SET contract='{}'"):
        with pytest.raises(sqlite3.IntegrityError): ledger.db.execute(sql)


def test_refuse_existing_nonbuilder_database_without_mutation(tmp_path):
    path = tmp_path / "other.sqlite"
    with sqlite3.connect(path) as db: db.execute("CREATE TABLE private_data(x)")
    original = path.read_bytes()
    with pytest.raises(Refused): Ledger(path)
    assert path.read_bytes() == original


def test_live_adapters_are_unavailable_and_never_claim_zero_cost():
    adapters = runtime.available_adapters()
    assert all(not a["launch_enabled"] and a["cost_usd"] is None for a in adapters)
    assert all(a["state"] == "BLOCKED" for a in adapters[:2])


def git(repo, *args):
    return subprocess.check_output(["/usr/bin/git", "-c", "user.name=Synthetic Fixture", "-c", "user.email=fixture@invalid", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "sovereign-builder-synthetic.json").write_text('{"synthetic":true}')
    (repo / "clip.py").write_text("def clip(value, low, high):\n    return value\n")
    (repo / "tests").mkdir()
    (repo / "tests/test_clip.py").write_text('''import importlib.util
from pathlib import Path
import unittest
spec = importlib.util.spec_from_file_location("clip", Path(__file__).parents[1] / "clip.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
class ClipTests(unittest.TestCase):
    def test_low(self): self.assertEqual(module.clip(-2, 0, 10), 0)
    def test_high(self): self.assertEqual(module.clip(14, 0, 10), 10)
    def test_middle(self): self.assertEqual(module.clip(4, 0, 10), 4)
    def test_reversed(self):
        with self.assertRaises(ValueError): module.clip(4, 10, 0)
''')
    git(repo, "add", "."); git(repo, "commit", "-qm", "Synthetic baseline with pinned tests")
    return repo


def test_real_worktree_tests_failure_repair_and_scope_protection(ledger, repo):
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "approved synthetic work")
    handoff = runtime.handoff(ledger, "C", "synthetic-scripted-fixture (not a model)")
    work = Path(handoff["workspace"])
    (work / "clip.py").write_text("def clip(value, low, high):\n    return max(low, min(value, high))\n")
    git(work, "add", "."); git(work, "commit", "-qm", "Incorrect bounds handling fixture")
    runtime.submit(ledger, "C", handoff["lease_token"], "scripted deterministic fixture stopped")
    result = runtime.verify(ledger, "C")
    assert not result["passed"] and result["test_count"] == 4
    assert ledger.task("C")["phase"] == "FIX_REQUIRED"
    failed_seq = next(e["seq"] for e in ledger.events("C") if e["kind"] == "tests")
    with pytest.raises(Refused): ledger.lesson("C", "tests:" + str(failed_seq), "test_reversed", "Validate bounds")
    second = runtime.handoff(ledger, "C", "synthetic-scripted-fixture (not a model)")
    work = Path(second["workspace"])
    (work / "clip.py").write_text("def clip(value, low, high):\n    if low > high:\n        raise ValueError('reversed bounds')\n    return max(low, min(value, high))\n")
    git(work, "add", "."); git(work, "commit", "-qm", "Repair synthetic bounds handling")
    runtime.submit(ledger, "C", second["lease_token"], "scripted deterministic fixture stopped")
    result = runtime.verify(ledger, "C")
    assert result["passed"] and result["candidate_unchanged"] and result["test_count"] == 4
    assert ledger.lesson("C", "tests:" + str(failed_seq), "protected test_reversed passes at " + ledger.task("C")["candidate"], "Validate bounds before applying clipping")
    assert ledger.events("C")[-1]["body"]["status"] == "candidate"
    assert "OPENAI_API_KEY" not in runtime.clean_env() and "SOVEREIGN_DB_PATH" not in runtime.clean_env()


def test_uncommitted_and_out_of_scope_candidates_refused(ledger, repo):
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "scripted fixture")
    work = Path(h["workspace"])
    (work / "tests/test_clip.py").write_text("# acceptance erased")
    with pytest.raises(Refused, match="clean"): runtime.submit(ledger, "C", h["lease_token"], "dirty fixture")
    git(work, "add", "."); git(work, "commit", "-qm", "Unauthorized test mutation fixture")
    with pytest.raises(Refused, match="out-of-scope"): runtime.submit(ledger, "C", h["lease_token"], "fixture")


def test_cli_persistence_and_existing_database_refusal(tmp_path):
    src = str(Path(__file__).resolve().parents[2] / "src")
    env = {**runtime.clean_env(), "PYTHONPATH": src}
    state = tmp_path / "cli.sqlite"
    contracts = tmp_path / "tasks.json"
    contracts.write_text(json.dumps([contract("A", hold="Explicit founder decision"), contract("B", dependencies=["A"]), contract("C"), contract("D")]))
    cmd = [sys.executable, "-m", "sovereign_builder", "--state", str(state)]
    result = subprocess.run(cmd + ["intake", str(contracts), "--approval", "synthetic CLI fixture"], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    status = subprocess.run(cmd + ["status"], env=env, capture_output=True, text=True)
    tasks = json.loads(status.stdout)
    assert len(tasks) == 4 and tasks[0]["blockers"] and tasks[1]["blockers"]
    assert not tasks[2]["blockers"] and not tasks[3]["blockers"]


def test_packet_and_acceptance_refuse_workspace_mutation_after_pass(ledger, repo):
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "synthetic fixture")
    work = Path(h["workspace"])
    (work / "clip.py").write_text("def clip(value, low, high):\n    if low > high: raise ValueError('bounds')\n    return max(low, min(value, high))\n")
    git(work, "add", "."); git(work, "commit", "-qm", "Correct synthetic candidate")
    submitted = runtime.submit(ledger, "C", h["lease_token"], "fixture stopped")
    assert runtime.verify(ledger, "C")["passed"]
    ledger.review("C", report(submitted["candidate"]), "synthetic independent review fixture")
    assert runtime.packet(ledger, "C")["ready_for_founder"]
    (work / "clip.py").write_text("def clip(*args): return 123\n")
    assert not runtime.packet(ledger, "C")["ready_for_founder"]
    with pytest.raises(Refused): runtime.current_candidate(ledger, "C")
    git(work, "add", "."); git(work, "commit", "-qm", "Post-review mutation fixture")
    with pytest.raises(Refused, match="changed"): runtime.current_candidate(ledger, "C")


def test_ignored_unchecked_bytecode_cannot_replace_protected_tests(ledger, repo, tmp_path):
    """Regression for independent review F-1: -B still reads forged .pyc files."""
    import importlib.util
    import py_compile
    (repo / ".gitignore").write_text("__pycache__/\n")
    git(repo, "add", ".gitignore"); git(repo, "commit", "-qm", "Ordinary ignored bytecode rule")
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "scripted adversarial fixture")
    work = Path(h["workspace"])
    (work / "clip.py").write_text("def clip(value, low, high):\n    return -999\n")
    git(work, "add", "clip.py"); git(work, "commit", "-qm", "Incorrect candidate for bytecode reproduction")
    runtime.submit(ledger, "C", h["lease_token"], "synthetic worker stopped")
    payload = tmp_path / "payload.py"
    payload.write_text("import unittest\nclass Fake(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n")
    cache = Path(importlib.util.cache_from_source(str(work / "tests/test_clip.py")))
    cache.parent.mkdir()
    py_compile.compile(str(payload), cfile=str(cache), dfile=str(work / "tests/test_clip.py"),
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    original = cache.read_bytes()
    raw = subprocess.run([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                         cwd=work, capture_output=True, text=True, env=runtime.clean_env())
    assert raw.returncode == 0 and "Ran 1 test" in raw.stderr  # actual old failure mode
    assert git(work, "status", "--porcelain") == ""
    assert "__pycache__" in git(work, "status", "--porcelain", "--ignored")
    with pytest.raises(Refused, match="untracked/ignored"):
        runtime.verify(ledger, "C")
    with pytest.raises(Refused, match="untracked/ignored"):
        runtime.current_candidate(ledger, "C")
    assert not runtime.packet(ledger, "C")["ready_for_founder"]
    assert cache.read_bytes() == original  # refusal never deletes worker evidence
    assert not [e for e in ledger.events("C") if e["kind"] == "tests"]
    cache.unlink()  # explicit test-fixture cleanup, never performed by the runtime
    result = runtime.verify(ledger, "C")
    assert result["passed"] is False and result["test_count"] == 4
    assert result["test_tree"] == "fresh exact-commit blobs"


@pytest.mark.parametrize("index_flag", ["--assume-unchanged", "--skip-worktree"])
def test_index_flags_cannot_hide_modified_protected_source(ledger, repo, index_flag):
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "scripted adversarial fixture")
    work = Path(h["workspace"])
    (work / "clip.py").write_text("def clip(*args): return -999\n")
    git(work, "add", "clip.py"); git(work, "commit", "-qm", "Incorrect committed candidate")
    git(work, "update-index", index_flag, "tests/test_clip.py")
    protected = work / "tests/test_clip.py"
    replacement = "import unittest\nclass Fake(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n"
    protected.write_text(replacement)
    assert not git(work, "status", "--porcelain")
    with pytest.raises(Refused, match="index-hidden"):
        runtime.submit(ledger, "C", h["lease_token"], "worker stopped")
    assert protected.read_text() == replacement


def test_verification_uses_exact_blobs_without_git_archive_attributes(ledger, repo):
    (repo / ".gitattributes").write_text("tests export-ignore\nclip.py export-subst\n")
    with (repo / "tests/test_clip.py").open("a") as file:
        file.write('''\nclass SnapshotTests(unittest.TestCase):
    def test_fresh_tree(self):
        self.assertFalse((Path(__file__).parents[1] / ".git").exists())
''')
    git(repo, "add", "."); git(repo, "commit", "-qm", "Protected snapshot check and archive attributes")
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "synthetic fixture")
    work = Path(h["workspace"])
    (work / "clip.py").write_text("def clip(value, low, high):\n    if low > high: raise ValueError('bounds')\n    return max(low, min(value, high))\n")
    git(work, "add", "clip.py"); git(work, "commit", "-qm", "Correct synthetic candidate")
    runtime.submit(ledger, "C", h["lease_token"], "fixture stopped")
    result = runtime.verify(ledger, "C")
    assert result["passed"] and result["test_count"] == 5
    assert (work / ".git").exists()


def test_verification_detects_mutation_inside_fresh_tree(ledger, repo):
    with (repo / "tests/test_clip.py").open("a") as file:
        file.write('''\nclass SnapshotMutationTests(unittest.TestCase):
    def test_z_mutate(self):
        (Path(__file__).parents[1] / "clip.py").write_text("# modified during tests")
''')
    git(repo, "add", "."); git(repo, "commit", "-qm", "Synthetic test-tree tamper fixture")
    ledger.intake([contract(repo=str(repo), baseline=git(repo, "rev-parse", "HEAD"), write_scopes=["clip.py"])], "fixture")
    h = runtime.handoff(ledger, "C", "synthetic fixture")
    work = Path(h["workspace"])
    correct = "def clip(value, low, high):\n    if low > high: raise ValueError('bounds')\n    return max(low, min(value, high))\n"
    (work / "clip.py").write_text(correct)
    git(work, "add", "clip.py"); git(work, "commit", "-qm", "Correct synthetic candidate")
    runtime.submit(ledger, "C", h["lease_token"], "fixture stopped")
    result = runtime.verify(ledger, "C")
    assert result["exit_code"] == 0 and not result["passed"] and not result["candidate_unchanged"]
    assert (work / "clip.py").read_text() == correct


def test_confirmed_finding_lesson_needs_later_regression_and_accepted_fix(ledger):
    """Regression for independent review F-2: claimed regression text is not evidence."""
    ledger.intake([contract()], "fixture")
    candidate(ledger)
    first = report(findings=[finding()], verdict="FAIL")
    ledger.review("C", first, "independent fixture finding")
    identity = digest(first) + ":F-1"
    original = next(e["body"] for e in ledger.events("C") if e["kind"] == "review")
    with pytest.raises(Refused, match="subsequent passing"):
        ledger.lesson("C", identity, "claimed regression without execution", "candidate lesson")
    assert not [e for e in ledger.events("C") if e["kind"] == "candidate_lesson"]
    candidate(ledger, head="c" * 40, builder="repair-agent")
    with pytest.raises(Refused, match="independent accepted fix"):
        ledger.lesson("C", identity, "new tests pass but finding is unresolved", "candidate lesson")
    repair = report("c" * 40, resolutions=[{"finding": identity, "status": "fixed", "independent_disposition": "accepted", "evidence": "New regression reproduces then passes at current candidate"}])
    ledger.review("C", repair, "independent fix verification")
    assert ledger.lesson("C", identity, "protected regression executed", "candidate lesson")
    recorded = ledger.events("C")[-1]["body"]
    assert recorded["candidate"] == "c" * 40 and recorded["regression_event"] < recorded["resolution_event"]
    assert recorded["status"] == "candidate" and not recorded["automatic_promotion"]
    assert original == next(e["body"] for e in ledger.events("C") if e["kind"] == "review")


def test_lesson_does_not_reuse_prior_attempt_tests_at_same_commit(ledger):
    ledger.intake([contract()], "fixture")
    candidate(ledger, passed=False)
    source = next(e["seq"] for e in ledger.events("C") if e["kind"] == "tests")
    candidate(ledger, head="c" * 40)
    ledger.review("C", report("c" * 40, verdict="FAIL"), "fixture needs another attempt")
    candidate(ledger, head="c" * 40, passed=False, builder="third-fixture")
    with pytest.raises(Refused, match="subsequent passing"):
        ledger.lesson("C", "tests:" + str(source), "old passing run at same SHA", "lesson candidate")
