"""Read-only view of a Builder ledger (ADR-0009) for the VELA interface. Founder decision 2026-12-04.

The application never writes, creates or migrates a ledger and offers no Builder action. The ledger path comes only
from server configuration (`SOVEREIGN_BUILDER_LEDGER`), never from a request. A lease token is a capability and is
never returned. Neither are workspace or repository paths and event bodies, which can hold receipts and approval text.
Reading a WAL-mode ledger can leave SQLite's standard `-wal`/`-shm` index files beside it (the Builder creates the same
files); the database itself is opened with `mode=ro` and never written.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

ENV = "SOVEREIGN_BUILDER_LEDGER"
MAX_EVENTS = 50
TASK_FIELDS = ("id", "phase", "hold", "attempts", "elapsed", "started", "candidate", "builder", "contract_hash")
CONTRACT_FIELDS = ("objective", "baseline", "dependencies", "max_attempts", "max_seconds")


def _unavailable(reason: str) -> dict:
    return {"configured": True, "available": False, "reason": reason, "read_only": True}


def read(vault_path: str | None, configured: str | None = None) -> dict:
    """The ledger's tasks and latest event kinds, or why there is nothing to show. Never raises for a bad ledger."""
    configured = os.getenv(ENV) if configured is None else configured
    if not configured:
        return {"configured": False, "available": False, "read_only": True,
                "reason": "No Builder ledger is configured for this application."}
    path = Path(configured).expanduser()
    if not path.is_absolute():
        return _unavailable("The configured Builder ledger path is not absolute.")
    path = path.resolve()
    if vault_path and path == Path(vault_path).expanduser().resolve():
        return _unavailable("The configured Builder ledger is the personal vault; it was not opened.")
    if not path.is_file():
        return _unavailable("No Builder ledger exists yet at the configured location.")
    try:
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return _unavailable("The Builder ledger could not be opened read-only.")
    try:
        db.row_factory = sqlite3.Row
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables != {"tasks", "events"}:
            return _unavailable("The configured file is not a Builder ledger; it was left untouched.")
        rows = db.execute(f"SELECT {', '.join(TASK_FIELDS)}, contract FROM tasks ORDER BY id").fetchall()
        phases = {r["id"]: r["phase"] for r in rows}
        tasks = []
        for r in rows:
            contract = json.loads(r["contract"])
            task = {k: r[k] for k in TASK_FIELDS}
            task.update({k: contract.get(k) for k in CONTRACT_FIELDS})
            # The same rule as Ledger.blockers for dependencies: a dependency counts only once ACCEPTED.
            task["waiting_on"] = [d for d in contract.get("dependencies", []) if phases.get(d) != "ACCEPTED"]
            tasks.append(task)
        events = [dict(r) for r in db.execute(
            "SELECT seq, at, task, kind FROM events ORDER BY seq DESC LIMIT ?", (MAX_EVENTS,))]
        total = db.execute("SELECT count(*) FROM events").fetchone()[0]
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        return _unavailable("The Builder ledger could not be read.")
    finally:
        db.close()
    return {"configured": True, "available": True, "read_only": True, "tasks": tasks,
            "events": events, "event_count": total, "merge_authorized": False}
