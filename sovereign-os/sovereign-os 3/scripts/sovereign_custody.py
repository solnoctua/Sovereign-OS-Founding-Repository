"""Unactivated pipe client for the proposed Keychain helper (ADR-0014).

No credential prompt, environment recovery, Keychain status probe, launcher stop, file write or logging.
The caller must obtain explicit approval and gather all selected credentials before stopping an app.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import time
from typing import Callable

HEADER = b"SOVEREIGN-KEYCHAIN/1"
PROVIDERS = frozenset({"openai", "anthropic", "kimi"})
MAX_FRAME = 8192
HELPER_ERRORS = frozenset({b"invalid_request", b"unavailable", b"denied", b"cancelled", b"missing", b"exists",
                           b"unsafe_acl", b"storage_uncertain", b"invalid_secret"})


class CustodyError(Exception):
    """Only fixed content-free codes from this module may be raised to the launcher."""


def valid_secret(value: str) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= 4096 and all(33 <= ord(c) <= 126 for c in value)


def selected_providers(providers) -> tuple[str, ...]:
    if not isinstance(providers, (tuple, list)) or any(not isinstance(p, str) or p not in PROVIDERS for p in providers):
        raise CustodyError("invalid_selection")
    if len(set(providers)) != len(providers):
        raise CustodyError("invalid_selection")
    return tuple(providers)


def response(raw: bytes, returncode: int, operation: str) -> str | None:
    if len(raw) > MAX_FRAME:
        raise CustodyError("invalid_protocol")
    fields = raw.split(b"\n")
    if (len(fields) == 4 and fields[0] == HEADER and fields[1] == b"ERROR"
            and fields[2] in HELPER_ERRORS and fields[3] == b"" and returncode == 1):
        raise CustodyError(fields[2].decode("ascii"))
    if returncode != 0:
        raise CustodyError("helper_failed")
    if operation == "STORE" and fields == [HEADER, b"STORED", b""]:
        return None
    if operation == "LOAD" and len(fields) == 4 and fields[0:2] == [HEADER, b"OK"] and fields[-1] == b"":
        try:
            key = fields[2].decode("ascii")
        except UnicodeError:
            raise CustodyError("invalid_protocol") from None
        if valid_secret(key):
            return key
    raise CustodyError("invalid_protocol")


class CustodyClient:
    def __init__(self, helper: Path, expected_sha256: str, *, timeout: float = 45):
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 45:
            raise CustodyError("invalid_timeout")
        if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise CustodyError("invalid_helper")
        self.helper = Path(helper).absolute()
        self.expected_sha256, self.timeout = expected_sha256, timeout

    def _verify_helper(self):
        try:
            if any(p.is_symlink() for p in (self.helper, *self.helper.parents)):
                raise CustodyError("invalid_helper")
            fd = os.open(self.helper, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                        or info.st_mode & 0o022 or not info.st_mode & stat.S_IXUSR or info.st_size > 32 * 1024 * 1024):
                    raise CustodyError("invalid_helper")
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != self.expected_sha256:
                raise CustodyError("helper_changed")
        except OSError:
            raise CustodyError("invalid_helper") from None

    def _invoke(self, operation: str, provider: str, secret: str | None = None, *, timeout: float | None = None,
                cancelled: Callable[[], bool] = lambda: False) -> str | None:
        selected_providers([provider])
        if operation not in {"LOAD", "STORE"} or (operation == "STORE" and not valid_secret(secret)):
            raise CustodyError("invalid_request")
        if operation == "LOAD" and secret is not None:
            raise CustodyError("invalid_request")
        if cancelled():
            raise CustodyError("cancelled")
        self._verify_helper()
        data = HEADER + b"\n" + operation.encode() + b"\n" + provider.encode() + b"\n"
        if operation == "STORE":
            data += secret.encode("ascii") + b"\n"
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        process = None
        selector = selectors.DefaultSelector()
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        try:
            # No shell, arguments, inherited credentials, HOME overrides, proxies, endpoints or Python settings.
            process = subprocess.Popen([str(self.helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
                                       close_fds=True, start_new_session=True)
            for name in ("stdin", "stdout", "stderr"):
                stream = getattr(process, name)
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_WRITE if name == "stdin" else selectors.EVENT_READ, name)
            pending = memoryview(data)
            while selector.get_map() or process.poll() is None:
                if cancelled():
                    raise CustodyError("cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CustodyError("timeout")
                for event, _ in selector.select(min(0.05, remaining)):
                    stream, name = event.fileobj, event.data
                    if name == "stdin":
                        count = os.write(stream.fileno(), pending[:1024])
                        pending = pending[count:]
                        if not pending:
                            selector.unregister(stream)
                            stream.close()
                    else:
                        chunk = os.read(stream.fileno(), 1024)
                        if not chunk:
                            selector.unregister(stream)
                            stream.close()
                        else:
                            buffers[name].extend(chunk)
                            if len(buffers[name]) > (MAX_FRAME if name == "stdout" else 1024):
                                raise CustodyError("invalid_protocol")
            if buffers["stderr"]:
                raise CustodyError("invalid_protocol")
            return response(bytes(buffers["stdout"]), process.returncode, operation)
        except OSError:
            raise CustodyError("helper_failed") from None
        finally:
            selector.close()
            if process is not None:
                try:
                    if process.poll() is None:
                        try:
                            process.terminate()  # only our unreaped child; never another application
                        except ProcessLookupError:
                            pass
                        try:
                            process.wait(timeout=.5)
                        except subprocess.TimeoutExpired:
                            try:
                                process.kill()
                            except ProcessLookupError:
                                pass
                            process.wait(timeout=.5)
                except (OSError, subprocess.TimeoutExpired):
                    raise CustodyError("cleanup_failed") from None
                finally:
                    for name in ("stdin", "stdout", "stderr"):
                        getattr(process, name).close()

    def store(self, provider: str, secret: str, *, cancelled: Callable[[], bool] = lambda: False) -> None:
        self._invoke("STORE", provider, secret, cancelled=cancelled)

    def load_selected(self, providers, *, cancelled: Callable[[], bool] = lambda: False) -> dict[str, str]:
        """All selected keys or an exception; resolve before launcher stop. No status/availability probing."""
        selected = selected_providers(providers)
        deadline = time.monotonic() + self.timeout
        result = {}
        for provider in selected:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CustodyError("timeout")
            result[provider] = self._invoke("LOAD", provider, timeout=remaining, cancelled=cancelled)
        return result
