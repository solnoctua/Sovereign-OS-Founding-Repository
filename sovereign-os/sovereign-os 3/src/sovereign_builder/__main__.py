"""Usage: PYTHONPATH=src python -m sovereign_builder --state /outside/repo/run.sqlite …"""
import argparse
import json
from pathlib import Path
import sys

from .ledger import Ledger, Refused
from . import runtime


def main(argv=None):
    parser = argparse.ArgumentParser(description="Trusted-operator synthetic Builder proof; never launches a paid model.")
    parser.add_argument("--state", required=True, help="Separate development ledger path; never the personal vault")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("intake"); p.add_argument("file"); p.add_argument("--approval", required=True)
    sub.add_parser("status"); sub.add_parser("adapters"); sub.add_parser("expire")
    p = sub.add_parser("handoff"); p.add_argument("task"); p.add_argument("--builder", required=True)
    p = sub.add_parser("submit"); p.add_argument("task"); p.add_argument("--token", required=True); p.add_argument("--receipt", required=True)
    p = sub.add_parser("verify"); p.add_argument("task")
    p = sub.add_parser("review"); p.add_argument("task"); p.add_argument("file"); p.add_argument("--attribution", required=True)
    p = sub.add_parser("packet"); p.add_argument("task")
    p = sub.add_parser("authorize"); p.add_argument("task"); p.add_argument("--decision", required=True)
    p = sub.add_parser("cancel"); p.add_argument("task"); p.add_argument("--reason", required=True)
    p = sub.add_parser("stopped"); p.add_argument("task"); p.add_argument("--token", required=True); p.add_argument("--receipt", required=True)
    p = sub.add_parser("accept"); p.add_argument("task"); p.add_argument("--candidate", required=True); p.add_argument("--decision", required=True)
    p = sub.add_parser("lesson"); p.add_argument("task"); p.add_argument("--finding", required=True); p.add_argument("--regression", required=True); p.add_argument("--proposal", required=True)
    args = parser.parse_args(argv)
    ledger = None
    try:
        path = Path(args.state).resolve()
        # Never accidentally open an existing personal database: ledger signature required.
        if path.exists():
            import sqlite3
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
                names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if names != {"tasks", "events"}:
                    raise Refused("Not a Builder ledger; existing database left untouched")
        ledger = Ledger(path)
        c = args.command
        if c == "intake":
            raw = Path(args.file).read_bytes()
            if len(raw) > 1_000_000: raise Refused("contract file too large")
            ledger.intake(json.loads(raw), args.approval); result = ledger.status()
        elif c == "status": result = ledger.status()
        elif c == "adapters": result = runtime.available_adapters()
        elif c == "expire": ledger.expire(); result = ledger.status()
        elif c == "handoff": result = runtime.handoff(ledger, args.task, args.builder)
        elif c == "submit": result = runtime.submit(ledger, args.task, args.token, args.receipt)
        elif c == "verify": result = runtime.verify(ledger, args.task)
        elif c == "review":
            raw = Path(args.file).read_bytes()
            if len(raw) > 1_000_000: raise Refused("review file too large")
            runtime.current_candidate(ledger, args.task)
            ledger.review(args.task, json.loads(raw), args.attribution); result = runtime.packet(ledger, args.task)
        elif c == "packet": result = runtime.packet(ledger, args.task)
        elif c == "authorize": ledger.clear_hold(args.task, args.decision); result = ledger.task(args.task)
        elif c == "cancel": ledger.cancel(args.task, args.reason); result = ledger.task(args.task)
        elif c == "stopped": ledger.stopped(args.task, args.token, args.receipt); result = ledger.task(args.task)
        elif c == "accept":
            runtime.current_candidate(ledger, args.task)
            ledger.accept(args.task, args.candidate, args.decision); result = ledger.task(args.task)
        elif c == "lesson": result = {"candidate_lesson": ledger.lesson(args.task, args.finding, args.regression, args.proposal)}
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (Refused, ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc), "action": "refused"}), file=sys.stderr)
        return 2
    finally:
        if ledger is not None: ledger.close()


if __name__ == "__main__":
    sys.exit(main())
