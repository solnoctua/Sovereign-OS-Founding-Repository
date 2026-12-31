"""ADR-0019 (PROPOSED): `python -m sovereign` keeps the vault in an owner-only folder and prints a one-time link.
Every test uses a throwaway home folder and synthetic data; no browser is opened and no provider is called."""
import json
import os
from pathlib import Path
import pty
import re
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

from sovereign import access, private_files, store
from sovereign.app import create_app

PROJECT = Path(__file__).resolve().parents[1]
CANARY = "synthetic-lantern-canary"


@pytest.fixture
def home(tmp_path, monkeypatch):
    home, clone = tmp_path / "home", tmp_path / "clone"
    home.mkdir()
    (clone / ".git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    for name in ("SOVEREIGN_DB_PATH", "SOVEREIGN_STATE_DIR", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(clone)
    # The code under test also looks in the clone it runs from; a developer's own old vault there must not matter.
    monkeypatch.setattr(private_files, "__file__", str(clone / "src/sovereign/private_files.py"))
    return home


def mode(path):
    return stat.S_IMODE(path.lstat().st_mode)


def old_vault(folder):
    path = folder / "data" / "sovereign.db"
    vault = store.Vault(str(path))
    vault.add(CANARY)
    return path


def test_default_vault_is_private_and_outside_git(home, monkeypatch):
    previous = os.umask(0)                                  # the permissions must not depend on the umask
    try:
        vault = private_files.prepare_vault()
        store.Vault(str(vault)).add("synthetic")
    finally:
        os.umask(previous)
    assert vault == private_files.default_folder() / "sovereign.db" and home in vault.parents
    assert mode(vault.parent) == 0o700 and mode(vault) == 0o600
    monkeypatch.setattr(sys, "platform", "darwin")
    assert private_files.default_folder() == home / "Library/Application Support/Sovereign.noindex"


def test_default_folder_inside_a_git_worktree_is_refused(home):
    (home / ".git").mkdir()
    with pytest.raises(private_files.Refused, match="outside every Git worktree"):
        private_files.prepare_vault()
    assert not private_files.default_folder().exists()


def test_a_chosen_vault_inside_a_git_worktree_is_refused(home, tmp_path, monkeypatch):   # F-3
    (home / "link").symlink_to(Path.cwd())
    for chosen in (Path.cwd() / "data/my.db", home / "link/my.db", "my.db"):
        monkeypatch.setenv("SOVEREIGN_DB_PATH", str(chosen))
        for attempt in (private_files.prepare_vault, create_app):
            with pytest.raises(private_files.Refused, match="outside every Git worktree"):
                attempt()
    assert os.listdir(Path.cwd()) == [".git"]


def test_db_path_still_overrides_and_is_checked(home, tmp_path, monkeypatch):
    old_vault(Path.cwd())                                   # not asked about when the person names a vault
    chosen = tmp_path / "chosen" / "my.db"
    monkeypatch.setenv("SOVEREIGN_DB_PATH", str(chosen))
    assert private_files.prepare_vault() == chosen and mode(chosen) == 0o600 and mode(chosen.parent) == 0o700
    chosen.chmod(0o640)
    with pytest.raises(private_files.Refused, match="chmod 600"):
        create_app()                                        # the application checks too, not only the launcher


@pytest.mark.parametrize("suffix", private_files.SIDECARS)
@pytest.mark.parametrize("problem", ["group", "world", "symlink", "hardlink", "owner"])
def test_unsafe_vault_files_are_refused_unopened(home, tmp_path, monkeypatch, suffix, problem):
    vault = private_files.prepare_vault()
    target = vault.with_name(vault.name + suffix)
    outside = tmp_path / "outside"
    outside.write_text(CANARY)
    outside.chmod(0o600)
    if problem in ("symlink", "hardlink"):
        target.unlink(missing_ok=True)
        (target.symlink_to if problem == "symlink" else target.hardlink_to)(outside)
    else:
        target.touch(mode=0o600)
        if problem == "owner":
            real, uid = Path.lstat, os.getuid()
            class Other:
                def __init__(self, info): self.info = info
                def __getattr__(self, name): return uid + 1 if name == "st_uid" else getattr(self.info, name)
            monkeypatch.setattr(Path, "lstat", lambda p: Other(real(p)) if p == target else real(p))
        else:
            target.chmod(0o640 if problem == "group" else 0o604)
    with pytest.raises(private_files.Refused) as refused:
        private_files.prepare_vault()
    assert CANARY not in str(refused.value) and outside.read_text() == CANARY


@pytest.mark.parametrize("problem", ["open", "symlink", "file"])
def test_unsafe_folders_are_refused(home, tmp_path, problem):
    folder = private_files.default_folder()
    folder.parent.mkdir(parents=True)
    if problem == "symlink":
        (tmp_path / "elsewhere").mkdir(mode=0o700)
        folder.symlink_to(tmp_path / "elsewhere")
    elif problem == "file":
        folder.write_text("")
    else:
        folder.mkdir()
        folder.chmod(0o750)
    with pytest.raises(private_files.Refused):
        private_files.prepare_vault()
    assert not (tmp_path / "elsewhere" / "sovereign.db").exists() and not os.path.lexists(folder / "sovereign.db")


def test_an_earlier_vault_stops_the_start_until_the_person_chooses(home):
    earlier = old_vault(Path.cwd())
    before = earlier.read_bytes()
    for attempt in (private_files.prepare_vault, create_app):
        with pytest.raises(private_files.Refused) as refused:
            attempt()
        assert "--copy-existing" in str(refused.value) and "--start-fresh" in str(refused.value)
        assert CANARY not in str(refused.value) and not private_files.default_folder().exists()
    vault = private_files.prepare_vault(copy_existing=True)
    assert mode(vault) == 0o600 and [r["content"] for r in store.Vault(str(vault)).search(CANARY)] == [CANARY]
    assert earlier.read_bytes() == before and os.listdir(vault.parent) == ["sovereign.db"]
    assert private_files.prepare_vault() == vault           # asked once
    with pytest.raises(private_files.Refused, match="nothing to copy"):
        private_files.prepare_vault(copy_existing=True)     # never over an existing vault


def test_the_earlier_vault_of_the_clone_is_found_from_another_folder(home, tmp_path, monkeypatch):
    old_vault(Path.cwd())
    monkeypatch.chdir(tmp_path)
    with pytest.raises(private_files.Refused, match="earlier vault exists"):
        private_files.prepare_vault()


def test_start_fresh_leaves_the_earlier_vault_alone(home):
    earlier = old_vault(Path.cwd())
    before = earlier.read_bytes()
    vault = private_files.prepare_vault(start_fresh=True)
    assert store.Vault(str(vault)).search("") == [] and earlier.read_bytes() == before


def test_the_copy_includes_committed_changes_still_in_a_write_ahead_log(home):
    earlier = old_vault(Path.cwd())
    writer = sqlite3.connect(earlier, isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE late(x)")
    writer.execute("INSERT INTO late VALUES (1)")
    assert Path(f"{earlier}-wal").stat().st_size            # a plain file copy would miss this
    vault = private_files.prepare_vault(copy_existing=True)
    with sqlite3.connect(vault) as db:
        assert db.execute("SELECT x FROM late").fetchall() == [(1,)]
    writer.close()


@pytest.mark.parametrize("problem", ["damaged", "symlink", "locked"])
def test_a_failed_copy_makes_no_vault(home, tmp_path, problem, monkeypatch):
    earlier = old_vault(Path.cwd())
    lock = None
    if problem == "damaged":
        earlier.write_bytes(b"not a database, " + CANARY.encode() * 100)
    elif problem == "symlink":
        earlier.rename(tmp_path / "real.db")
        earlier.symlink_to(tmp_path / "real.db")
    else:
        real = sqlite3.connect
        monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0.1}))
        lock = real(earlier, isolation_level=None)
        lock.execute("PRAGMA locking_mode=EXCLUSIVE")
        lock.execute("BEGIN EXCLUSIVE")
    with pytest.raises(private_files.Refused) as refused:
        private_files.prepare_vault(copy_existing=True)
    assert CANARY not in str(refused.value) and os.listdir(private_files.default_folder()) == []
    if lock:
        lock.close()


@pytest.mark.parametrize("moment", ["backup", "unlink"])
def test_a_copy_killed_part_way_does_not_block_the_next_start(home, monkeypatch, moment):   # F-9
    earlier = old_vault(Path.cwd())
    before = earlier.read_bytes()
    child = os.fork()
    if not child:                                           # the process dies at once, as with SIGKILL or a power cut
        if moment == "unlink":
            os.unlink = Path.unlink = lambda *a, **k: os._exit(9)      # after the copy has its final name
        else:
            os.link = lambda *a, **k: os._exit(9)                      # before it has
        private_files.prepare_vault(copy_existing=True)
        os._exit(0)
    assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 9
    assert any(p.name.startswith(".copying-") for p in private_files.default_folder().iterdir())
    vault = private_files.prepare_vault(copy_existing=moment == "backup", serve=True)
    assert [r["content"] for r in store.Vault(str(vault)).search(CANARY)] == [CANARY]
    assert os.listdir(vault.parent) == ["sovereign.db"] and vault.lstat().st_nlink == 1
    assert earlier.read_bytes() == before


def test_a_second_start_does_not_touch_a_copy_in_progress(home, tmp_path, monkeypatch):   # F-18
    old_vault(Path.cwd())
    folder, go, reached = private_files.default_folder(), tmp_path / "go", tmp_path / "reached"
    program = ("import os, pathlib, sys, time\nfrom sovereign import private_files as p\nlink = os.link\n"
               "def slow(*a):\n    pathlib.Path(sys.argv[1]).touch()\n    while not os.path.exists(sys.argv[2]): time.sleep(.02)\n    link(*a)\n"
               "os.link = slow\nprint(p.prepare_vault(copy_existing=True, serve=True))")
    first = subprocess.Popen([sys.executable, "-c", program, str(reached), str(go)], env=environment(home), stdout=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 20
        while not reached.exists():
            assert time.monotonic() < deadline and first.poll() is None
            time.sleep(0.02)
        [copying] = folder.glob(".copying-*")
        for state in (None, tmp_path / "other-state"):      # another state folder does not get round it
            env = {**environment(home), **({"SOVEREIGN_STATE_DIR": str(state)} if state else {})}
            for choice in ("--start-fresh", "--copy-existing"):
                second = subprocess.run(command(choice, "--no-browser", "--port", str(free_port())), env=env, capture_output=True, text=True, timeout=20)
                assert second.returncode == 1 and "already running" in second.stderr, second.stderr
        private_files.prepare_vault(start_fresh=True)       # what a direct create_app() does: it cleans up nothing
        assert copying.exists()
        (folder / "sovereign.db").unlink()
        go.touch()
        assert first.communicate(timeout=20)[0].strip() == str(folder / "sovereign.db")
    finally:
        first.kill()
        first.wait()
    assert [r["content"] for r in store.Vault(str(folder / "sovereign.db")).search(CANARY)] == [CANARY]


# --- The real command ------------------------------------------------------------------------------------------------
def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def command(*args):
    return [sys.executable, "-m", "sovereign", *args]


def environment(home):
    return {"PATH": os.defpath, "HOME": str(home), "PYTHONPATH": str(PROJECT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}


def read_until(fd, pattern, seconds=20):
    text, deadline = "", time.monotonic() + seconds
    while not re.search(pattern, text):
        assert time.monotonic() < deadline, text
        try:
            text += os.read(fd, 65536).decode()
        except OSError:
            pytest.fail(f"ended early: {text}")
    return text


def call(port, path, token=None, body=None):
    headers = {"Content-Type": "application/json"} if body else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers,
                                     data=json.dumps(body).encode() if body else None)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, None


CODE = r"http://127\.0\.0\.1:\d+/#code=([\w.-]+)&key=[0-9a-f]{64}\s"


@pytest.mark.parametrize("stop", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])     # F-10: a closed terminal
def test_start_open_enter_and_stop(home, stop):
    port = free_port()
    ours, theirs = pty.openpty()
    server = subprocess.Popen(command("--no-browser", "--port", str(port)), cwd=home, env=environment(home),
                              stdin=theirs, stdout=theirs, stderr=theirs, start_new_session=True)
    os.close(theirs)
    try:
        output = read_until(ours, r"Press Enter")
        code = re.search(CODE, output).group(1)
        folder = home / ("Library/Application Support/Sovereign.noindex" if sys.platform == "darwin" else ".local/share/sovereign")
        run = json.loads((folder / private_files.RUN_FILE).read_text())
        assert mode(folder) == 0o700 and {mode(p) for p in folder.iterdir()} == {0o600}
        assert (folder / private_files.HEADER_FILE).read_text() == f"Authorization: Bearer {run['secret']}\n"
        arguments = subprocess.run(["ps", "-ww", "-p", str(server.pid), "-o", "command="], capture_output=True, text=True).stdout
        assert run["secret"] not in output + arguments and "sovereign" in arguments

        assert call(port, "/api/status")[0] == 401
        status, session = call(port, "/api/session", body={"code": code})
        assert status == 200 and call(port, "/api/health", session["token"])[0] == 200
        assert call(port, "/api/session", body={"code": code})[0] == 401

        os.write(ours, b"\n")                               # Enter: a new link without a restart
        second = re.search(CODE, read_until(ours, CODE)).group(1)
        reopened = subprocess.run(command("open", "--no-browser"), cwd=home, env=environment(home), capture_output=True, text=True)
        third = re.search(CODE, reopened.stdout).group(1)
        assert len({code, second, third}) == 3 and run["secret"] not in reopened.stdout + reopened.stderr
        for fresh in (second, third):
            assert call(port, "/api/session", body={"code": fresh})[0] == 200

        busy = subprocess.run(command("--no-browser", "--port", str(port)), cwd=home, env=environment(home), capture_output=True, text=True)
        assert busy.returncode == 1 and "is in use" in busy.stderr and "Traceback" not in busy.stderr
        other = subprocess.run(command("--no-browser", "--port", str(free_port())), cwd=home, env=environment(home), capture_output=True, text=True, timeout=20)
        assert other.returncode == 1 and "already running" in other.stderr      # F-11: one server per state folder
        assert json.loads((folder / private_files.RUN_FILE).read_text()) == run
    finally:
        server.send_signal(stop)
        server.wait(10)
        os.close(ours)
    assert not (folder / private_files.RUN_FILE).exists() and not (folder / private_files.HEADER_FILE).exists()
    closed = subprocess.run(command("open", "--no-browser"), cwd=home, env=environment(home), capture_output=True, text=True)
    assert closed.returncode == 1 and "not running" in closed.stderr


@pytest.mark.parametrize("same_port", [True, False])
def test_of_simultaneous_starts_exactly_one_serves(home, same_port):      # F-11
    port = free_port()
    ports = [port] * 4 if same_port else [port] + [free_port() for _ in range(3)]
    starts = [subprocess.Popen(command("--no-browser", "--port", str(p)), cwd=home, env=environment(home), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for p in ports]
    try:
        deadline = time.monotonic() + 40
        while sum(s.poll() is None for s in starts) > 1:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        [server] = [s for s in starts if s.poll() is None]
        for refused in (s for s in starts if s is not server):
            error = refused.communicate()[1]
            assert refused.returncode == 1 and "Traceback" not in error and ("already running" in error or "is in use" in error), error
        while (run := private_files.read_run()) is None:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        assert run["pid"] == server.pid and call(run["port"], "/api/health", run["secret"])[0] == 200
    finally:
        for start in starts:
            start.kill()
            start.communicate()


def test_the_command_refuses_before_opening_an_earlier_or_unsafe_vault(home):
    clone = Path.cwd()
    old_vault(clone)
    asked = subprocess.run(command("--no-browser", "--port", str(free_port())), cwd=clone, env=environment(home), capture_output=True, text=True)
    assert asked.returncode == 1 and "--copy-existing" in asked.stderr and "Traceback" not in asked.stderr
    assert not (home / ".local/share/sovereign").exists() and not (home / "Library").exists()
    refused = subprocess.run(command("--host", "0.0.0.0"), cwd=clone, env=environment(home), capture_output=True, text=True)
    assert refused.returncode == 2                          # there is no way to ask for another address


def test_a_stale_or_unsafe_run_file_is_not_used(home):
    folder = private_files.state_folder()
    dead = subprocess.Popen([sys.executable, "-c", ""])
    dead.wait()
    run = folder / private_files.RUN_FILE
    for text in ("{", "[]", '{"pid": 1}', json.dumps({"pid": dead.pid, "port": 1, "secret": "s"})):
        private_files.write_private(run, text)
        assert private_files.read_run() is None
    run.chmod(0o644)
    with pytest.raises(private_files.Refused):
        private_files.read_run()


def test_dev_launcher_real_app_works_with_the_token(home, tmp_path, monkeypatch, capsys):
    import argparse
    import importlib.util
    spec = importlib.util.spec_from_file_location("sovereign_dev", PROJECT / "scripts/sovereign-dev.py")
    launch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launch)
    state = launch.private_directory(tmp_path / "development")
    options = argparse.Namespace(python=sys.executable, prompt_keys="", allow_env_keys="", port=free_port())
    opened = []
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    launch.start(options, state)
    try:
        record = launch.read_process(state)
        secret, output = record["secret"], capsys.readouterr().out
        assert re.search(CODE, output) and secret not in output
        assert secret not in launch.process_identity(record["pid"])[1] and secret != record["token"]
        assert {mode(p) for p in state.iterdir() if p.is_file()} == {0o600}
        assert launch.ready(record) and not launch.ready({**record, "secret": "wrong"})
        assert call(options.port, "/api/health")[0] == 401 and call(options.port, "/api/health", record["token"])[0] == 401
        launch.status(state)
        launch.open_interface(state)
        assert call(options.port, "/api/session", body={"code": re.search(CODE, opened[0] + "\n").group(1)})[0] == 200
    finally:
        launch.stop(state)
    assert not (state / "process.json").exists() and not (state / launch.HEADER_FILE).exists()
    with pytest.raises(launch.LaunchError, match="No ready managed"):
        launch.open_interface(state)


def test_links_are_made_without_asking_the_server():
    secret = access.new_secret()
    assert secret not in access.link(secret, 8765) and access.link(secret, 8765) != access.link(secret, 8765)
