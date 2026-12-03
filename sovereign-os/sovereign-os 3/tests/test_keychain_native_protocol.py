"""Compile both C targets, execute ONLY the compile-time fake backend. No Keychain operations."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS native compile/fake protocol checks")
SOURCE = Path(__file__).parents[1] / "scripts/sovereign-keychain.c"
HEADER = b"SOVEREIGN-KEYCHAIN/1\n"
MINIMAL_ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
MODULE = Path(__file__).parents[1] / "scripts/sovereign_custody.py"
spec = importlib.util.spec_from_file_location("native_custody_client", MODULE)
custody = importlib.util.module_from_spec(spec)
spec.loader.exec_module(custody)


@pytest.fixture(scope="module")
def binaries(tmp_path_factory):
    folder = tmp_path_factory.mktemp("native-custody").resolve()
    flags = ["/usr/bin/xcrun", "clang", "-std=c11", "-fno-modules", "-Wall", "-Wextra", "-Werror",
             "-Wno-deprecated-declarations", "-framework", "Security", "-framework", "CoreFoundation"]
    targets = {}
    for name, define in [("production", []), ("fake", ["-DSOVEREIGN_PROTOCOL_TESTING"])]:
        target = folder / name
        result = subprocess.run(flags + define + [str(SOURCE), "-o", str(target)], capture_output=True,
                                timeout=30, env=MINIMAL_ENV)
        assert result.returncode == 0, "Native compile failed; inspect local compiler output separately"
        targets[name] = target
    # The production target is only compiled and inspected as bytes, NEVER passed to subprocess execution.
    return targets


def call_fake(binaries, frame, arguments=()):
    return subprocess.run([str(binaries["fake"]), *arguments], input=frame, capture_output=True,
                          timeout=2, env=MINIMAL_ENV)


def test_fake_has_no_keychain_operation_symbols(binaries):
    result = subprocess.run(["/usr/bin/nm", "-u", str(binaries["fake"])], capture_output=True, timeout=2, env=MINIMAL_ENV)
    assert result.returncode == 0
    for prefix in [b"_SecItem", b"_SecAccess", b"_SecKeychain", b"_SecACL"]:
        assert prefix not in result.stdout
    production = subprocess.run(["/usr/bin/nm", "-u", str(binaries["production"])], capture_output=True, timeout=2, env=MINIMAL_ENV)
    assert production.returncode == 0 and b"_SecItemAdd" in production.stdout
    assert b"_SecItemUpdate" not in production.stdout and b"_SecItemDelete" not in production.stdout


@pytest.mark.parametrize("frame,code,expected", [
    (HEADER + b"LOAD\nopenai\n", 0, HEADER + b"OK\nsynthetic-protocol-key\n"),
    (HEADER + b"STORE\nopenai\nsynthetic-entered-key\n", 0, HEADER + b"STORED\n"),
    (HEADER + b"STORE\nopenai\n" + b"a" * 4096 + b"\n", 0, HEADER + b"STORED\n"),
    (HEADER + b"LOAD\nanthropic\n", 1, HEADER + b"ERROR\ndenied\n"),
    (HEADER + b"LOAD\nkimi\n", 1, HEADER + b"ERROR\nunsafe_acl\n"),
])
def test_native_fake_protocol_responses(binaries, frame, code, expected):
    result = call_fake(binaries, frame)
    assert (result.returncode, result.stdout, result.stderr) == (code, expected, b"")


@pytest.mark.parametrize("frame", [
    b"", b"x" * 8193, b"\xff\nLOAD\nopenai\n", HEADER + b"STATUS\nopenai\n",
    HEADER + b"DELETE\nopenai\n", HEADER + b"LOAD\nunknown\n", HEADER + b"LOAD\nOPENAI\n",
    HEADER + b"LOAD\nopenai", HEADER + b"LOAD\nopenai\n\n", HEADER + b"LOAD\nopenai\ntrailing\n",
    HEADER + b"LOAD\nopenai\x00\n", HEADER + b"LOAD\nopenai\r\n",
    HEADER + b"STORE\nopenai\n\n", HEADER + b"STORE\nopenai\nspace key\n",
    HEADER + b"STORE\nopenai\nsynthetic\x00key\n", HEADER + b"STORE\nopenai\nsynthetic\x7fkey\n",
    HEADER + b"STORE\nopenai\n\xff\n", HEADER + b"STORE\nopenai\n" + b"a" * 4097 + b"\n",
    HEADER + b"STORE\nopenai\nkey\ntrailing", HEADER + b"STORE\nopenai\nkey\ntrailing\n",
])
def test_native_rejects_unsafe_or_unbounded_requests(binaries, frame):
    result = call_fake(binaries, frame)
    assert (result.returncode, result.stdout, result.stderr) == (1, HEADER + b"ERROR\ninvalid_request\n", b"")


def test_native_rejects_arguments_without_echo(binaries):
    result = call_fake(binaries, HEADER + b"LOAD\nopenai\n", ["synthetic-argument-must-not-be-used"])
    assert (result.returncode, result.stdout, result.stderr) == (64, b"", b"")


def test_native_rejects_regular_file_transport(binaries, tmp_path):
    frame = HEADER + b"LOAD\nopenai\n"
    target = tmp_path / "output"
    with target.open("wb") as output:
        result = subprocess.run([str(binaries["fake"])], input=frame, stdout=output, stderr=subprocess.PIPE, timeout=2, env=MINIMAL_ENV)
    assert result.returncode == 64 and result.stderr == b"" and target.read_bytes() == b""
    source = tmp_path / "input"
    source.write_bytes(frame)
    with source.open("rb") as input_file:
        result = subprocess.run([str(binaries["fake"])], stdin=input_file, capture_output=True, timeout=2, env=MINIMAL_ENV)
    assert (result.returncode, result.stdout, result.stderr) == (64, b"", b"")


def test_native_pipe_client_compatibility_without_secret_disk_output(binaries, capsys):
    helper = binaries["fake"]
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in helper.parent.iterdir()}
    client = custody.CustodyClient(helper, hashlib.sha256(helper.read_bytes()).hexdigest())
    client.store("openai", "synthetic-one-time-entry")
    assert client.load_selected(["openai"]) == {"openai": "synthetic-protocol-key"}
    with pytest.raises(custody.CustodyError, match="denied"):
        client.load_selected(["openai", "anthropic"])
    with pytest.raises(custody.CustodyError, match="unsafe_acl"):
        client.load_selected(["kimi"])
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in helper.parent.iterdir()} == before
    assert capsys.readouterr() == ("", "")


def test_native_fake_exits_when_client_cancels_incomplete_frame(binaries):
    helper = binaries["fake"]
    process = subprocess.Popen([str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=MINIMAL_ENV)
    try:
        process.stdin.write(HEADER + b"STORE\nopenai\n")
        process.stdin.flush()  # no EOF: helper cannot execute a partial frame
        process.terminate()
        process.wait(timeout=1)
        assert process.stdout.read() == b"" and process.stderr.read() == b""
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=1)
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()
