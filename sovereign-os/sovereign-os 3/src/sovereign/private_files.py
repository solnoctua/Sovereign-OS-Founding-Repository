"""Where the vault lives and who may read it (ADR-0019, PROPOSED). Checked before the vault is opened.

The default folder is owner-only and outside every Git worktree; SOVEREIGN_DB_PATH names another vault file.
A vault from before this rule (`./data/sovereign.db`) is never moved, changed or deleted here: the person chooses to
copy it or to start fresh. Messages name paths and commands, never anything a vault holds.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
import shlex
import sqlite3
import stat
import sys
import tempfile

SIDECARS = ("", "-wal", "-shm", "-journal")
RUN_FILE = "server.json"
HEADER_FILE = "authorization.header"    # for `encrypted_backup.sh --header-file`; the same secret, the same protection


class Refused(Exception):
    """A message that is safe to print: paths and commands only."""


def default_folder() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Sovereign.noindex"
    data = os.getenv("XDG_DATA_HOME", "")
    return (Path(data) if data.startswith("/") else Path.home() / ".local/share") / "sovereign"


def _outside_git(folder: Path) -> None:
    resolved = folder.resolve()
    if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
        raise Refused(f"The private folder must be outside every Git worktree, where a commit could publish it: {folder}\n"
                      "Name another place with SOVEREIGN_DB_PATH (the vault file) and SOVEREIGN_STATE_DIR (a folder).")


def private_folder(folder: Path) -> Path:
    """Create the folder 0700, or refuse one that is a link, someone else's, or open to others."""
    if folder.is_symlink():
        raise Refused(f"The vault folder must not be a symbolic link: {folder}")
    if not os.path.lexists(folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise Refused(f"The vault folder must belong to you: {folder}")
    if info.st_mode & 0o077:
        raise Refused(f"Other accounts can open the vault folder. Close it, then start again:\n  chmod 700 {shlex.quote(str(folder))}")
    return folder


def _private_file(path: Path) -> bool:
    """False when absent. Refuses a link, someone else's file, or one open to others."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Refused(f"The vault and its side files must be regular files, not links: {path}")
    if info.st_uid != os.getuid():
        raise Refused(f"The vault and its side files must belong to you: {path}")
    if info.st_mode & 0o077:
        raise Refused(f"Other accounts can read a vault file. Close it, then start again:\n  chmod 600 {shlex.quote(str(path))}")
    return True


def _earlier_vault() -> Path | None:
    """The old default was relative to the current folder; also look in the clone this code runs from."""
    for base in dict.fromkeys((Path.cwd(), Path(__file__).resolve().parents[2])):
        path = base / "data" / "sovereign.db"
        if os.path.lexists(path):
            return path
    return None


def prepare_vault(copy_existing: bool = False, start_fresh: bool = False, serve: bool = False) -> Path:
    """The vault file to open: present, 0600, in an owner-only folder. Raises Refused before anything is opened.
    With `serve`, this process also becomes the one server of the vault's and the state folder."""
    configured = os.getenv("SOVEREIGN_DB_PATH")
    vault = Path(configured).expanduser().absolute() if configured else default_folder() / "sovereign.db"
    _outside_git(vault.parent)
    earlier = None if configured or os.path.lexists(vault) else _earlier_vault()
    if copy_existing and earlier is None:
        raise Refused("There is nothing to copy: the vault already exists, or no earlier data/sovereign.db was found. "
                      "Nothing was changed.")
    if earlier is not None and not copy_existing and not start_fresh:
        raise Refused(
            f"An earlier vault exists: {earlier}\n"
            f"The vault now lives in a private folder: {vault}\n"
            "Nothing has been opened or changed. Choose one:\n"
            "  python -m sovereign --copy-existing   copy it across (the original stays where it is)\n"
            "  python -m sovereign --start-fresh     begin with an empty vault")
    private_folder(vault.parent)
    if serve:
        for folder in {vault.parent.resolve(), state_folder().resolve()}:
            _hold(folder)
        if not configured:
            _remove_unfinished_copies(vault.parent)         # only under the lock: another start may still be copying
    for suffix in SIDECARS:
        _private_file(vault.with_name(vault.name + suffix))
    if copy_existing:
        _copy(earlier, vault)
    # Created 0600 here; SQLite gives its side files the vault file's own permissions.
    with contextlib.suppress(FileExistsError):
        os.close(os.open(vault, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    return vault


def _remove_unfinished_copies(folder: Path) -> None:
    """What `_copy` leaves if it is killed: a partial copy, or a second name of a finished one. The original has it all."""
    for left in folder.glob(".copying-*"):
        if stat.S_ISREG(left.lstat().st_mode):
            left.unlink()


def _copy(source: Path, vault: Path) -> None:
    """One consistent snapshot through SQLite's backup API. The original is opened read-only, and the copy takes its
    final name only when complete, never replacing a file."""
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise Refused(f"The earlier vault is not a regular file that belongs to you; it was not copied: {source}")
    fd, name = tempfile.mkstemp(dir=vault.parent, prefix=".copying-")       # mkstemp creates it 0600
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(f"{source.absolute().as_uri()}?mode=ro", uri=True, timeout=5,
                                                isolation_level=None)) as old, \
             contextlib.closing(sqlite3.connect(name)) as new:
            # Hold the snapshot first: `backup` alone waits for ever on a vault another process has locked.
            old.execute("BEGIN")
            old.execute("SELECT count(*) FROM sqlite_master").fetchone()
            old.backup(new)
            if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError
        os.link(name, vault)
    except (sqlite3.Error, OSError):
        raise Refused("The earlier vault could not be copied as one consistent snapshot. Stop any Sovereign that is "
                      "still using it and try again. The original was not changed and no new vault was made.") from None
    finally:
        for suffix in SIDECARS:
            Path(name + suffix).unlink(missing_ok=True)


# --- How `python -m sovereign open` finds the running server ---------------------------------------------------------
def state_folder() -> Path:
    """SOVEREIGN_STATE_DIR, or the default vault folder even when SOVEREIGN_DB_PATH names a vault elsewhere, so a
    second terminal finds the running server without repeating that setting."""
    configured = os.getenv("SOVEREIGN_STATE_DIR")
    folder = Path(configured).expanduser().absolute() if configured else default_folder()
    _outside_git(folder)
    return private_folder(folder)


def write_private(path: Path, text: str) -> None:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".writing-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _hold(folder: Path) -> None:
    """One server per folder, so `open` always means that one. The open descriptor is the lock: it is kept on purpose
    and ends with the process, however that ends."""
    held = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(held)
        raise Refused("Sovereign is already running. Open it with: python -m sovereign open") from None


def write_run(port: int, secret: str) -> None:
    folder = state_folder()
    write_private(folder / RUN_FILE, json.dumps({"pid": os.getpid(), "port": port, "secret": secret}))
    write_private(folder / HEADER_FILE, f"Authorization: Bearer {secret}\n")


def read_run() -> dict | None:
    """The running server's port and secret, or None when none is running."""
    path = state_folder() / RUN_FILE
    if not _private_file(path):
        return None
    try:
        record = json.loads(path.read_text("utf-8"))
        pid, port, secret = record["pid"], record["port"], record["secret"]
        if type(pid) is not int or pid <= 1 or type(port) is not int or not isinstance(secret, str):
            return None
        os.kill(pid, 0)                 # signal 0 only asks whether the process exists
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return record


def clear_run() -> None:
    record = read_run()
    if record and record["pid"] == os.getpid():     # never a newer server's
        for name in (RUN_FILE, HEADER_FILE):
            (state_folder() / name).unlink(missing_ok=True)
