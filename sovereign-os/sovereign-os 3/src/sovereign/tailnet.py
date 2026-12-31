"""`python -m sovereign phone …`: turn phone access on or off and manage the paired phones (ADR-0032, PROPOSED).

Runs only when the person types it. It asks this computer's own Tailscale program to serve Sovereign inside their
private network, never on the public internet, and refuses to touch a Serve setup it did not make.
"""
from __future__ import annotations

import json
import os
import subprocess

from . import access, phone, private_files

PROGRAMS = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/local/bin/tailscale",
            "/opt/homebrew/bin/tailscale", "/usr/bin/tailscale")
Refused = private_files.Refused


def program() -> str:
    for path in PROGRAMS:
        if os.access(path, os.X_OK):
            return path
    raise Refused("Tailscale is not installed on this computer. Install it from https://tailscale.com/download, sign in, "
                  "then run this again.")


def ask(*arguments: str) -> dict:
    done = subprocess.run([program(), *arguments], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    try:
        answer = json.loads(done.stdout or b"{}")
    except ValueError:
        answer = None
    if done.returncode or not isinstance(answer, dict):
        raise Refused("Tailscale did not answer. Open the Tailscale app, check that it is connected, then run this again.")
    return answer


def here() -> tuple[str, str]:
    """This computer's name in the private network and the account it belongs to."""
    status = ask("status", "--json")
    me = status.get("Self") or {}
    if status.get("BackendState") != "Running" or not me.get("DNSName"):
        raise Refused("Tailscale is not connected. Open the Tailscale app, sign in and connect, then run this again.")
    if me.get("Tags"):
        raise Refused("This computer is tagged in Tailscale, so requests to it carry no account. Phone access needs it "
                      "to be signed in as you.")
    user = (status.get("User") or {}).get(str(me.get("UserID"))) or {}
    return me["DNSName"].rstrip(".").lower(), user.get("LoginName", "")


def served(host: str) -> tuple[str | None, bool, bool]:
    """What Serve does on this address now: where `/` goes, whether anything else is there, and whether it is public."""
    config = ask("serve", "status", "--json")
    every = [config, *(config.get("Foreground") or {}).values()]
    handlers = {}
    for part in every:
        handlers.update(((part.get("Web") or {}).get(f"{host}:443") or {}).get("Handlers") or {})
    raw = any("443" in (part.get("TCP") or {}) and not part["TCP"]["443"].get("HTTPS") for part in every)
    public = any((part.get("AllowFunnel") or {}).get(f"{host}:443") for part in every)
    root = (handlers.get("/") or {}).get("Proxy")
    other = raw or any(mount != "/" for mount in handlers) or ("/" in handlers and root is None)
    return root, other, public


def _target() -> str:
    run = private_files.read_run()
    return f"http://127.0.0.1:{run['port'] if run else 8765}"


def _phones() -> phone.Phones:
    return phone.Phones(private_files.state_folder() / phone.FILE)


def turn_on() -> None:
    if not phone.available():
        raise Refused("Phone access needs two more packages:\n  python -m pip install -e '.[phone]'\n"
                      "Then restart Sovereign and run this again.")
    host, login = here()
    target = _target()
    root, other, public = served(host)
    if public:
        raise Refused(f"Tailscale Funnel makes {host} public. Turn it off first: tailscale funnel --https=443 off")
    if other or root not in (None, target):
        raise Refused(f"Tailscale already serves something else on https://{host}. Nothing was changed. Remove it first "
                      "if you no longer need it: tailscale serve --https=443 off")
    print(f"Sovereign will answer at https://{host}, only inside your own Tailscale network and only for {login}.\n"
          "To use HTTPS, this computer's Tailscale name is written in a public certificate list. Your data is not.\n",
          flush=True)
    # In this terminal, not captured: the first time, Tailscale prints a link to approve HTTPS and waits.
    if subprocess.run([program(), "serve", "--bg", "--https=443", target]).returncode:
        raise Refused("Tailscale could not start serving. Follow what it printed above, then run this again.")
    if served(host) != (target, False, False):
        raise Refused("Tailscale is not serving Sovereign the expected way, so phone access stays off. "
                      "See: tailscale serve status")
    _phones().turn_on(host, login, target)          # last: until now Sovereign refuses that address
    print("\nPhone access is on. Pair your iPhone with: python -m sovereign phone pair")


def turn_off() -> None:
    record = _phones().current()
    _phones().turn_off()                    # first: from here on Sovereign refuses every phone
    print("Phone access is off, and every paired phone was removed.")
    try:
        host = record["host"] if record else here()[0]
        root, other, _ = served(host)
        if root is not None and root in (_target(), (record or {}).get("target")) and not other:
            subprocess.run([program(), "serve", "--https=443", "off"], stdin=subprocess.DEVNULL, timeout=30, check=True)
        elif root is not None or other:
            print("Tailscale still serves something on this address that Sovereign did not set up. It was left as it is. "
                  "See: tailscale serve status")
    except (Refused, OSError, subprocess.SubprocessError):
        print("Tailscale may still forward to this computer; Sovereign refuses it. To stop that too: "
              "tailscale serve --https=443 off")


def pair() -> None:
    record, run = _phones().current(), private_files.read_run()
    if record is None:
        raise Refused("Phone access is off. Turn it on first: python -m sovereign phone on")
    if run is None:
        raise Refused("Sovereign is not running. Start it, then run this again.")
    if len(record["devices"]) >= phone.MAX_PHONES:
        raise Refused("Too many phones are paired. Remove one first: python -m sovereign phone list")
    import segno
    link = access.pair_link(run["secret"], record["host"])
    segno.make(link, error="l").terminal(compact=True)
    print(f"\nScan this with your iPhone's Camera. It works once, for {phone.PAIR_SECONDS // 60} minutes.\n"
          "Anyone who scans it from your Tailscale account gets in, so do not share a picture of it.\n"
          "Tailscale must be connected on the iPhone, signed in to the same account.")


def show() -> None:
    record = _phones().current()
    if record is None:
        print("Phone access is off.")
        return
    print(f"Phone access is on: https://{record['host']}")
    for device in record["devices"]:
        print(f"  {device['id']}  {device['name']}  paired {device['paired_at'][:10]}")
    print("Remove one with: python -m sovereign phone remove <the code at the start of its line>"
          if record["devices"] else "No phone is paired. Pair one with: python -m sovereign phone pair")


def remove(device_id: str | None) -> None:
    if not device_id:
        raise Refused("Which phone? See: python -m sovereign phone list")
    if not _phones().remove(device_id):
        raise Refused("No paired phone has that code. See: python -m sovereign phone list")
    print("Removed. That phone can no longer open Sovereign, starting now.\n"
          "If it was lost or stolen, also remove it at https://login.tailscale.com/admin/machines")


def main(action: str | None, device_id: str | None) -> int:
    if action == "remove":
        remove(device_id)
        return 0
    chosen = {"on": turn_on, "off": turn_off, "pair": pair, "list": show, None: show}.get(action)
    if chosen is None or device_id:
        raise Refused("Use: python -m sovereign phone on | pair | list | remove <code> | off")
    try:
        chosen()
    except subprocess.TimeoutExpired:
        raise Refused("Tailscale took too long to answer. Try again.") from None
    return 0
