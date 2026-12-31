"""Lifecycle tests use disposable state and loopback ports, never provider requests."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sovereign-dev.py"


@pytest.fixture
def launch():
    spec = importlib.util.spec_from_file_location("sovereign_dev", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def state(tmp_path, launch):
    return launch.private_directory(tmp_path / "development")


def args(**kwargs):
    return argparse.Namespace(python=sys.executable, prompt_keys="", allow_env_keys="", port=8765, **kwargs)


@pytest.mark.parametrize("marker", ["directory", "file"])
def test_refuses_state_in_git_worktree(launch, tmp_path, marker):
    root = tmp_path / "repository"
    root.mkdir()
    if marker == "file":
        (root / ".git").write_text("gitdir: elsewhere")
    else:
        (root / ".git").mkdir()
    with pytest.raises(launch.LaunchError, match="outside every Git"):
        launch.private_directory(root / "nested/state")
    assert not (root / "nested").exists()


def test_rejects_unsafe_state_and_config_files(launch, tmp_path, state):
    public = tmp_path / "public"
    public.mkdir(mode=0o755)
    public.chmod(0o755)
    with pytest.raises(launch.LaunchError, match="0700"):
        launch.private_directory(public)
    alias = tmp_path / "alias"
    alias.symlink_to(state)
    with pytest.raises(launch.LaunchError, match="symlink"):
        launch.private_directory(alias)
    (state / "models.json").symlink_to(public / "outside.json")
    with pytest.raises(launch.LaunchError, match="unsafe"):
        launch.config(state)


def test_non_secret_config_and_error_redaction(launch, state, capsys):
    canary = "synthetic-secret-DO-NOT-PRINT"
    launch.write_json(state / "models.json", {"OPENAI_API_KEY": canary})
    assert launch.main(["start", "--state-dir", str(state), "--python", sys.executable]) == 1
    output = capsys.readouterr()
    assert canary not in output.out + output.err
    assert "API keys are not allowed" in output.err


def test_environment_is_opt_in_and_vault_is_separate(launch, state, monkeypatch):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KIMI_API_KEY", "UNRELATED_SECRET",
                 "PYTHONPATH", "SOVEREIGN_DB_PATH", "HTTP_PROXY", "OPENAI_BASE_URL"):
        monkeypatch.setenv(name, "synthetic-canary")
    launch.write_json(state / "models.json", {"OPENAI_MODEL": "configured-model"})
    env = launch.child_environment(state, "", "", "build")
    assert not any(key in env for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KIMI_API_KEY",
                                         "UNRELATED_SECRET", "PYTHONPATH", "HTTP_PROXY", "OPENAI_BASE_URL"))
    assert env["SOVEREIGN_DB_PATH"] == str(state / "NON-SENSITIVE-DEVELOPMENT.sqlite3")
    assert env["OPENAI_MODEL"] == "configured-model"
    explicit = launch.child_environment(state, "", "openai", "build")
    assert explicit["OPENAI_API_KEY"] == "synthetic-canary"
    assert "ANTHROPIC_API_KEY" not in explicit
    assert "KIMI_API_KEY" not in explicit


def test_prompt_keys_not_persisted_and_requires_terminal(launch, state, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(launch.LaunchError, match="interactive terminal"):
        launch.child_environment(state, "openai", "", "build")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(launch.getpass, "getpass", lambda _: "synthetic-hidden-key")
    env = launch.child_environment(state, "openai", "", "build")
    assert env["OPENAI_API_KEY"] == "synthetic-hidden-key"
    assert not list(state.iterdir())


def test_credential_prompt_never_falls_back_to_echo(launch, state, monkeypatch):
    import warnings
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    def insecure_prompt(_):
        warnings.warn("Cannot disable echo", launch.getpass.GetPassWarning)
        pytest.fail("must refuse before accepting echoed input")
    monkeypatch.setattr(launch.getpass, "getpass", insecure_prompt)
    with pytest.raises(launch.LaunchError, match="cannot hide"):
        launch.child_environment(state, "openai", "", "build")


def test_malformed_process_record_never_signals(launch, state, monkeypatch, capsys):
    launch.write_json(state / "process.json", {"pid": 1, "secret": "synthetic-secret"})
    monkeypatch.setattr(os, "kill", lambda *_: pytest.fail("must never signal"))
    assert launch.main(["stop", "--state-dir", str(state)]) == 1
    output = capsys.readouterr()
    assert "synthetic-secret" not in output.err
    assert "refusing to signal" in output.err


def test_pid_reuse_refuses_to_signal(launch, state, monkeypatch):
    identity = launch.process_identity(os.getpid())
    launch.write_json(state / "process.json", {"pid": os.getpid(), "started": identity[0],
        "token": "a" * 32, "build_id": "build", "port": 8765,
        "project": str(launch.PROJECT), "script": str(SCRIPT)})
    monkeypatch.setattr(os, "kill", lambda *_: pytest.fail("must never signal reused PID"))
    with pytest.raises(launch.LaunchError, match="different process"):
        launch.stop(state)
    assert (state / "process.json").exists()


def test_occupied_port_is_preserved(launch, state):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        options = args()
        options.port = occupied.getsockname()[1]
        with pytest.raises(launch.LaunchError, match="already occupied"):
            launch.start(options, state)
        with socket.create_connection(occupied.getsockname(), timeout=1):
            pass
        assert not (state / "process.json").exists()


def test_rejects_database_symlink(launch, state, tmp_path):
    outside = tmp_path / "not-the-development-database"
    outside.write_text("do not touch")
    (state / "NON-SENSITIVE-DEVELOPMENT.sqlite3").symlink_to(outside)
    with pytest.raises(launch.LaunchError, match="owner-only regular file"):
        launch.start(args(), state)
    assert outside.read_text() == "do not touch"


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_database_hardlinks_and_sidecar_links_are_refused(launch, state, tmp_path, suffix):
    outside = tmp_path / "other-data"
    outside.write_text("do not open")
    outside.chmod(0o600)
    destination = state / ("NON-SENSITIVE-DEVELOPMENT.sqlite3" + suffix)
    if suffix:
        destination.symlink_to(outside)
    else:
        os.link(outside, destination)
    with pytest.raises(launch.LaunchError, match="without links"):
        launch.start(args(), state)
    assert outside.read_text() == "do not open"


def test_state_write_failure_cleans_up_the_untracked_child(launch, state, monkeypatch):
    processes = []
    popen = subprocess.Popen
    def spawn(*a, **kw):
        process = popen(*a, **kw)
        if "_serve" in a[0]:
            processes.append(process)
        return process
    monkeypatch.setattr(subprocess, "Popen", spawn)
    def fail_save(*_):
        raise OSError("synthetic disk full")
    monkeypatch.setattr(launch, "write_json", fail_save)
    options = args()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        options.port = free.getsockname()[1]
    with pytest.raises(OSError, match="disk full"):
        launch.start(options, state)
    assert len(processes) == 1
    assert processes[0].poll() is not None
    assert not (state / "process.json").exists()


def test_concurrent_lifecycle_command_refuses(launch, state):
    with launch.locked(state):
        result = subprocess.run([sys.executable, str(SCRIPT), "stop", "--state-dir", str(state)],
                                capture_output=True, text=True)
        assert result.returncode == 1
        assert "Another lifecycle command" in result.stderr


@pytest.mark.parametrize("columns", [80, 240])
def test_real_process_lifecycle_and_readiness_identity(launch, state, tmp_path, monkeypatch, capsys, columns):
    # A genuine child, inherited loopback socket, HTTP readiness, SIGTERM and restart.
    # This tiny protocol fixture keeps lifecycle tests independent of app imports/providers.
    # Keep the script/token beyond ordinary ps display widths, including in Linux CI.
    monkeypatch.setenv("COLUMNS", str(columns))
    child_dir = tmp_path / ("long-launch-path-" * 8) / ("nested-launch-path-" * 8)
    child_dir.mkdir(parents=True)
    child = child_dir / "server.py"
    child.write_text('''import argparse, http.server, json, os, signal, socket
p=argparse.ArgumentParser(); p.add_argument("command"); p.add_argument("token"); p.add_argument("--fd",type=int); p.add_argument("--port",type=int); a=p.parse_args()
class Handler(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"status":"ok","build_id":os.environ["SOVEREIGN_BUILD_ID"]}).encode())
 def log_message(self,*a): pass
s=http.server.HTTPServer(("127.0.0.1",a.port),Handler,bind_and_activate=False); s.socket=socket.socket(fileno=a.fd)
s.serve_forever()
''')
    monkeypatch.setattr(launch, "SCRIPT", child)
    options = args()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        options.port = free.getsockname()[1]
    try:
        launch.start(options, state)
        first = launch.read_process(state)
        assert launch.is_managed(first)
        assert not launch.is_managed({**first, "token": "0" * 32})
        assert not launch.is_managed({**first, "started": "another-start-time"})
        assert not launch.is_managed({**first, "script": str(child) + ".other"})
        assert launch.ready(first)
        assert not launch.ready({**first, "build_id": "another-build"})
        launch.start(options, state)
        assert launch.read_process(state)["pid"] == first["pid"]
        launch.status(state)
        launch.stop(state)
        assert not (state / "process.json").exists()
        launch.start(options, state)
        second = launch.read_process(state)
        assert second["token"] != first["token"]
        launch.stop(state)
        assert not (state / "process.json").exists()
        assert "Ready:" in capsys.readouterr().out
    finally:
        record = launch.read_process(state)
        if record and launch.is_managed(record):
            os.kill(record["pid"], signal.SIGTERM)


def test_readiness_rejects_redirect_and_non_json(launch):
    import http.server
    import threading
    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "https://example.invalid/")
            self.end_headers()
        def log_message(self, *_):
            pass
    with http.server.HTTPServer(("127.0.0.1", 0), Redirect) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert not launch.ready({"port": server.server_port, "build_id": "build"})
        finally:
            server.shutdown()
            thread.join()


def test_internal_and_public_arguments_fail_closed(launch, state, capsys):
    assert launch.main(["start", "--state-dir", str(state), "--port", "0"]) == 1
    assert launch.main(["_serve", "not-a-token", "--fd", "0"]) == 1
    assert "supported application URL" in capsys.readouterr().err


@pytest.mark.parametrize("failure", [EOFError, KeyboardInterrupt, "", "invalid key", "invalid\x00key", "invalid\x1bkey", "invalidékey"])
def test_restart_bad_or_cancelled_credential_keeps_running_instance(launch, state, monkeypatch, capsys, failure):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    def prompt(_):
        if isinstance(failure, type):
            raise failure()
        return failure
    monkeypatch.setattr(launch.getpass, "getpass", prompt)
    monkeypatch.setattr(launch, "stop", lambda *_: pytest.fail("must not stop before valid credentials"))
    monkeypatch.setattr(launch, "start", lambda *_: pytest.fail("must not launch after failed preflight"))
    result = launch.main(["restart", "--state-dir", str(state), "--python", sys.executable,
                          "--prompt-keys", "openai"])
    assert result == (130 if isinstance(failure, type) else 1)
    assert "invalid key" not in capsys.readouterr().err


def test_restart_prepares_all_keys_once_before_stopping(launch, state, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    events = []
    def prompt(label):
        events.append(label.split()[0].lower())
        return "synthetic-hidden-canary"
    def stopped(_):
        assert events == ["openai", "anthropic", "kimi"]
        events.append("stop")
    def started(options, directory, prepared):
        assert events == ["openai", "anthropic", "kimi", "stop"]
        assert all(prepared[2][p.upper() + "_API_KEY"] == "synthetic-hidden-canary" for p in launch.PROVIDERS)
        assert not any("synthetic-hidden-canary" in p.read_text() for p in state.iterdir())
        events.append("start")
    monkeypatch.setattr(launch.getpass, "getpass", prompt)
    monkeypatch.setattr(launch, "stop", stopped)
    monkeypatch.setattr(launch, "start", started)
    assert launch.main(["restart", "--state-dir", str(state), "--python", sys.executable,
                        "--prompt-keys", "openai,anthropic,kimi"]) == 0
    assert events[-1] == "start"
    output = capsys.readouterr()
    assert "synthetic-hidden-canary" not in output.out + output.err


@pytest.mark.parametrize("failure", ["unsafe_database", "missing_runtime", "mixed_selection"])
def test_restart_preflight_failure_never_stops(launch, state, monkeypatch, tmp_path, failure):
    options = ["restart", "--state-dir", str(state), "--python", sys.executable]
    if failure == "unsafe_database":
        (state / "NON-SENSITIVE-DEVELOPMENT.sqlite3").symlink_to(tmp_path / "outside")
    elif failure == "missing_runtime":
        options[-1] = str(tmp_path / "absent-python")
    else:
        options += ["--prompt-keys", "openai", "--allow-env-keys", "openai"]
    monkeypatch.setattr(launch, "stop", lambda *_: pytest.fail("must preserve running instance"))
    assert launch.main(options) == 1


def test_launch_reports_preferences_without_selected_credentials(launch, state, monkeypatch, capsys):
    launch.write_json(state / "models.json", {"OPENAI_MODEL": "model-a", "ANTHROPIC_MODEL": "model-b"})
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-canary")
    options = args()
    options.allow_env_keys = "openai"
    prepared = launch.prepare_start(options, state)
    output = capsys.readouterr().out
    assert "no key selected for: anthropic" in output
    assert "synthetic-canary" not in output
    assert "ANTHROPIC_API_KEY" not in prepared[2]


@pytest.mark.parametrize("value", ["", "/somewhere/else"])
def test_the_recall_model_setting_reaches_the_application(launch, monkeypatch, value):
    # ADR-0022: setting it to nothing is the documented way to turn the local model off.
    monkeypatch.setenv("SOVEREIGN_RECALL_MODEL", value)
    assert launch.base_environment()["SOVEREIGN_RECALL_MODEL"] == value
    monkeypatch.delenv("SOVEREIGN_RECALL_MODEL")
    assert "SOVEREIGN_RECALL_MODEL" not in launch.base_environment()
