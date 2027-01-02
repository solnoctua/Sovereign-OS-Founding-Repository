"""ADR-0019 (PROPOSED): every /api route needs a token. Synthetic data only; the plain client carries none."""
import http.client
import json
from pathlib import Path
import re
import threading
import time

from fastapi import FastAPI, WebSocket
import pytest
from starlette.routing import Route
from starlette.websockets import WebSocketDisconnect
from starlette.testclient import TestClient as PlainClient     # deliberately not the authenticated one from conftest
import uvicorn

from sovereign import access
from sovereign.app import create_app

SECRET = "synthetic-server-secret-" + "x" * 20
STATIC = Path(access.__file__).parent / "static"


def TestClient(app, **kwargs):
    return PlainClient(app, base_url="http://127.0.0.1", **kwargs)


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def app(tmp_path):
    return create_app(str(tmp_path / "vault.db"), secret=SECRET)


@pytest.fixture
def client(app):
    return TestClient(app)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def routes(app):
    """Every registered path under /api with a concrete value for each parameter."""
    found = []

    def walk(items, prefix=""):
        for route in items:
            path = prefix + getattr(route, "path", "")
            if isinstance(route, Route):
                found.extend((method, re.sub(r"\{[^}]+\}", "x", path)) for method in route.methods)
            elif hasattr(route, "original_router"):      # FastAPI's lazily included routers
                walk(route.original_router.routes, prefix)
            else:                                        # a mount or websocket must not hide under /api
                assert not path.startswith("/api"), f"{route!r} is not covered by this test"
                walk(getattr(route, "routes", None) or [], path)
    walk(app.routes)
    return [(m, p) for m, p in found if p.startswith("/api")]


def test_every_registered_api_route_refuses_without_a_token(app, client):
    listed = routes(app)
    assert len(listed) > 25 and ("GET", "/api/export") in listed and ("POST", "/api/restore") in listed
    for method, path in listed:
        if (method, path) == ("POST", access.SESSION_PATH):
            continue
        for headers in ({}, bearer("wrong"), {"Authorization": SECRET}, {"Authorization": f"Basic {SECRET}"}, bearer("")):
            response = client.request(method, path, headers=headers)
            assert response.status_code == 401, (method, path, headers)
            assert SECRET not in response.text and response.headers["cache-control"] == "no-store"


def test_a_route_added_later_and_unknown_paths_are_covered(app, client):
    @app.get("/api/added-later")
    def added():
        return {"reached": True}
    assert client.get("/api/added-later").status_code == 401
    assert client.get("/api/added-later", headers=bearer(SECRET)).json() == {"reached": True}
    for path in ("/api", "/api/", "/api/none", "/%61pi/status", "/api%2Fstatus", "/api/session"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/none", headers=bearer(SECRET)).status_code == 404


def test_the_interface_itself_loads_without_a_token(client):
    for path in ("/", "/ui.js", "/ui.css", "/assets/access.js", "/playground", "/artifact-sandbox"):
        response = client.get(path)
        assert response.status_code == 200 and response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert SECRET not in response.text


def test_a_tag_or_navigation_request_without_an_origin_is_refused(client):
    assert client.get("/api/export", headers={"Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"}).status_code == 401
    assert client.get("/api/export", headers={"Sec-Fetch-Mode": "navigate"}).status_code == 401


def test_a_token_in_the_address_or_a_cookie_is_refused(client):
    for query in ("token", "access_token", "authorization", "code"):
        assert client.get(f"/api/status?{query}={SECRET}").status_code == 401
    assert client.get("/api/status", headers={"Cookie": f"token={SECRET}; Authorization=Bearer {SECRET}"}).status_code == 401


def test_a_code_works_once_and_gives_a_session_not_the_secret(client):
    code = access.one_time_code(SECRET)
    token = client.post("/api/session", json={"code": code}).json()["token"]
    assert token != SECRET and client.get("/api/status", headers=bearer(token)).status_code == 200
    replayed = client.post("/api/session", json={"code": code})
    assert replayed.status_code == 401 and "token" not in replayed.json()
    assert client.get("/api/status", headers=bearer(code)).status_code == 401


def test_an_expired_future_altered_or_foreign_code_is_refused(app, client):
    clock = app.state.access._clock = Clock()
    good = access.one_time_code(SECRET, clock.now)
    issued, nonce, signature = good.split(".")
    bad = [access.one_time_code(SECRET, clock.now - 61), access.one_time_code(SECRET, clock.now + 60),
           f"{int(issued) + 1}.{nonce}.{signature}", f"{issued}.{nonce}.{'0' * 64}", f"{issued}.{nonce}.", "a", ".",
           access.one_time_code("another-secret-" + "y" * 30, clock.now)]
    for code in bad:
        assert client.post("/api/session", json={"code": code}).status_code == 401, code
    clock.now += 60
    assert client.post("/api/session", json={"code": good}).status_code == 200


def test_wrong_codes_never_keep_the_owner_out(client):           # F-7
    for _ in range(200):
        assert client.post("/api/session", json={"code": "1.guess.0"}).status_code == 401
    assert client.post("/api/session", json={"code": access.one_time_code(SECRET)}).status_code == 200


@pytest.mark.parametrize("how", ["root_path", "mounted"])
def test_the_token_is_needed_whatever_the_root_path(app, how):   # F-2
    if how == "mounted":
        served = FastAPI()
        served.mount("/vela", app)
        client = TestClient(served)
    else:
        client = TestClient(app, root_path="/vela")
    for prefix in ("/vela", *([""] if how == "root_path" else [])):
        for method, path in (("GET", "/api/memories"), ("GET", "/api/export"), ("POST", "/api/memories"), ("GET", "/api/none")):
            assert client.request(method, prefix + path, json={"content": "x"} if method == "POST" else None).status_code == 401, (prefix, path)
        assert client.get(prefix + "/api/memories", headers=bearer(SECRET)).status_code == 200
        assert client.post(prefix + "/api/session", json={"code": access.one_time_code(SECRET)}).status_code == 200


def test_a_later_websocket_under_the_api_needs_a_token(app, client):    # F-13
    async def talk(socket: WebSocket):
        await socket.accept()
        await socket.send_text("open")
        await socket.close()
    app.add_api_websocket_route("/api/ws", talk)
    app.add_api_websocket_route("/api/session", talk)
    for path in ("/api/ws", "/api/session"):
        here = {"Host": "127.0.0.1"}
        for headers in (here, {**here, **bearer("wrong")}, {**here, **bearer(SECRET), "Origin": "http://127.0.0.1:9999"}, {**bearer(SECRET), "Host": "evil"}):
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(path, headers=headers) as socket:
                    socket.receive_text()
        with client.websocket_connect(path, headers={**here, **bearer(SECRET)}) as socket:
            assert socket.receive_text() == "open"


def test_a_refusal_and_a_session_prove_who_answered(client):
    nonce = "ab" * 32
    refused = client.get("/api/memories", headers={access.NONCE_HEADER: nonce})
    assert refused.status_code == 401 and refused.headers[access.PROOF_HEADER] == access.server_proof(SECRET, nonce)
    assert access.PROOF_HEADER not in client.get("/api/memories", headers={access.NONCE_HEADER: "x"}).headers
    code, _, key = access.link(SECRET, 8765).partition("#code=")[2].partition("&key=")
    session = client.post("/api/session", json={"code": code}).json()
    assert session["proof"] == access.server_proof(key, f"{session['token']}:{session['proof_key']}")     # F-16
    assert key not in str(session) and key != access.link_key(SECRET, access.one_time_code(SECRET))
    assert client.get(access.PROOF_PATH, headers={access.NONCE_HEADER: nonce}).status_code == 401
    assert client.get(access.PROOF_PATH, headers=bearer(session["token"])).status_code == 422
    proof = client.get(access.PROOF_PATH, headers={**bearer(session["token"]), access.NONCE_HEADER: nonce}).json()["proof"]
    assert proof == access.server_proof(session["proof_key"], nonce) and proof != refused.headers[access.PROOF_HEADER]


def test_a_session_ends_when_idle_and_with_the_server(app, client, tmp_path):
    clock = app.state.access._clock = Clock()
    token = client.post("/api/session", json={"code": access.one_time_code(SECRET, clock.now)}).json()["token"]
    clock.now += access.IDLE_SECONDS
    assert client.get("/api/status", headers=bearer(token)).status_code == 200      # use renews it
    clock.now += access.IDLE_SECONDS
    assert client.get("/api/status", headers=bearer(token)).status_code == 200
    clock.now += access.IDLE_SECONDS + 1
    assert client.get("/api/status", headers=bearer(token)).status_code == 401
    restarted = TestClient(create_app(str(tmp_path / "vault.db")))
    assert restarted.get("/api/status", headers=bearer(token)).status_code == 401


def test_open_sessions_are_bounded_and_drop_the_least_used():
    clock = Clock()
    guard = access.Access(SECRET, clock)
    tokens = []
    for _ in range(access.MAX_SESSIONS + 1):
        clock.now += 1
        tokens.append(guard.exchange(access.one_time_code(SECRET, clock.now)))
    assert not guard.allows(f"Bearer {tokens[0]}") and guard.allows(f"Bearer {tokens[1]}")


def test_without_a_configured_secret_the_app_makes_one_and_a_weak_one_is_refused(tmp_path, monkeypatch):
    for name in ("SOVEREIGN_AUTH", "SOVEREIGN_NO_AUTH", "SOVEREIGN_SECRET", "SOVEREIGN_TOKEN"):
        monkeypatch.setenv(name, "0")
    app = create_app(str(tmp_path / "a.db"))
    assert len(app.state.access.secret) >= 43 and app.state.access.secret != create_app(str(tmp_path / "b.db")).state.access.secret
    assert TestClient(app).get("/api/status").status_code == 401
    for weak in ("", "short"):
        with pytest.raises(ValueError):
            create_app(str(tmp_path / "c.db"), secret=weak)


def test_no_environment_variable_reaches_the_check():
    assert not re.search(r"environ|getenv", Path(access.__file__).read_text("utf-8"))


def test_host_and_origin_checks_stay_with_a_valid_token(client):
    for host in ("attacker.invalid", "127.0.0.1.attacker.invalid", "127.0.0.1:80/x?", "127.0.0.1:80@evil", "",
                 "testserver", "127.0.0.1:9999"):
        assert client.get("/api/status", headers={**bearer(SECRET), "Host": host}).status_code == 400, host
    for origin in ("https://attacker.invalid", "http://127.0.0.1:9999", "null", "http://testserver", "http://localhost",
                   "https://127.0.0.1", "http://127.0.0.1/"):
        assert client.get("/api/status", headers={**bearer(SECRET), "Origin": origin}).status_code == 403, origin
    foreign = client.post("/api/session", json={"code": access.one_time_code(SECRET)}, headers={"Origin": "http://127.0.0.1:9999"})
    assert foreign.status_code == 403
    for host in ("127.0.0.1", "127.0.0.1:80", "localhost"):
        own = {"Host": host, "Origin": f"http://{host.partition(':')[0]}"}
        assert client.get("/api/status", headers={**bearer(SECRET), **own}).status_code == 200, host


@pytest.mark.parametrize("address,status", [("127.0.0.1", 200), ("::1", 200), ("192.168.1.20", 403), ("0.0.0.0", 403)])
def test_a_request_that_arrived_on_another_interface_is_refused(app, address, status):
    async def moved(scope, receive, send):
        await app({**scope, "server": (address, 8765)}, receive, send)
    headers = {**bearer(SECRET), "Host": "127.0.0.1:8765"}
    assert TestClient(moved).get("/api/status", headers=headers).status_code == status


@pytest.fixture
def live(app):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(10)


def raw(port, method, path, headers, body=b""):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.putrequest(method, path, skip_host="Host" in headers)
    for name, value in headers.items():
        connection.putheader(name, value)
    connection.endheaders()
    if body:
        connection.send(body)
    response = connection.getresponse()
    result = response.status, response.read()
    connection.close()
    return result


def test_a_crafted_host_header_cannot_move_the_path_out_of_the_api(live):
    for host in (f"127.0.0.1:{live}/x?", f"127.0.0.1:{live}#", "127.0.0.1/ui.js?"):
        assert raw(live, "GET", "/api/status", {"Host": host})[0] == 400, host
        assert raw(live, "GET", "/api/status", {"Host": host, **bearer(SECRET)})[0] == 400, host


def test_every_write_is_bounded_over_a_real_connection(live):
    auth = {**bearer(SECRET), "Content-Type": "application/json"}
    too_large = str(access.MAX_WRITE_BYTES + 1)
    for method, path in (("POST", "/api/memories"), ("PUT", "/api/preferences"), ("PATCH", "/api/conversations/x"),
                         ("POST", "/api/ask"), ("POST", "/api/context/compile"), ("POST", "/api/files/read"), ("DELETE", "/api/claims/x")):
        assert raw(live, method, path, {**auth, "Content-Length": str(access.FILE_PATHS.get(path, access.MAX_WRITE_BYTES) + 1)})[0] == 413, (method, path)
        chunked = raw(live, method, path, {**auth, "Transfer-Encoding": "chunked"}, b"2\r\n{}\r\n0\r\n\r\n")
        assert chunked[0] == 411, (method, path)
        if method != "DELETE":                          # a DELETE without a body has no length to state
            assert raw(live, method, path, auth)[0] == 411, (method, path)
    assert raw(live, "POST", "/api/session", {"Content-Type": "application/json", "Content-Length": "4097"})[0] == 413
    assert raw(live, "DELETE", "/api/claims/x", bearer(SECRET))[0] == 404
    # Unauthenticated callers learn nothing about limits.
    assert raw(live, "POST", "/api/ask", {"Content-Type": "application/json", "Content-Length": too_large})[0] == 401


def test_malformed_lengths_are_refused_cleanly(client):
    for length in ("-1", "1e3", "\u00b2", "9" * 5000):
        response = client.post("/api/memories", content=b"{}",
                               headers={**bearer(SECRET), "Content-Type": "application/json", "Content-Length": length.encode("latin-1")})
        assert response.status_code == 400, length[:10]


def test_the_largest_conversation_the_compiler_accepts_fits(client):
    turn = "é" * 16_000
    history = [{"role": role, "content": turn, **({"provider": "kimi"} if role == "assistant" else {})}
               for role in ("user", "assistant")] * 32
    body = json.dumps({"question": turn, "conversation": {"history": history}})     # ASCII-escaped: 6 bytes a character
    assert len(body) > 6_000_000
    response = client.post("/api/context/compile", content=body, headers={**bearer(SECRET), "Content-Type": "application/json"})
    assert response.status_code == 200


def test_the_interface_calls_the_api_only_through_the_one_helper():
    for path in STATIC.glob("*.js"):
        text = path.read_text("utf-8")
        bare = re.findall(r"(?<![\w.])fetch\(|XMLHttpRequest|EventSource|WebSocket|sendBeacon|location\.href\s*=", text)
        # access.js: opening a session, its proof, the request itself and the count of removals, and (ADR-0032) one helper for a phone's three doors.
        assert len(bare) == (5 if path.name == "access.js" else 0), (path.name, bare)
    for page in STATIC.glob("*.html"):
        text = page.read_text("utf-8")
        assert not re.search(r"""(?:href|src|action)=["']/api""", text)
        assert text.index("/assets/access.js") < text.index("/assets/model-selector.js")
