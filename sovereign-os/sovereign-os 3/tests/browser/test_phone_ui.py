"""ADR-0032 (PROPOSED) in a real browser at iPhone size: pairing, Face ID, a lost connection. Chromium with a virtual
passkey device stands in for the iPhone, and a small HTTPS forwarder for Tailscale Serve. Synthetic data only."""
import asyncio
import base64
import datetime
import hashlib
import http.client
import http.server
import json
import os
import ssl
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import pytest

from sovereign import providers
from test_chat_ui import PORT, approve, expect, server, shot, sync_api
from test_operational_ui import streamed
from sovereign import access, phone

HOST, LOGIN = "synthetic-mac.example-net.ts.net", "owner@example.test"
IPHONE = {"viewport": {"width": 390, "height": 664}, "screen": {"width": 390, "height": 844}, "is_mobile": True,
          "has_touch": True, "device_scale_factor": 2, "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"}


class Forwarder(http.server.BaseHTTPRequestHandler):
    """Tailscale Serve as its source describes it: same Host, its own identity headers in place of the caller's."""
    protocol_version = "HTTP/1.1"

    def forward(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0)) or None
        headers = {k: v for k, v in self.headers.items() if not k.lower().startswith(("tailscale-", "x-forwarded-"))}
        headers |= {"X-Forwarded-Proto": "https", "X-Forwarded-Host": self.headers["host"], "X-Forwarded-For": "100.64.0.2",
                    "Tailscale-User-Login": LOGIN, "Connection": "close"}
        upstream = http.client.HTTPConnection("127.0.0.1", PORT)
        self.close_connection = True
        try:
            upstream.request(self.command, self.path, body, headers)
            self.server.open.append(self.connection)
            answer = upstream.getresponse()
            self.send_response(answer.status)
            for k, v in answer.getheaders():
                if k.lower() not in ("transfer-encoding", "connection", "date", "server"):
                    self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            while chunk := answer.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (OSError, http.client.HTTPException, ValueError):
            pass
        finally:
            upstream.close()
    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = forward

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])
    now = datetime.datetime.now(datetime.timezone.utc)
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), False).sign(key, hashes.SHA256()))
    path = tmp_path_factory.mktemp("tls") / "both.pem"
    path.write_bytes(made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return path, base64.b64encode(hashlib.sha256(spki).digest()).decode()


@pytest.fixture
def tunnel(certificate):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Forwarder)
    server.open = []
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate[0])
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def iphone(tunnel, certificate, tmp_path):
    with sync_api.sync_playwright() as p:
        # A profile folder, because Chromium honours the certificate pin only with one.
        context = p.chromium.launch_persistent_context(str(tmp_path / "profile"), args=[
            f"--host-resolver-rules=MAP {HOST}:443 127.0.0.1:{tunnel.server_port}",
            f"--ignore-certificate-errors-spki-list={certificate[1]}", "--no-proxy-server"],
            # The name exists only in the rule above, so a proxy set for this machine must not be asked for it.
            env={k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}, **IPHONE)
        page = context.pages[0]
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.errors.append(m.text)
                if m.type == "error" and not m.text.startswith("Failed to load resource") else None)
        cdp = context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        page.face = cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
            "isUserVerified": True, "automaticPresenceSimulation": True}})["authenticatorId"]
        page.cdp = cdp
        yield page
        context.close()


@pytest.fixture
def phones(streamed, tmp_path):
    folder = tmp_path / "state"
    folder.mkdir(mode=0o700)
    found = phone.Phones(folder / phone.FILE)
    found.turn_on(HOST, LOGIN)
    streamed["app"].state.access.phones = found
    streamed["phones"] = found
    return found


LOADS = """src=>new Promise(done=>{addEventListener('securitypolicyviolation',()=>done('blocked'),{once:true});
    const i=new Image();i.onload=()=>done(true);i.onerror=()=>setTimeout(()=>done('missing'),200);i.src=src})"""


def open_paired(page, server):
    page.goto(access.pair_link(server["app"].state.access.secret, HOST))
    expect(page.locator("#locked h1")).to_have_text("Pair this phone")
    assert "pair=" not in page.url
    page.click("#phone-unlock")
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator("#provider")).to_have_value("openai")


def say(page, text):
    page.fill("#message", text)
    page.press("#message", "Enter")                                      # an iPhone keyboard has no Shift+Enter
    assert page.input_value("#message") == text + "\n"
    page.click("#send")


def cut(tunnel):
    for connection in tunnel.open:
        try:
            connection.shutdown(2)
        except OSError:
            pass
    tunnel.open.clear()


def fits(page):
    box = page.locator("#composer").bounding_box()
    assert box is None or box["y"] + box["height"] <= page.viewport_size["height"], "the message box is cut off"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "the page scrolls sideways"


def test_pair_reload_unlock_and_removal(iphone, streamed, phones):
    page = iphone
    page.goto(f"https://{HOST}/")
    page.click("#phone-unlock")
    expect(page.locator("#locked-note")).to_contain_text("No phone is paired")
    shot(page, "phone-locked")
    open_paired(page, streamed)
    fits(page)
    shot(page, "phone-empty")
    assert page.evaluate("[localStorage.length, sessionStorage.length, document.cookie]") == [0, 0, ""]
    page.reload()
    expect(page.locator("#locked h1")).to_have_text("Locked")
    page.cdp.send("WebAuthn.setUserVerified", {"authenticatorId": page.face, "isUserVerified": False})
    page.click("#phone-unlock")
    expect(page.locator("#locked-note")).to_contain_text("Face ID was cancelled", timeout=15000)
    page.cdp.send("WebAuthn.setUserVerified", {"authenticatorId": page.face, "isUserVerified": True})
    page.click("#phone-unlock")
    expect(page.locator("#locked")).to_be_hidden()
    page.click("#toggle-sidebar")
    page.click(".nav[data-view=memory]")
    for hidden in ("#export", "#import", "#restore", "#import-file"):
        expect(page.locator(hidden)).to_be_hidden()
    page.wait_for_timeout(300)                                           # the drawer slides away
    fits(page)
    shot(page, "phone-memory")
    page.locator("#memory-view .phone-menu").click()
    page.click(".nav[data-view=chat]")
    expect(page.locator("#composer")).to_be_visible()                    # and back
    page.click("#toggle-sidebar")
    page.click(".nav[data-view=memory]")
    phones.remove(phones.current()["devices"][0]["id"])
    page.evaluate("()=>{refresh().catch(()=>{})}")                       # whatever it asks for next
    expect(page.locator("#locked")).to_be_visible()
    page.click("#phone-unlock")
    expect(page.locator("#locked-note")).to_contain_text("No phone is paired")
    assert page.errors == []


def test_a_reply_survives_a_cut_connection(iphone, streamed, phones, tunnel, monkeypatch):
    page = iphone
    open_paired(page, streamed)
    say(page, "HOLD-STREAM a synthetic question")
    fits(page)
    shot(page, "phone-review")
    approve(page)
    expect(page.locator(".streaming .mixed-response")).to_contain_text("synthetic reply")
    cut(tunnel)
    page.wait_for_timeout(300)
    assert not streamed["cancelled"].is_set()
    expect(page.locator(".streaming .mixed-response")).to_contain_text("synthetic reply")
    assert page.evaluate("activeChat().turns[0].status") == "sending"
    assert page.evaluate("activeChat().turns[0].link!=null||activeChat().turns[0].waiting")
    page.get_by_role("button", name="Stop generation").click()
    assert streamed["cancelled"].wait(5) and len(streamed["calls"]) == 1
    assert page.errors == []


@pytest.fixture
def slow(streamed, monkeypatch):
    """A provider that finishes only when told to."""
    go = threading.Event()
    go.calls = []

    async def events(p, m, profile):
        go.calls.append(p)
        yield {"type": "delta", "text": "A slow synthetic start. "}
        while not go.is_set():
            await asyncio.sleep(0.02)
        yield {"type": "delta", "text": "And its **end**."}
        yield {"type": "done", "provider": p, "model": profile["model"], "complete": True, "finish_reason": "stop"}
    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(p, m, profile))
    yield go
    go.set()


def saved_turns(server):
    vault = server["app"].state.vault
    return [t["id"] for c in vault.list_conversations() for t in vault.get_conversation(c["id"])["turns"]]


def ask_slowly(page, server):
    open_paired(page, server)
    say(page, "A slow synthetic question")
    approve(page)
    expect(page.locator(".streaming")).to_contain_text("slow synthetic start")


def finish_unseen(page, server, tunnel, slow):
    """The connection breaks, the page cannot join again, and the reply finishes and is saved meanwhile."""
    page.route("**/api/replies/*", lambda r: r.abort() if r.request.method == "GET" else r.continue_())
    cut(tunnel)
    expect(page.locator(".streaming")).to_contain_text("Reconnecting")
    slow.set()
    for _ in range(100):
        if saved_turns(server):
            return
        page.wait_for_timeout(50)
    raise AssertionError("not saved")


def test_a_cut_reply_is_joined_and_finishes_once(iphone, streamed, phones, tunnel, slow):
    page = iphone
    ask_slowly(page, streamed)
    cut(tunnel)
    page.wait_for_timeout(200)
    slow.set()
    expect(page.locator(".msg.assistant .md")).to_contain_text("A slow synthetic start. And its end.")
    assert page.evaluate("activeChat().turns.map(t=>t.status)") == ["done"]
    assert len(saved_turns(streamed)) == 1 and len(slow.calls) == 1 and page.errors == []


def test_stop_after_the_reply_was_saved_shows_it_and_remove_removes_it(iphone, streamed, phones, tunnel, slow):
    page = iphone
    ask_slowly(page, streamed)
    finish_unseen(page, streamed, tunnel, slow)
    page.get_by_role("button", name="Stop generation").click()
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    expect(page.locator("#composer-note")).to_contain_text("already finished and was saved")
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Remove this message and its reply").click()
    page.wait_for_timeout(300)
    assert saved_turns(streamed) == [] and page.errors == []


def test_a_saved_regeneration_is_shown_before_it_can_be_removed(iphone, streamed, phones, tunnel, slow):
    page = iphone
    slow.set()
    open_paired(page, streamed)
    say(page, "A slow synthetic question")
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    slow.clear()
    old = saved_turns(streamed)
    page.get_by_role("button", name="Regenerate").click()
    approve(page)
    expect(page.locator(".streaming")).to_contain_text("slow synthetic start")
    page.route("**/api/replies/*", lambda r: r.abort())
    cut(tunnel)
    page.get_by_role("button", name="Stop generation").click()
    expect(page.locator(".interrupted .notice")).to_contain_text("may still finish and be saved")
    slow.set()
    for _ in range(100):
        if saved_turns(streamed) != old:
            break
        page.wait_for_timeout(50)
    page.unroute("**/api/replies/*")
    page.locator(".interrupted").get_by_role("button", name="Remove").click()
    expect(page.locator(".msg.user")).to_have_count(1)
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    assert page.evaluate("activeChat().turns.map(t=>t.status)") == ["done"]
    assert saved_turns(streamed) == [page.evaluate("activeChat().turns[0].id")] != old and page.errors == []


def test_a_forget_meanwhile_does_not_turn_a_removal_into_a_retry(iphone, streamed, phones, slow):
    page = iphone
    slow.set()
    open_paired(page, streamed)
    say(page, "A slow synthetic question")
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    slow.clear()
    page.get_by_role("button", name="Regenerate").click()
    approve(page)
    expect(page.locator(".streaming")).to_contain_text("slow synthetic start")
    page.get_by_role("button", name="Stop generation").click()
    expect(page.locator(".interrupted")).to_be_visible()
    page.evaluate("()=>{const c=activeChat(),t=c.turns.at(-1);cancel(c,t);invalidateReviews('Something was forgotten.')}")
    expect(page.locator(".msg.user")).to_have_count(1)
    page.wait_for_load_state("networkidle")
    assert page.evaluate("activeChat().turns.map(t=>t.status)") == ["done"]
    assert len(slow.calls) == 2 and page.errors == []


def test_a_change_in_another_tab_while_a_saved_regeneration_is_checked_shows_it_once(iphone, streamed, phones, slow):
    page = iphone
    slow.set()
    open_paired(page, streamed)
    say(page, "A slow synthetic question")
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    page.get_by_role("button", name="Regenerate").click()
    approve(page)
    page.wait_for_load_state("networkidle")
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    expect(page.locator(".streaming")).to_have_count(0)
    saved = saved_turns(streamed)
    # The page missed that the regeneration was saved, and Remove checks it while another tab says the vault changed.
    page.evaluate("""()=>{const c=activeChat(),t=c.turns.at(-1);Object.assign(t,{status:'interrupted',replaces:'an-older-one',sent:true,stream:true});
        cancel(c,t);vaultChangedElsewhere()}""")
    page.wait_for_timeout(600)
    assert page.evaluate("activeChat().turns.map(t=>[t.id,t.status])") == [[saved[0], "done"]]
    assert saved_turns(streamed) == saved and len(slow.calls) == 2 and page.errors == []


READ_LATER = """()=>{const real=readConversation;window.release=null;
    const gate=new Promise(done=>{window.release=done});readConversation=async id=>{const d=await real(id);await gate;return d}}"""


@pytest.fixture
def one_saved(iphone, streamed, phones, slow):
    slow.set()
    open_paired(iphone, streamed)
    say(iphone, "A slow synthetic question")
    approve(iphone)
    expect(iphone.locator(".msg.assistant .md")).to_contain_text("And its end.")
    return iphone


def shown(page):
    return page.evaluate("activeChat().turns.map(t=>[t.message,t.status])")


def test_what_the_person_does_while_a_conversation_is_read_again_stands(one_saved, slow):
    page = one_saved
    say(page, "Removed meanwhile")
    expect(page.locator(".review-actions")).to_be_visible()
    page.evaluate(READ_LATER)
    page.evaluate("()=>{const c=activeChat(),t=c.turns.at(-1);vaultChangedElsewhere();cancel(c,t)}")
    page.fill("#message", "")
    say(page, "Typed meanwhile")
    expect(page.locator(".review-actions")).to_be_visible()
    page.evaluate("release()")
    expect(page.locator("#messages")).to_contain_text("And its end.")
    expect(page.locator(".review-actions")).to_be_visible()
    assert shown(page) == [["A slow synthetic question", "done"], ["Typed meanwhile", "review"]]
    assert page.evaluate("activeChat().turns[1].request.conversation.history.length") > 0   # compiled again, with what is saved
    assert len(slow.calls) == 1 and page.errors == []


def test_a_failed_message_survives_a_change_in_another_tab(one_saved):
    page = one_saved
    page.route("**/api/context/compile", lambda r: r.abort())
    say(page, "Typed while offline")
    expect(page.locator("#messages")).to_contain_text("Could not prepare this message")
    page.evaluate("vaultChangedElsewhere()")
    page.wait_for_timeout(300)
    assert shown(page) == [["A slow synthetic question", "done"], ["Typed while offline", "error"]]
    page.unroute("**/api/context/compile")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".review-actions")).to_contain_text("Cancel")
    assert page.errors == []


def test_usage_fits_the_phone_and_has_a_way_back(iphone, streamed, phones):
    page = iphone
    open_paired(page, streamed)
    page.evaluate("showView('usage')")
    expect(page.locator("#usage-body")).to_contain_text("Conversations")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    shot(page, "phone-usage")
    page.locator("#usage-view").get_by_role("button", name="Menu").click()
    page.locator("#sidebar").get_by_role("button", name="Conversations", exact=False).last.click()
    expect(page.locator("#message")).to_be_visible()
    assert page.errors == []


def test_retry_after_an_unheard_stop_shows_the_saved_reply_instead_of_paying_twice(iphone, streamed, phones, tunnel, slow):
    page = iphone
    ask_slowly(page, streamed)
    page.route("**/api/replies/*", lambda r: r.abort())
    cut(tunnel)
    page.get_by_role("button", name="Stop generation").click()
    expect(page.locator(".interrupted .notice")).to_contain_text("could not be told")
    slow.set()
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Retry with fresh approval").click()
    expect(page.locator("#messages")).to_contain_text("Could not check the earlier attempt")
    page.unroute("**/api/replies/*")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    assert len(slow.calls) == 1 and len(saved_turns(streamed)) == 1 and page.errors == []


def test_a_reply_stopped_elsewhere_can_be_asked_again(iphone, streamed, phones, slow):
    page = iphone
    ask_slowly(page, streamed)
    first = page.evaluate("activeChat().turns[0].id")
    page.evaluate("id=>SovereignAccess.fetch('/api/replies/'+id,{method:'DELETE'})", first)   # as another page would
    page.get_by_role("button", name="Retry with fresh approval").click()
    slow.set()
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    assert len(slow.calls) == 2 and saved_turns(streamed) != [first] and page.errors == []


def test_a_locked_phone_finds_its_reply_after_reload(iphone, streamed, phones, slow):
    page, go = iphone, slow
    open_paired(page, streamed)
    say(page, "A slow synthetic question")
    approve(page)
    expect(page.locator(".streaming")).to_contain_text("slow synthetic start")
    page.reload()
    page.click("#phone-unlock")
    expect(page.locator("#provider")).to_have_value("openai")
    page.click("#toggle-sidebar")
    page.locator("#chat-list .chat-open").first.click()
    expect(page.locator(".streaming")).to_contain_text("slow synthetic start")           # still being written: joined
    page.reload()
    go.set()                                                                              # it ends while nobody looks
    page.click("#phone-unlock")
    expect(page.locator("#provider")).to_have_value("openai")
    page.click("#toggle-sidebar")
    page.locator("#chat-list .chat-open").first.click()
    expect(page.locator(".msg.assistant .md")).to_contain_text("And its end.")
    page.wait_for_timeout(300)
    fits(page)
    shot(page, "phone-reply")
    assert page.evaluate("activeChat().turns.map(t=>t.status)") == ["done"]
    assert page.errors == []


def test_added_to_the_home_screen_it_is_an_app_that_unlocks_with_the_same_passkey(iphone, streamed, phones):
    page = iphone
    open_paired(page, streamed)
    found = page.cdp.send("Page.getAppManifest")
    manifest = json.loads(found["data"])
    assert found["errors"] == [] and manifest["display"] == "standalone" and manifest["start_url"] == "/"
    icons = [i["src"] for i in manifest["icons"]] + [page.locator("link[rel=apple-touch-icon]").get_attribute("href")]
    for icon in icons:                                       # the page's own policy lets the icon load, and nothing else
        assert page.evaluate(LOADS, icon) is True
    assert page.evaluate(LOADS, "/assets/other.png") == "blocked"
    for theme in ("light", "dark"):
        page.evaluate("t=>{document.documentElement.dataset.theme=t}", theme)
        page.wait_for_timeout(50)
        assert page.evaluate("""()=>document.querySelector('meta[name=theme-color]').content.toUpperCase()===
            getComputedStyle(document.documentElement).getPropertyValue('--surface-canvas').trim().toUpperCase()""")
    page.goto(f"https://{HOST}{manifest['start_url']}")       # what the icon opens: no pairing link, nothing remembered
    expect(page.locator("#locked h1")).to_have_text("Locked")
    page.click("#phone-unlock")
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator("#provider")).to_have_value("openai")
    assert len(phones.current()["devices"]) == 1
