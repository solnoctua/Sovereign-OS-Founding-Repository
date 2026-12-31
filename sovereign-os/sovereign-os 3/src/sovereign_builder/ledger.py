"""Trusted-operator ledger for bounded, non-sensitive engineering experiments.

This is a coordination/evidence tool, NOT an authorization or OS isolation boundary.
The operator owns this database. Agents must not be given its write path. Direct
SQLite/file access by the same OS identity can defeat the application guards.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import time
import uuid


class Refused(ValueError):
    pass


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def bounded_text(value, name, maximum=4096):
    require(isinstance(value, str) and 0 < len(value) <= maximum and "\x00" not in value,
            f"invalid {name}")
    return value


def scope(value):
    bounded_text(value, "write scope", 512)
    p = PurePosixPath(value)
    require(value != "." and not p.is_absolute() and str(p) == value and
            all(part not in (".", "..", ".git") for part in p.parts), "unsafe write scope")
    return value


def overlaps(left, right):
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


class Ledger:
    def __init__(self, path, clock=time.time):
        self.path = Path(path).resolve()
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            with sqlite3.connect(f"file:{self.path}?mode=ro", uri=True) as existing:
                names = {r[0] for r in existing.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                require(names == {"tasks", "events"}, "Not a Builder ledger; existing database left untouched")
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
              id TEXT PRIMARY KEY, contract TEXT NOT NULL, contract_hash TEXT NOT NULL,
              phase TEXT NOT NULL, hold TEXT, attempts INTEGER NOT NULL DEFAULT 0,
              elapsed REAL NOT NULL DEFAULT 0, token TEXT, expires REAL, started REAL,
              workspace TEXT, candidate TEXT, builder TEXT);
            CREATE TABLE IF NOT EXISTS events (
              seq INTEGER PRIMARY KEY, at REAL NOT NULL, task TEXT, kind TEXT NOT NULL,
              body TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
              BEGIN SELECT RAISE(ABORT, 'append-only evidence'); END;
            CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
              BEGIN SELECT RAISE(ABORT, 'append-only evidence'); END;
            CREATE TRIGGER IF NOT EXISTS contracts_immutable
              BEFORE UPDATE OF id, contract, contract_hash ON tasks
              BEGIN SELECT RAISE(ABORT, 'immutable task contract'); END;
            CREATE TRIGGER IF NOT EXISTS tasks_no_delete BEFORE DELETE ON tasks
              BEGIN SELECT RAISE(ABORT, 'retained task history'); END;
        """)
        self.path.chmod(0o600)

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def event(self, task, kind, body):
        self.db.execute("INSERT INTO events(at,task,kind,body) VALUES(?,?,?,?)",
                        (self.clock(), task, kind, encoded(body)))

    def events(self, task=None):
        rows = self.db.execute("SELECT * FROM events ORDER BY seq") if task is None else self.db.execute(
            "SELECT * FROM events WHERE task=? ORDER BY seq", (task,))
        return [{**dict(row), "body": json.loads(row["body"])} for row in rows]

    def task(self, task):
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        require(row is not None, "unknown task")
        return {**dict(row), "contract": json.loads(row["contract"])}

    def intake(self, contracts, approval):
        bounded_text(approval, "operator approval reference")
        require(isinstance(contracts, list) and 0 < len(contracts) <= 100, "task batch limit")
        with self.transaction():
            known = {r[0] for r in self.db.execute("SELECT id FROM tasks")}
            for c in contracts:
                required = {"id", "objective", "repo", "baseline", "write_scopes", "locks",
                            "dependencies", "max_attempts", "max_seconds", "lease_seconds",
                            "acceptance", "protected_paths", "skills", "hold"}
                require(isinstance(c, dict) and set(c) == required, "task contract fields mismatch")
                require(isinstance(c["id"], str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", c["id"]), "invalid task id")
                require(c["id"] not in known, "duplicate task id")
                known.add(c["id"])
                bounded_text(c["objective"], "objective")
                require(isinstance(c["baseline"], str) and re.fullmatch(r"[0-9a-f]{40}", c["baseline"]), "exact baseline required")
                require(isinstance(c["repo"], str) and Path(c["repo"]).is_absolute(), "absolute repository required")
                require(isinstance(c["write_scopes"], list) and 0 < len(c["write_scopes"]) <= 32, "write scope required")
                for item in c["write_scopes"]:
                    scope(item)
                require(isinstance(c["protected_paths"], list) and len(c["protected_paths"]) <= 32, "protected paths required")
                for item in c["protected_paths"]:
                    scope(item)
                    require(not any(overlaps(item, s) for s in c["write_scopes"]), "protected path overlaps write scope")
                for key in ("locks", "dependencies", "skills"):
                    require(isinstance(c[key], list) and len(c[key]) <= 32 and len(set(c[key])) == len(c[key]), f"invalid {key}")
                    for item in c[key]:
                        bounded_text(item, key, 256)
                require(type(c["max_attempts"]) is int and 1 <= c["max_attempts"] <= 3, "attempt limit 1..3")
                require(type(c["max_seconds"]) is int and 1 <= c["max_seconds"] <= 3600, "time limit 1..3600")
                require(type(c["lease_seconds"]) is int and 1 <= c["lease_seconds"] <= c["max_seconds"], "invalid lease")
                bounded_text(c["acceptance"], "acceptance criteria")
                if c["hold"] is not None:
                    bounded_text(c["hold"], "founder decision hold")
                self.db.execute("INSERT INTO tasks(id,contract,contract_hash,phase,hold) VALUES(?,?,?,?,?)",
                                (c["id"], encoded(c), digest(c), "READY", c["hold"]))
                self.event(c["id"], "approved_task", {"approval": approval, "contract_hash": digest(c),
                                                       "cost_usd": None, "paid_execution_authorized": False})
            graph = {r["id"]: json.loads(r["contract"])["dependencies"] for r in self.db.execute("SELECT id,contract FROM tasks")}
            visiting, visited = set(), set()
            def visit(node):
                require(node in graph, "unknown dependency")
                require(node not in visiting, "dependency cycle")
                if node in visited:
                    return
                visiting.add(node)
                for dep in graph[node]:
                    visit(dep)
                visiting.remove(node)
                visited.add(node)
            for node in graph:
                visit(node)

    def blockers(self, t):
        reasons = []
        if t["phase"] not in ("READY", "FIX_REQUIRED"):
            reasons.append("phase:" + t["phase"])
        if t["hold"]:
            reasons.append("hold:" + t["hold"])
        c = t["contract"]
        if t["attempts"] >= c["max_attempts"] or t["elapsed"] >= c["max_seconds"]:
            reasons.append("budget exhausted")
        for dep in c["dependencies"]:
            if self.task(dep)["phase"] != "ACCEPTED":
                reasons.append("requires founder-accepted artifact:" + dep)
        for other in self.db.execute("SELECT id FROM tasks WHERE token IS NOT NULL"):
            if other[0] == t["id"]:
                continue
            active = self.task(other[0])
            if c["repo"] == active["contract"]["repo"] and any(
                overlaps(a, b) for a in c["write_scopes"] for b in active["contract"]["write_scopes"]
            ) or set(c["locks"]) & set(active["contract"]["locks"]):
                reasons.append("held write/contract lock:" + active["id"])
        return reasons

    def status(self):
        return [{**self.task(r[0]), "blockers": self.blockers(self.task(r[0]))}
                for r in self.db.execute("SELECT id FROM tasks ORDER BY id")]

    def clear_hold(self, task, decision):
        bounded_text(decision, "explicit founder decision")
        with self.transaction():
            t = self.task(task)
            require(t["hold"] is not None and t["token"] is None, "cannot clear a worker-outcome hold")
            require(t["phase"] in ("READY", "FIX_REQUIRED"), "terminal/verification state cannot be authorized anew")
            self.event(task, "founder_decision", {"previous_hold": t["hold"], "decision": decision})
            self.db.execute("UPDATE tasks SET hold=NULL WHERE id=?", (task,))

    def start(self, task, builder):
        bounded_text(builder, "builder principal", 256)
        with self.transaction():
            t = self.task(task)
            require(not self.blockers(t), "; ".join(self.blockers(t)))
            token = uuid.uuid4().hex
            now = self.clock()
            remaining = t["contract"]["max_seconds"] - t["elapsed"]
            self.db.execute("UPDATE tasks SET phase='RUNNING', attempts=attempts+1, token=?, expires=?, started=?, candidate=NULL, builder=?, workspace=NULL WHERE id=?",
                            (token, now + min(remaining, t["contract"]["lease_seconds"]), now, builder, task))
            self.event(task, "worker_admitted", {"token": token, "builder": builder,
                                                "adapter": "operator-assisted", "cost_usd": None})
            return token

    def lease(self, task, token):
        t = self.task(task)
        require(t["phase"] == "RUNNING" and t["token"] == token and
                self.clock() < t["expires"], "stale/expired worker lease")
        return t

    def workspace(self, task, token, path):
        with self.transaction():
            self.lease(task, token)
            self.db.execute("UPDATE tasks SET workspace=? WHERE id=?", (str(path), task))
            self.event(task, "workspace", {"path": str(path)})

    def expire(self):
        with self.transaction():
            for row in self.db.execute("SELECT id FROM tasks WHERE phase='RUNNING' AND expires<=?", (self.clock(),)).fetchall():
                self.db.execute("UPDATE tasks SET phase='STOP_REQUIRED', hold='Expired lease: confirm worker and descendants stopped; reconcile effects' WHERE id=?", (row[0],))
                self.event(row[0], "expired_lease", {"redispatch_allowed": False})

    def cancel(self, task, reason):
        bounded_text(reason, "cancellation reason")
        with self.transaction():
            t = self.task(task)
            require(t["phase"] not in ("ACCEPTED", "CANCELLED"), "terminal task")
            self.db.execute("UPDATE tasks SET phase=?, hold=? WHERE id=?",
                            ("CANCEL_PENDING" if t["token"] else "CANCELLED", reason, task))
            self.event(task, "cancellation_requested", {"reason": reason, "stop_confirmed": t["token"] is None})

    def stopped(self, task, token, receipt):
        bounded_text(receipt, "operator stop/effect reconciliation receipt")
        with self.transaction():
            t = self.task(task)
            require(t["token"] == token and t["phase"] in ("STOP_REQUIRED", "CANCEL_PENDING"), "no matching stopped worker")
            phase = "CANCELLED" if t["phase"] == "CANCEL_PENDING" else "FIX_REQUIRED"
            elapsed = max(0, self.clock() - t["started"])
            self.db.execute("UPDATE tasks SET phase=?, token=NULL, hold=NULL, elapsed=elapsed+? WHERE id=?", (phase, elapsed, task))
            self.event(task, "operator_confirmed_stop", {"token": token, "receipt": receipt})

    def candidate(self, task, token, candidate, receipt):
        bounded_text(receipt, "execution receipt")
        require(re.fullmatch(r"[0-9a-f]{40}", candidate or ""), "exact candidate required")
        with self.transaction():
            t = self.lease(task, token)
            require(t["workspace"], "workspace missing")
            elapsed = max(0, self.clock() - t["started"])
            self.db.execute("UPDATE tasks SET phase='VERIFYING', candidate=?, token=NULL, elapsed=elapsed+? WHERE id=?", (candidate, elapsed, task))
            self.event(task, "candidate", {"candidate": candidate, "builder": t["builder"], "receipt": receipt,
                                          "elapsed_seconds": elapsed, "cost_usd": None, "usage": None})

    def tested(self, task, candidate, passed, evidence):
        with self.transaction():
            t = self.task(task)
            require(t["phase"] == "VERIFYING" and candidate == t["candidate"], "test candidate mismatch")
            self.event(task, "tests", {"candidate": candidate, "passed": passed,
                                       "criteria_hash": digest(t["contract"]["acceptance"]), **evidence})
            self.db.execute("UPDATE tasks SET phase=? WHERE id=?", ("AUDITING" if passed else "FIX_REQUIRED", task))

    def review(self, task, document, attribution_receipt):
        """Operator imports reviewer-owned bytes, not authenticated by an agent claim."""
        bounded_text(attribution_receipt, "independent attribution receipt")
        with self.transaction():
            t = self.task(task)
            require(t["phase"] in ("AUDITING", "FIX_REQUIRED", "READY_FOR_FOUNDER"), "task not reviewable")
            require(set(document) == {"candidate", "reviewer", "verdict", "findings", "resolutions"}, "review fields")
            require(document["candidate"] == t["candidate"], "review candidate mismatch")
            history = self.events(task)
            latest_candidate = max((e["seq"] for e in history if e["kind"] == "candidate"), default=0)
            test_runs = [e for e in history if e["kind"] == "tests" and e["seq"] > latest_candidate]
            require(test_runs and test_runs[-1]["body"]["passed"] and
                    test_runs[-1]["body"]["candidate"] == t["candidate"], "current candidate needs passing tests")
            bounded_text(document["reviewer"], "reviewer", 256)
            builders = {e["body"]["builder"] for e in self.events(task) if e["kind"] == "worker_admitted"}
            require(document["reviewer"] not in builders, "builder cannot independently review own task")
            require(document["verdict"] in ("PASS", "FAIL"), "review verdict")
            require(isinstance(document["findings"], list) and len(document["findings"]) <= 100, "findings limit")
            prior = self.unresolved(task)
            review_hash = digest(document)
            require(not any(e["kind"] == "review" and e["body"]["sha256"] == review_hash for e in self.events(task)), "duplicate review")
            ids = set()
            for f in document["findings"]:
                require(set(f) == {"id", "severity", "title", "summary", "evidence", "reproduction", "confidence", "status", "builder_response", "independent_disposition"}, "findings format mismatch")
                require(re.fullmatch(r"F-[0-9]+", f["id"]) and f["id"] not in ids, "duplicate/invalid finding id")
                ids.add(f["id"])
                require(f["confidence"] in ("confirmed", "needs_validation", "rejected"), "finding confidence")
                require(f["severity"] in ("P0", "P1", "P2", "P3", None), "finding severity")
                require(f["status"] in ("open", "fixed", "wontfix", "deferred"), "finding status")
                require(f["independent_disposition"] in ("accepted", "not_accepted", "pending"), "finding disposition")
                bounded_text(f["title"], "finding title")
                bounded_text(f["summary"], "finding summary")
                require(isinstance(f["evidence"], list) and f["evidence"], "finding evidence required")
                require(f["confidence"] != "confirmed" or f["reproduction"], "confirmed finding requires reproduction")
                require(f["confidence"] != "needs_validation" or f["severity"] is None, "unvalidated finding cannot have severity")
                require(f["builder_response"] == [], "original findings cannot contain builder edits")
            require(isinstance(document["resolutions"], list), "resolution list")
            for r in document["resolutions"]:
                require(set(r) == {"finding", "status", "independent_disposition", "evidence"}, "resolution fields")
                require(r["finding"] in prior, "resolution must reference retained unresolved finding")
                require(r["status"] == "fixed" and r["independent_disposition"] == "accepted", "only independently verified fixes close findings")
                bounded_text(r["evidence"], "fix verification evidence")
            self.event(task, "review", {"sha256": review_hash, "document": document,
                                         "attribution_receipt": attribution_receipt,
                                         "ownership": "operator-attested; not cryptographically authenticated"})
            unresolved = self.unresolved(task)
            self.db.execute("UPDATE tasks SET phase=? WHERE id=?",
                            ("READY_FOR_FOUNDER" if document["verdict"] == "PASS" and not unresolved else "FIX_REQUIRED", task))

    def unresolved(self, task):
        findings = {}
        for e in self.events(task):
            if e["kind"] != "review":
                continue
            data = e["body"]
            for f in data["document"]["findings"]:
                if f["confidence"] != "rejected" and (f["severity"] != "P3"):
                    if f["status"] != "fixed" or f["independent_disposition"] != "accepted":
                        findings[data["sha256"] + ":" + f["id"]] = f
            for r in data["document"]["resolutions"]:
                findings.pop(r["finding"], None)
        return findings

    def accept(self, task, candidate, decision):
        bounded_text(decision, "founder acceptance reference")
        with self.transaction():
            t = self.task(task)
            require(t["phase"] == "READY_FOR_FOUNDER" and t["candidate"] == candidate and not self.unresolved(task), "not ready for founder acceptance")
            self.event(task, "founder_accepted", {"candidate": candidate, "decision": decision, "merged": False})
            self.db.execute("UPDATE tasks SET phase='ACCEPTED' WHERE id=?", (task,))

    def lesson(self, task, finding, regression, proposal):
        bounded_text(regression, "regression evidence")
        bounded_text(proposal, "candidate lesson")
        with self.transaction():
            history = self.events(task)
            confirmed = {e["body"]["sha256"] + ":" + f["id"]: e["seq"] for e in history if e["kind"] == "review"
                         for f in e["body"]["document"]["findings"] if f["confidence"] == "confirmed"}
            failed_tests = {"tests:" + str(e["seq"]): e["seq"] for e in history if e["kind"] == "tests" and e["body"]["passed"] is False}
            require(finding in confirmed or finding in failed_tests, "lesson needs confirmed reviewer evidence or an actual failed test receipt")
            source_seq = confirmed.get(finding, failed_tests.get(finding))
            candidate = self.task(task)["candidate"]
            candidate_seq = max((e["seq"] for e in history if e["kind"] == "candidate"), default=0)
            regression_runs = [e for e in history if e["kind"] == "tests" and e["seq"] > max(source_seq, candidate_seq)]
            require(regression_runs and regression_runs[-1]["body"]["passed"] and
                    regression_runs[-1]["body"]["candidate"] == candidate,
                    "lesson requires subsequent passing regression evidence for the current candidate")
            regression_event = regression_runs[-1]
            resolution_event = None
            if finding in confirmed:
                resolutions = [e for e in history if e["kind"] == "review" and
                               e["seq"] > regression_event["seq"] and e["body"]["document"]["candidate"] == candidate and
                               any(r["finding"] == finding and r["status"] == "fixed" and
                                   r["independent_disposition"] == "accepted" for r in e["body"]["document"]["resolutions"])]
                require(resolutions and finding not in self.unresolved(task), "lesson requires an independent accepted fix after regression verification")
                resolution_event = resolutions[-1]["seq"]
            body = {"finding": finding, "regression": regression, "proposal": proposal,
                    "candidate": candidate, "regression_event": regression_event["seq"],
                    "resolution_event": resolution_event, "status": "candidate", "automatic_promotion": False}
            self.event(task, "candidate_lesson", body)
            return digest(body)

    def packet(self, task):
        t = self.task(task)
        return {"task": t, "unresolved_findings": self.unresolved(task), "evidence": self.events(task),
                "ready_for_founder": t["phase"] == "READY_FOR_FOUNDER", "merge_authorized": False,
                "live_runtime_verified": False, "isolation_verified": False, "cost_usd": None,
                "limitations": "Trusted-operator, non-sensitive proof. No authenticated reviewer boundary or autonomous runtime."}
