"""Local-only operation (ADR-0028, PROPOSED): with SOVEREIGN_LOCAL_ONLY set, nothing leaves this computer.

Three layers, so that one mistake elsewhere is not enough to reach a cloud provider:

1. `providers.py` refuses every route outside ROUTES before a profile, a catalog or a request exists for it.
2. `activate` removes the cloud credentials from this process and turns the subscription routes off.
3. An interpreter audit hook refuses any connection to an address that is not loopback, any lookup of another host,
   and any child program that is not part of the operating system or Sovereign's own file reader. Python offers no way to remove it, so the mode
   lasts until the process ends. It is a backstop, not a sandbox: it cannot see inside a child program, and system
   programs that use the network (a shell, curl) would be let through. Nothing in the application starts one.

What this does not cover: the model runtime (Ollama) is a separate program. `providers.py` asks it for a local copy of
the model only and refuses it while its own cloud features are on; `scripts/local_model.py canary` observes it.
"""
from __future__ import annotations

import ipaddress
import os
import shutil
import sys

FLAG = "SOVEREIGN_LOCAL_ONLY"
ROUTES = frozenset({"ollama"})
REFUSED = "Local-only mode is on: cloud providers are turned off. Restart without SOVEREIGN_LOCAL_ONLY to use them."
_OFF = frozenset({"", "0"})     # any other value turns the mode on: a typing mistake must not leave it off
_SYSTEM = ("/bin/", "/sbin/", "/usr/bin/", "/usr/sbin/", "/System/")
_LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"})
_SENDS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
_CHILDREN = frozenset({"subprocess.Popen", "os.posix_spawn", "os.exec"})
_READER_TASKS = frozenset({"read", "pages", "picture"})
_active = False


class NetworkRefused(PermissionError):
    """Raised instead of leaving this computer. Names no address: a host name can be personal."""
    def __init__(self):
        super().__init__("Local-only mode refused a connection that leaves this computer.")


def active() -> bool:
    """Whether the mode is on. Once activated, changing the environment does not turn it off."""
    return _active or os.getenv(FLAG, "").strip() not in _OFF


def _loopback(host) -> bool:
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if host is None or host in ("", "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _system_program(program) -> bool:
    program = os.fsdecode(program) if isinstance(program, (str, bytes, os.PathLike)) else ""
    found = program if os.path.isabs(program) else shutil.which(program) or ""
    # The path as named, not where a link leads: only the system can put a link in these folders, and Linux
    # distributions link their basic tools elsewhere.
    return os.path.normpath(found).startswith(_SYSTEM)


def _file_reader(event: str, args: tuple) -> bool:
    """The one child of Sovereign's own: the process that turns an attached file into text (ADR-0025). It is matched by its
    whole command, runs in Python's isolated mode and only reads what it is given."""
    if event != "subprocess.Popen" or not isinstance(args[1], (list, tuple)) or len(args[1]) != 4:
        return False
    return (list(args[1][:3]) == [sys.executable, "-I", os.path.join(os.path.dirname(__file__), "attachments.py")]
            and args[1][3] in _READER_TASKS and args[0] == sys.executable)


def guard(event: str, args: tuple) -> None:
    if event in _SENDS:
        address = args[1]
        # A connected socket sends with no address; its connection was already checked. Text is a local Unix socket.
        if isinstance(address, tuple) and not _loopback(address[0] or "0.0.0.0"):
            raise NetworkRefused()
    elif event in _LOOKUPS:
        host = args[0][0] if isinstance(args[0], tuple) else args[0]     # getnameinfo passes a whole address
        if not _loopback(host):
            raise NetworkRefused()
    elif event == "os.system":
        raise NetworkRefused()
    elif event in _CHILDREN:
        if not _system_program(args[0]) and not _file_reader(event, args):
            raise NetworkRefused()


def activate(credentials: dict[str, str], others: tuple[str, ...] = ()) -> None:
    """Turn the mode on for the rest of this process. `credentials`: provider id -> its environment variable;
    `others`: further credential variables a vendor's runtime would read."""
    global _active
    if _active:
        return
    if "uvloop" in sys.modules:     # it opens sockets outside Python, where the hook cannot see them
        raise RuntimeError("Local-only mode cannot run with uvloop. Start with python -m sovereign, or uninstall uvloop.")
    for name in others:
        os.environ.pop(name, None)
    for provider, name in credentials.items():
        if provider in ROUTES:
            os.environ[name] = "1"
        else:
            os.environ.pop(name, None)
    _active = True
    sys.addaudithook(guard)


def describe() -> dict:
    return {"enabled": active(), "network_guard": _active}
