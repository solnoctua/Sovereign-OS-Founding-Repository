"""Fake executable and pipe tests only. Never invokes Security.framework or touches any Keychain."""
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

MODULE = Path(__file__).parents[1] / "scripts/sovereign_custody.py"
spec = importlib.util.spec_from_file_location("sovereign_custody", MODULE)
custody = importlib.util.module_from_spec(spec)
spec.loader.exec_module(custody)


def executable(tmp_path, body):
    path = tmp_path / "fake-helper"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700)
    with os.fdopen(fd, "w") as handle:
        handle.write(f"#!{Path(sys.executable).resolve()}\nimport os,sys,time\n" + body)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def client(tmp_path, body, timeout=.8):
    path, digest = executable(tmp_path, body)
    return custody.CustodyClient(path, digest, timeout=timeout)


GOOD = '''data=sys.stdin.buffer.read()
assert len(sys.argv)==1
assert set(os.environ).issubset({'PATH','LC_CTYPE','__CF_USER_TEXT_ENCODING'})
assert b'\\nopenai\\n' in data
if b'\\nSTORE\\n' in data: out=b'SOVEREIGN-KEYCHAIN/1\\nSTORED\\n'
else: out=b'SOVEREIGN-KEYCHAIN/1\\nOK\\nsynthetic-loaded-key\\n'
sys.stdout.buffer.write(out)
'''


def test_store_and_load_use_only_selected_anonymous_pipes_without_disk_secrets(tmp_path, monkeypatch, capsys):
    c = client(tmp_path, GOOD)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    calls = []
    original = subprocess.Popen
    def capture(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)
    monkeypatch.setattr(custody.subprocess, "Popen", capture)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-ambient-key-not-authorized")
    monkeypatch.setenv("HTTP_PROXY", "synthetic-proxy-not-authorized")
    secret = "synthetic-entered-key-not-written"
    c.store("openai", secret)
    assert c.load_selected(["openai"]) == {"openai": "synthetic-loaded-key"}
    assert c.load_selected([]) == {}
    assert len(calls) == 2
    for args, kwargs in calls:
        assert args == ([str(c.helper)],)
        assert kwargs["stdin"] == kwargs["stdout"] == kwargs["stderr"] == subprocess.PIPE
        assert kwargs["env"] == {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
        assert secret not in repr((args, kwargs))
        assert kwargs["start_new_session"] and kwargs["close_fds"]
        assert not kwargs.get("shell", False)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("raw,code,operation,error", [
    (b'SOVEREIGN-KEYCHAIN/1\nOK\nsecret\ntrailing', 0, 'LOAD', 'invalid_protocol'),
    (b'SOVEREIGN-KEYCHAIN/1\nOK\nsecret\n', 1, 'LOAD', 'helper_failed'),
    (b'SOVEREIGN-KEYCHAIN/1\nERROR\nsecret-untrusted-message\n', 1, 'LOAD', 'helper_failed'),
    (b'SOVEREIGN-KEYCHAIN/1\nERROR\nmissing\n', 0, 'LOAD', 'invalid_protocol'),
    (b'SOVEREIGN-KEYCHAIN/1\nOK\nwhite space\n', 0, 'LOAD', 'invalid_protocol'),
    (b'SOVEREIGN-KEYCHAIN/1\nOK\n\xff\n', 0, 'LOAD', 'invalid_protocol'),
    (b'SOVEREIGN-KEYCHAIN/1\nOK\nsecret\n', 0, 'STORE', 'invalid_protocol'),
    (b'SOVEREIGN-KEYCHAIN/1\nSTORED\n', 0, 'LOAD', 'invalid_protocol'),
])
def test_protocol_rejection_never_includes_untrusted_output(raw, code, operation, error):
    with pytest.raises(custody.CustodyError) as caught:
        custody.response(raw, code, operation)
    assert str(caught.value) == error


@pytest.mark.parametrize("error", sorted(custody.HELPER_ERRORS))
def test_allowlisted_error_codes_only(error):
    with pytest.raises(custody.CustodyError) as caught:
        custody.response(custody.HEADER + b"\nERROR\n" + error + b"\n", 1, "LOAD")
    assert str(caught.value) == error.decode()


@pytest.mark.parametrize("selection", [["unknown"], ["openai", "openai"], "openai", [None]])
def test_invalid_selection_never_starts_helper(tmp_path, monkeypatch, selection):
    c = client(tmp_path, GOOD)
    monkeypatch.setattr(custody.subprocess, "Popen", lambda *a, **k: pytest.fail("helper started"))
    with pytest.raises(custody.CustodyError, match="invalid_selection"):
        c.load_selected(selection)


@pytest.mark.parametrize("secret", ["", "has space", "newline\nkey", "\x00key", "é", "a" * 4097])
def test_invalid_secret_never_starts_helper(tmp_path, monkeypatch, secret):
    c = client(tmp_path, GOOD)
    monkeypatch.setattr(custody.subprocess, "Popen", lambda *a, **k: pytest.fail("helper started"))
    with pytest.raises(custody.CustodyError, match="invalid_request"):
        c.store("openai", secret)


def test_changed_helper_fails_before_execution(tmp_path, monkeypatch):
    c = client(tmp_path, GOOD)
    c.helper.write_text(c.helper.read_text() + "# change\n")
    monkeypatch.setattr(custody.subprocess, "Popen", lambda *a, **k: pytest.fail("helper started"))
    with pytest.raises(custody.CustodyError, match="helper_changed"):
        c.load_selected(["openai"])


def test_symlink_helper_fails_before_execution(tmp_path):
    c = client(tmp_path, GOOD)
    link = tmp_path / "link"
    link.symlink_to(c.helper)
    with pytest.raises(custody.CustodyError, match="invalid_helper"):
        custody.CustodyClient(link, c.expected_sha256).load_selected(["openai"])


@pytest.mark.parametrize("kind", ["timeout", "cancel", "stdout-flood", "stderr-flood"])
def test_helper_is_reaped_on_timeout_cancellation_or_unsafe_output(tmp_path, monkeypatch, kind):
    body = "sys.stdin.buffer.read()\n"
    if kind == "stdout-flood": body += "sys.stdout.buffer.write(b'x'*20000);sys.stdout.flush()\n"
    if kind == "stderr-flood": body += "sys.stderr.buffer.write(b'x'*20000);sys.stderr.flush()\n"
    body += "time.sleep(10)\n"
    c = client(tmp_path, body, timeout=3 if "flood" in kind else .25)
    processes = []
    original = subprocess.Popen
    def capture(*a, **k):
        p = original(*a, **k)
        processes.append(p)
        return p
    monkeypatch.setattr(custody.subprocess, "Popen", capture)
    start = time.monotonic()
    cancel = (lambda: time.monotonic() - start > .12) if kind == "cancel" else (lambda: False)
    want = {"timeout": "timeout", "cancel": "cancelled"}.get(kind, "invalid_protocol")
    with pytest.raises(custody.CustodyError, match=want):
        c.load_selected(["openai"], cancelled=cancel)
    assert time.monotonic() - start < (5 if "flood" in kind else 2)
    assert len(processes) == 1 and processes[0].poll() is not None


def test_partial_selection_failure_never_returns_partial_credentials(tmp_path):
    c = client(tmp_path, '''data=sys.stdin.buffer.read()
if b'\\nopenai\\n' in data: sys.stdout.buffer.write(b'SOVEREIGN-KEYCHAIN/1\\nOK\\nsynthetic-first-key\\n')
else:
 sys.stdout.buffer.write(b'SOVEREIGN-KEYCHAIN/1\\nERROR\\ndenied\\n');sys.exit(1)
''')
    with pytest.raises(custody.CustodyError, match="denied"):
        c.load_selected(["openai", "anthropic"])


def test_cancelled_before_start_leaves_existing_app_lifecycle_to_caller(tmp_path, monkeypatch):
    c = client(tmp_path, GOOD)
    monkeypatch.setattr(custody.subprocess, "Popen", lambda *a, **k: pytest.fail("helper started"))
    with pytest.raises(custody.CustodyError, match="cancelled"):
        c.load_selected(["openai"], cancelled=lambda: True)
    # This module has no launcher lifecycle dependency; integration must resolve keys before stopping.
    assert "sovereign-dev" not in MODULE.read_text()


@pytest.mark.parametrize("timeout", [True, 0, -1, 46, float("inf"), float("nan"), "1"])
def test_invalid_deadline_rejected(tmp_path, timeout):
    with pytest.raises(custody.CustodyError, match="invalid_timeout"):
        custody.CustodyClient(tmp_path / "unused", "0" * 64, timeout=timeout)


def test_group_writable_helper_rejected_before_execution(tmp_path, monkeypatch):
    c = client(tmp_path, GOOD)
    c.helper.chmod(0o720)
    monkeypatch.setattr(custody.subprocess, "Popen", lambda *a, **k: pytest.fail("helper started"))
    with pytest.raises(custody.CustodyError, match="invalid_helper"):
        c.load_selected(["openai"])


def test_finite_deadline_reaps_child_that_ignores_terminate(tmp_path, monkeypatch):
    body = "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nsys.stdin.buffer.read()\ntime.sleep(10)\n"
    c = client(tmp_path, body, timeout=.8)
    processes = []
    original = subprocess.Popen
    def capture(*a, **k):
        p = original(*a, **k)
        processes.append(p)
        return p
    monkeypatch.setattr(custody.subprocess, "Popen", capture)
    start = time.monotonic()
    with pytest.raises(custody.CustodyError, match="timeout"):
        c.load_selected(["openai"])
    assert time.monotonic() - start < 3
    assert len(processes) == 1 and processes[0].poll() is not None


def test_fifo_helper_rejected_without_waiting_for_writer(tmp_path):
    path = tmp_path / "fifo-helper"
    os.mkfifo(path, 0o700)
    c = custody.CustodyClient(path, "0" * 64, timeout=.25)
    start = time.monotonic()
    with pytest.raises(custody.CustodyError, match="invalid_helper"):
        c.load_selected(["openai"])
    assert time.monotonic() - start < .5


def test_failed_spawn_returns_content_free_code(tmp_path, monkeypatch):
    c = client(tmp_path, GOOD)
    def fail(*a, **k):
        raise OSError("untrusted error with synthetic-secret")
    monkeypatch.setattr(custody.subprocess, "Popen", fail)
    with pytest.raises(custody.CustodyError) as caught:
        c.store("openai", "synthetic-secret")
    assert str(caught.value) == "helper_failed"
