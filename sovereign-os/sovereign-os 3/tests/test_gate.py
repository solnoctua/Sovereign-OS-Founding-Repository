"""The Threshold 3 machine check (ADR-0021). macOS tool answers are simulated; nothing here ran on a Mac."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from sovereign import access, gate
from sovereign.gate import FAIL, MANUAL, NOTICE, PASS, UNKNOWN

CANARY = "sk-CANARY-do-not-print-7f3a"
SWAP = "vm.swapusage: total = 2048.00M  used = 1024.50M  free = 1023.50M"
DESTINATION = ("====================================================\nName          : Disk\nKind          : Local\n"
               "Mount Point   : /Volumes/Disk\nID            : 0A1B2C3D-0000-0000-0000-000000000000\n")
DATA = "/System/Volumes/Data"
SECRET = "synthetic-server-secret-" + "x" * 20


def image(folder: Path, days: int = 0, name: str = "vela") -> Path:
    """A stand-in for a finished backup: a dated name and the checksum file the script writes last."""
    path = folder / f"{name}-{time.strftime('%Y%m%d', time.localtime(time.time() - days * 86400))}.sparseimage"
    path.write_text(CANARY)
    Path(f"{path}.sha256").write_text(hashlib.sha256(CANARY.encode()).hexdigest() + "\n")
    return path


def genuine(status):
    return lambda port, nonce: (status, access.server_proof(SECRET, nonce))


class Mac:
    """Answers for the stock tools, keyed by tool name (and subcommand for tmutil and defaults)."""

    def __init__(self, **answers):
        self.calls = []
        self.answers = {"fdesetup": "FileVault is On.\n", "isexcluded": "[Excluded]    {asked}\n",
                        "destinationinfo": (0, "", "tmutil: No destinations configured.\n"), "mdfind": "",
                        "mdutil": f"{DATA}:\n\tIndexing disabled. \n", "sysctl": SWAP + "  (encrypted)\n",
                        "defaults": "0\n", "hdiutil": "encrypted: YES\nblocksize: 512\nuuid: 0A1B\n", **answers}

    def __call__(self, argv, home):
        self.calls.append(argv)
        tool = Path(argv[0]).name
        answer = self.answers[argv[1] if tool == "tmutil" else tool]
        if isinstance(answer, str):
            answer = answer.replace("{asked}", argv[-1])
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, tuple) else (0, answer, "")


@pytest.fixture
def world(tmp_path):
    """A home that meets every machine requirement, and a function that checks it."""
    home, project = tmp_path / "home", tmp_path / "project"
    folder = home / "Library/Application Support/Sovereign.noindex"
    for path in (folder, home / "Downloads", home / ".config/sovereign", project, tmp_path / "disk"):
        path.mkdir(parents=True)
    folder.chmod(0o700)
    (home / ".config/sovereign").chmod(0o700)
    image(tmp_path / "disk")
    (folder / "server.json").write_text(json.dumps({"pid": os.getpid(), "port": 8765, "secret": SECRET}))
    (folder / "server.json").chmod(0o600)
    for path in (folder / "sovereign.db", folder / "sovereign.db-wal", home / ".config/sovereign/chatgpt-signin.json"):
        path.write_text(CANARY)
        path.chmod(0o600)

    class World:
        pass

    w = World()
    w.home, w.project, w.folder, w.vault, w.disk = home, project, folder, folder / "sovereign.db", tmp_path / "disk"
    w.probes = dict(runner=Mac(), fetch=genuine(401), system="darwin", home=home, environ={}, project=project,
                    cwd=project)

    def check(name, vault=None, backup=w.disk, **changes):
        probes = {**w.probes, **changes}
        return next(r for r in gate.Gate(vault, str(backup) if backup else None, **probes).results() if r.id == name)

    w.check = check
    return w


def plain(world, tool: str) -> str | None:
    """A vault outside any .noindex folder for mdutil, which is asked only then; the default vault for other tools."""
    if tool != "mdutil":
        return None
    folder = world.home / "Plain"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "v.db").touch(0o600)
    return str(folder / "v.db")


def tree(root: Path) -> dict:
    return {str(p): (p.lstat().st_mode, p.lstat().st_size, p.lstat().st_mtime_ns, p.lstat().st_ino)
            for p in [root, *root.rglob("*")]}


def test_everything_in_order_exits_zero_but_opens_nothing(world, capsys, tmp_path):
    before = tree(tmp_path)
    assert gate.main(["--backup", str(world.disk)], **world.probes) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == NOTICE and lines[-2] == "13 PASS, 0 FAIL, 0 UNKNOWN, 6 MANUAL"
    assert tree(tmp_path) == before


@pytest.mark.parametrize("name,tool,answer,expected", [
    ("filevault", "fdesetup", "FileVault is Off.\n", FAIL),
    ("filevault", "fdesetup", "FileVault is On.\nEncryption in progress: Percent completed = 42\n", FAIL),
    ("filevault", "fdesetup", "FileVault is On.\nDecryption in progress: Percent completed = 42\n", FAIL),
    ("filevault", "fdesetup", "FileVault is Off, but will be enabled after the next restart.\n", FAIL),
    ("filevault", "fdesetup", "FileVault ist aktiviert.\n", UNKNOWN),
    ("filevault", "fdesetup", "FileVault is On.\nSomething new\n", UNKNOWN),
    ("filevault", "fdesetup", (1, "FileVault is On.\n", ""), UNKNOWN),
    ("time-machine", "isexcluded", "[Ausgeschlossen] /x\n", UNKNOWN),
    ("time-machine", "isexcluded", "", UNKNOWN),
    ("swap", "sysctl", "vm.swapusage: total = 0,00M  used = 0,00M  free = 0,00M  (encrypted)\n", PASS),
    ("swap", "sysctl", SWAP + "\n", FAIL),
    ("swap", "sysctl", SWAP + "  (not encrypted)\n", UNKNOWN),
    ("spotlight", "mdfind", "/x/sovereign.db\n", FAIL),
    ("spotlight", "mdfind", "Failed to create query\n", UNKNOWN),
    ("spotlight", "mdutil", f"{DATA}:\n\tIndexing enabled. \n", UNKNOWN),
    ("spotlight", "mdutil", f"{DATA}:\n\tError: unknown indexing state.\n", UNKNOWN),
    ("spotlight", "mdutil", "Indexing disabled.\n", UNKNOWN),
    ("backup", "hdiutil", "encrypted: NO\n", FAIL),
    ("backup", "hdiutil", "verschlüsselt: JA\n", UNKNOWN),
])
def test_tool_answers(world, name, tool, answer, expected):
    assert world.check(name, vault=plain(world, tool), runner=Mac(**{tool: answer})).status == expected


@pytest.mark.parametrize("answer", ["", "\x00garbage\n\n", (127, "", "not found"), OSError(CANARY),
                                    subprocess.TimeoutExpired(CANARY, 1)])
@pytest.mark.parametrize("name,tool", [("filevault", "fdesetup"), ("time-machine", "isexcluded"), ("swap", "sysctl"),
                                       ("spotlight", "mdutil"), ("backup", "hdiutil")])
def test_a_probe_that_errors_or_answers_garbage_is_never_a_pass(world, name, tool, answer):
    result = world.check(name, vault=plain(world, tool), runner=Mac(**{tool: answer}))
    assert result.status == UNKNOWN and CANARY not in result.summary


@pytest.mark.parametrize("state", ["Excluded", "Included"])
def test_time_machine_answer_about_another_folder_says_nothing(world, state):
    for other in ("/some/other/folder", "{asked}/below", "{asked}-2"):
        assert world.check("time-machine", runner=Mac(isexcluded=f"[{state}] {other}\n")).status == UNKNOWN


@pytest.mark.parametrize("answer,expected", [
    ((0, "tmutil: No destinations configured.\n", ""), PASS), ((1, "", "tmutil: No destinations configured.\n"), PASS),
    (DESTINATION, FAIL), ((1, DESTINATION, ""), UNKNOWN), ("", UNKNOWN), ("Keine Ziele\n", UNKNOWN)])
def test_time_machine_destination_when_not_excluded(world, answer, expected):
    result = world.check("time-machine", runner=Mac(isexcluded="[Included]    {asked}\n", destinationinfo=answer))
    assert result.status == expected
    assert result.fix == "tmutil addexclusion \"$HOME\"/'Library/Application Support/Sovereign.noindex'"


def test_filevault_does_not_vouch_for_another_volume(world):
    assert world.check("filevault", vault="/Volumes/Disk/sovereign.db").status == UNKNOWN


def test_a_noindex_folder_passes_while_indexing_is_on(world):
    folder = world.home / "Vault.noindex"
    folder.mkdir(mode=0o700)
    (folder / "v.db").touch(0o600)
    on = Mac(mdutil=f"{DATA}:\n\tIndexing enabled. \n")
    assert world.check("spotlight", vault=str(folder / "v.db"), runner=on).status == PASS
    vault = plain(world, "mdutil")
    Path(vault).with_name(".metadata_never_index").touch()      # honoured at the root of a volume only
    assert world.check("spotlight", vault=vault, runner=on).status == UNKNOWN


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal", "-backup"])
def test_a_readable_vault_or_side_file_fails(world, suffix):
    path = world.folder / ("sovereign.db" + suffix)
    path.touch()
    path.chmod(0o644)
    result = world.check("vault-files")
    assert result.status == FAIL and "0644" in result.summary and result.fix.startswith("chmod 700 ")
    # The fix is a real command that works.
    subprocess.run(["/bin/sh", "-c", result.fix], env={"HOME": str(world.home), "PATH": "/bin:/usr/bin"}, check=True)
    assert world.check("vault-files").status == PASS


def test_vault_folder_owner_symlink_and_git(world):
    assert world.check("vault-files", uid=os.getuid() + 1).status == FAIL
    link = world.home / "link.db"
    link.symlink_to(world.vault)
    assert "symlink" in world.check("vault-files", vault=str(link)).summary
    (world.home / "alias").symlink_to(world.folder)
    assert "symlink" in world.check("vault-files", vault=str(world.home / "alias/sovereign.db")).summary
    (world.home / "Library/.git").write_text("gitdir: x")
    assert "Git" in world.check("vault-files").summary
    world.folder.chmod(0o755)
    assert "folder has permissions 0755" in world.check("vault-files").summary


def test_a_missing_vault_is_unknown_and_is_not_created(world, tmp_path):
    before = tree(tmp_path)
    for name in ("vault-files", "spotlight", "time-machine"):
        assert world.check(name, vault=str(world.home / "nowhere/v.db")).status == UNKNOWN
    assert tree(tmp_path) == before


def test_vault_path_order(world):
    env = {"SOVEREIGN_DB_PATH": "/env/v.db"}
    assert gate.Gate("/arg/v.db", **{**world.probes, "environ": env}).vault == Path("/arg/v.db")
    assert gate.Gate(**{**world.probes, "environ": env}).vault == Path("/env/v.db")
    assert gate.Gate(**world.probes).vault == world.vault
    assert gate.default_vault(Path("/h"), "linux", {}) == Path("/h/.local/share/sovereign/sovereign.db")


def test_an_old_vault_in_the_clone_fails(world):
    assert world.check("old-vault").status == PASS
    (world.project / "data").mkdir()
    for name in ("sovereign.db", "sovereign.db-wal", "sovereign.db-journal", "sovereign.db.bak"):   # F-14: leftovers
        (world.project / "data" / name).touch()
        assert world.check("old-vault").status == FAIL, name
        (world.project / "data" / name).unlink()
    assert world.check("old-vault").status == PASS


@pytest.mark.parametrize("where", ["Library/Mobile Documents/com~apple~CloudDocs/S", "library/cloudstorage/X/S",
                                   "Dropbox (Personal)/S", "OneDrive - Work/S", "Google Drive/S"])
def test_synchronised_locations_fail_even_through_a_symlink(world, where):
    folder = world.home / where
    folder.mkdir(parents=True)
    assert world.check("sync", vault=str(folder / "v.db")).status == FAIL
    (world.home / "plain").symlink_to(folder)
    assert world.check("sync", vault=str(world.home / "plain/v.db")).status == FAIL


@pytest.mark.parametrize("answer,expected", [("1\n", FAIL), ("0\n", PASS), ((1, "", "does not exist"), UNKNOWN),
                                             ("ja\n", UNKNOWN)])
def test_desktop_and_documents_depend_on_the_icloud_setting(world, answer, expected):
    vault = str(world.home / "Documents/S/v.db")
    assert world.check("sync", vault=vault, runner=Mac(defaults=answer)).status == expected
    assert world.check("sync", runner=Mac(defaults=answer)).status == PASS


@pytest.mark.parametrize("line", [f"export OPENAI_API_KEY={CANARY}", f"  KIMI_API_KEY = '{CANARY}'",
                                  f"# ANTHROPIC_AUTH_TOKEN={CANARY}", f"set -gx NEW_API_KEY {CANARY}",
                                  f"A=1 OPENROUTER_API_KEY=\"{CANARY}\""])
@pytest.mark.parametrize("name", [".zshrc", ".zprofile", ".zshenv", ".bash_profile", "../project/.env"])
def test_keys_in_files_are_named_but_never_shown(world, line, name):
    (world.home / name).write_text("# hello\n" + line + "\n")
    result = world.check("key-files")
    assert result.status == FAIL and Path(name).name in result.summary and "_" in result.summary
    assert CANARY not in str(result)


def test_key_files_without_values_pass_and_unreadable_ones_are_unknown(world):
    (world.home / ".zshrc").write_text('export OPENAI_API_KEY=\nKIMI_API_KEY=""\necho $OPENAI_API_KEY\n'
                                       "# keep OPENAI_API_KEY in the Keychain\nOPENAI_MODEL=x\n")
    (world.project / ".env.example").write_text("OPENAI_API_KEY=put-yours-here\n")
    assert world.check("key-files").status == PASS
    (world.home / ".zprofile").mkdir()
    assert world.check("key-files").status == UNKNOWN


def test_keys_in_the_environment(world):
    assert world.check("key-environment", environ={"OPENAI_API_KEY": "", "OPENAI_MODEL": "x"}).status == PASS
    result = world.check("key-environment", environ={"OPENAI_API_KEY": CANARY})
    assert result.status == FAIL and result.fix == "unset OPENAI_API_KEY" and CANARY not in str(result)


def test_chatgpt_sign_in_permissions(world, tmp_path):
    state = world.home / ".config/sovereign"
    assert world.check("chatgpt-sign-in").status == PASS
    (state / "chatgpt-signin.json").chmod(0o640)
    assert world.check("chatgpt-sign-in").status == FAIL
    (state / "chatgpt-signin.json").chmod(0o600)
    (world.home / ".config/.git").mkdir()
    assert "Git" in world.check("chatgpt-sign-in").summary
    (world.home / ".config/.git").rmdir()
    (state / "chatgpt-signin.json").unlink()
    assert "No ChatGPT" in world.check("chatgpt-sign-in").summary
    state.chmod(0o755)
    assert world.check("chatgpt-sign-in").status == FAIL
    assert world.check("chatgpt-sign-in", environ={"SOVEREIGN_STATE_DIR": str(tmp_path / "none")}).status == PASS


def test_state_folder_matches_the_application(world, monkeypatch):
    from sovereign import chatgpt
    monkeypatch.setenv("SOVEREIGN_STATE_DIR", str(world.home / ".config/sovereign"))
    assert chatgpt.state_dir(create=False) == gate.Gate(**{**world.probes, "environ": os.environ}).state.resolve()
    monkeypatch.delenv("SOVEREIGN_STATE_DIR")
    monkeypatch.setattr(Path, "home", lambda: world.home)
    assert chatgpt.state_dir(create=False) == gate.Gate(**world.probes).state.resolve()


@pytest.mark.parametrize("name", ["sovereign-export.json", "sovereign-export (1).json", "sovereign-conversation.json"])
def test_stray_exports(world, name):
    (world.home / "Downloads/other.json").touch()
    assert world.check("exports").status == PASS
    (world.home / "Downloads" / name).write_text(CANARY)
    assert world.check("exports").status == FAIL


def test_a_refused_folder_is_unknown(world, monkeypatch):
    def refuse(self):
        raise PermissionError(CANARY)
    monkeypatch.setattr(Path, "iterdir", refuse)
    for name in ("exports", "vault-files", "key-files", "chatgpt-sign-in", "backup"):
        result = world.check(name)
        assert result.status == UNKNOWN and CANARY not in result.summary


@pytest.mark.parametrize("status,proves,expected", [
    (401, True, PASS), (200, True, FAIL), (200, False, FAIL), (403, True, UNKNOWN), (500, True, UNKNOWN),
    (401, False, UNKNOWN)])                                     # F-4: a 401 from any other program proves nothing
def test_token_probe_against_a_real_socket(world, status, proves, expected):
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization"), SECRET in str(self.headers)))
            self.send_response(status)
            if proves:
                self.send_header(access.PROOF_HEADER, access.server_proof(SECRET, self.headers[access.NONCE_HEADER]))
            self.send_header("Content-Length", "1000000")       # promised but never sent: reading it would hang
            self.end_headers()

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        (world.folder / "server.json").write_text(json.dumps({"port": server.server_port, "secret": SECRET}))
        try:
            result = world.check("api-token", fetch=gate.fetch_status)
        finally:
            server.shutdown()
    assert result.status == expected and seen == [("/api/memories", None, False)]


def test_token_probe_against_the_real_application(world, tmp_path):
    import uvicorn
    from sovereign.app import create_app
    app = create_app(str(tmp_path / "app.db"), secret=SECRET)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    record = world.folder / "server.json"
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        record.write_text(json.dumps({"port": port, "secret": SECRET}))
        assert world.check("api-token", fetch=gate.fetch_status).status == PASS
        record.write_text(json.dumps({"port": port, "secret": SECRET + "another run"}))
        assert world.check("api-token", fetch=gate.fetch_status).status == UNKNOWN
        record.unlink()
        assert world.check("api-token", fetch=gate.fetch_status, port=port).status == UNKNOWN
    finally:
        server.should_exit = True
        thread.join(10)


def test_the_run_file_is_where_the_application_writes_it(world, monkeypatch):
    from sovereign import private_files
    monkeypatch.setenv("HOME", str(world.home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(private_files.sys, "platform", "darwin")
    for state in (None, "~/.config/sovereign"):
        monkeypatch.setenv("SOVEREIGN_STATE_DIR", state) if state else monkeypatch.delenv("SOVEREIGN_STATE_DIR", raising=False)
        assert gate.Gate(**{**world.probes, "environ": os.environ}).run_file == private_files.state_folder() / private_files.RUN_FILE
    (world.folder / "server.json").chmod(0o644)
    assert world.check("api-token").status == UNKNOWN           # a record others can read proves nothing


@pytest.mark.parametrize("error", [ConnectionRefusedError(), TimeoutError(CANARY), ValueError(CANARY)])
def test_no_usable_server_is_unknown(world, error):
    def fetch(port, nonce):
        raise error
    assert world.check("api-token", fetch=fetch).status == UNKNOWN


def test_backup_age_presence_and_place(world, tmp_path):
    today = next(world.disk.glob("*.sparseimage"))
    assert world.check("backup", backup=today).status == PASS
    assert world.check("backup", backup=None).status == UNKNOWN
    assert world.check("backup", backup=tmp_path / "none").status == FAIL
    disk = tmp_path / "disk2"
    disk.mkdir()
    old = image(disk, days=40)                                  # just written, as a copied or opened image looks
    assert world.check("backup", backup=disk).status == FAIL
    image(disk, days=3)
    assert "3 days old" in world.check("backup", backup=disk).summary
    image(disk, days=-3)
    assert world.check("backup", backup=disk).status == UNKNOWN and old.exists()
    (tmp_path / "Dropbox").mkdir()
    image(tmp_path / "Dropbox")
    assert world.check("backup", backup=tmp_path / "Dropbox").status == FAIL


def test_an_image_that_is_not_a_finished_backup_is_not_one(world, tmp_path):   # F-5
    disk = tmp_path / "disk2"
    disk.mkdir()
    (disk / "holiday-photos.sparseimage").write_text("x")
    assert world.check("backup", backup=disk).status == UNKNOWN
    unfinished = image(disk)
    Path(f"{unfinished}.sha256").unlink()
    assert world.check("backup", backup=disk).status == UNKNOWN
    image(disk).write_text("changed since the checksum was written")
    assert world.check("backup", backup=disk).status == FAIL
    undated = image(disk, name="x").rename(disk / "undated.sparseimage")
    Path(f"{undated}.sha256").write_text(hashlib.sha256(CANARY.encode()).hexdigest())
    assert world.check("backup", backup=undated).status == UNKNOWN
    summary = world.check("backup").summary
    assert "not opened" in summary and "verify" in summary      # says what was not established


@pytest.mark.parametrize("name,text", [                         # F-6
    (".bash_login", "export OPENAI_API_KEY={}"), (".config/fish/config.fish", "set -gx ANTHROPIC_API_KEY {}"),
    (".config/fish/config.fish", "set -g -x ANTHROPIC_API_KEY {}"), (".config/fish/conf.d/k.fish", "set --export KIMI_API_KEY {}"),
    (".config/fish/fish_variables", "SETUVAR --export OPENAI_API_KEY:{}"), (".cshrc", "setenv OPENAI_API_KEY {}"),
    (".zshrc", 'OPENAI_API_KEY=""{}'), (".zshrc", "OPENAI_API_KEY=''\"\"{}"), (".zshrc", "OPENAI_API_KEY=#{}"),
    (".zshrc", "export OPENAI_API_KEY\\\n={}"), ("zsh/.zshrc", "export OPENAI_API_KEY={}")])
def test_keys_in_less_common_places_and_forms(world, name, text):
    path = world.home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    environ = {"ZDOTDIR": str(world.home / "zsh")}
    path.write_text(text.format(CANARY) + "\n")
    result = world.check("key-files", environ=environ)
    assert result.status == FAIL and CANARY not in str(result)
    path.write_text(text.format("").replace("=#", "= #") + "\n")
    assert world.check("key-files", environ=environ).status == PASS


def test_a_tilde_in_a_configured_path_is_the_home_folder(world):    # F-14
    folder = world.home / "Documents/S"
    folder.mkdir(parents=True, mode=0o700)
    (folder / "v.db").touch(0o600)
    environ = {"SOVEREIGN_DB_PATH": "~/Documents/S/v.db"}
    assert gate.Gate(**{**world.probes, "environ": environ}).vault == folder / "v.db"
    assert world.check("sync", environ=environ, runner=Mac(defaults="1\n")).status == FAIL


def test_a_hard_linked_vault_passes_nothing(world):             # F-14
    (world.home / "Dropbox").mkdir()
    (world.home / "Dropbox/copy.db").hardlink_to(world.vault)
    assert world.check("vault-files").status == FAIL and world.check("sync").status == UNKNOWN


def test_only_read_only_commands_with_absolute_paths(world):
    mac = Mac(isexcluded="[Included]    {asked}\n")
    gate.Gate(str(world.home / "Documents/v.db"), str(world.disk), **{**world.probes, "runner": mac}).results()
    gate.Gate(plain(world, "mdutil"), str(world.disk), **{**world.probes, "runner": mac}).results()
    assert {tuple(call[:2]) for call in mac.calls} == {
        ("/usr/bin/fdesetup", "status"), ("/usr/bin/tmutil", "isexcluded"), ("/usr/bin/tmutil", "destinationinfo"),
        ("/usr/bin/mdfind", "-onlyin"), ("/usr/bin/mdutil", "-s"), ("/usr/sbin/sysctl", "vm.swapusage"),
        ("/usr/bin/defaults", "read"), ("/usr/bin/hdiutil", "isencrypted")}


def test_the_runner_gives_programs_no_secrets_and_no_input(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", CANARY)
    code, out, _ = gate.run([sys.executable, "-c", "import os,sys;print(sorted(os.environ),repr(sys.stdin.read()))"],
                            "/h")
    assert code == 0 and CANARY not in out and "OPENAI" not in out and "''" in out
    monkeypatch.setattr(gate, "TIMEOUT", 0.2)
    with pytest.raises(subprocess.TimeoutExpired):
        gate.run([sys.executable, "-c", "import time;time.sleep(5)"], "/h")


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_real_command_on_a_bad_home(world, flags, tmp_path):
    """As a separate process: no secret in the output, nothing changed, no application import, honest exit code."""
    (world.home / ".zshrc").write_text(f"export OPENAI_API_KEY={CANARY}\n")
    (world.home / "Downloads/sovereign-export.json").write_text(CANARY)
    world.vault.chmod(0o644)
    before = tree(tmp_path)
    source = Path(gate.__file__).parents[1]
    done = subprocess.run([sys.executable, "-B", "-X", "importtime", "-m", "sovereign.gate", *flags],
                          cwd=world.project, capture_output=True, text=True,
                          env={"HOME": str(world.home), "PYTHONPATH": str(source), "KIMI_API_KEY": CANARY,
                               "SOVEREIGN_DB_PATH": str(world.vault), "PATH": "/usr/bin:/bin"})
    assert done.returncode == 1 and tree(tmp_path) == before
    assert CANARY not in done.stdout + done.stderr
    assert "sovereign.app" not in done.stderr and "httpx" not in done.stderr and "sqlite3" not in done.stderr
    assert NOTICE in done.stdout.splitlines()[-1]
    if flags:
        report = json.loads(done.stdout)
        by_id = {check["id"]: check["status"] for check in report["checks"]}
        assert report["opens_gate"] is False and report["machine_checks_hold"] is False
        assert by_id["vault-files"] == by_id["key-files"] == by_id["key-environment"] == by_id["exports"] == FAIL
        assert by_id["restore-drill"] == by_id["residual-risks"] == MANUAL
        assert str(world.home) not in done.stdout


def test_macos_checks_are_unknown_elsewhere(world):
    results = gate.Gate(None, str(world.disk), **{**world.probes, "system": "linux", "environ":
                        {"SOVEREIGN_DB_PATH": str(world.vault), "SOVEREIGN_STATE_DIR": str(world.folder)}}).results()
    unknown = {r.id for r in results if r.status == UNKNOWN}
    assert unknown == {"filevault", "sync", "time-machine", "spotlight", "swap", "backup"}
    assert not world.probes["runner"].calls


def test_control_characters_in_a_path_never_reach_the_terminal(world):
    folder = world.home / "a\x1b[2Jb"
    folder.mkdir(mode=0o755)
    (folder / "v.db").touch(0o644)
    for result in gate.Gate(str(folder / "v.db"), **world.probes).results():
        assert (result.summary + (result.fix or "")).isprintable()


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_default_vault_is_the_one_the_application_uses(monkeypatch, tmp_path, system):
    from sovereign import private_files
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(private_files.sys, "platform", system)
    assert gate.default_vault(tmp_path, system, {}) == private_files.default_folder() / "sovereign.db"
