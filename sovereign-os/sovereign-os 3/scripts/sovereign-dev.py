#!/usr/bin/env python3
"""Explicit, loopback-only development lifecycle. No daemon installation or model calls."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
import warnings
import webbrowser

PROJECT = Path(__file__).resolve().parent.parent
SCRIPT = Path(__file__).resolve()
DEFAULT_STATE = Path.home() / "Library/Application Support/Sovereign Development"
PROVIDERS = ("openai", "anthropic", "kimi")
MODEL_KEYS = {p.upper() + suffix for p in PROVIDERS for suffix in ("_MODEL", "_MODELS")}
MODEL_VALUE = re.compile(r"[a-zA-Z0-9._:/, -]{1,1000}\Z")
PORT = 8765
HEADER_FILE = "authorization.header"     # for encrypted_backup.sh --header-file (ADR-0019)
sys.path.insert(0, str(PROJECT / "src"))
from sovereign import access  # noqa: E402  (standard library only; this source tree, not an installed one)
LOCAL_SETTINGS = ("SOVEREIGN_LOCAL_ONLY", "SOVEREIGN_LOCAL_CONTEXT", "SOVEREIGN_OLLAMA_ENABLED")


class LaunchError(Exception):
    """A fixed, content-free message safe for the terminal."""


def private_directory(path: Path) -> Path:
    """A dedicated, owner-only directory outside every Git worktree (including .git files)."""
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise LaunchError("State directory must not be a symlink.")
    path = path.resolve()
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise LaunchError("State directory must be outside every Git worktree.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise LaunchError("State directory must belong to this user with permissions 0700.")
    return path


def read_json(path: Path, default=None):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return default
    except OSError:
        raise LaunchError("Refusing an unsafe state or configuration file.") from None
    with os.fdopen(fd) as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LaunchError("State and configuration files must be owner-only regular files.")
        try:
            return json.loads(handle.read(16385))
        except (ValueError, UnicodeError):
            raise LaunchError("Invalid state or configuration JSON; values were not printed.") from None


def write_json(path: Path, value):
    temporary = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(value, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextlib.contextmanager
def locked(state: Path):
    fd = os.open(state / "lifecycle.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LaunchError("Unsafe lifecycle lock file.")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LaunchError("Another lifecycle command is running; retry when it finishes.") from None
        yield
    finally:
        os.close(fd)


def config(state: Path) -> dict:
    result = read_json(state / "models.json", {})
    if not isinstance(result, dict) or set(result) - MODEL_KEYS:
        raise LaunchError("Model configuration contains unsupported fields. API keys are not allowed.")
    if any(not isinstance(v, str) or not MODEL_VALUE.fullmatch(v) for v in result.values()):
        raise LaunchError("Invalid model configuration value; values were not printed.")
    return result


def base_environment() -> dict:
    # No inherited credentials, proxies, PYTHONPATH, provider endpoints or vault settings.
    env = {key: os.environ[key] for key in ("HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE") if key in os.environ}
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    # ADR-0022: where the local recall model is; set to nothing, it is off. Never a credential, and read by setup too.
    if "SOVEREIGN_RECALL_MODEL" in os.environ:
        env["SOVEREIGN_RECALL_MODEL"] = os.environ["SOVEREIGN_RECALL_MODEL"]
    # ADR-0028: dropping a request for local-only mode would start the application with cloud routes available.
    env.update({key: os.environ[key] for key in LOCAL_SETTINGS if key in os.environ})
    return env


def selected_providers(raw: str) -> list[str]:
    names = raw.split(",") if raw else []
    if len(names) != len(set(names)) or any(name not in PROVIDERS for name in names):
        raise LaunchError("Provider selection must contain only openai,anthropic,kimi, each at most once.")
    return names


def child_environment(state: Path, prompt_keys: str, env_keys: str, build_id: str) -> dict:
    env = base_environment()
    env.update(config(state))
    prompted, inherited = selected_providers(prompt_keys), selected_providers(env_keys)
    if set(prompted) & set(inherited):
        raise LaunchError("Select either prompted or explicit environment credentials per provider.")
    for provider in prompted + inherited:
        name = provider.upper() + "_API_KEY"
        if provider in prompted:
            if not sys.stdin.isatty():
                raise LaunchError("Credential prompts require an interactive terminal.")
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    key = getpass.getpass(f"{provider.capitalize()} API key (hidden, not saved): ")
            except getpass.GetPassWarning:
                raise LaunchError("This terminal cannot hide credential input; no key was read.") from None
        else:
            key = os.environ.get(name, "")
        # HTTP credentials and subprocess environments cannot carry controls/NUL.
        # Refuse before stop, rather than discovering an encoding failure at spawn/send.
        if not key or any(not 0x21 <= ord(c) <= 0x7e for c in key) or len(key) > 4096:
            raise LaunchError("A selected API key is missing or invalid; no credential values were printed.")
        env[name] = key
    env["SOVEREIGN_DB_PATH"] = str(state / "NON-SENSITIVE-DEVELOPMENT.sqlite3")
    # Read-only Builder view (VELA, founder decision 2026-12-04). The application only reads this path; the operator
    # creates the ledger with `python -m sovereign_builder --state <this path> ...`. Absent, the view says so.
    env["SOVEREIGN_BUILDER_LEDGER"] = str(state / "builder" / "ledger.sqlite3")
    env["SOVEREIGN_BUILD_ID"] = build_id
    return env


def process_identity(pid: int) -> tuple[str, str] | None:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return None
    # Captured ps output can otherwise truncate a long script path or instance token.
    result = subprocess.run(["/bin/ps", "-ww", "-p", str(pid), "-o", "lstart=", "-o", "command="],
                            capture_output=True, text=True, check=False)
    fields = result.stdout.strip().split(maxsplit=5)
    if result.returncode or len(fields) != 6:
        return None
    return " ".join(fields[:5]), fields[5]


def read_process(state: Path) -> dict | None:
    record = read_json(state / "process.json")
    if record is None:
        return None
    required = {"pid", "started", "token", "build_id", "port", "project", "script"}
    # `secret` is absent only from a record written before ADR-0019, whose process must still be stoppable.
    if (not isinstance(record, dict) or set(record) - {"secret"} != required or
            not isinstance(record.get("secret", ""), str) or
            type(record["pid"]) is not int or record["pid"] <= 1 or
            type(record["port"]) is not int or not 1024 <= record["port"] <= 65535 or
            any(not isinstance(record[k], str) for k in required - {"pid", "port"}) or
            not re.fullmatch(r"[a-f0-9]{32}", record["token"])):
        raise LaunchError("Invalid process record; refusing to signal any process.")
    return record


def forget_process(state: Path):
    (state / "process.json").unlink(missing_ok=True)
    (state / HEADER_FILE).unlink(missing_ok=True)


def one_time_link(record: dict) -> str:
    url = access.link(record["secret"], record["port"])
    print(f"Open within {access.CODE_SECONDS} seconds (works once):\n  {url}")
    return url


def open_interface(state: Path):
    record = read_process(state)
    if not record or not is_managed(record) or "secret" not in record or not ready(record):
        raise LaunchError("No ready managed application to open. Use status, then start or restart.")
    webbrowser.open(one_time_link(record))


def is_managed(record: dict) -> bool:
    identity = process_identity(record["pid"])
    return bool(identity and identity[0] == record["started"] and
                f" _serve {record['token']} " in identity[1] and record["script"] in identity[1])


def ready(record: dict) -> bool:
    data = answer(record, "/api/health")
    return data.get("status") == "ok" and data.get("build_id") == record["build_id"]


def answer(record: dict, path: str) -> dict:
    # No proxy inherited for loopback probes, no redirects, no provider request.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        probe = urllib.request.Request(f"http://127.0.0.1:{record['port']}{path}",
                                       headers={"Authorization": "Bearer " + record.get("secret", "")})
        with opener.open(probe, timeout=0.5) as response:
            data = json.loads(response.read(4096))
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def python_path(args, state: Path) -> Path:
    python = Path(args.python).expanduser().absolute() if args.python else state / "runtime/bin/python"
    if not python.is_file() or not os.access(python, os.X_OK):
        raise LaunchError("Python runtime missing. Run setup first or select an existing runtime with --python.")
    return python


def build_id() -> str:
    # Includes local edits. Used for readiness identity, not a signed provenance/security claim.
    digest = hashlib.sha256()
    for path in sorted((PROJECT / "src").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            digest.update(str(path.relative_to(PROJECT)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def validate_database(state: Path):
    # Refuse a substituted DB, including sidecars, before disrupting a working process.
    for suffix in ("", "-wal", "-shm", "-journal"):
        database = state / ("NON-SENSITIVE-DEVELOPMENT.sqlite3" + suffix)
        if database.exists() or database.is_symlink():
            info = database.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise LaunchError("Development database and sidecars must be owner-only regular files without links.")


def prepare_start(args, state: Path) -> tuple:
    runtime, version = python_path(args, state), build_id()
    validate_database(state)
    env = child_environment(state, args.prompt_keys, args.allow_env_keys, version)
    omitted = [p for p in PROVIDERS if any(env.get(p.upper() + suffix) for suffix in ("_MODEL", "_MODELS"))
               and p.upper() + "_API_KEY" not in env]
    if omitted:
        print("Model preferences retained, but no key selected for: " + ", ".join(omitted) + ".")
        print("This launch cannot use those providers. Select all required providers together.")
    return runtime, version, env


def start(args, state: Path, prepared: tuple | None = None):
    previous = read_process(state)
    if previous and is_managed(previous):
        if previous["project"] != str(PROJECT) or previous["build_id"] != build_id():
            raise LaunchError("A different source build is running. Stop it before starting this build.")
        if not ready(previous):
            raise LaunchError("Managed process is running but not ready; use status, then stop or restart.")
        if os.environ.get("SOVEREIGN_LOCAL_ONLY", "").strip() not in ("", "0") and \
                answer(previous, "/api/health").get("local_only") is not True:
            raise LaunchError("Already running, and not confirmed to be in local-only mode. Use restart to start it that way.")
        print(f"Already running: http://127.0.0.1:{previous['port']}/  Open it with the open command.")
        return
    if previous and process_identity(previous["pid"]):
        raise LaunchError("Saved PID belongs to a different process; refusing to start or signal it.")
    runtime, version, env = prepared if prepared is not None else prepare_start(args, state)
    token, secret = secrets.token_hex(16), access.new_secret()   # `token` names the process in argv; it opens nothing
    validate_database(state)  # recheck after a graceful stop, before opening the database
    listener = socket.socket()
    try:
        # Reserve and pass the listening socket, avoiding a check-then-bind race.
        # Reuse this address after a clean shutdown's TCP TIME_WAIT, never a live listener.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", args.port))
        listener.listen(128)
    except OSError:
        listener.close()
        raise LaunchError("Local port is already occupied or unavailable; no process was stopped.") from None
    with listener:
        process = subprocess.Popen([str(runtime), "-I", str(SCRIPT), "_serve", token,
                                    "--fd", str(listener.fileno()), "--port", str(args.port)],
                                   cwd=state, env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True, pass_fds=(listener.fileno(),))
    with contextlib.suppress(BrokenPipeError):      # a child that already exited is reported below
        with process.stdin:
            process.stdin.write(secret.encode() + b"\n")
    identity = process_identity(process.pid)
    if identity is None:
        process.wait(timeout=2)
        raise LaunchError("Application exited during startup. Check installed runtime and model configuration.")
    record = {"pid": process.pid, "started": identity[0], "token": token, "build_id": version,
              "port": args.port, "project": str(PROJECT), "script": str(SCRIPT), "secret": secret}
    try:
        write_json(state / "process.json", record)
        fd = os.open(state / HEADER_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(f"Authorization: Bearer {secret}\n")
    except BaseException:
        # Do not leave an untracked child if state could not be saved (e.g. disk full).
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()  # This unreaped child cannot have had its PID reused.
            process.wait(timeout=5)
        raise
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and process.poll() is None:
        if ready(record):
            print(f"Running: http://127.0.0.1:{args.port}/")
            one_time_link(record)
            print("After a reload, or for another browser, use the open command.")
            print("Non-sensitive development only. Provider connections have not been verified by launch.")
            return
        time.sleep(0.1)
    # A child we created and have not reaped cannot have its PID reused.
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Do not silently force-kill. Preserve identity for a later explicit stop.
            raise LaunchError("Startup was not ready; shutdown is pending. Use stop to retry.") from None
    forget_process(state)
    raise LaunchError("Application failed readiness. Run setup to repair dependencies; no model call was made.")


def stop(state: Path):
    record = read_process(state)
    if record is None:
        print("Stopped (no managed process).")
        return
    if not is_managed(record):
        if process_identity(record["pid"]):
            raise LaunchError("Saved PID belongs to a different process; refusing to signal it.")
        forget_process(state)
        print("Stopped (removed stale process record).")
        return
    os.kill(record["pid"], signal.SIGTERM)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not is_managed(record):
            forget_process(state)
            print("Stopped. Development data was preserved.")
            return
        time.sleep(0.1)
    raise LaunchError("Graceful shutdown is still pending; no force-kill was sent. Retry stop later.")


def status(state: Path):
    record = read_process(state)
    if not record:
        print("Stopped (no managed process).")
        return
    if not is_managed(record):
        raise LaunchError("Managed process is absent or its identity changed; use stop to inspect/clear stale state.")
    if not ready(record):
        raise LaunchError("Managed process exists but failed readiness; no provider connectivity is implied.")
    print(f"Ready: http://127.0.0.1:{record['port']}/")
    print(f"Source: {record['project']}")
    print(f"Build: {record['build_id']}")
    print("Provider status is visible in the application; readiness does not make paid calls.")


def setup(args, state: Path):
    runtime = Path(args.python).expanduser().absolute() if args.python else Path(sys.executable)
    check = subprocess.run([str(runtime), "-I", "-c", "import sys;raise SystemExit(sys.version_info[:2] != (3,12))"],
                           env=base_environment(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode:
        raise LaunchError("The checked runtime lock requires Python 3.12. Select it with --python.")
    record = read_process(state)
    if record and is_managed(record):
        raise LaunchError("Stop the managed application before changing its runtime.")
    target = state / "runtime"
    if target.is_symlink():
        raise LaunchError("Runtime directory must not be a symlink.")
    commands = ([str(runtime), "-I", "-m", "venv", str(target)],
                [str(target / "bin/python"), "-I", "-m", "pip", "--isolated", "install",
                 "--require-hashes", "--only-binary=:all:", "--disable-pip-version-check",
                 "-r", str(PROJECT / "requirements-runtime.lock")])
    for command in commands:
        result = subprocess.run(command, env=base_environment(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise LaunchError("Runtime setup failed; verify Python 3.12, registry access and supported wheel platform, then retry.")
    print("Runtime installed from the hash-pinned lock. Start does not install dependencies.")
    # Optional (ADR-0022): the local model that lets recall find related ideas. Its absence never blocks the application.
    if os.environ.get("SOVEREIGN_RECALL_MODEL") == "":
        print("The local recall model is turned off; earlier conversations are found by their words only.")
        return
    optional = ([str(target / "bin/python"), "-I", "-m", "pip", "--isolated", "install", "--require-hashes",
                 "--only-binary=:all:", "--disable-pip-version-check", "-r", str(PROJECT / "requirements-recall.lock")],
                [str(target / "bin/python"), "-I", str(PROJECT / "scripts/recall_model.py")])
    for command in optional:
        if subprocess.run(command, env=base_environment(), stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode:
            print("The local recall model was not installed; earlier conversations are found by their words only.")
            return
    print("Local recall model installed.")


def serve(args):
    os.umask(0o077)
    secret = sys.stdin.readline().strip()           # from the launcher's pipe: never argv or the environment
    if len(secret) < 32:
        raise LaunchError("Invalid internal launch invocation.")
    import uvicorn
    from sovereign.app import create_app
    server = uvicorn.Server(uvicorn.Config(create_app(secret=secret), host="127.0.0.1", port=args.port,
                                           access_log=False, log_level="critical"))
    with socket.socket(fileno=args.fd) as listener:
        server.run(sockets=[listener])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "configure", "start", "status", "stop", "restart", "open", "_serve"))
    parser.add_argument("token", nargs="?", help=argparse.SUPPRESS)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--python", help="Python 3.12 executable for setup, or an explicitly prepared runtime for start")
    parser.add_argument("--model", action="append", default=[], metavar="PROVIDER=MODEL_ID")
    parser.add_argument("--prompt-keys", default="", metavar="PROVIDERS", help="Read selected API keys privately for this process only")
    parser.add_argument("--allow-env-keys", default="", metavar="PROVIDERS", help="Explicitly pass only selected provider API keys from this invocation's environment")
    parser.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)
    parser.add_argument("--fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        if args.command == "_serve":
            if not args.token or not re.fullmatch(r"[a-f0-9]{32}", args.token) or args.fd is None:
                raise LaunchError("Invalid internal launch invocation.")
            serve(args)
            return 0
        if args.port != PORT:
            raise LaunchError("The supported application URL uses port 8765.")
        if args.token or args.fd is not None:
            raise LaunchError("Internal launch arguments are not valid for lifecycle commands.")
        state = private_directory(args.state_dir)
        with locked(state):
            if args.command == "setup":
                setup(args, state)
            elif args.command == "configure":
                models = config(state)
                for item in args.model:
                    provider, separator, value = item.partition("=")
                    if provider not in PROVIDERS or not separator or not MODEL_VALUE.fullmatch(value):
                        raise LaunchError("Use --model PROVIDER=MODEL_ID with a supported provider and valid model ID.")
                    models[provider.upper() + "_MODEL"] = value
                write_json(state / "models.json", models)
                print("Non-secret model configuration saved. API keys are never saved here.")
            elif args.command == "status":
                status(state)
            elif args.command == "open":
                open_interface(state)
            elif args.command == "stop":
                stop(state)
            else:
                prepared = None
                if args.command == "restart":
                    # Cancellation or invalid input must leave the current instance running.
                    # Credentials stay in this process and are never written to lifecycle state.
                    prepared = prepare_start(args, state)
                    stop(state)
                start(args, state, prepared)
        return 0
    except LaunchError as exc:
        print(f"Sovereign: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Sovereign: cancelled. Use status to inspect any managed process.", file=sys.stderr)
        return 130
    except (OSError, ValueError, subprocess.SubprocessError):
        # No raw exception/traceback: paths and environment values may be untrusted or confidential.
        print("Sovereign: local lifecycle operation failed; check permissions and runtime setup. No values were printed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
