"""Read-only Threshold 3 readiness check for this machine (ADR-0021, PROPOSED).

    python -m sovereign.gate [--vault PATH] [--backup PATH] [--json]

It reports which Threshold 3 requirements (docs/SECURITY-GATE.md, THRESHOLD3-READINESS.md section 1) hold here. It
changes no file or setting, never opens the vault, and never prints a key value or stored content. Anything it cannot
establish is UNKNOWN, never PASS. It does not open the gate. Standard library only: importing `sovereign.app` would
open a vault and `sovereign.chatgpt` needs httpx, so neither is imported here.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import time

PASS, FAIL, UNKNOWN, MANUAL = "PASS", "FAIL", "UNKNOWN", "MANUAL"
NOTICE = ("This command does not open the Security Gate. Only the owner's explicit approval after independent "
          "review does.")
TIMEOUT = 15
MAX_CONFIG_BYTES = 1024 * 1024
BACKUP_DAYS = 35                                    # the readiness plan asks for one backup per month
STARTUP_FILES = (".zshrc", ".zprofile", ".zshenv", ".zlogin", ".bash_profile", ".bashrc", ".profile")
KEY_NAME = (r"(?:[A-Z][A-Z0-9_]*_API_KEY|ANTHROPIC_AUTH_TOKEN|CLAUDE_CODE_OAUTH_TOKEN|OPENAI_ACCESS_TOKEN)")
# An assignment with a value, commented out or not (a commented key is still a key in a file).
KEY_LINE = re.compile(r"(?:(?<![A-Za-z0-9_$])(" + KEY_NAME + r")[ \t]*=[ \t]*|\b(?:setenv|set[ \t]+-\w+)[ \t]+("
                      + KEY_NAME + r")[ \t]+)(?!\"\"|''|[;#\s]|$)", re.MULTILINE)
SYNC_PREFIXES = ("dropbox", "onedrive", "google drive", "googledrive", "my drive", "icloud", "synologydrive",
                 "box sync")


@dataclass(frozen=True)
class Result:
    id: str
    title: str
    status: str
    summary: str
    fix: str | None = None


class Unsure(Exception):
    """A probe that could not establish its answer. The message is fixed text that is safe to show."""

    def __init__(self, summary: str, fix: str | None = None):
        super().__init__(summary)
        self.summary, self.fix = summary, fix


def run(argv: list[str], home: str) -> tuple[int, str, str]:
    """The only place that starts a program: absolute path, no shell, no input, a time limit, minimal environment."""
    done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT, cwd="/",
                          env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": home, "LC_ALL": "C", "LANG": "C"})
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def fetch_status(port: int) -> int:
    """The status of an unauthenticated read. The body is never read."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)   # never uses a proxy
    try:
        connection.request("GET", "/api/memories")
        return connection.getresponse().status
    finally:
        connection.close()


def default_vault(home: Path, system: str, environ) -> Path:
    """Where Sovereign keeps its vault when nothing else is set.

    Equal to `private_files.default_folder()`; repeated because this module imports nothing of the application
    (tests/test_gate.py keeps the two equal). `.noindex` keeps Spotlight out of the folder."""
    if system == "darwin":
        return home / "Library/Application Support/Sovereign.noindex/sovereign.db"
    data = environ.get("XDG_DATA_HOME", "")
    return (Path(data) if data.startswith("/") else home / ".local/share") / "sovereign/sovereign.db"


def lstat(path: Path) -> os.stat_result | None:
    """None only when nothing is there. A refusal is an error, so it can never read as absence."""
    try:
        return os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None


def in_git(path: Path) -> bool:
    return any(lstat(parent / ".git") is not None for parent in (path, *path.parents))


def under(path: Path, base: Path) -> bool:
    """Whether path is base or inside it, ignoring case as the usual macOS volume does."""
    parts, prefix = ([p.casefold() for p in item.parts] for item in (path, base))
    return parts[:len(prefix)] == prefix


class Gate:
    def __init__(self, vault: str | None = None, backup: str | None = None, *, runner=run, fetch=fetch_status,
                 system: str = sys.platform, home: Path | None = None, environ=None, project: Path | None = None,
                 cwd: Path | None = None, port: int = 8765, uid: int | None = None):
        self.runner, self.fetch, self.system, self.port = runner, fetch, system, port
        self.environ = os.environ if environ is None else environ
        self.home = Path(home or Path.home()).absolute()
        self.cwd = Path(cwd or Path.cwd())
        self.project = Path(project or Path(__file__).resolve().parents[2])
        self.uid = os.getuid() if uid is None else uid
        chosen = Path(vault).expanduser() if vault else Path(self.environ["SOVEREIGN_DB_PATH"]) if self.environ.get(
            "SOVEREIGN_DB_PATH") else default_vault(self.home, system, self.environ)
        self.vault = self.cwd / chosen
        self.folder = self.vault.parent
        self.backup = self.cwd / Path(backup).expanduser() if backup else None
        self.state = self.cwd / Path(self.environ.get("SOVEREIGN_STATE_DIR")
                                     or self.home / ".config/sovereign").expanduser()

    # Helpers

    def mac(self, *argv: str) -> tuple[int, str, str]:
        if self.system != "darwin":
            raise Unsure("This can only be checked on macOS.")
        try:
            return self.runner(list(argv), str(self.home))
        except Exception:
            raise Unsure(f"{Path(argv[0]).name} did not run or did not finish in time.") from None

    def show(self, path: Path) -> str:
        text = "~/" + str(path.relative_to(self.home)) if path != self.home and path.is_relative_to(self.home) \
            else str(path)
        return "".join(c if c.isprintable() else "?" for c in text)

    def quote(self, path: Path) -> str:
        """A path for a command to paste into a shell."""
        if not str(path).isprintable():
            return "'<that path>'"
        if path != self.home and path.is_relative_to(self.home):
            return '"$HOME"/' + shlex.quote(str(path.relative_to(self.home)))
        return shlex.quote(str(path))

    def private(self, path: Path, info: os.stat_result, directory: bool = False) -> str | None:
        """What is wrong with the type, owner or permission bits of one item, or None."""
        if stat.S_ISLNK(info.st_mode):
            return "is a symlink"
        if not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode):
            return "is not a folder" if directory else "is not a regular file"
        if info.st_uid != self.uid:
            return "belongs to another user"
        if info.st_mode & (0o077 if directory else 0o177):
            return f"has permissions {stat.S_IMODE(info.st_mode):04o}"
        return None

    def synced(self, path: Path) -> bool:
        for item in {path, path.resolve()}:
            for home in {self.home, self.home.resolve()}:
                if under(item, home / "Library/Mobile Documents") or under(item, home / "Library/CloudStorage"):
                    return True
            parts = item.parts[len(self.home.parts):] if under(item, self.home) else item.parts
            if any(part.casefold().startswith(SYNC_PREFIXES) or part.casefold() == "box" for part in parts):
                return True
        return False

    # Checks. Each returns (status, summary[, fix]); an Unsure or any other exception becomes UNKNOWN.

    def filevault(self):
        code, out, _ = self.mac("/usr/bin/fdesetup", "status")
        text, settings = out.strip(), "System Settings > Privacy & Security > FileVault > Turn On"
        if code == 0 and text == "FileVault is On.":
            if under(self.folder.resolve(), Path("/Volumes")):
                raise Unsure("FileVault is on, but the vault is on another volume, which FileVault does not cover.",
                             "Move the vault to the internal disk.")
            return PASS, "FileVault is on and the disk is fully encrypted."
        if "FileVault is Off" in text or "Decryption in progress" in text:
            return FAIL, "FileVault is off or being turned off, so the disk is not protected.", settings
        if "Encryption in progress" in text:
            return FAIL, "FileVault is still encrypting the disk; run this again when it has finished."
        raise Unsure("fdesetup gave an answer this check does not recognise.", "/usr/bin/fdesetup status")

    def vault_files(self):
        folder, file = lstat(self.folder), lstat(self.vault)
        if folder is None or file is None:
            raise Unsure("No vault was found at the expected place, so its protection could not be checked.",
                         "Start Sovereign once, or name the vault with --vault PATH")
        problems, chmod = [], False
        wrong = self.private(self.folder, folder, directory=True)
        if wrong:
            problems.append(f"the folder {wrong}")
            chmod |= "permissions" in wrong
        # The vault, its -wal, -shm and -journal files, and any copy beside it that kept the name.
        for entry in sorted(p for p in self.folder.iterdir() if p.name.startswith(self.vault.name)):
            info = lstat(entry)
            wrong = info and self.private(entry, info)
            if wrong:
                problems.append(f"{self.show(Path(entry.name))} {wrong}")
                chmod |= "permissions" in wrong
        if in_git(self.folder.resolve()):
            problems.append("the folder is inside a Git worktree")
        if not problems:
            return PASS, (f"The vault in {self.show(self.folder)} and its side files are readable only by you, "
                          "by permission bits (extra access lists are not checked).")
        fix = (f"chmod 700 {self.quote(self.folder)} && chmod 600 {self.quote(self.vault)}*" if chmod else
               "Stop Sovereign, then move the vault to a private folder of your own outside any Git clone.")
        return FAIL, f"The vault in {self.show(self.folder)} is not private: {'; '.join(problems)}.", fix

    def old_vault(self):
        places = {(base / "data/sovereign.db").resolve() for base in (self.project, self.cwd)}
        if any(lstat(place) is not None for place in places):
            return FAIL, ("An old vault, data/sovereign.db, is still in the project folder; it may hold earlier data."
                          ), "Look at it yourself, then delete it or move it into the vault folder."
        return PASS, "There is no old data/sovereign.db in the project folder or the current folder."

    def sync(self):
        folders = [self.folder] + ([self.state] if lstat(self.state) is not None else [])
        move = "Stop Sovereign, then move the folder out of the synchronised location."
        for folder in folders:
            if self.synced(folder):
                return FAIL, f"{self.show(folder)} is inside a synchronised folder, so copies leave this Mac.", move
        if self.system != "darwin":
            raise Unsure("Synchronisation can only be checked on macOS.")
        for folder in folders:
            for name in ("Desktop", "Documents"):
                if not any(under(item, home / name) for item in (folder, folder.resolve())
                           for home in (self.home, self.home.resolve())):
                    continue
                code, out, _ = self.mac("/usr/bin/defaults", "read", "com.apple.finder", f"FXICloudDrive{name}")
                if code == 0 and out.strip() == "1":
                    return FAIL, f"{self.show(folder)} is in {name}, which iCloud Drive synchronises.", move
                if code != 0 or out.strip() != "0":
                    raise Unsure(f"{self.show(folder)} is in {name}, and it is not clear whether iCloud Drive "
                                 "synchronises that.", move)
        return PASS, "The vault and sign-in folders are not in a location used by a known synchronisation service."

    def time_machine(self):
        if self.system == "darwin" and lstat(self.folder) is None:
            raise Unsure("The vault folder does not exist yet.")
        fix = f"tmutil addexclusion {self.quote(self.folder)}"
        code, out, _ = self.mac("/usr/bin/tmutil", "isexcluded", str(self.folder))
        found = re.fullmatch(r"\[(Excluded|Included)\]\s+/[^\n]*", out.strip())
        if code != 0 or not found:
            raise Unsure("tmutil gave an answer about the vault folder that this check does not recognise.", fix)
        if found[1] == "Excluded":
            return PASS, "Time Machine is told to skip the vault folder."
        code, out, err = self.mac("/usr/bin/tmutil", "destinationinfo")
        if (out.strip() or err.strip()) == "tmutil: No destinations configured.":
            return PASS, ("Time Machine has no backup disk now; the vault folder is not excluded, so a future one "
                          "would copy it."), fix
        if code == 0 and re.search(r"^Name\s*:", out, re.M) and re.search(r"^ID\s*:", out, re.M):
            return FAIL, "Time Machine copies the vault folder to a backup disk, out of reach of Forget.", fix
        raise Unsure("tmutil gave an answer about backup disks that this check does not recognise.", fix)

    def spotlight(self):
        fix = ("Stop Sovereign, move the vault into a folder whose name ends in .noindex, and set SOVEREIGN_DB_PATH "
               "to it.")
        if self.system == "darwin" and lstat(self.vault) is None:
            raise Unsure("There is no vault yet, so its indexing could not be checked.")
        folder = self.folder.resolve()
        code, out, _ = self.mac("/usr/bin/mdfind", "-onlyin", str(folder), "-name", self.vault.name)
        lines = out.split("\n")[:-1] if out.endswith("\n") else out.split("\n") if out else []
        if code != 0 or any(not line.startswith("/") for line in lines):
            raise Unsure("mdfind gave an answer this check does not recognise.", fix)
        if lines:
            return FAIL, "Spotlight has the vault in its index, at least by name.", fix
        if any(part.casefold().endswith(".noindex") for part in folder.parts):
            return PASS, "The vault is in a .noindex folder and Spotlight does not find it."
        # Only a volume has an indexing state. Home folders are on the Data volume.
        volume = "/".join(folder.parts[:3])[1:] if under(folder, Path("/Volumes")) else "/System/Volumes/Data"
        code, out, _ = self.mac("/usr/bin/mdutil", "-s", volume)
        state = [line.strip() for line in out.strip().splitlines()]
        if code == 0 and len(state) == 2 and state[0] == volume + ":":
            if re.match(r"Indexing (and searching )?disabled\b", state[1]):
                return PASS, "Spotlight indexing is off for the vault's volume and Spotlight does not find the vault."
            if state[1] == "Indexing enabled.":
                raise Unsure("Spotlight does not find the vault now, but nothing this check can see keeps it out. A "
                             "Spotlight privacy entry or a .metadata_never_index file in the folder cannot be "
                             "confirmed.", fix)
        raise Unsure("mdutil gave an answer this check does not recognise.", fix)

    def swap(self):
        code, out, _ = self.mac("/usr/sbin/sysctl", "vm.swapusage")
        size = r"[\d.,]+[KMGT]"
        found = re.fullmatch(rf"vm\.swapusage: total = {size}\s+used = {size}\s+free = {size}(\s+\(encrypted\))?",
                             out.strip())
        if code != 0 or not found:
            raise Unsure("sysctl gave an answer about swap that this check does not recognise.")
        if found[1]:
            return PASS, "Memory that macOS writes to disk (swap) is encrypted."
        return FAIL, "macOS does not report its swap as encrypted; turn on FileVault and restart."

    def key_environment(self):
        names = sorted(name for name, value in self.environ.items() if value and re.fullmatch(KEY_NAME, name))
        if names:
            return FAIL, f"This terminal's environment holds provider keys: {', '.join(names)}.", \
                f"unset {' '.join(names)}"
        return PASS, "This terminal's environment holds no known provider key (a running server is not checked)."

    def key_files(self):
        files = [self.home / name for name in STARTUP_FILES]
        for base in dict.fromkeys((self.project, *(p for p in self.project.parents if lstat(p / ".git")))):
            files += sorted(p for p in base.iterdir() if p.name.startswith(".env")
                            and not p.name.endswith((".example", ".sample", ".template")))
        found, unread = [], []
        for path in files:
            try:
                if lstat(path) is None:
                    continue
                if not path.is_file() or path.stat().st_size > MAX_CONFIG_BYTES:
                    raise OSError
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                unread.append(self.show(Path(path.name)))
                continue
            names = sorted({a or b for a, b in KEY_LINE.findall(text)})
            if names:
                found.append(f"{self.show(Path(path.name))} ({', '.join(names)})")
        if found:
            return FAIL, f"Provider keys are written in plain text in {'; '.join(found)}.", \
                "Delete those lines, then replace the keys at the provider."
        if unread:
            raise Unsure(f"Could not read {', '.join(unread)}.")
        return PASS, "Your shell startup files and the project's .env files assign no known provider key."

    def chatgpt(self):
        folder = lstat(self.state)
        if folder is None:
            return PASS, "No ChatGPT sign-in is saved on this machine."
        names = [] if stat.S_ISLNK(folder.st_mode) or not stat.S_ISDIR(folder.st_mode) else [
            p for p in self.state.iterdir() if p.name.lstrip(".").startswith("chatgpt-signin")]
        problems = [self.private(self.state, folder, directory=True)] + [
            self.private(p, info) for p in names if (info := lstat(p))]
        if in_git(self.state.resolve()):
            problems.append("is inside a Git worktree")
        problems = list(dict.fromkeys(p for p in problems if p))
        if problems:
            return FAIL, f"The ChatGPT sign-in folder or a file in it {'; '.join(problems)}.", \
                (f"chmod 700 {self.quote(self.state)}; chmod 600 {self.quote(self.state)}/chatgpt-signin*"
                 if any("permissions" in p for p in problems) else
                 "Sign out, set SOVEREIGN_STATE_DIR to a private folder outside any Git clone, and sign in again.")
        if not names:
            return PASS, "No ChatGPT sign-in is saved on this machine."
        return PASS, "The ChatGPT sign-in is readable only by you (it is a file, not a Keychain item)."

    def exports(self):
        folder = self.home / "Downloads"
        if lstat(folder) is None:
            return PASS, "There is no Downloads folder."
        count = sum(bool(re.fullmatch(r"sovereign-(export|conversation).*\.json", p.name, re.I | re.S))
                    for p in folder.iterdir())
        if count:
            return FAIL, f"Downloads holds {count} unencrypted Sovereign export{'s' * (count > 1)}.", \
                'rm -i "$HOME"/Downloads/sovereign-export*.json "$HOME"/Downloads/sovereign-conversation*.json'
        return PASS, "Downloads holds no unencrypted Sovereign export under its usual name."

    def api_token(self):
        try:
            status = self.fetch(self.port)
        except ConnectionRefusedError:
            raise Unsure(f"No server is running on port {self.port}, so the token could not be tested.",
                         "Start Sovereign, then run this again.") from None
        if status == 401:
            return PASS, "The running server refuses to list memories without a token (only that route was tried)."
        if status == 200:
            return FAIL, "The running server gives out memories to any program on this machine, without a token.", \
                "Update Sovereign to a version with the session token, then restart it."
        raise Unsure(f"The server answered {int(status)}, which says nothing about the token.")

    def encrypted_backup(self):
        if self.backup is None:
            raise Unsure("No backup was checked, because no path was given.",
                         "python -m sovereign.gate --backup /Volumes/YOUR_DISK")
        info = lstat(self.backup)
        images = [(p.stat().st_mtime, p) for p in self.backup.iterdir()
                  if p.suffix == ".sparseimage" and p.is_file()] if self.backup.is_dir() else \
            [(info.st_mtime, self.backup)] if info and stat.S_ISREG(info.st_mode) else []
        make = "bash scripts/encrypted_backup.sh backup --image /Volumes/YOUR_DISK/NAME.sparseimage " \
               "--url http://127.0.0.1:8765"
        if not images:
            return FAIL, "There is no encrypted backup at the path you gave.", make
        made, latest = max(images)
        if self.synced(latest):
            return FAIL, "The latest backup is in a synchronised folder.", "Move it to an offline disk."
        code, out, err = self.mac("/usr/bin/hdiutil", "isencrypted", str(latest))
        found = re.findall(r"^encrypted: (YES|NO)\s*$", out + "\n" + err, re.M)
        if code != 0 or len(found) != 1:
            raise Unsure("hdiutil gave an answer about the backup that this check does not recognise.")
        if found[0] == "NO":
            return FAIL, "The latest backup is not encrypted.", make
        days = (time.time() - made) / 86400
        if days < -1:
            raise Unsure("The latest backup is dated in the future, so its age is not known.")
        age = f"{max(0, int(days))} day{'s' * (int(days) != 1)} old"
        if days > BACKUP_DAYS:
            return FAIL, f"The latest encrypted backup is {age}; the plan is one a month.", make
        return PASS, f"The latest encrypted backup is {age} (this does not prove that it restores)."

    CHECKS = (("filevault", "FileVault", filevault), ("vault-files", "Vault files", vault_files),
              ("old-vault", "Old vault", old_vault), ("sync", "No sync", sync),
              ("time-machine", "Time Machine", time_machine), ("spotlight", "Spotlight", spotlight),
              ("swap", "Encrypted swap", swap), ("key-environment", "Keys in environment", key_environment),
              ("key-files", "Keys in files", key_files), ("chatgpt-sign-in", "ChatGPT sign-in", chatgpt),
              ("exports", "Stray exports", exports), ("api-token", "API token", api_token),
              ("backup", "Encrypted backup", encrypted_backup))
    BY_HAND = (
        ("code-review", "Code requirements", "Confirm that sensitivity inheritance (D15) and the token on every API "
         "route are in this version and were independently reviewed."),
        ("keychain", "Keys in Keychain", "Confirm that every provider key you use is kept only in the Keychain."),
        ("recovery-key", "FileVault recovery key", "Confirm that your FileVault recovery key is stored safely away "
         "from this Mac."),
        ("restore-drill", "Restore drill", "Restore the encrypted backup in a fresh macOS account and record the "
         "result."),
        ("provider-settings", "Provider accounts", "Check the retention and training settings in each provider "
         "account you use."),
        ("residual-risks", "Residual risks", "Accept the residual risks in THRESHOLD3-READINESS.md section 7 in "
         "writing."))

    def results(self) -> list[Result]:
        done = []
        for name, title, check in self.CHECKS:
            try:
                done.append(Result(name, title, *check(self)))
            except Unsure as unsure:
                done.append(Result(name, title, UNKNOWN, unsure.summary, unsure.fix))
            except Exception as error:              # never its text: it can hold a path or a value
                done.append(Result(name, title, UNKNOWN, f"The check could not finish ({type(error).__name__})."))
        return done + [Result(name, title, MANUAL, text) for name, title, text in self.BY_HAND]


def main(argv: list[str] | None = None, **probes) -> int:
    parser = argparse.ArgumentParser(prog="python -m sovereign.gate", description="Read-only Threshold 3 check. "
                                     + NOTICE)
    parser.add_argument("--vault", help="the vault file (default: SOVEREIGN_DB_PATH, then the usual place)")
    parser.add_argument("--backup", help="an encrypted backup image, or the folder that holds them")
    parser.add_argument("--json", action="store_true", help="one line of JSON")
    args = parser.parse_args(argv)
    results = Gate(args.vault, args.backup, **probes).results()
    unmet = any(result.status in (FAIL, UNKNOWN) for result in results)
    if args.json:
        print(json.dumps({"threshold": 3, "opens_gate": False, "machine_checks_hold": not unmet,
                          "checks": [asdict(result) for result in results], "notice": NOTICE}))
        return int(unmet)
    for result in results:
        print(f"{result.status:<8}{result.title}: {result.summary}")
        if result.fix:
            print(f"        Fix: {result.fix}")
    print("\n" + ", ".join(f"{sum(r.status == s for r in results)} {s}" for s in (PASS, FAIL, UNKNOWN, MANUAL)))
    print(NOTICE)
    return int(unmet)


if __name__ == "__main__":
    raise SystemExit(main())
