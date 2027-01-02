"""scripts/encrypted_backup.sh and scripts/backup_drill.py, end to end against real local instances.

`hdiutil` exists only on macOS, so these tests put stand-ins for `hdiutil`, `uname` and `stat -f` first on PATH; the
scripts themselves have no test mode. NOT covered here: the real encrypted image, its passphrase check, mounting,
permissions and detaching, and macOS's bash 3.2, curl and Python. Those need a run on a Mac. Synthetic data only.
"""
import inspect
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

import pytest
import uvicorn

from sovereign import store
from stand_in import PYTHON
from sovereign.app import create_app

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
PASSPHRASE = "synthetic passphrase"
SECRET = "UNIQUE-TRANSCRIPT-TEXT"
SECRET_KEY = "synthetic-server-secret-of-40-characters"

# An "image" is a tar file with the passphrase's hash in front: enough to test the scripts' own logic, no encryption.
HDIUTIL = f"""#!{PYTHON}
import hashlib, io, pathlib, shutil, sys, tarfile
command, args = sys.argv[1], sys.argv[2:]
def key(): return hashlib.sha256(sys.stdin.buffer.read()).digest()
def pack(folder):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar: tar.add(folder, arcname=".")
    return out.getvalue()
if command == "create":
    pathlib.Path(args[-1]).write_bytes(key())
elif command == "attach":
    mount, image = pathlib.Path(args[args.index("-mountpoint") + 1]), pathlib.Path(args[-2])
    raw = image.read_bytes()
    if raw[:32] != key(): sys.exit(1)
    if raw[32:]: tarfile.open(fileobj=io.BytesIO(raw[32:])).extractall(mount, filter="data")
    mount.with_suffix(".mounted").write_text(str(image) if "-readonly" not in args else "")
elif command == "detach":
    mount = pathlib.Path(args[0]); note = mount.with_suffix(".mounted")
    if note.read_text():
        image = pathlib.Path(note.read_text()); image.write_bytes(image.read_bytes()[:32] + pack(mount))
    note.unlink()
    for child in mount.iterdir(): shutil.rmtree(child) if child.is_dir() else child.unlink()
"""
STAT = f"""#!{PYTHON}
import os, sys
assert sys.argv[1:3] == ["-f", "%Lp"]
print(format(os.stat(sys.argv[3]).st_mode & 0o777, "o"))
"""


@pytest.fixture
def env(tmp_path):
    bin_dir, temp = tmp_path / "bin", tmp_path / "tmp"
    bin_dir.mkdir(), temp.mkdir()
    for name, text in (("hdiutil", HDIUTIL), ("stat", STAT), ("uname", "#!/bin/sh\necho Darwin\n")):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    # An unreachable proxy: the scripts must never send vault content through one.
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TMPDIR": str(temp), "http_proxy": "http://127.0.0.1:9"}


@pytest.fixture
def authorized(tmp_path):
    headers = tmp_path / "headers"
    headers.write_text(f"Authorization: Bearer {SECRET_KEY}\n")
    headers.chmod(0o600)
    return ("--header-file", headers)


@pytest.fixture
def instance(tmp_path):
    """Start real instances; each is (vault, url, headers seen by its API). All accept `authorized`'s header."""
    running = []
    own = {"secret": SECRET_KEY} if "secret" in inspect.signature(create_app).parameters else {}   # ADR-0019

    def start(name):
        app = create_app(str(tmp_path / f"{name}.db"), **own)
        seen = []

        @app.middleware("http")
        async def note(request, call_next):
            seen.append((request.url.path, request.headers.get("authorization")))
            return await call_next(request)
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
        thread = threading.Thread(target=server.run)
        thread.start()
        while not server.started:
            time.sleep(0.02)
        running.append((server, thread))
        return app.state.vault, f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}", seen
    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join()


def seed(vault):
    record, gone = vault.add("Lantern stores readings in SQLite."), vault.add("Forgotten.")
    claim = vault.add_claim("Lantern uses SQLite.", [record["id"]])
    vault.transition_claim(claim["id"], "approved")
    for conv, turn, used in (("c1", "t1", record), ("c1", "t2", None), ("c2", "t3", gone)):
        items = [{"id": used["id"], "type": "source", "role": "evidence", "label": "E1", "pinned": False}] if used else []
        assert vault.record_turn(conv, turn, kind="cloud", message=f"{SECRET} żółć", reply="Reply 🌞", provider="anthropic",
                                 model="m", reported_model="m", usage={"input_tokens": 1}, items=items)["stored"]
    vault.delete(gone["id"])


def script(env, *args, passphrase=PASSPHRASE):
    return subprocess.run(["bash", str(SCRIPTS / "encrypted_backup.sh"), *map(str, args)], env=env, text=True,
                          input=passphrase + "\n", capture_output=True, timeout=60)


def drill(env, url, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / "backup_drill.py"), "--url", url, "--python", sys.executable, *args],
                          env=env, text=True, capture_output=True, timeout=120)


COUNTS = {"records": 1, "tombstones": 1, "claims": 1, "claim_tombstones": 0, "conversations": 2, "conversation_turns": 2,
          "conversation_turn_refs": 1, "conversation_turn_files": 0}


def test_backup_verify_restore_with_conversations(tmp_path, env, instance, authorized):
    vault, url, seen = instance("source")
    seed(vault)
    target, target_url, _ = instance("target")
    image = tmp_path / "b.sparseimage"
    made = script(env, "backup", "--image", image, "--url", url, *authorized)
    assert made.returncode == 0, made.stderr
    assert ("/api/export", f"Bearer {SECRET_KEY}") in seen
    checked = script(env, "verify", "--image", image, "--json")
    assert checked.returncode == 0, checked.stderr
    assert json.loads(checked.stdout)["counts"] == COUNTS
    assert SECRET not in made.stderr + checked.stdout + checked.stderr
    restored = script(env, "restore", "--image", image, "--url", target_url, "--confirm-trusted-restore", *authorized)
    assert restored.returncode == 0, restored.stderr
    assert '"conversation_turns_restored": 2' in restored.stderr
    assert {**target.export(), "exported_at": 0} == {**vault.export(), "exported_at": 0}
    assert list((tmp_path / "tmp").iterdir()) == []      # nothing left mounted or behind
    authorized[1].chmod(0o644)
    assert "0600" in script(env, "verify", "--image", image, *authorized).stderr


def test_a_backup_changed_inside_or_outside_the_image_is_refused(tmp_path, env, instance, authorized):
    vault, url, _ = instance("source")
    seed(vault)
    target, target_url, _ = instance("target")
    image = tmp_path / "b.sparseimage"
    assert script(env, "backup", "--image", image, "--url", url, *authorized).returncode == 0
    assert script(env, "verify", "--image", image, passphrase="another passphrase").returncode == 1
    good = image.read_bytes()
    image.write_bytes(good.replace(SECRET.encode(), SECRET.lower().encode()))
    assert "checksum differs" in script(env, "verify", "--image", image).stderr
    (tmp_path / "b.sparseimage.sha256").unlink()
    assert "manifest mismatch on sha256" in script(env, "verify", "--image", image).stderr
    refused = script(env, "restore", "--image", image, "--url", target_url, "--confirm-trusted-restore", *authorized)
    assert refused.returncode == 1 and target.search() == []


def test_a_backup_without_conversations_says_so_and_a_failed_one_leaves_nothing(tmp_path, env, instance, authorized, monkeypatch):
    vault, url, _ = instance("source")
    seed(vault)
    monkeypatch.setattr(store, "MAX_BACKUP_BYTES", len(json.dumps(vault.export(conversations=False), indent=2)) + 10)
    image = tmp_path / "b.sparseimage"
    over = script(env, "backup", "--image", image, "--url", url, *authorized)
    assert over.returncode == 1 and "--without-conversations" in over.stderr and not image.exists()
    assert script(env, "backup", "--image", image, "--url", url, *authorized, "--without-conversations").returncode == 0
    checked = script(env, "verify", "--image", image)
    assert checked.returncode == 0 and "does not contain saved conversations" in checked.stderr


@pytest.mark.parametrize("conversations, told", [(False, "NOT included"), (True, "are included")])
def test_images_made_without_a_content_digest_still_verify_and_say_what_they_hold(tmp_path, env, conversations, told):
    export = store.Vault(str(tmp_path / "v.db")).export(conversations=conversations)
    (tmp_path / "e.json").write_text(json.dumps(export))
    image = tmp_path / "b.sparseimage"
    assert script(env, "backup", "--image", image, "--from-file", tmp_path / "e.json").returncode == 0
    (tmp_path / "b.sparseimage.sha256").unlink()
    raw = image.read_bytes()
    mount = tmp_path / "old"
    mount.mkdir()
    # Rewrite the manifest as the earlier script wrote it: without content_sha256.
    subprocess.run(["hdiutil", "attach", "-mountpoint", str(mount), str(image), "-quiet"], env=env, input=PASSPHRASE.encode(), check=True)
    manifest = json.loads((mount / "manifest.json").read_text())
    assert told in manifest["note"]
    del manifest["content_sha256"]
    (mount / "manifest.json").write_text(json.dumps(manifest))
    subprocess.run(["hdiutil", "detach", str(mount)], env=env, check=True)
    assert image.read_bytes() != raw
    assert script(env, "verify", "--image", image).returncode == 0


def test_the_drill_passes_reads_only_the_source_and_leaves_nothing(tmp_path, env, instance, authorized):
    vault, url, seen = instance("source")
    seed(vault)
    result = drill(env, url, *authorized)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1].startswith("PASS")
    assert "conversation_turns               2         2" in result.stdout
    assert SECRET not in result.stdout + result.stderr
    assert {path for path, _ in seen} == {"/api/export"}
    assert list((tmp_path / "tmp").iterdir()) == []


def test_the_drill_fails_when_something_does_not_come_back(tmp_path, env, instance, authorized, monkeypatch):
    vault, url, _ = instance("source")
    seed(vault)
    whole = type(vault).export

    def tampered(self, conversations=True):    # a backup whose own claim is that one item was forgotten: a restore drops more
        backup = whole(self, conversations)
        return {**backup, "tombstones": backup["tombstones"] + [{"id": backup["records"][0]["id"], "deleted_at": "x"}]}
    monkeypatch.setattr(type(vault), "export", tampered)
    result = drill(env, url, *authorized)
    assert result.returncode == 1 and "FAIL: the counts differ." in result.stdout
    monkeypatch.setattr(type(vault), "export", lambda self, conversations=True: whole(self, False))
    assert "without conversations" in drill(env, url, *authorized).stdout
    assert "FAIL" in drill(env, "http://127.0.0.1:9").stdout            # nothing is listening
    assert "FAIL" in drill(env, url, *authorized, "--python", "/bin/false").stdout
    assert list((tmp_path / "tmp").iterdir()) == []


def test_an_interrupted_drill_cleans_up(tmp_path, env, instance, authorized, monkeypatch):
    vault, url, _ = instance("source")
    seed(vault)
    whole, asked = type(vault).export, threading.Event()

    def slow(self, conversations=True):
        asked.set()
        time.sleep(2)
        return whole(self, conversations)
    monkeypatch.setattr(type(vault), "export", slow)
    process = subprocess.Popen([sys.executable, str(SCRIPTS / "backup_drill.py"), "--url", url, *authorized], env=env, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert asked.wait(30)
    process.send_signal(signal.SIGTERM)
    out, _ = process.communicate(timeout=60)
    assert process.returncode == 1 and "FAIL: interrupted." in out
    assert list((tmp_path / "tmp").iterdir()) == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765@127.0.0.2:18099", "http://127.0.0.1:8765@example.test/", "http://127.0.0.1:1/x",
                                 "http://127.0.0.1:1?x", "http://127.0.0.1:1#@h", "http://127.0.0.1:", "http://127.0.0.1", "http://localhost:80a",
                                 "http://127.0.0.1:1 http://h", "http://127.0.0.1:1\nhttp://h", "http://127.0.0.1.example.test:1",
                                 "https://127.0.0.1:1", "http://127.0.0.1:123456"])
def test_only_a_loopback_address_and_port_is_accepted(tmp_path, env, url):
    done = script(env, "restore", "--image", tmp_path / "none.sparseimage", "--url", url, "--confirm-trusted-restore")
    assert done.returncode == 1 and "loopback only" in done.stderr
    ok = script(env, "restore", "--image", tmp_path / "none.sparseimage", "--url", "http://localhost:8765/", "--confirm-trusted-restore")
    assert "image not found" in ok.stderr
