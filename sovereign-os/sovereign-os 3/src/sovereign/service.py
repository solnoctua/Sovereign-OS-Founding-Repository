"""`python -m sovereign service …`: let macOS start Sovereign when you log in, and again if it stops (ADR-0032, PROPOSED).

One launch agent for this account, never a system-wide one. It holds no key or secret: only switches and places from
the terminal that installed it.
"""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys

from . import private_files

LABEL = "os.sovereign.server"
LOG = "service.log"
# Switches, model names and places. Never a key: the file is readable by backups and other programs of this account.
KEPT = re.compile(r"PATH|LANG|SOVEREIGN_[A-Z]+_SUBSCRIPTION|SOVEREIGN_OLLAMA_ENABLED|OLLAMA_MODELS?|SOVEREIGN_DB_PATH|"
                  r"SOVEREIGN_STATE_DIR|SOVEREIGN_MAX_OUTPUT_TOKENS|SOVEREIGN_LOCAL_ONLY|SOVEREIGN_LIVE_DATA|SOVEREIGN_LOCAL_CONTEXT|SOVEREIGN_RECALL_MODEL|"
                  r"(CLAUDE|CHATGPT|GROK)_SUBSCRIPTION_MODELS?|CLAUDE_CONFIG_DIR|SOVEREIGN_BUILDER_LEDGER")
Refused = private_files.Refused


def agent_file() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def description(state: Path, keep_awake: bool, environ=os.environ, python: str = sys.executable) -> dict:
    log = str(state / LOG)
    kept = {k: v for k, v in sorted(environ.items()) if KEPT.fullmatch(k) and v}
    for name in ("SOVEREIGN_DB_PATH", "SOVEREIGN_STATE_DIR", "CLAUDE_CONFIG_DIR"):
        if name in kept:                # the agent runs in another folder, where a relative place would be another one
            kept[name] = str(Path(kept[name]).expanduser().absolute())
    return {
        "Label": LABEL,
        # -P: never import from the working directory.
        "ProgramArguments": [python, "-P", "-m", "sovereign", "--background", *(["--keep-awake"] if keep_awake else [])],
        "EnvironmentVariables": kept,
        "WorkingDirectory": str(state),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},         # again after a crash, not after a stop on purpose
        "ThrottleInterval": 30,
        "ProcessType": "Interactive",                   # a person waits for its answers
        "Umask": 0o077,
        "StandardOutPath": log, "StandardErrorPath": log,
    }


def _launchctl(*arguments: str) -> int:
    return subprocess.run(["/bin/launchctl", *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=60).returncode


def main(action: str | None, keep_awake: bool) -> int:
    if sys.platform != "darwin":
        raise Refused("Starting by itself is set up for macOS only.")
    domain, path = f"gui/{os.getuid()}", agent_file()
    if action == "install":
        if private_files.read_run() is not None and _launchctl("print", f"{domain}/{LABEL}"):
            raise Refused("Sovereign is running in a terminal. Stop it there (Ctrl-C), then run this again.")
        state = private_files.state_folder()
        # Answers the first-start question about an earlier vault here, where someone can read it.
        private_files.prepare_vault()
        path.parent.mkdir(parents=True, exist_ok=True)
        _launchctl("bootout", f"{domain}/{LABEL}")
        private_files.write_private(path, plistlib.dumps(description(state, keep_awake)).decode())
        if _launchctl("bootstrap", domain, str(path)):
            raise Refused("macOS did not start Sovereign. Wait a few seconds and run this again.")
        print("Sovereign now starts by itself when you log in to this Mac. You can close this window.\n"
              "Open it here with:           python -m sovereign open\n"
              "After an update, restart it: python -m sovereign service restart")
        left = sorted(k for k in os.environ if k.endswith("_API_KEY") and os.environ[k])
        if left:
            print(f"Not carried over, because this file must not hold keys: {', '.join(left)}. Subscriptions keep working.")
    elif action == "restart":
        if _launchctl("kickstart", "-k", f"{domain}/{LABEL}"):
            raise Refused("Sovereign is not set up to start by itself. See: python -m sovereign service install")
        print("Restarted. Open it with: python -m sovereign open")
    elif action == "remove":
        _launchctl("bootout", f"{domain}/{LABEL}")
        path.unlink(missing_ok=True)
        print("Sovereign no longer starts by itself. Nothing it saved was changed.")
    else:
        raise Refused("Use: python -m sovereign service install | restart | remove")
    return 0


def keep_awake() -> None:
    """While this server runs, a plugged-in Mac does not go to sleep by itself. Closing the lid still puts it to sleep."""
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
