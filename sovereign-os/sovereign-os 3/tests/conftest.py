import os
import tempfile

import fastapi.testclient

# `sovereign.app` builds a module-level app on import; keep it away from the
# repository's ./data vault so a test run never migrates or writes to it.
os.environ.setdefault("SOVEREIGN_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="sovereign-test-"), "vault.db"))


class AuthenticatedClient(fastapi.testclient.TestClient):
    """The one way tests get past ADR-0019: the client reads the secret from the app object it was given, as only code
    inside the process can. Nothing in `src` turns authentication off. Test files that import `TestClient` from
    `fastapi.testclient` get this class; a test about authentication imports the plain one from `starlette.testclient`.
    The address is the one the server really answers on, since nothing in `src` accepts a test host."""

    def __init__(self, app, base_url="http://127.0.0.1", headers=None, **kwargs):
        super().__init__(app, base_url, headers={"Authorization": f"Bearer {app.state.access.secret}", **(headers or {})}, **kwargs)


fastapi.testclient.TestClient = AuthenticatedClient
