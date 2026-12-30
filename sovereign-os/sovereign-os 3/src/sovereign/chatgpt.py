"""ChatGPT plan usage through Sign in with ChatGPT (ADR-0018, PROPOSED).

OpenAI's documented flow for open-source and locally hosted apps (developers.openai.com/siwc/token-sharing-open-source,
read 2026-12-30): the person signs in with OpenAI in their own browser and grants this app permission to use their
ChatGPT plan for Responses API requests. The app is a public OAuth client (PKCE, loopback callback, no secret) and
receives tokens that it must keep in a protected local file and refresh.

What this module holds: one sign-in for one person on one computer. The credential file is written atomically with
owner-only permissions inside an owner-only folder outside every Git worktree. Tokens are never logged, never put in
a URL (except the ID token as `id_token_hint`, to OpenAI's authorization endpoint only, as the flow requires), never
stored in the vault and never shown by the application. Every error message here is fixed text.

    python -m sovereign.chatgpt login | status | logout
"""
from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import http.server
import json
import os
from pathlib import Path
import secrets
import stat
import tempfile
import threading
import time
import urllib.parse
import uuid

import httpx

ISSUER = "https://auth.openai.com"
AUTHORIZE = f"{ISSUER}/api/accounts/authorize"
TOKEN = f"{ISSUER}/api/accounts/oauth/token"
DISCOVERY = f"{ISSUER}/.well-known/openid-configuration"
RESOURCE = "https://api.openai.com/v1"
RESPONSES = f"{RESOURCE}/responses"
MODELS = f"{RESOURCE}/models"
REGISTRATION_CLIENT = "dynamic_agent_client"       # the first-time entry point, never a client id to save
APP_NAME = "Sovereign"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
CALLBACK_PATH = "/auth/callback"                   # scheme, host and path never vary; only the port may
PORTS = (1455, 0)                                  # the documented example port, then any free one
REFRESH_MARGIN = 120                               # seconds before expiry at which the access token is renewed
UNUSABLE = frozenset({"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                      "refresh_token_invalidated", "refresh_token_reused"})
USAGE_PAGE = "https://chatgpt.com/settings/usage"


class SignInError(Exception):
    """A fixed, content-free message that is safe to show."""


def _client() -> httpx.Client:
    # No redirects, no retries and no proxy or other settings inherited from the environment.
    return httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=False, trust_env=False)


def state_dir(create: bool = True) -> Path | None:
    """An owner-only folder outside every Git worktree (a credential must never be committable). With
    `create=False`, None when it does not exist yet: reading a sign-in never creates anything."""
    path = Path(os.getenv("SOVEREIGN_STATE_DIR") or Path.home() / ".config" / "sovereign").expanduser().absolute()
    if path.is_symlink():
        raise SignInError("The Sovereign state folder must not be a symlink.")
    path = path.resolve()
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise SignInError("The Sovereign state folder must be outside every Git worktree.")
    if not path.exists():
        if not create:
            return None
        path.mkdir(mode=0o700, parents=True)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SignInError("The Sovereign state folder must belong to you with permissions 0700.")
    return path


FILE = "chatgpt-signin.json"


def load() -> dict:
    """The saved record, or {} when there is none. Refuses a file that others can read."""
    folder = state_dir(create=False)
    if folder is None:
        return {}
    try:
        fd = os.open(folder / FILE, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {}
    except OSError:
        raise SignInError("The ChatGPT sign-in file is not a regular private file.") from None
    with os.fdopen(fd, encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise SignInError("The ChatGPT sign-in file must belong to you with permissions 0600.")
        try:
            record = json.load(handle)
        except ValueError:
            raise SignInError("The ChatGPT sign-in file is damaged. Sign in again.") from None
    return record if isinstance(record, dict) else {}


def save(record: dict) -> None:
    """Replace the whole record atomically, owner-only from the first byte."""
    path = state_dir() / FILE
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".chatgpt-signin-")      # mkstemp creates it 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


@contextlib.contextmanager
def _locked():
    """One refresh or sign-in at a time across processes: a refresh token rotates and must not be raced."""
    with open(state_dir() / "chatgpt-signin.lock", "a") as handle:
        os.chmod(handle.name, 0o600)
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _validated_identity(id_token: str, client_id: str, nonce: str | None) -> dict:
    """Verify the ID token's signature against OpenAI's published keys, and its issuer, audience, expiry and nonce."""
    try:
        import jwt
    except ImportError:
        raise SignInError("Install the sign-in dependencies: pip install 'sovereign-os[subscriptions]'.") from None
    try:
        with _client() as client:
            discovery = client.get(DISCOVERY)
            if discovery.status_code != 200 or discovery.json().get("issuer") != ISSUER:
                raise SignInError("OpenAI's sign-in configuration could not be verified.")
            keys_url = discovery.json().get("jwks_uri", "")
            if urllib.parse.urlsplit(keys_url).scheme != "https":
                raise SignInError("OpenAI's sign-in configuration could not be verified.")
            keys = client.get(keys_url)
            if keys.status_code != 200:
                raise SignInError("OpenAI's signing keys could not be read.")
        header = jwt.get_unverified_header(id_token)
        key = next(jwt.PyJWK(k) for k in keys.json().get("keys", []) if k.get("kid") == header.get("kid"))
        claims = jwt.decode(id_token, key.key, algorithms=["RS256", "ES256"], audience=client_id, issuer=ISSUER,
                            options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except SignInError:
        raise
    except Exception:                       # any library error: never echo a token or a claim
        raise SignInError("The ID token from OpenAI did not pass validation. Nothing was saved.") from None
    if nonce is not None and not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise SignInError("The ID token from OpenAI did not pass validation. Nothing was saved.")
    return claims


def _token_request(form: dict) -> dict:
    try:
        with _client() as client:
            response = client.post(TOKEN, data=form)
            body = response.json()
    except (httpx.HTTPError, ValueError):
        raise SignInError("OpenAI's sign-in service could not be reached. Try again.") from None
    if response.status_code != 200 or not isinstance(body, dict):
        code = body.get("error") if isinstance(body, dict) else None
        error = SignInError("OpenAI did not issue tokens. Sign in again." if code in UNUSABLE
                            else "OpenAI refused the sign-in request.")
        error.unusable = code in UNUSABLE
        raise error
    return body


def _tokens(body: dict) -> dict:
    """The token fields worth saving from a token response, with the time they were received."""
    if not all(isinstance(body.get(k), str) and body[k] for k in ("access_token", "refresh_token")):
        raise SignInError("OpenAI's token response was incomplete. Nothing was saved.")
    expires = body.get("expires_in")
    return {"access_token": body["access_token"], "refresh_token": body["refresh_token"],
            "token_type": "Bearer", "expires_in": expires if isinstance(expires, int) and expires > 0 else 3600,
            "scopes": sorted(str(body.get("scope", "")).split()), "saved_at": int(time.time())}


class _Callback(http.server.BaseHTTPRequestHandler):
    result: dict | None = None
    done: threading.Event

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path != CALLBACK_PATH:
            self.send_error(404)
            return
        if type(self).result is None:       # the first answer is the answer; `state` decides whether it is genuine
            type(self).result = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        body = b"<!doctype html><title>Sovereign</title><p>You can close this tab and return to Sovereign.</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        self.done.set()

    def log_message(self, *args):       # the callback carries a code: never log it
        pass


def _listen():
    handler = type("Callback", (_Callback,), {"result": None, "done": threading.Event()})
    for port in PORTS:
        with contextlib.suppress(OSError):
            return http.server.HTTPServer(("127.0.0.1", port), handler), handler
    raise SignInError("No local port was free for the sign-in callback.")


def login(open_browser=None, timeout: int = 300, announce=print) -> dict:
    """Sign in with ChatGPT in the system browser and save the validated result. Returns status()."""
    with _locked():
        record = load()
        host = record.get("ext_agent_host_id") or f"urn:uuid:{uuid.uuid4()}"
        if record.get("ext_agent_host_id") != host:
            save({**record, "ext_agent_host_id": host})        # chosen and persisted before the first sign-in
        issued = record.get("client_id")
        state, nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        server, handler = _listen()
        redirect = f"http://127.0.0.1:{server.server_address[1]}{CALLBACK_PATH}"
        query = {"client_id": issued or REGISTRATION_CLIENT, "ext_agent_host_id": host, "response_type": "code",
                 "redirect_uri": redirect, "scope": SCOPES, "resource": RESOURCE, "state": state, "nonce": nonce,
                 "code_challenge_method": "S256",
                 "code_challenge": _b64(hashlib.sha256(verifier.encode("ascii")).digest())}
        if issued:
            query.update({k: v for k, v in (("id_token_hint", record.get("id_token")),
                                            ("login_hint", record.get("email"))) if v})
        else:
            query["agent_name_hint"] = APP_NAME
        url = f"{AUTHORIZE}?{urllib.parse.urlencode(query)}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            announce("Continue with ChatGPT in your browser. Waiting for you to finish there...")
            if open_browser is None:
                import webbrowser
                if not webbrowser.open(url):
                    # Printed without the ID-token hint, which must not appear outside the authorization request.
                    plain = urllib.parse.urlencode({k: v for k, v in query.items() if k != "id_token_hint"})
                    announce(f"Open this address in your browser:\n{AUTHORIZE}?{plain}")
            else:
                open_browser(url)
            if not handler.done.wait(timeout):
                raise SignInError("Sign-in was not completed in time. Nothing was saved.")
        finally:
            server.shutdown()
            server.server_close()
        answer = handler.result or {}
        if not secrets.compare_digest(answer.get("state", ""), state):
            raise SignInError("The sign-in answer did not match this attempt. Nothing was saved.")
        if answer.get("error"):
            raise SignInError("ChatGPT plan use was not authorized. Nothing was saved."
                              if answer["error"] == "access_denied" else "OpenAI reported a sign-in error.")
        returned = answer.get("client_id")
        if issued and returned and returned != issued:
            raise SignInError("OpenAI answered for a different registration. Nothing was changed.")
        client_id = issued or returned
        if not client_id or client_id == REGISTRATION_CLIENT or not answer.get("code"):
            raise SignInError("Registration was not completed. Nothing was saved.")
        body = _token_request({"grant_type": "authorization_code", "client_id": client_id, "code": answer["code"],
                               "code_verifier": verifier, "redirect_uri": redirect, "resource": RESOURCE})
        tokens = _tokens(body)
        if not isinstance(body.get("id_token"), str):
            raise SignInError("OpenAI's token response was incomplete. Nothing was saved.")
        claims = _validated_identity(body["id_token"], client_id, nonce)
        if issued and record.get("subject") and claims["sub"] != record["subject"]:
            raise SignInError("That is a different ChatGPT account from the one saved here. Sign out first.")
        if PLAN_SCOPE not in tokens["scopes"]:
            raise SignInError("You signed in, but ChatGPT plan use was not granted. Nothing was saved.")
        saved = {"issuer": ISSUER, "subject": claims["sub"], "email": claims.get("email"), "client_id": client_id,
                 "ext_agent_host_id": host, "id_token": body["id_token"], **tokens, "models": []}
        save(saved)
    with contextlib.suppress(SignInError):
        refresh_models()
    return status()


def access_token() -> str:
    """A valid access token for a plan-usage request, renewed first when it is about to expire."""
    record = load()
    if not record.get("access_token"):
        raise SignInError("Not signed in with ChatGPT. Run: python -m sovereign.chatgpt login")
    if PLAN_SCOPE not in record.get("scopes", []):
        raise SignInError("ChatGPT plan use is not granted for this sign-in. Sign in again.")
    if time.time() < record.get("saved_at", 0) + record.get("expires_in", 0) - REFRESH_MARGIN:
        return record["access_token"]
    with _locked():
        record = load()                       # another process may have renewed it while this one waited
        if time.time() < record.get("saved_at", 0) + record.get("expires_in", 0) - REFRESH_MARGIN:
            return record["access_token"]
        try:
            body = _token_request({"grant_type": "refresh_token", "client_id": record["client_id"],
                                   "refresh_token": record["refresh_token"], "resource": RESOURCE})
        except SignInError as exc:
            if getattr(exc, "unusable", False):      # clear the dead tokens, keep the registration for the next sign-in
                save({k: v for k, v in record.items() if k not in ("access_token", "refresh_token")})
                raise SignInError("The ChatGPT sign-in expired. Run: python -m sovereign.chatgpt login") from None
            raise
        record = {**record, **_tokens({"scope": " ".join(record.get("scopes", [])), **body})}
        save(record)                          # access token, expiry, scopes and the rotated refresh token together
        return record["access_token"]


def refresh_models() -> list[str]:
    """The model slugs this ChatGPT account may use, saved beside the sign-in (names only)."""
    token = access_token()
    try:
        with _client() as client:
            response = client.get(MODELS, headers={"Authorization": f"Bearer {token}"})
            rows = response.json().get("models", []) if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError, AttributeError):
        rows = None
    if not isinstance(rows, list):
        raise SignInError("The model list for this ChatGPT account could not be read.")
    slugs = [r["slug"] for r in rows if isinstance(r, dict) and r.get("visibility") == "list"
             and isinstance(r.get("slug"), str) and 0 < len(r["slug"]) <= 128][:200]
    with _locked():
        save({**load(), "models": slugs})
    return slugs


def models() -> list[str]:
    with contextlib.suppress(SignInError):
        found = load().get("models", [])
        return [m for m in found if isinstance(m, str)] if isinstance(found, list) else []
    return []


def identity() -> str:
    """Which sign-in a request would use, as an opaque value for binding an approval. Never a token."""
    with contextlib.suppress(SignInError):
        record = load()
        if record.get("access_token"):
            return hashlib.sha256(f"{record.get('client_id')}\n{record.get('subject')}".encode()).hexdigest()
    return ""


def status() -> dict:
    record = load()
    signed_in = bool(record.get("access_token"))
    return {"signed_in": signed_in, "email": record.get("email") if signed_in else None,
            "plan_use_granted": signed_in and PLAN_SCOPE in record.get("scopes", []),
            "models": models() if signed_in else [], "usage_page": USAGE_PAGE}


def logout() -> dict:
    """End the renewable session at OpenAI, then clear the tokens. The registration and host id are kept."""
    with _locked():
        record = load()
        revoked = None
        if record.get("refresh_token"):
            revoked = False
            with contextlib.suppress(httpx.HTTPError, ValueError, AttributeError):
                with _client() as client:
                    endpoint = client.get(DISCOVERY).json().get("revocation_endpoint", "")
                    if urllib.parse.urlsplit(endpoint).scheme == "https":
                        revoked = client.post(endpoint, data={"token": record["refresh_token"],
                                                              "token_type_hint": "refresh_token",
                                                              "client_id": record["client_id"]}).status_code == 200
        save({k: v for k, v in record.items() if k not in ("access_token", "refresh_token", "id_token", "models")})
    return {"signed_out": True, "revocation_confirmed": revoked}


if __name__ == "__main__":
    import sys
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        if action == "login":
            print(json.dumps(login(), indent=1))
        elif action == "status":
            print(json.dumps(status(), indent=1))
        elif action == "logout":
            result = logout()
            print(json.dumps(result, indent=1))
            if result["revocation_confirmed"] is False:
                print("Signed out here, but OpenAI did not confirm it. You can disconnect the app in ChatGPT Settings.")
        else:
            sys.exit("usage: python -m sovereign.chatgpt login|status|logout")
    except SignInError as exc:
        sys.exit(str(exc))
