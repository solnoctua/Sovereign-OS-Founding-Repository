"""Offline Git/test operations and honest execution-adapter availability.

Only operator-approved disposable synthetic repositories are supported. Test
execution is deliberately explicit, never triggered by tracker text or admission.
The assisted bridge records a real external agent's receipt; it does not launch it.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import subprocess
import sys
import time

from .ledger import Refused, overlaps, require


def clean_env():
    # No ambient provider keys, vault paths, Git credentials or Python paths.
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1",
            "PYTHONDONTWRITEBYTECODE": "1"}


def git_bytes(repo, *args):
    result = subprocess.run(["/usr/bin/git", "-c", "core.hooksPath=" + os.devnull,
                             "-c", "core.fsmonitor=false", "-C", str(repo), *args],
                            env=clean_env(), capture_output=True, timeout=15)
    require(result.returncode == 0, "Git operation failed (check repository/baseline)")
    return result.stdout


def git(repo, *args):
    return git_bytes(repo, *args).decode("utf-8", errors="strict").strip()


def committed_files(repo, head):
    """Read raw pinned blobs, without checkout filters or archive attributes."""
    entries = git_bytes(repo, "ls-tree", "-rz", "--full-tree", head).split(b"\x00")
    require(len(entries) <= 5001, "synthetic tree file limit exceeded")
    files, size = {}, 0
    for entry in filter(None, entries):
        metadata, raw_name = entry.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        name = raw_name.decode("utf-8", errors="strict")
        path = Path(name)
        require(mode in ("100644", "100755") and kind == "blob", "symlinks/submodules excluded")
        require(not path.is_absolute() and str(path) == name and
                all(part not in (".", "..", ".git") for part in path.parts), "unsafe Git tree path")
        require(path.suffix not in (".pyc", ".pyo") and "__pycache__" not in path.parts,
                "committed Python bytecode excluded from source verification")
        length = int(git(repo, "cat-file", "-s", oid))
        size += length
        require(length <= 4_000_000 and size <= 32_000_000, "synthetic tree byte limit exceeded")
        files[name] = (mode, git_bytes(repo, "cat-file", "blob", oid))
    return files


def exact_files(path, expected, *, git_metadata=False):
    """Check the filesystem, not the index: ignore rules/flags cannot hide files."""
    observed = set()
    def failed(error):
        raise error
    for root, directories, names in os.walk(path, followlinks=False, onerror=failed):
        if git_metadata and Path(root) == Path(path):
            directories[:] = [d for d in directories if d != ".git"]
            names = [n for n in names if n != ".git"]
        for directory in directories:
            require(not (Path(root) / directory).is_symlink(), "workspace directory symlink refused")
        for name in names:
            file = Path(root) / name
            relative = file.relative_to(path).as_posix()
            require(relative in expected, "workspace contains untracked/ignored files; preserve and reconcile them")
            mode, content = expected[relative]
            info = file.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_size == len(content) and
                    file.read_bytes() == content and bool(info.st_mode & 0o111) == (mode == "100755"),
                    "workspace file differs from committed tree (including index-hidden edits)")
            observed.add(relative)
    require(observed == set(expected), "workspace is missing committed files")


def materialize(path, expected):
    for name, (mode, content) in expected.items():
        file = Path(path) / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        file.chmod(0o755 if mode == "100755" else 0o644)


def inspect_repo(repo, baseline):
    path = Path(repo).resolve(strict=True)
    require(git(path, "rev-parse", "--show-toplevel") == str(path), "repository root required")
    marker = git(path, "show", baseline + ":sovereign-builder-synthetic.json")
    require(json.loads(marker) == {"synthetic": True}, "explicit synthetic repository marker required")
    tree = git(path, "ls-tree", "-r", baseline)
    require(not any(line.startswith(("120000 ", "160000 ")) for line in tree.splitlines()), "symlinks/submodules excluded")
    require(not git(path, "status", "--porcelain"), "source repository must be clean")
    exact_files(path, committed_files(path, git(path, "rev-parse", "HEAD")), git_metadata=True)
    return path


def handoff(ledger, task, builder):
    t = ledger.task(task)
    c = t["contract"]
    repo = inspect_repo(c["repo"], c["baseline"])
    require(str(repo) == c["repo"], "canonical repository path required")
    token = ledger.start(task, builder)
    target = ledger.path.parent / "workspaces" / (task + "-" + token)
    # A failed setup deliberately retains the lease/lock for explicit reconciliation.
    target.parent.mkdir(parents=True, exist_ok=True)
    require(target.parent.resolve() == target.parent, "workspace root must not be a symlink")
    git(repo, "worktree", "add", "--detach", str(target), c["baseline"])
    ledger.workspace(task, token, target)
    return {"task": task, "lease_token": token, "workspace": str(target),
            "baseline": c["baseline"], "contract_hash": t["contract_hash"],
            "objective": c["objective"], "acceptance": c["acceptance"],
            "write_scopes": c["write_scopes"], "protected_paths": c["protected_paths"],
            "adapter": "operator-assisted", "paid_execution_authorized": False,
            "instructions": "Give only this approved synthetic task to the external agent. Stop it before submit. Never grant ledger/review paths. Operator records attributable receipt.",
            "isolation": "Git worktree only; not OS/credential/network containment"}


def inspect_candidate(t):
    require(t["workspace"], "missing workspace")
    path = Path(t["workspace"])
    require(not git(path, "status", "--porcelain"), "candidate must be committed and clean")
    head = git(path, "rev-parse", "HEAD")
    exact_files(path, committed_files(path, head), git_metadata=True)
    c = t["contract"]
    git(path, "merge-base", "--is-ancestor", c["baseline"], head)
    require(not any(line.startswith(("120000 ", "160000 ")) for line in git(path, "ls-tree", "-r", head).splitlines()), "candidate symlinks/submodules excluded")
    changed = git(path, "diff", "--name-only", "--no-renames", "-z", c["baseline"], head).split("\x00")
    changed = [p for p in changed if p]
    require(changed, "candidate has no changes")
    for item in changed:
        require(any(item == s or item.startswith(s + "/") for s in c["write_scopes"]), "candidate changed out-of-scope file")
        require(not any(overlaps(item, p) for p in c["protected_paths"]), "candidate changed protected criterion")
    return head, changed


def submit(ledger, task, token, receipt):
    t = ledger.lease(task, token)
    head, changed = inspect_candidate(t)
    ledger.candidate(task, token, head, receipt)
    return {"candidate": head, "changed": changed}


def verify(ledger, task):
    t = ledger.task(task)
    require(t["phase"] == "VERIFYING", "task not awaiting tests")
    head, changed = inspect_candidate(t)
    require(head == t["candidate"], "candidate changed after submission")
    remaining = t["contract"]["max_seconds"] - t["elapsed"]
    require(remaining > 0, "task time budget exhausted")
    # Fixed trusted-operator harness, not a command taken from agent/tracker output.
    # Python -I excludes the current directory from imports except unittest discovery.
    command = [sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
    started = time.monotonic()
    timed_out = False
    # Copy exact Git blobs into a fresh tree. Never execute ignored bytecode or
    # index-hidden edits from the worker tree; export-ignore/subst do not apply.
    expected = committed_files(t["workspace"], head)
    with tempfile.TemporaryDirectory(prefix="sovereign-builder-verify-") as scratch:
        materialize(scratch, expected)
        exact_files(scratch, expected)
        with tempfile.TemporaryFile() as output:
            process = subprocess.Popen(command, cwd=scratch, env=clean_env(),
                                       stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = process.wait(timeout=min(30, remaining))
            except subprocess.TimeoutExpired:
                import signal
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                code, timed_out = -9, True
            # Process-group cleanup is not OS containment of malicious descendants.
            import signal
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            output.seek(0)
            log = output.read(65537)
        try:
            exact_files(scratch, expected)
            require(inspect_candidate(t)[0] == head, "candidate changed during verification")
            unchanged = True
        except (Refused, OSError, subprocess.SubprocessError):
            unchanged = False
    elapsed = time.monotonic() - started
    # unittest returns zero with no tests. Refuse that empty verification.
    import re
    count = re.search(rb"Ran ([1-9][0-9]*) tests? in ", log)
    passed = code == 0 and unchanged and bool(count) and len(log) <= 65536 and elapsed <= remaining
    evidence = {"command": command, "exit_code": code, "test_count": int(count[1]) if count else 0,
                "elapsed_seconds": elapsed, "timed_out": timed_out,
                "candidate_unchanged": unchanged, "output_sha256": hashlib.sha256(log).hexdigest(),
                "output": log[:65536].decode("utf-8", errors="replace"), "truncated": len(log) > 65536,
                "changed": changed, "test_tree": "fresh exact-commit blobs",
                "containment": "trusted synthetic tests; process-group cleanup only"}
    ledger.tested(task, head, passed, evidence)
    with ledger.transaction():
        ledger.db.execute("UPDATE tasks SET elapsed=elapsed+? WHERE id=?", (elapsed, task))
    return {"passed": passed, **evidence}


def available_adapters():
    result = []
    for name, executable in (("codex", "codex"), ("claude-code", "claude")):
        path = shutil.which(executable)
        result.append({"adapter": name, "executable_present": path is not None,
                       "state": "BLOCKED", "launch_enabled": False,
                       "reason": "Reviewed containment, scoped authentication and execution/budget authorization are not established; no credentials inspected." if path else "Official CLI is not on PATH; no credentials inspected.",
                       "contract": ["capabilities", "start", "events", "status", "interrupt", "stop"],
                       "implemented_operations": ["capabilities"], "cost_usd": None})
    return result + [{"adapter": "operator-assisted", "state": "AVAILABLE",
                      "launch_enabled": False, "contract": ["handoff", "submit"],
                      "limitations": "The operator dispatches and stops an external authorized agent; not autonomous execution or containment.", "cost_usd": None}]


def current_candidate(ledger, task):
    t = ledger.task(task)
    head, _ = inspect_candidate(t)
    require(head == t["candidate"], "workspace candidate changed; prior PASS is historical only")
    return head


def packet(ledger, task):
    result = ledger.packet(task)
    try:
        current_candidate(ledger, task)
        result["workspace_matches_candidate"] = True
    except (Refused, OSError, subprocess.SubprocessError):
        result["workspace_matches_candidate"] = False
        result["ready_for_founder"] = False
    return result
