"""ChatGPT plan usage through Sign in with ChatGPT (ADR-0018, PROPOSED). Synthetic data and a synthetic OpenAI.

OpenAI's endpoints are replaced by an in-process transport that behaves as the documentation describes
(developers.openai.com/siwc/token-sharing-open-source, read 2026-12-30). No test reaches the network.
"""
import asyncio
import json
import os
import stat
import threading
import time
import urllib.parse
import urllib.request

import httpx
import pytest

jwt = pytest.importorskip("jwt")
rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")

from sovereign import chatgpt, providers   # noqa: E402

CLIENT = "oaiapp_synthetic"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "k1", "use": "sig", "alg": "RS256"}


class OpenAI:
    """What the documented endpoints answer, with everything a test needs to steer and inspect."""
    def __init__(self):
        self.requests, self.nonce, self.refreshes = [], None, 0
        self.scope = "chatgpt.tokens.use.direct email offline_access openid profile resource.invoke"
        self.signing_key, self.subject, self.refresh_error, self.stream = KEY, "sub-1", None, None

    def id_token(self):
        now = int(time.time())
        return jwt.encode({"iss": chatgpt.ISSUER, "aud": CLIENT, "sub": self.subject, "email": "person@example.com",
                           "iat": now, "exp": now + 600, "nonce": self.nonce}, self.signing_key, "RS256",
                          headers={"kid": "k1"})

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url, form = str(request.url), dict(urllib.parse.parse_qsl(request.content.decode()))
        if url == chatgpt.DISCOVERY:
            return httpx.Response(200, json={"issuer": chatgpt.ISSUER, "jwks_uri": "https://auth.openai.com/jwks",
                                             "revocation_endpoint": "https://auth.openai.com/revoke"})
        if url == "https://auth.openai.com/jwks":
            return httpx.Response(200, json={"keys": [JWK]})
        if url == "https://auth.openai.com/revoke":
            return httpx.Response(200)
        if url == chatgpt.TOKEN and form["grant_type"] == "authorization_code":
            assert form["client_id"] == CLIENT and form["resource"] == chatgpt.RESOURCE and form["code"] == "the-code"
            return httpx.Response(200, json={"access_token": "access-1", "refresh_token": "refresh-1",
                                             "id_token": self.id_token(), "token_type": "Bearer", "expires_in": 3600,
                                             "scope": self.scope})
        if url == chatgpt.TOKEN and form["grant_type"] == "refresh_token":
            if self.refresh_error:
                return httpx.Response(400, json={"error": self.refresh_error})
            self.refreshes += 1
            assert form["client_id"] == CLIENT and "scope" not in form
            return httpx.Response(200, json={"access_token": f"access-{self.refreshes + 1}", "expires_in": 3600,
                                             "refresh_token": f"refresh-{self.refreshes + 1}", "token_type": "Bearer"})
        if url == chatgpt.MODELS:
            return httpx.Response(200, json={"models": [{"slug": "gpt-plan-a", "visibility": "list"},
                                                        {"slug": "gpt-hidden", "visibility": "hide"}]})
        if url == chatgpt.RESPONSES:
            return self.stream(request)
        return httpx.Response(404)


@pytest.fixture
def openai(monkeypatch, tmp_path):
    fake = OpenAI()
    monkeypatch.setenv("SOVEREIGN_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(chatgpt, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handle)))
    monkeypatch.setattr(chatgpt, "PORTS", (0,))
    return fake


def browser(fake, **answer):
    """The person's browser: follows the authorization address and returns to the loopback callback."""
    def visit(url):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        fake.authorize, fake.nonce = query, query["nonce"]
        reply = {"code": "the-code", "state": query["state"], "client_id": CLIENT, **answer}
        target = query["redirect_uri"] + "?" + urllib.parse.urlencode({k: v for k, v in reply.items() if v is not None})
        threading.Thread(target=lambda: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(target).read(),
                         daemon=True).start()
    return visit


def sign_in(fake, **answer):
    return chatgpt.login(open_browser=browser(fake, **answer), timeout=10, announce=lambda *_: None)


def test_first_sign_in_registers_validates_and_saves_a_private_record(openai, tmp_path):
    result = sign_in(openai)
    assert result == {"signed_in": True, "email": "person@example.com", "plan_use_granted": True,
                      "models": ["gpt-plan-a"], "usage_page": chatgpt.USAGE_PAGE}
    sent = openai.authorize
    assert sent["client_id"] == "dynamic_agent_client" and sent["agent_name_hint"] == "Sovereign"
    assert sent["ext_agent_host_id"].startswith("urn:uuid:") and sent["code_challenge_method"] == "S256"
    assert sent["resource"] == chatgpt.RESOURCE and "chatgpt.tokens.use.direct" in sent["scope"]
    redirect = urllib.parse.urlsplit(sent["redirect_uri"])
    assert (redirect.scheme, redirect.hostname, redirect.path) == ("http", "127.0.0.1", "/auth/callback")
    file = tmp_path / "state" / "chatgpt-signin.json"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and stat.S_IMODE(file.parent.stat().st_mode) == 0o700
    record = json.loads(file.read_text())
    assert record["client_id"] == CLIENT and record["subject"] == "sub-1"       # the issued id, never the entry point
    assert sorted(p.name for p in file.parent.iterdir()) == ["chatgpt-signin.json", "chatgpt-signin.lock"]


def test_returning_sign_in_reuses_the_registration_and_refuses_another_account(openai):
    sign_in(openai)
    host = chatgpt.load()["ext_agent_host_id"]
    sign_in(openai, client_id=None)                                   # a reauthorization callback may omit client_id
    again = openai.authorize
    assert again["client_id"] == CLIENT and "agent_name_hint" not in again and again["ext_agent_host_id"] == host
    assert again["login_hint"] == "person@example.com" and again["id_token_hint"]
    openai.subject = "someone-else"
    with pytest.raises(chatgpt.SignInError, match="different ChatGPT account"):
        sign_in(openai, client_id=None)
    assert chatgpt.load()["subject"] == "sub-1"
    with pytest.raises(chatgpt.SignInError, match="different registration"):
        sign_in(openai, client_id="oaiapp_other")


@pytest.mark.parametrize("change, answer, message", [
    ("none", {"state": "forged"}, "did not match this attempt"),
    ("none", {"error": "access_denied", "code": None}, "was not authorized"),
    ("none", {"client_id": None}, "Registration was not completed"),
    ("wrong_key", {}, "did not pass validation"),
    ("no_plan", {}, "plan use was not granted"),
])
def test_a_sign_in_that_does_not_validate_saves_no_token(openai, change, answer, message):
    if change == "wrong_key":
        openai.signing_key = OTHER_KEY
    if change == "no_plan":
        openai.scope = "email offline_access openid profile"
    with pytest.raises(chatgpt.SignInError, match=message):
        sign_in(openai, **answer)
    assert "access_token" not in chatgpt.load() and chatgpt.identity() == ""


def test_a_forged_nonce_is_refused(openai):
    visit = browser(openai)

    def forged(url):
        visit(url)
        openai.nonce = "not-the-nonce"
    with pytest.raises(chatgpt.SignInError, match="did not pass validation"):
        chatgpt.login(open_browser=forged, timeout=10, announce=lambda *_: None)


def test_the_access_token_is_renewed_near_expiry_and_a_dead_session_asks_for_sign_in(openai):
    sign_in(openai)
    assert chatgpt.access_token() == "access-1" and openai.refreshes == 0
    record = chatgpt.load()
    chatgpt.save({**record, "saved_at": int(time.time()) - 3590})                # ten seconds left
    assert chatgpt.access_token() == "access-2"
    renewed = chatgpt.load()
    assert renewed["refresh_token"] == "refresh-2" and renewed["scopes"] == record["scopes"]   # rotated together
    chatgpt.save({**renewed, "saved_at": 0})
    openai.refresh_error = "refresh_token_reused"
    with pytest.raises(chatgpt.SignInError, match="expired"):
        chatgpt.access_token()
    left = chatgpt.load()
    assert "access_token" not in left and "refresh_token" not in left and left["client_id"] == CLIENT


def test_sign_out_revokes_and_keeps_only_the_registration(openai):
    sign_in(openai)
    assert chatgpt.logout() == {"signed_out": True, "revocation_confirmed": True}
    revoke = next(r for r in openai.requests if str(r.url).endswith("/revoke"))
    assert dict(urllib.parse.parse_qsl(revoke.content.decode())) == {
        "token": "refresh-1", "token_type_hint": "refresh_token", "client_id": CLIENT}
    left = chatgpt.load()
    assert set(left) & {"access_token", "refresh_token", "id_token"} == set() and left["client_id"] == CLIENT
    assert chatgpt.status()["signed_in"] is False


def test_a_sign_in_file_others_can_read_is_refused_and_reading_never_creates_anything(openai, tmp_path):
    assert chatgpt.load() == {} and not (tmp_path / "state").exists()
    sign_in(openai)
    os.chmod(tmp_path / "state" / "chatgpt-signin.json", 0o644)
    with pytest.raises(chatgpt.SignInError, match="0600"):
        chatgpt.load()
    assert chatgpt.identity() == ""


MESSAGES = [{"role": "system", "content": "SYSTEM-FROM-COMPILER"}, {"role": "user", "content": "first"},
            {"role": "assistant", "content": "answer"}, {"role": "user", "content": "second"}]


def sse(*events):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode()


@pytest.fixture
def route(openai, monkeypatch):
    monkeypatch.setenv("SOVEREIGN_CHATGPT_SUBSCRIPTION", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-api-key-that-must-never-be-used")
    for name in ("CHATGPT_SUBSCRIPTION_MODEL", "CHATGPT_SUBSCRIPTION_MODELS"):
        monkeypatch.delenv(name, raising=False)
    sign_in(openai)
    seen = {}

    def handler(request):
        seen["request"] = request
        return openai.stream(request)
    real = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler)))
    openai.stream = lambda request: httpx.Response(200, content=sse(
        {"type": "response.output_text.delta", "delta": "Hello."},
        {"type": "response.completed", "response": {"status": "completed", "model": "gpt-plan-a",
                                                    "usage": {"input_tokens": 5, "output_tokens": 2}}}))
    return seen


def run(stream=True):
    profile = providers.resolve_profile("chatgpt-subscription", None, stream, {}, False)

    async def collect():
        return [e async for e in providers.generate("chatgpt-subscription", MESSAGES, profile=profile, stream=True)]
    return profile, asyncio.run(collect())


def test_a_plan_request_follows_openais_rules_and_uses_the_sign_in_never_the_api_key(route):
    listed = next(p for p in providers.available() if p["id"] == "chatgpt-subscription")
    assert listed["ready"] and listed["billing"] == "subscription" and listed["default_model"] == "gpt-plan-a"
    profile, events = run()
    assert [e["text"] for e in events if e["type"] == "delta"] == ["Hello."] and events[-1]["reported_model"] == "gpt-plan-a"
    request = route["request"]
    assert str(request.url) == "https://api.openai.com/v1/responses"
    assert request.headers["authorization"] == "Bearer access-1"                       # the sign-in, not the API key
    body = json.loads(request.content)
    assert body == providers.payload(profile, MESSAGES)                                 # exactly the previewed body
    assert body["store"] is False and body["stream"] is True and body["instructions"] == "SYSTEM-FROM-COMPILER"
    assert [m["role"] for m in body["input"]] == ["user", "assistant", "user"]         # no system item
    assert not set(body) & {"max_output_tokens", "temperature", "metadata", "user", "previous_response_id", "tools"}


def test_a_plan_limit_or_a_lost_sign_in_ends_the_request_without_another_route(route, openai):
    openai.stream = lambda request: httpx.Response(429, json={"error": {"code": "usage_limit_reached"}})
    with pytest.raises(providers.ProviderError) as limited:
        run()
    assert limited.value.code == "rate_limit" and str(route["request"].url) == chatgpt.RESPONSES
    profile = providers.resolve_profile("chatgpt-subscription", None, True, {}, False)
    chatgpt.logout()
    with pytest.raises(providers.ProviderError) as changed:        # a different sign-in state needs a new approval

        async def collect():
            return [e async for e in providers.generate("chatgpt-subscription", MESSAGES, profile=profile, stream=True)]
        asyncio.run(collect())
    assert changed.value.code == "configuration_changed"
    assert not next(p for p in providers.available() if p["id"] == "chatgpt-subscription")["ready"]


def test_the_route_is_off_by_default_and_touches_nothing(openai, monkeypatch, tmp_path):
    monkeypatch.delenv("SOVEREIGN_CHATGPT_SUBSCRIPTION", raising=False)
    listed = next(p for p in providers.available() if p["id"] == "chatgpt-subscription")
    assert not listed["ready"] and not (tmp_path / "state").exists()
    profile = {"transport": "responses_chatgpt", "stream": False, "model": "m", "options": {}}
    with pytest.raises(ValueError, match="streamed"):
        providers.payload(profile, MESSAGES)


def test_effort_is_offered_and_sent_as_the_responses_reasoning_setting(route):
    listed = next(p for p in providers.available() if p["id"] == "chatgpt-subscription")
    assert listed["models"][0]["capabilities"]["reasoning_efforts"] == ["low", "medium", "high"]
    profile = providers.resolve_profile("chatgpt-subscription", None, True, {"reasoning_effort": "high"}, False)
    assert providers.payload(profile, MESSAGES)["reasoning"] == {"effort": "high"}
    with pytest.raises(ValueError):
        providers.resolve_profile("chatgpt-subscription", None, True, {"reasoning_effort": "extreme"}, False)
