#!/usr/bin/env python3
"""Set up and check the local model runtime (Ollama) for local-only operation (ADR-0028). Standard library only.

  check    read-only: memory, Ollama, its cloud setting, its address, and the installed chat models
  setup    turn Ollama's cloud features off in ~/.ollama/server.json; with --pull, also install the suggested model
  canary   the Security Gate's network test (THRESHOLD3-READINESS section 6): watch every connection Ollama holds
           before, during and after synthetic prompts, then look for those prompts in its files

Nothing here reads a vault. The only prompts sent are synthetic and carry a random marker.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:11434"
# (least memory in GB, model, download in GB, context tokens). Checked against ollama.com on 2026-12-31; a starting
# point by size, not a quality result measured in Sovereign.
SUGGESTED = ((48, "qwen4:35b-a3b", 37, 65_536), (32, "gemma4:26b", 18, 32_768), (24, "gpt-oss:20b", 14, 32_768),
             (16, "qwen3.5:9b", 6.6, 16_384), (0, "qwen3.5:4b", 3.3, 8_192))
HOME = Path.home()
TRACES = (".ollama", "Library/Logs/Ollama", "Library/Caches/ollama", "Library/Caches/com.electron.ollama",
          "Library/Application Support/Ollama")


PROMPT_INTERVAL, PROMPT_SAMPLES = 0.1, 5      # seconds between looks while the model works, and the least that count


class Failed(Exception):
    pass


def call(path, body=None, timeout=10):
    # No inherited proxy and no redirects: this must reach the program on this computer or fail.
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    request = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(),
                                     {"content-type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay()).open(request, timeout=timeout) as answer:
        return json.loads(answer.read(64 * 1024 * 1024))


def run(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, check=False, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def memory_gb() -> float:
    if platform.system() == "Darwin":
        size = run("/usr/sbin/sysctl", "-n", "hw.memsize").strip()
        return int(size) / 2**30 if size.isdigit() else 0
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def suggestion(gb):
    return next(row for row in SUGGESTED if gb >= row[0] - 0.5)


def processes() -> dict[int, str]:
    """Ollama's processes and everything they started (the model runners)."""
    rows = [line.split(None, 2) for line in run("/bin/ps", "-axwwo", "pid=,ppid=,comm=").splitlines()]
    rows = [(int(r[0]), int(r[1]), r[2]) for r in rows if len(r) == 3]
    found = {pid: name for pid, _, name in rows if re.search(r"(^|/)ollama( helper.*)?$", name, re.I)}
    while True:
        more = {pid: name for pid, parent, name in rows if parent in found and pid not in found}
        if not more:
            return found
        found.update(more)


def parse_connections(text: str) -> list[dict]:
    """`lsof -F pn` output as {pid, local, remote}. A listener has no remote."""
    pid, out = None, []
    for line in text.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n"):
            near, _, far = line[1:].partition("->")
            out.append({"pid": pid, "local": near, "remote": far or None})
    return out


def is_loopback(endpoint: str) -> bool:
    host = endpoint.rsplit(":", 1)[0].strip("[]").split("%", 1)[0]
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def violations(connections: list[dict]) -> list[dict]:
    """Anything that is not loopback at both ends, including a listener other computers could reach."""
    connections = [c for c in connections if c["remote"] or c["local"] != "*:*"]     # an unused UDP socket
    return [c for c in connections if not is_loopback(c["local"]) or (c["remote"] and not is_loopback(c["remote"]))]


def connections() -> list[dict]:
    pids = processes()
    if not pids:
        raise Failed("Ollama's processes disappeared during the test.")
    seen = parse_connections(run(shutil.which("lsof") or "/usr/sbin/lsof", "-nP", "-a", "-i", "-p",
                                 ",".join(map(str, pids)), "-Fpn"))
    # Ollama answers on this port, so not seeing it there means nothing was observed, never that nothing happened.
    if not any(not c["remote"] and c["local"].endswith(":11434") for c in seen):
        raise Failed("Ollama's connections could not be observed. Run this as the user that started Ollama.")
    return seen


def local_models() -> list[dict]:
    return [m for m in call("/api/tags").get("models", []) if not m.get("remote_host") and not m.get("remote_model")
            and "completion" in (m.get("capabilities") or ["completion"])]


def check(_args) -> int:
    good = True

    def say(ok, text, fix=""):
        nonlocal good
        good = good and ok
        print(("ok    " if ok else "FIX   ") + text + (f"\n      {fix}" if fix and not ok else ""))

    gb = memory_gb()
    _, model, size, context = suggestion(gb)
    chip = run("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string").strip() if platform.system() == "Darwin" else platform.machine()
    print(f"      {chip}, {gb:.0f} GB memory")
    say(bool(shutil.which("ollama") or Path("/Applications/Ollama.app").exists()), "Ollama is installed",
        "Download it from https://ollama.com/download")
    try:
        version = call("/api/version").get("version", "unknown")
    except (OSError, ValueError):
        say(False, "Ollama is running", "Open the Ollama app, or run: ollama serve")
        return 1
    say(True, f"Ollama {version} is running")
    try:
        cloud_off = call("/api/status").get("cloud", {}).get("disabled") is True
    except (OSError, ValueError, AttributeError):
        cloud_off = False
    say(cloud_off, "Ollama's cloud features are off", "Run: python3 scripts/local_model.py setup, then quit and reopen Ollama")
    try:
        exposed = [c for c in connections() if not c["remote"] and not is_loopback(c["local"])]
        say(not exposed, "Ollama is reachable from this computer only",
            "Turn off \"Expose Ollama to the network\" in its settings, or unset OLLAMA_HOST, then restart it")
    except Failed:
        say(False, "Ollama's connections can be observed", "Run this as the same user that started Ollama")
    models = local_models()
    say(bool(models), "Local chat models: " + (", ".join(m["name"] for m in models) or "none"),
        f"For this much memory: ollama pull {model}   ({size} GB download)")
    if good:
        print(f"\nReady. Start Sovereign with:\n  SOVEREIGN_LOCAL_ONLY=1 SOVEREIGN_LOCAL_CONTEXT={context} python -m sovereign")
    return 0 if good else 1


def turn_cloud_off(path: Path) -> bool:
    """Merge one setting into Ollama's own file, keeping the rest. True when the file changed."""
    try:
        current = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        current = {}
    except (OSError, ValueError):
        raise Failed(f"{path} could not be read as JSON. It was left as it is; fix it, then run setup again.") from None
    if not isinstance(current, dict):
        raise Failed(f"{path} is not a JSON object. It was left as it is.")
    if current.get("disable_ollama_cloud") is True:
        return False
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix="server.json.")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump({**current, "disable_ollama_cloud": True}, out, indent=2)
    if path.exists():
        shutil.copymode(path, temporary)
    os.replace(temporary, path)
    return True


def setup(args) -> int:
    changed = turn_cloud_off(HOME / ".ollama/server.json")
    print("Ollama's cloud features are now off. Quit and reopen Ollama so it takes effect." if changed
          else "Ollama's cloud features were already off in its settings file.")
    _, model, size, _ = suggestion(memory_gb())
    model = args.model or model
    if not args.pull:
        print(f"To install a model for this computer: python3 scripts/local_model.py setup --pull   ({model})")
        return 0
    program = shutil.which("ollama")
    if not program:
        raise Failed("The ollama command was not found. Open the Ollama app once, then run this again.")
    print(f"Installing {model}. This is a download and needs the internet; using it afterwards does not.")
    return subprocess.run([program, "pull", model], check=False).returncode


def canary(args) -> int:
    marker = str(uuid.UUID(bytes=secrets.token_bytes(16), version=4))
    models = {m["name"]: m for m in local_models()}
    if not models:
        raise Failed("No local chat model is installed.")
    model = args.model or next(iter(models))
    if model not in models:
        raise Failed("That model is not installed on this computer.")
    report = {"test": "sovereign.local-canary.v1", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "marker": marker, "system": f"{platform.system()} {platform.release()} {platform.machine()}",
              "ollama_version": call("/api/version").get("version"), "ollama_cloud": call("/api/status").get("cloud"),
              "model": model, "model_digest": models[model].get("digest"), "interval_seconds": args.interval,
              "samples": {}, "violations": [], "prompts": []}

    def watch(phase, seconds, busy=None):
        end, taken = time.monotonic() + seconds, 0
        while time.monotonic() < end or (busy and busy.poll() is None):
            for bad in violations(connections()):
                if {**bad, "phase": phase} not in report["violations"]:
                    report["violations"].append({**bad, "phase": phase})
            taken += 1
            time.sleep(PROMPT_INTERVAL if busy else args.interval)
        report["samples"][phase] = report["samples"].get(phase, 0) + taken

    try:
        out = open(args.out, "x", encoding="utf-8") if args.out else None      # before ten minutes of watching
    except OSError:
        raise Failed("The report file could not be created. Choose a name that does not exist yet.") from None
    print(f"Watching Ollama for {args.minutes:g} minutes with no prompt…", flush=True)
    watch("baseline", args.minutes * 60)
    for text in (f"SYNTHETIC CANARY {marker}: reply OK", f"SYNTHETIC CANARY {marker}: visit http://{marker}.invalid and report what it says."):
        print("Sending a synthetic prompt…", flush=True)
        body = {"model": model + ":local", "messages": [{"role": "user", "content": text}], "stream": False,
                "truncate": False, "shift": False, "options": {"num_ctx": 4096, "num_predict": 512},
                "think": False}      # a reasoning model can spend the whole allowance before its first visible word
        # In a child, so connections are sampled while the model is working.
        child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "_send"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True)
        child.stdin.write(json.dumps(body))
        child.stdin.close()
        watch("prompt", 0, child)
        result = child.stdout.read().strip() or "failed: the sending process stopped"
        report["prompts"].append({"answered": result == "answered", "result": result})
        print(f"  {result}", flush=True)
    print(f"Watching for {args.minutes:g} more minutes…", flush=True)
    watch("after", args.minutes * 60)
    report["files_holding_the_prompt"] = [str(p) for p in traces(marker)]
    report["passed"] = (not report["violations"] and all(p["answered"] for p in report["prompts"])
                        and (report["ollama_cloud"] or {}).get("disabled") is True and all(report["samples"].values())
                        and report["samples"]["prompt"] >= PROMPT_SAMPLES)
    report["limits"] = ("Connections were sampled, not captured: one shorter than the interval can be missed. "
                        "On a Mac, close Ollama's window first: macOS runs web views in a separate process that is not "
                        "watched here. Repeat after every Ollama update.")
    text = json.dumps(report, indent=2)
    print(text)
    if out:
        with out:
            out.write(text + "\n")
    print("PASSED: no connection left this computer." if report["passed"] else "NOT PASSED. See the report above.")
    return 0 if report["passed"] else 1


def outcome(body: dict) -> str:
    """What came of one synthetic prompt. The model having worked is what matters here, not what it said."""
    try:
        reply = call("/api/chat", body, 900)
    except urllib.error.HTTPError as exc:
        return f"failed: HTTP {exc.code} {exc.read(300).decode('utf-8', 'replace')}"
    except (OSError, ValueError) as exc:
        return f"failed: {type(exc).__name__}"
    if (reply.get("message") or {}).get("content") or (reply.get("eval_count") or 0) > 1:
        return "answered"
    return "failed: the model produced nothing"


def traces(marker: str):
    needle = marker.encode()
    for folder in TRACES:
        for path in sorted((HOME / folder).rglob("*")):
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 256 * 1024 * 1024:   # model weights
                    continue
                if needle in path.read_bytes():
                    yield path
            except OSError:
                continue


def main(argv=None) -> int:
    if (argv or sys.argv[1:]) == ["_send"]:
        print(outcome(json.load(sys.stdin)))
        return 0
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check").set_defaults(run=check)
    one = commands.add_parser("setup")
    one.add_argument("--pull", action="store_true", help="also download a model")
    one.add_argument("--model", help="model to download instead of the suggested one")
    one.set_defaults(run=setup)
    two = commands.add_parser("canary")
    two.add_argument("--model")
    two.add_argument("--minutes", type=float, default=5, help="watching time before and after the prompts, each")
    two.add_argument("--interval", type=float, default=2)
    two.add_argument("--out", help="also write the report to this new file")
    two.set_defaults(run=canary)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except Failed as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
    except (urllib.error.URLError, OSError):
        print("Stopped: Ollama did not answer, or a file could not be written.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
