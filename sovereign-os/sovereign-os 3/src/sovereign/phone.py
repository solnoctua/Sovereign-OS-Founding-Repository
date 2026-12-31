"""Paired phones: which exist, and whether a request really comes from one (ADR-0032, PROPOSED).

A phone reaches this server through Tailscale Serve on this computer, under one exact HTTPS name. Each pairing is a
passkey: the phone holds the private key, this file holds the public one, and every unlock is signed after Face ID.
Only commands on this computer pair or remove a phone. Nothing here opens a connection or reads the vault.
"""
from __future__ import annotations

import base64
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

from . import private_files

FILE = "phones.json"
MAX_PHONES = 8
PAIR_SECONDS = 5 * 60                   # time to pick up the phone and scan
PAIR_PATH, CHALLENGE_PATH, UNLOCK_PATH = "/api/session/pair", "/api/session/challenge", "/api/session/phone"
OPENING_PATHS = frozenset({PAIR_PATH, CHALLENGE_PATH, UNLOCK_PATH})
# The whole vault leaves or changes at once through these, so they stay on the computer.
COMPUTER_ONLY = frozenset({"/api/export", "/api/import", "/api/restore"})
HOST = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}")          # printed in a terminal, so nothing that controls one
# An ES256 public key in the one byte order an authenticator may write it (CTAP2 canonical CBOR): kty EC2, alg -7,
# curve P-256, then x and y. Anything else is refused, so no CBOR parser is needed.
_COSE = re.compile(rb"\xa5\x01\x02\x03\x26\x20\x01\x21\x58\x20(.{32})\x22\x58\x20(.{32})", re.S)
_PRESENT, _VERIFIED, _ATTESTED = 0x01, 0x04, 0x40


class NotVerified(Exception):
    """The phone's answer does not prove what it must. Says nothing about which check failed."""


def encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def decode(text: str) -> bytes:
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except ValueError:
        raise NotVerified from None


class Phones:
    """The private file that names the address, the one Tailscale account and the paired phones. It is read again when
    it changes, so removing a phone in a terminal ends its access at its next request."""

    OPENING_PATHS, COMPUTER_ONLY = OPENING_PATHS, COMPUTER_ONLY     # read by the one access check

    def __init__(self, path: Path):
        self.path = Path(path)
        self._seen, self._record = None, None

    def current(self) -> dict | None:
        """The record, or None when phone access is off. A damaged or exposed file also means off."""
        try:
            info = self.path.lstat()
            seen = (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
            if seen != self._seen:
                self._record, self._seen = self._read(), seen
        except (OSError, ValueError, KeyError, TypeError, private_files.Refused):
            self._record = self._seen = None
        return self._record

    def _read(self) -> dict | None:
        if not private_files._private_file(self.path):
            return None
        record = json.loads(self.path.read_text("utf-8"))
        if not HOST.fullmatch(record["host"]) or not record["login"] or not isinstance(record["login"], str):
            raise ValueError
        for device in record["devices"]:
            if not all(isinstance(device[k], str) for k in ("id", "name", "credential", "key", "paired_at")):
                raise ValueError
        return record

    def device(self, device_id: str) -> dict | None:
        return next((d for d in (self.current() or {}).get("devices", []) if d["id"] == device_id), None)

    @contextlib.contextmanager
    def _changing(self):
        """One writer at a time, so a pairing can never bring back a phone that is being removed."""
        held = os.open(self.path.with_name(self.path.name + ".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(held, fcntl.LOCK_EX)
            yield
        finally:
            os.close(held)

    def _write(self, record: dict) -> None:
        private_files.write_private(self.path, json.dumps(record, indent=1))

    def turn_on(self, host: str, login: str, target: str = "") -> None:
        if not HOST.fullmatch(host) or not login or not login.isascii():
            raise private_files.Refused("Tailscale did not give this computer a usable name.")
        with self._changing():
            before = self.current() or {}
            # A passkey belongs to one address and a pairing to one account, so a change of either starts again.
            same = (before.get("host"), before.get("login")) == (host, login)
            self._write({"host": host, "login": login, "target": target, "devices": before["devices"] if same else []})

    def turn_off(self) -> None:
        with self._changing():
            self.path.unlink(missing_ok=True)

    def add(self, host: str, name: str, credential: str, key: str) -> dict:
        with self._changing():
            record = self.current()
            if record is None or record["host"] != host:
                raise NotVerified
            if len(record["devices"]) >= MAX_PHONES or any(d["credential"] == credential for d in record["devices"]):
                raise NotVerified
            device = {"id": secrets.token_hex(4), "name": name, "credential": credential, "key": key,
                      "paired_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write({**record, "devices": [*record["devices"], device]})
            return device

    def remove(self, device_id: str) -> bool:
        with self._changing():
            record = self.current()
            left = [d for d in record["devices"] if d["id"] != device_id] if record else []
            if record is None or len(left) == len(record["devices"]):
                return False
            self._write({**record, "devices": left})
            return True


# --- What a phone's answer must prove (WebAuthn level 2, sections 7.1 and 7.2) -----------------------------------------
def _client(data: bytes, kind: str, challenge: str, host: str) -> None:
    try:
        client = json.loads(data.decode("utf-8"))
        good = (client["type"] == kind and client["challenge"] == encode(challenge.encode())
                and client["origin"] == f"https://{host}" and client.get("crossOrigin", False) is False)
    except (ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise NotVerified


def _authenticator(data: bytes, host: str) -> int:
    if len(data) < 37 or data[:32] != hashlib.sha256(host.encode()).digest():
        raise NotVerified
    flags = data[32]
    if not flags & _PRESENT or not flags & _VERIFIED:       # verified: Face ID, Touch ID or the passcode
        raise NotVerified
    return flags


def new_passkey(host: str, code: str, client_data: bytes, authenticator_data: bytes) -> tuple[str, str]:
    """The credential id and public key of a passkey made for this pairing code. No attestation is asked for: what
    makes the phone trusted is the code, which only this computer's owner can show it."""
    _client(client_data, "webauthn.create", code, host)
    if not _authenticator(authenticator_data, host) & _ATTESTED:
        raise NotVerified
    size = int.from_bytes(authenticator_data[53:55], "big")
    credential, rest = authenticator_data[55:55 + size], authenticator_data[55 + size:]
    key = _COSE.match(rest)
    if not 16 <= size <= 1023 or len(credential) != size or key is None:
        raise NotVerified
    _public_key(key[1] + key[2])
    return encode(credential), encode(key[1] + key[2])


def _public_key(point: bytes):
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04" + point)    # checks it is on the curve
    except ValueError:
        raise NotVerified from None


def check_unlock(host: str, device: dict, challenge: str, client_data: bytes, authenticator_data: bytes,
                 signature: bytes) -> None:
    """The signature counter is not used: passkeys that sync through iCloud always report zero."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    _client(client_data, "webauthn.get", challenge, host)
    _authenticator(authenticator_data, host)
    try:
        _public_key(decode(device["key"])).verify(signature, authenticator_data + hashlib.sha256(client_data).digest(),
                                                  ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise NotVerified from None


def available() -> bool:
    try:
        import cryptography.hazmat.primitives.asymmetric.ec  # noqa: F401
        import segno  # noqa: F401
    except ImportError:
        return False
    return True
