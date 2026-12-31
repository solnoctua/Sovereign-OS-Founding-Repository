"""ADR-0032 (PROPOSED): what gets a phone in, and everything that must not. Synthetic keys and names only."""
import hashlib
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
import pytest
from starlette.testclient import TestClient     # carries no token

from sovereign import access, local, phone
from sovereign.app import create_app

HOST, LOGIN = "synthetic-mac.example-net.ts.net", "owner@example.test"
SECRET = "synthetic-server-secret-" + "x" * 20
SERVE = {"Host": HOST, "X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST, "X-Forwarded-For": "100.64.0.2",
         "Tailscale-User-Login": LOGIN}


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


class Passkey:
    """What an iPhone does, with a key made here."""

    def __init__(self, host=HOST):
        self.key, self.id, self.host = ec.generate_private_key(ec.SECP256R1()), os.urandom(20), host
        self.flags, self.origin = 0x05, f"https://{host}"

    def _client(self, kind, code, **extra):
        return json.dumps({"type": kind, "challenge": phone.encode(code.encode()), "origin": self.origin,
                           "crossOrigin": False, **extra}).encode()

    def _head(self, flags):
        return hashlib.sha256(self.host.encode()).digest() + bytes([flags]) + bytes(4)

    def create(self, code, name="iPhone", kind="webauthn.create"):
        n = self.key.public_key().public_numbers()
        cose = (b"\xa5\x01\x02\x03\x26\x20\x01\x21\x58\x20" + n.x.to_bytes(32, "big") + b"\x22\x58\x20" + n.y.to_bytes(32, "big"))
        data = self._head(self.flags | 0x40) + bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cose
        return {"code": code, "name": name, "client_data": phone.encode(self._client(kind, code)),
                "authenticator_data": phone.encode(data)}

    def get(self, code, kind="webauthn.get", **extra):
        client, head = self._client(kind, code, **extra), self._head(self.flags)
        signature = self.key.sign(head + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"code": code, "credential": phone.encode(self.id), "client_data": phone.encode(client),
                "authenticator_data": phone.encode(head), "signature": phone.encode(signature)}


@pytest.fixture
def phones(tmp_path):
    folder = tmp_path / "state"
    folder.mkdir(mode=0o700)
    found = phone.Phones(folder / phone.FILE)
    found.turn_on(HOST, LOGIN)
    return found


@pytest.fixture
def app(tmp_path, phones):
    made = create_app(str(tmp_path / "vault.db"), secret=SECRET, phones=phones)
    made.state.access._clock = Clock()
    return made


@pytest.fixture
def client(app):
    return TestClient(app, base_url=f"https://{HOST}", headers=dict(SERVE))


@pytest.fixture
def computer(app):
    return TestClient(app, base_url="http://127.0.0.1")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def pair_code(app):
    link = access.pair_link(SECRET, HOST)
    return access.one_time_code(SECRET, app.state.access._clock(), "pair-phone") if link else None


def paired(app, client):
    key = Passkey()
    answer = client.post(phone.PAIR_PATH, json=key.create(pair_code(app)))
    assert answer.status_code == 200, answer.text
    return key, answer.json()["token"]


def challenge(client):
    return client.post(phone.CHALLENGE_PATH, json={}).json()["challenge"]


def test_pair_use_unlock_and_remove(app, client, phones):
    key, token = paired(app, client)
    assert client.get("/api/status", headers=bearer(token)).status_code == 200
    assert client.post(phone.CHALLENGE_PATH, json={}).json()["credentials"] == [phone.encode(key.id)]
    again = client.post(phone.UNLOCK_PATH, json=key.get(challenge(client)))
    assert again.status_code == 200
    device = phones.current()["devices"][0]
    assert phone.Phones(phones.path).remove(device["id"])                # another process: the terminal
    for held in (token, again.json()["token"]):                           # open sessions end at their next request
        assert client.get("/api/status", headers=bearer(held)).status_code == 401
    assert client.post(phone.UNLOCK_PATH, json=key.get(challenge(client))).status_code == 401
    assert (phones.path.stat().st_mode & 0o777) == 0o600
    assert "PRIVATE" not in phones.path.read_text("utf-8")


def test_the_pairing_answer_proves_it_came_from_this_sovereign(app, client):
    code = pair_code(app)
    answer = client.post(phone.PAIR_PATH, json=Passkey().create(code)).json()
    assert answer["proof"] == access.server_proof(access.link_key(SECRET, code), f"{answer['token']}:{answer['proof_key']}")


@pytest.mark.parametrize("change", [
    {"Tailscale-User-Login": "someone-else@example.test"}, {"Tailscale-User-Login": ""}, {"X-Forwarded-Proto": "http"},
    {"Tailscale-Funnel-Request": "?1"}, {"Host": "other.example-net.ts.net"}, {"Host": HOST + ":443"},
    {"Host": HOST + "."}, {"Host": HOST.upper()}, {"Origin": "https://evil.example"}, {"Origin": f"http://{HOST}"}])
def test_nothing_answers_outside_the_exact_channel(app, client, change):
    key, token = paired(app, client)
    for method, path in (("GET", "/api/status"), ("GET", "/"), ("POST", phone.CHALLENGE_PATH)):
        refused = client.request(method, path, headers={**bearer(token), **change}, json={} if method == "POST" else None)
        assert refused.status_code in (400, 403), (path, change, refused.status_code)
        assert LOGIN not in refused.text and SECRET not in refused.text


def test_a_public_funnel_request_without_an_account_is_refused(app):
    outside = TestClient(app, base_url=f"https://{HOST}", headers={k: v for k, v in SERVE.items() if "User" not in k})
    assert outside.get("/").status_code == 403


def test_each_session_works_only_where_it_was_opened(app, client, computer):
    _, token = paired(app, client)
    local = app.state.access.open()
    assert computer.get("/api/status", headers=bearer(local)).status_code == 200
    assert computer.get("/api/status", headers=bearer(token)).status_code == 401
    assert client.get("/api/status", headers=bearer(local)).status_code == 401
    assert client.get("/api/status", headers=bearer(SECRET)).status_code == 401       # the launcher's secret, on a phone
    code = access.one_time_code(SECRET, app.state.access._clock())
    assert client.post(access.SESSION_PATH, json={"code": code}).status_code == 401   # the computer's link, on a phone
    for path in phone.OPENING_PATHS:                                                  # the phone's doors, on the computer
        assert computer.post(path, json={}).status_code == 401


def test_the_computer_address_refuses_anything_that_was_forwarded(computer):
    for name, value in SERVE.items():
        if name != "Host":
            assert computer.get("/", headers={name: value}).status_code == 403, name


def test_backups_stay_on_the_computer(app, client):
    _, token = paired(app, client)
    for method, path in (("GET", "/api/export"), ("GET", "/api/export?conversations=false"), ("POST", "/api/import"),
                         ("POST", "/api/restore"), ("GET", "/api/export/"), ("GET", "/%61pi/export")):
        assert client.request(method, path, headers=bearer(token), json={} if method == "POST" else None).status_code == 403, path


def test_a_pairing_code_works_once_and_for_five_minutes(app, client, phones):
    code = pair_code(app)
    assert client.post(phone.PAIR_PATH, json=Passkey().create(code)).status_code == 200
    assert client.post(phone.PAIR_PATH, json=Passkey().create(code)).status_code == 401
    late = pair_code(app)
    app.state.access._clock.now += phone.PAIR_SECONDS + 1
    assert client.post(phone.PAIR_PATH, json=Passkey().create(late)).status_code == 401
    now = app.state.access._clock()
    for wrong in (access.one_time_code(SECRET, now), access.one_time_code(SECRET, now, "unlock-phone"),
                  access.one_time_code("y" * 40, now, "pair-phone"), "a.b.c", "x"):
        assert client.post(phone.PAIR_PATH, json=Passkey().create(wrong)).status_code == 401
    assert len(phones.current()["devices"]) == 1


def test_an_unlock_must_be_fresh_verified_and_signed_by_a_paired_phone(app, client):
    key, _ = paired(app, client)
    used = key.get(challenge(client))
    assert client.post(phone.UNLOCK_PATH, json=used).status_code == 200
    bad = {"replayed": used}
    stranger = Passkey()
    bad["not paired"] = stranger.get(challenge(client))
    stranger.id = key.id
    bad["another key under a paired id"] = stranger.get(challenge(client))
    bad["wrong type"] = key.get(challenge(client), kind="webauthn.create")
    bad["in another site's frame"] = key.get(challenge(client), crossOrigin=True)
    signed = key.get(challenge(client))
    bad["signature moved to another challenge"] = {**signed, "code": challenge(client)}
    now = app.state.access._clock()
    bad["a code for something else"] = key.get(access.one_time_code(SECRET, now))
    bad["an old challenge"] = key.get(access.one_time_code(SECRET, now - 61, "unlock-phone"))
    bad["a made-up challenge"] = key.get(access.one_time_code("y" * 40, now, "unlock-phone"))
    key.flags = 0x01
    bad["no Face ID"] = key.get(challenge(client))
    key.flags, key.origin = 0x05, "https://evil.example"
    bad["another site"] = key.get(challenge(client))
    key.origin, key.host = f"https://{HOST}", "evil.example"
    bad["a passkey for another site"] = key.get(challenge(client))
    for why, body in bad.items():
        answer = client.post(phone.UNLOCK_PATH, json=body)
        assert answer.status_code == 401 and "token" not in answer.json(), why


def test_a_new_passkey_must_be_verified_and_well_formed(app, client, phones):
    code = pair_code(app)
    weak, elsewhere = Passkey(), Passkey("evil.example")
    weak.flags = 0x01
    good = Passkey().create(code)
    data = bytearray(phone.decode(good["authenticator_data"]))
    off_curve = bytes(data[:-1] + bytes([data[-1] ^ 1]))
    huge = bytes(data[:53] + b"\xff\xff" + data[55:])
    for body in (weak.create(code), elsewhere.create(code), Passkey().create(code, kind="webauthn.get"),
                 *({**good, "authenticator_data": phone.encode(d)} for d in (off_curve, huge, bytes(data[:60]), b"x", bytes(200)))):
        assert client.post(phone.PAIR_PATH, json=body).status_code == 401
    assert client.post(phone.PAIR_PATH, json={**good, "name": "\x1b[2J"}).status_code == 422       # printed in a terminal
    assert phones.current()["devices"] == []
    assert client.post(phone.PAIR_PATH, json=good).status_code == 200                              # failures used nothing up


def test_a_phone_session_ends_sooner(app, client):
    clock = app.state.access._clock
    _, token = paired(app, client)
    for _ in range(int(access.PHONE_MAX_SECONDS / 1500)):
        clock.now += 1500
        assert client.get("/api/status", headers=bearer(token)).status_code == 200
    clock.now += 1500
    assert client.get("/api/status", headers=bearer(token)).status_code == 401        # twelve hours, however busy
    _, token = paired(app, client)
    clock.now += access.PHONE_IDLE_SECONDS + 1
    assert client.get("/api/status", headers=bearer(token)).status_code == 401


def test_off_damaged_or_exposed_means_closed(app, client, phones, tmp_path):
    _, token = paired(app, client)
    kept = phones.path.read_text("utf-8")
    for spoil in (lambda: phones.path.write_text("{", "utf-8"), lambda: phones.path.write_text(kept.replace(HOST, "*"), "utf-8"),
                  lambda: phones.path.write_text('{"host": "a.b", "login": "", "devices": []}', "utf-8"),
                  lambda: phones.path.chmod(0o644), phones.path.unlink):
        spoil()
        assert client.get("/api/status", headers=bearer(token)).status_code == 400
        phones.path.unlink(missing_ok=True)
        phone.private_files.write_private(phones.path, kept)
        assert client.get("/", headers=dict(SERVE)).status_code == 200
    phones.turn_off()
    assert client.get("/").status_code == 400
    plain = TestClient(create_app(str(tmp_path / "other.db")), base_url=f"https://{HOST}", headers=dict(SERVE))
    assert plain.get("/").status_code == 400                                          # an app without phone support


def test_another_address_or_account_starts_without_phones(app, client, phones):
    paired(app, client)
    phones.turn_on(HOST, LOGIN)
    assert len(phones.current()["devices"]) == 1
    phones.turn_on(HOST, "new@example.test")
    assert phones.current()["devices"] == []


def test_the_number_of_phones_is_bounded(app, client, phones):
    for _ in range(phone.MAX_PHONES):
        paired(app, client)
    assert client.post(phone.PAIR_PATH, json=Passkey().create(pair_code(app))).status_code == 401
    assert len(phones.current()["devices"]) == phone.MAX_PHONES


def test_pictures_load_only_from_the_icon_folder(client, computer, phones):
    policy = "Content-Security-Policy"
    assert f"img-src https://{HOST}/assets/icons/; " in client.get("/").headers[policy]
    local = computer.get("/")
    assert local.status_code == 200 and f"img-src http://{local.request.url.netloc.decode()}/assets/icons/; " in local.headers[policy]
    assert client.get("/assets/app.webmanifest").headers["content-type"].startswith("application/manifest+json")
    phones.turn_off()
    assert "img-src 'none'; " in client.get("/").headers[policy]


def test_local_only_mode_refuses_the_phone_and_keeps_the_computer(tmp_path, app, client, phones, monkeypatch):
    _, token = paired(app, client)
    assert client.get("/api/status", headers=bearer(token)).status_code == 200
    monkeypatch.setattr(local, "active", lambda: True)         # started again: Serve still runs, the phone is still paired
    monkeypatch.setattr(local, "activate", lambda *_: None)    # the real one would last for this whole test process
    app = create_app(str(tmp_path / "other.db"), secret=SECRET, phones=phones)
    client = TestClient(app, base_url=f"https://{HOST}", headers=dict(SERVE))
    computer = TestClient(app, base_url="http://127.0.0.1")
    for path in ("/", "/api/status"):
        refused = client.get(path, headers=bearer(token))
        assert refused.status_code == 403 and "local-only" in refused.text
    assert computer.get("/api/status", headers=bearer(app.state.access.open())).status_code == 200
