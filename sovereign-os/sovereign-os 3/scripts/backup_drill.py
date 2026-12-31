#!/usr/bin/env python3
"""Rehearse recovery on this Mac: back up a running vault, restore it into a throwaway one, compare, clean up.

    python3 scripts/backup_drill.py [--url http://127.0.0.1:8765] [--header-file FILE] [--python PATH]

It runs scripts/encrypted_backup.sh (backup, verify, restore) with a random one-time passphrase, starts a second
Sovereign process on a free loopback port over an empty vault, restores into it, exports that vault again, and compares
counts and a digest of everything both hold except the export time. It prints counts only and exits 0 only on PASS.
The running vault is only read. Nothing it creates is kept; removing the files is not secure erasure.

This is a rehearsal. It proves the software brings everything back on this account. It does not prove that a kept image,
its passphrase and another account are enough: the Security Gate still requires the fresh-account drill (ADR-0020).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PROJECT = Path(__file__).resolve().parent.parent
BACKUP = PROJECT / "scripts" / "encrypted_backup.sh"
LAUNCHER_PYTHON = Path.home() / "Library/Application Support/Sovereign Development/runtime/bin/python"
# The throwaway instance: this source tree, an explicit vault path, an inherited listening socket and, once the API
# requires one (ADR-0019), a secret of its own, read from stdin.
SERVE = """import inspect, socket, sys
sys.path.insert(0, sys.argv[1])
import uvicorn
from sovereign.app import create_app
secret = sys.stdin.readline().strip()
own = {"secret": secret} if "secret" in inspect.signature(create_app).parameters else {}
uvicorn.Server(uvicorn.Config(create_app(sys.argv[2], **own), log_level="critical", access_log=False)).run(
    sockets=[socket.socket(fileno=int(sys.argv[3]))])
"""


class DrillFailed(Exception):
    """A content-free reason."""


def backup_script(*args, passphrase: str | None = None) -> str:
    """Run encrypted_backup.sh; its messages (counts only) go to the terminal, its stdout is returned."""
    process = subprocess.Popen(["bash", str(BACKUP), *map(str, args)], text=True, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE)
    try:
        out, _ = process.communicate((passphrase or "") + "\n")
    except KeyboardInterrupt:
        stop(process, patience=60)   # its own exit trap detaches the image
        raise
    if process.returncode:
        raise DrillFailed(f"'{args[0]}' failed; its message is above.")
    return out


def start_throwaway(python: Path, work: Path, secret: str) -> tuple[subprocess.Popen, str]:
    state = work / "state"
    state.mkdir(mode=0o700)
    # No provider key, sign-in, proxy or vault setting of the running instance is inherited.
    env = {key: os.environ[key] for key in ("HOME", "TMPDIR", "LANG", "LC_ALL") if key in os.environ}
    env |= {"PATH": "/usr/bin:/bin", "SOVEREIGN_STATE_DIR": str(state)}
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        process = subprocess.Popen([str(python), "-I", "-c", SERVE, str(PROJECT / "src"), str(work / "throwaway.db"),
                                    str(listener.fileno())], cwd=work, env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, pass_fds=(listener.fileno(),))
    try:
        with contextlib.suppress(BrokenPipeError):   # a child that already exited is reported below
            with process.stdin:
                process.stdin.write(secret.encode() + b"\n")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and process.poll() is None:
            try:
                opener.open(url + "/api/health", timeout=1).close()
                return process, url
            except urllib.error.HTTPError:
                return process, url   # it answers; encrypted_backup.sh reports a refusal
            except OSError:
                time.sleep(0.1)
    except KeyboardInterrupt:
        stop(process)
        raise
    stop(process)
    raise DrillFailed("the throwaway instance did not start; check --python (it needs Sovereign's runtime packages).")


def stop(process: subprocess.Popen, patience: int = 10) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=patience)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def drill(args, work: Path) -> dict:
    image, passphrase = work / "drill.sparseimage", secrets.token_urlsafe(24)
    source_headers = ["--header-file", args.header_file] if args.header_file else []
    backup_script("backup", "--image", image, "--url", args.url, *source_headers, passphrase=passphrase)
    backed_up = json.loads(backup_script("verify", "--image", image, "--json", passphrase=passphrase))
    if not backed_up["schema"].endswith((".4", ".5")):
        raise DrillFailed("the running instance made a backup without conversations; update it to this version first.")
    secret, headers = secrets.token_urlsafe(32), work / "authorization.header"
    headers.touch(mode=0o600)
    headers.write_text(f"Authorization: Bearer {secret}\n")
    process, url = start_throwaway(args.python.absolute(), work, secret)
    try:
        backup_script("restore", "--image", image, "--url", url, "--confirm-trusted-restore", "--header-file", headers,
                      passphrase=passphrase)
        export = work / "restored.json"
        curl = ["curl", "-sS", "--fail", "--max-time", "600", "--proto", "=http", "--noproxy", "127.0.0.1",
                "-H", f"@{headers}", "-o", str(export), url + "/api/export"]
        if subprocess.run(curl, stdin=subprocess.DEVNULL).returncode:
            raise DrillFailed("the restored vault could not be exported.")
    finally:
        stop(process)
    restored = json.loads(backup_script("summary", "--from-file", export))
    print(f"{'':24}{'backup':>10}{'restored':>10}")
    for kind, count in backed_up["counts"].items():
        print(f"{kind:24}{count:>10}{restored['counts'].get(kind, 0):>10}")
    if restored["counts"] != backed_up["counts"]:
        raise DrillFailed("the counts differ.")
    if restored["content_sha256"] != backed_up["content_sha256"]:
        raise DrillFailed("the counts match but the content differs.")
    return backed_up["counts"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8765", help="the running instance (loopback only)")
    parser.add_argument("--header-file", help="0600 file with extra request headers for the running instance")
    parser.add_argument("--python", type=Path, default=LAUNCHER_PYTHON if LAUNCHER_PYTHON.is_file() else Path(sys.executable),
                        help="a Python with Sovereign's runtime packages (default: the launcher's, else this one)")
    args = parser.parse_args(argv)

    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    work = Path(tempfile.mkdtemp(prefix="sovereign-drill-"))   # 0700
    try:
        counts = drill(args, work)
        if not any(counts.values()):
            print("Note: the running vault is empty, so this proves little.")
        outcome = "PASS: everything in the backup came back identical. The fresh-account drill is still required."
    except DrillFailed as failure:
        outcome = f"FAIL: {failure}"
    except KeyboardInterrupt:
        outcome = "FAIL: interrupted."
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if work.exists():
        outcome = f"FAIL: temporary files could not be removed: {work}"
    print(outcome)
    return 0 if outcome.startswith("PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
