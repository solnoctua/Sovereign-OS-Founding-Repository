"""Who may call the API (ADR-0019, PROPOSED): one bearer token on every `/api` route.

The launcher holds a long-lived secret for one server run. To open the interface it signs a one-time code with that
secret and puts the code in the link's fragment, which browsers never send to a server. The page exchanges the code
for a session token that it keeps only in JavaScript memory. A key beside the code lets it check who answered. Standard library only: both launchers import this file.

This refuses callers that cannot read the owner's private folder. It is not containment against the owner's own
processes, which can read the secret, the vault and this process's memory.

A paired phone uses the same checks through its own exact address, with sessions of its own kind (ADR-0032). `phones` is
handed in by the application, so this file still imports nothing of Sovereign's.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import time

CODE_SECONDS = 60
IDLE_SECONDS = 12 * 60 * 60
PHONE_IDLE_SECONDS = 30 * 60            # Face ID opens it again, so a phone left unlocked is not open for long
PHONE_MAX_SECONDS = 12 * 60 * 60
MAX_SESSIONS = 32                       # the least recently used one is dropped, so open pages cannot grow memory
SESSION_PATH = "/api/session"           # the only exempt route, and only for POST
PROOF_PATH = "/api/session/proof"
CHANGES_PATH = "/api/changes"           # a page on screen asks this by itself: that is not use, so it keeps no session open
NONCE_HEADER, PROOF_HEADER = "x-sovereign-nonce", "x-sovereign-proof"

# A picked file (ADR-0025) arrives as base64, and a message can carry the pictures of up to 200 file pages of 1.5 MB.
MAX_FILE_BYTES, MAX_MESSAGE_BYTES = 36 * 1024 * 1024, 448 * 1024 * 1024
FILE_PATHS = {"/api/files/read": MAX_FILE_BYTES, **dict.fromkeys(("/api/context/compile", "/api/ask"), MAX_MESSAGE_BYTES)}
MAX_WRITE_BYTES = 8 * 1024 * 1024       # room for the largest conversation the compiler accepts (64 x 16,000 characters)
MAX_SESSION_BYTES = 4096
LOCKED = "Locked. Open Sovereign again from the terminal: python -m sovereign open"
PHONE_LOCKED = "Locked. Unlock with Face ID."
NOT_HERE = "This phone may not open Sovereign."
LOCAL_ONLY = "Sovereign is in local-only mode, so it answers only on your computer."
# What a proxy adds. On this computer's own address it means that something forwards Sovereign without the phone rules.
FORWARDED = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "tailscale-user-login",
             "tailscale-funnel-request")
_HOST = re.compile(r"(127\.0\.0\.1|localhost)(:[0-9]{1,5})?")


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def _sign(secret: str, value: str, purpose: str = "open-code") -> str:
    return hmac.new(secret.encode(), f"sovereign.{purpose}.v1:{value}".encode(), hashlib.sha256).hexdigest()


def proof_key(secret: str, token: str) -> str:
    """Given to the page once, with its token, and never sent back: what the page checks the server's proofs with."""
    return _sign(secret, token, "proof-key")


def server_proof(key: str, nonce: str) -> str:
    """Shows that whoever answers holds `key`. With the secret itself as key, it marks a refusal as Sovereign's."""
    return _sign(key, nonce, "server-proof")


def nonce_in(headers) -> str | None:
    value = headers.get(NONCE_HEADER, "")
    return value if re.fullmatch(r"[0-9a-f]{32,64}", value) else None


def one_time_code(secret: str, now: float | None = None, purpose: str = "open-code") -> str:
    """A code only a holder of the server's secret can make. Making one needs no request to the server."""
    value = f"{int(time.time() if now is None else now)}.{secrets.token_urlsafe(16)}"
    return f"{value}.{_sign(secret, value, purpose)}"


def link(secret: str, port: int) -> str:
    code = one_time_code(secret)
    return f"http://127.0.0.1:{port}/#code={code}&key={link_key(secret, code)}"


def pair_link(secret: str, host: str) -> str:
    """What the QR code holds. Like the link above, a code and a key, in the part a browser does not send."""
    code = one_time_code(secret, purpose="pair-phone")
    return f"https://{host}/#pair={code}&key={link_key(secret, code)}"


def link_key(secret: str, code: str) -> str:
    """Travels only in the link, beside its code. The page never sends it, so an answer that shows knowledge of it came
    from the server the link was made for."""
    return _sign(secret, code, "link-key")


def session_answer(secret: str, code: str, token: str) -> dict:
    """What the page gets for its code: the token and proof key, bound together by the link's own key."""
    key = proof_key(secret, token)
    return {"token": token, "proof_key": key, "proof": server_proof(link_key(secret, code), f"{token}:{key}")}


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


class Access:
    """The secret, the open sessions and the used codes of one server run. Everything ends with the process.
    Used only from the server's event loop, so checking and consuming a code is one step."""

    def __init__(self, secret: str | None = None, clock=time.time, phones=None, local_only=False):
        if secret is not None and len(secret) < 32:
            raise ValueError("The server secret must be at least 32 characters.")   # never run with a weak or empty one
        self.secret = new_secret() if secret is None else secret
        self.phones = phones            # None: no phone can ever connect
        self.local_only = local_only    # the mode lasts for the life of the process
        self._clock = clock             # wall time: idle hours include the time the computer slept
        self._sessions: dict[str, float] = {}
        self._phone_of: dict[str, tuple[str, float]] = {}       # a phone's session: which phone, and when it opened
        self._used: set[str] = set()    # only correctly signed codes enter, so a guesser cannot fill it

    def genuine(self, code: str, purpose: str = "open-code", seconds: int = CODE_SECONDS) -> bool:
        """Signed here for this purpose, not used and not too old. Does not use it up."""
        value, _, signature = code.rpartition(".")
        # The signature is checked first; the time is parsed only from a value this secret signed.
        return (_same(signature, _sign(self.secret, value, purpose)) and value not in self._used
                and -2 <= self._clock() - int(value.split(".")[0]) <= seconds)

    def use(self, code: str) -> None:
        self._used.add(code.rpartition(".")[0])

    def open(self, phone: str | None = None) -> str:
        now = self._clock()
        token = secrets.token_urlsafe(32)
        for old in [t for t in self._sessions if self._over(t, now)]:
            self._end(old)
        same = [t for t in self._sessions if (t in self._phone_of) == (phone is not None)]
        if len(same) >= MAX_SESSIONS:       # each kind has its own places: a phone never ends the computer's session
            self._end(min(same, key=self._sessions.get))
        self._sessions[token] = now
        if phone is not None:
            self._phone_of[token] = (phone, now)
        return token

    def _end(self, token: str) -> None:
        self._sessions.pop(token, None)
        self._phone_of.pop(token, None)

    def exchange(self, code: str) -> str | None:
        """A session token for an unused code. Wrong codes are not counted: a 256-bit signature is what stops guessing,
        and a shared count would let any page or account that can send wrong codes keep the owner out."""
        if not self.genuine(code):
            return None
        self.use(code)
        return self.open()

    def _over(self, token: str, now: float) -> bool:
        if token not in self._phone_of:
            return now - self._sessions[token] > IDLE_SECONDS
        phone, opened = self._phone_of[token]
        return (now - self._sessions[token] > PHONE_IDLE_SECONDS or now - opened > PHONE_MAX_SECONDS
                or self.phones is None or self.phones.device(phone) is None)

    def allows(self, authorization: str | None, phone: bool = False, use: bool = True) -> bool:
        """A session works only where it was opened: the computer's on its own address, a phone's on the phone address.
        The launcher's secret never works for a phone. A request that is no `use` does not put off the session's end."""
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            return False
        now = self._clock()
        for known in [t for t in self._sessions if self._over(t, now)]:
            self._end(known)
        match = None
        for known in self._sessions:    # every session is compared; no early exit
            if _same(token, known) and (known in self._phone_of) == phone:
                match = known
        if match is not None and use:
            self._sessions[match] = now
        return (not phone and _same(token, self.secret)) or match is not None


def in_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def refusal(access: Access, scope, path: str, headers, backup_bytes: int) -> tuple[int, str] | None:
    """Why this request or WebSocket may not proceed, or None. One check for the whole application: any path at or under
    `/api`, registered or not, needs a token. `path` is the one the router will match."""
    server = (scope.get("server") or ("",))[0]
    try:
        exposed = not ipaddress.ip_address(server).is_loopback
    except ValueError:
        exposed = False                 # a test client or a Unix socket has no network address
    if exposed:
        return 403, "Sovereign answers only on this computer's loopback address."
    host, origin = headers.get("host", ""), headers.get("origin", "")
    record = access.phones.current() if access.phones is not None else None
    phone = record is not None and host == record["host"]
    if phone:
        # Tailscale Serve on this computer writes these itself and removes what a caller sent (it is the only way in: the
        # listener is loopback). A public Funnel request carries no account, so it is refused even if someone turns one on.
        if (headers.get("x-forwarded-proto") != "https" or "tailscale-funnel-request" in headers
                or headers.get("tailscale-user-login", "").lower() != record["login"].lower()):
            return 403, NOT_HERE
        if access.local_only:              # Tailscale connects over loopback, so the mode's own hook cannot see it (ADR-0028)
            return 403, LOCAL_ONLY
        own = f"https://{host}"
    else:
        if not _HOST.fullmatch(host):
            return 400, "Invalid host header"
        if any(name in headers for name in FORWARDED):
            return 403, "Sovereign does not answer through a proxy on this address."
        # Only the page this very address served: `localhost` and `127.0.0.1` are two origins to a browser, and to this check.
        name, _, port = host.partition(":")
        port, serving = int(port or 80), (scope.get("server") or ("", None))[1]
        if serving is not None and port != serving:
            return 400, "Invalid host header"
        own = f"http://{name}" + (f":{port}" if port != 80 else "")
    if origin and origin != own:
        return 403, "Cross-origin request denied"
    if re.search(r"[\x00-\x1f\x7f]", path):      # some routers read a path that ends in a line break as the path before it
        return 400, "Invalid path"
    method = scope.get("method", "GET")     # a WebSocket has none
    if not in_api(path):
        return None
    doors = access.phones.OPENING_PATHS if phone else {SESSION_PATH}
    opening = scope["type"] == "http" and path in doors and method == "POST"
    if not opening and not access.allows(headers.get("authorization"), phone, use=path != CHANGES_PATH):
        return 401, PHONE_LOCKED if phone else LOCKED
    if phone and path in access.phones.COMPUTER_ONLY:
        return 403, "Backups, imports and restores are done on your computer."
    if method in ("GET", "HEAD", "OPTIONS"):
        return None
    if method != "DELETE" and not headers.get("content-type", "").startswith("application/json"):
        return 415, "JSON only"
    length = headers.get("content-length", "")
    if headers.get("transfer-encoding") or (method != "DELETE" and not length):
        return 411, "Content-Length required"       # a chunked body has no size to check before it is read
    if length and not re.fullmatch(r"[0-9]{1,15}", length):
        return 400, "Invalid Content-Length"
    backup = path in ("/api/import", "/api/restore")
    limit = MAX_SESSION_BYTES if opening else backup_bytes if backup else FILE_PATHS.get(path, MAX_WRITE_BYTES)
    if int(length or 0) > limit:
        return 413, "Backup exceeds the V0 single-file size limit" if backup else "Request is too large"
    return None
