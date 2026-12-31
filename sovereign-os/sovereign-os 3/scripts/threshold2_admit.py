#!/usr/bin/env python3
"""Threshold 2 project admission that follows the independently reviewed frozen plan exactly.

Reviewed plan: docs/reviews/evidence/2026-12-02-threshold2/frozen-admission-plan-sanitized.json (final findings PASS,
F-1 fixed by the deterministic footer). Each of the ten package documents becomes ONE ordinary `private` source
record whose stored body is, byte for byte, the plan's header + the exact UTF-8 source text (trailing newline kept) +
the plan's footer. Every body's SHA-256 must equal the plan's `stored_body_sha256` before anything is written.

Differences from ~/Sovereign/import_onboarding_v1.py (2026-12-03): that importer strips the source text and uses
another wrapper, so its stored bodies match 0/10 of the reviewed hashes; it also defaults to port 8765, the
founder's main instance. This script uses the reviewed wrapper, has no default port, refuses 8765, and requires the
target vault to be the separate project vault: empty, or holding only exact bodies from this plan (resume).

DRY RUN by default. `--apply` also needs `--founder-approval DATE` (the date the founder approved this plan and
signed the owner discipline). No claims, approvals, restore or model calls. Loopback only. Standard library only.
The receipt holds record ids and hashes only and is never written inside a Git working tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile

HEADERS: dict[str, str] = {}       # the running instance's bearer token (ADR-0019), read from a 0600 file, never argv
ROOT = "sovereign-onboarding-v1/"
MAIN_INSTANCE_PORT = 8765
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))  # loopback only


class Refused(Exception):
    pass


def load_plan(path: str) -> dict:
    plan = json.load(open(path, encoding="utf-8"))
    if plan.get("format") != "sovereign.onboarding.admission-plan.v1" or len(plan.get("documents", [])) != 10:
        raise Refused("not the reviewed ten-document admission plan; nothing imported.")
    if plan.get("cloud_disclosure_authorized") or plan.get("paid_budget_authorized"):
        raise Refused("the plan claims cloud or budget authority it was not reviewed for; nothing imported.")
    return plan


def bodies(plan: dict, zip_path: str) -> list[dict]:
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for d in plan["documents"]:
            raw = z.read(ROOT + d["relative_path"])
            if hashlib.sha256(raw).hexdigest() != d["sha256"] or len(raw) != d["bytes"]:
                raise Refused(f"{d['relative_path']} does not match its reviewed hash; nothing imported.")
            body = d["header"] + raw.decode("utf-8") + plan["footer"]
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if digest != d["stored_body_sha256"] or len(body) != d["stored_codepoints"] or body != body.strip():
                raise Refused(f"{d['relative_path']} would not be stored exactly as reviewed; nothing imported.")
            inner = body[len(d["header"]):len(body) - len(plan["footer"])]
            if hashlib.sha256(inner.encode("utf-8")).hexdigest() != d["sha256"]:
                raise Refused(f"{d['relative_path']}: inner text does not recover the source bytes; nothing imported.")
            out.append({"id": d["id"], "file": d["relative_path"], "source_sha256": d["sha256"],
                        "body": body, "body_sha256": digest})
    return out


def call(base: str, method: str, path: str, body=None):
    req = urllib.request.Request(base + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={**HEADERS, **({"Content-Type": "application/json"} if body is not None else {})})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


def records(base: str) -> list[dict]:
    return call(base, "GET", "/api/memories")["records"]


def claims(base: str) -> list:
    got = call(base, "GET", "/api/claims")
    return got.get("claims", got) if isinstance(got, dict) else got


def inside_git_tree(path: str) -> bool:
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return True
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plan", required=True, help="the frozen admission plan JSON (sanitized or private original)")
    p.add_argument("--zip", required=True, help="sovereign-onboarding-v1.zip")
    p.add_argument("--port", type=int, required=True, help="the separate project-vault instance; 8765 is refused")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--founder-approval", metavar="YYYY-MM-DD", help="required with --apply")
    p.add_argument("--receipt", help="receipt path outside any Git tree (default: ~/Sovereign/receipts/...)")
    p.add_argument("--header-file", required=True, help="the running instance's authorization.header (mode 0600)")
    a = p.parse_args(argv)
    base = f"http://127.0.0.1:{a.port}"
    try:
        if a.port == MAIN_INSTANCE_PORT:
            raise Refused("port 8765 is the founder's main instance; the reviewed plan targets a separate project vault.")
        if a.apply and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.founder_approval or ""):
            raise Refused("--apply needs --founder-approval YYYY-MM-DD (plan and owner discipline approved).")
        with open(a.header_file, encoding="utf-8") as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                raise Refused("--header-file must have mode 0600.")
            name, _, value = f.readline().strip().partition(": ")
        if name != "Authorization" or not value:
            raise Refused("--header-file must hold one Authorization line.")
        HEADERS[name] = value
        plan = load_plan(a.plan)
        docs = bodies(plan, a.zip)
        health = call(base, "GET", "/api/health")
        if health.get("status") != "ok":
            raise Refused("the application is not ready; nothing imported.")
        print(f"App at {base}: build {health.get('build_id')}, Security Gate {health.get('security_gate')}")
        print(f"Plan runtime commit {plan['runtime_commit'][:7]}; confirm the running build matches it or record why not.")
        expected = {d["body_sha256"]: d for d in docs}
        existing = records(base)
        foreign = [r for r in existing if hashlib.sha256(str(r["content"]).encode()).hexdigest() not in expected]
        if foreign:
            raise Refused(f"the vault holds {len(foreign)} record(s) outside this plan: not the empty project vault.")
        if claims(base):
            raise Refused("the vault holds claims: not the empty project vault; nothing imported.")
        done = {hashlib.sha256(str(r["content"]).encode()).hexdigest(): r["id"] for r in existing}
        if len(done) != len(existing):
            raise Refused("a plan document is present more than once: stop and decide (nothing changed).")
        todo = [d for d in docs if d["body_sha256"] not in done]
        print(f"Verified 10/10 source and stored-body hashes against the plan. Present: {10 - len(todo)}. To import: {len(todo)}.")
        if not a.apply:
            for d in todo:
                print(f"  would import {d['id']} {d['file']} ({len(d['body'])} chars, body {d['body_sha256'][:12]}…)")
            print("Dry run only: nothing changed.")
            return 0
        receipt_path = a.receipt or os.path.expanduser(
            time.strftime("~/Sovereign/receipts/threshold2-admission-%Y%m%dT%H%M%SZ.json", time.gmtime()))
        if inside_git_tree(receipt_path):
            raise Refused("the receipt path is inside a Git working tree; choose a private location.")
        os.makedirs(os.path.dirname(receipt_path), mode=0o700, exist_ok=True)
        for d in docs:
            if d["body_sha256"] in done:
                d["record_id"], d["status"] = done[d["body_sha256"]], "already admitted"
                continue
            try:
                rec = call(base, "POST", "/api/memories", {"content": d["body"], "sensitivity": "private"})
                d["record_id"], d["status"] = rec.get("id"), "imported"
            except urllib.error.HTTPError as exc:
                raise Refused(f"the app refused {d['file']} (HTTP {exc.code}); earlier documents stay admitted.") from None
            except (urllib.error.URLError, OSError):
                raise Refused(f"outcome for {d['file']} is unknown; do not retry blindly. Rerun the dry run to see "
                              "whether it is present.") from None
            print(f"  admitted {d['id']} {d['file']} -> {d['record_id']}")
        final = {r["id"]: r for r in records(base)}
        verified = [d["record_id"] in final and
                    hashlib.sha256(str(final[d["record_id"]]["content"]).encode()).hexdigest() == d["body_sha256"]
                    for d in docs]
        receipt = {"package": "sovereign-onboarding-v1", "plan_format": plan["format"],
                   "plan_runtime_commit": plan["runtime_commit"], "founder_approval": a.founder_approval,
                   "admitted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "app": base,
                   "build_id": health.get("build_id"), "all_verified": all(verified),
                   "documents": [{k: d[k] for k in ("id", "file", "source_sha256", "body_sha256", "record_id", "status")}
                                 for d in docs]}
        fd = os.open(receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never overwrite a receipt
        with os.fdopen(fd, "w") as f:
            json.dump(receipt, f, indent=2)
        print(f"Stored-body verification: {sum(verified)}/10 exact. Receipt: {receipt_path}")
        return 0 if all(verified) else 1
    except Refused as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 3
    except (urllib.error.URLError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"Failed: could not reach the app on --port or read the inputs ({type(exc).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
