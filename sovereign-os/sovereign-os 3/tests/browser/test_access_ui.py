"""ADR-0019 (PROPOSED) in a real browser: opening, reloading, reopening, and the export. Synthetic data only."""
import hashlib
import hmac
import http.server
import json
from pathlib import Path
import re
import threading

from test_chat_ui import browser, server, open_page, one_time_link, say, approve, expect, quiet, shot
from sovereign import access


def raw_page(browser):
    page = browser.new_context(viewport={"width": 1280, "height": 860}).new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return page


def test_a_plain_address_shows_what_to_run_and_loads_nothing(browser, server):
    page = raw_page(browser)
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "/api/" in r.url else None)
    page.goto(server["url"])
    locked = page.locator("#locked")
    expect(locked).to_be_visible()
    expect(locked).to_contain_text("python -m sovereign open")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(locked).to_be_visible()                                      # Escape does not uncover the page
    assert calls == []                                                  # nothing is asked for while locked
    shot(page, "locked")
    page.get_by_label("Or paste the link here").fill("https://example.invalid/")
    page.get_by_role("button", name="Unlock").click()
    expect(page.locator("#locked-note")).to_contain_text("not a complete Sovereign link")
    page.get_by_label("Or paste the link here").fill(one_time_link(server))
    page.keyboard.press("Enter")
    expect(locked).to_be_hidden()
    expect(page.locator("#provider")).to_have_value("kimi")             # the waiting start continued
    assert page.errors == []
    page.context.close()


def test_link_reload_reopen_and_used_link(browser, server):
    page = raw_page(browser)
    link = one_time_link(server)
    page.goto(link)
    expect(page.locator("#provider")).to_have_value("kimi")
    assert "code" not in page.url and page.locator("#locked").count() == 0
    say(page, "How does Lantern store readings?")
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("Reply 1")
    assert page.evaluate("[localStorage.length, sessionStorage.length, document.cookie]") == [0, 0, ""]
    page.reload()
    expect(page.locator("#locked")).to_be_visible()
    page.goto(link)                                                     # the first link again: used
    expect(page.locator("#locked-note")).to_contain_text("already used or has expired")
    page.goto(one_time_link(server))                                    # a new one in the same tab
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator("#chat-list")).to_contain_text("How does Lantern store readings?")
    assert page.errors == []
    page.context.close()


def test_an_ended_session_locks_in_place_and_keeps_the_draft(browser, server):
    page = open_page(browser, server)
    page.fill("#message", "An unsent synthetic draft")
    quiet(page)                                                         # or a request of the page's start locks it first
    server["app"].state.access._sessions.clear()                        # idle limit reached
    # A read: refused, then repeated after unlocking. Called directly, because a read the page is still making as it
    # starts can be refused first, and the lock it raises then covers the button.
    page.evaluate("showView('usage')")
    expect(page.locator("#locked")).to_contain_text("This session ended")
    page.goto(one_time_link(server))
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator("#message")).to_have_value("An unsent synthetic draft")
    expect(page.locator("#usage-body")).not_to_be_empty()
    expect(page.locator("#usage-body")).not_to_contain_text("Locked")

    before = len(server["app"].state.vault.search("", 60))
    with page.expect_response(lambda r: r.url.endswith("/api/claims")):  # the view's last read: a later one would lock first
        page.evaluate("showView('memory')")
    page.fill("#note", "A synthetic note")
    quiet(page)
    server["app"].state.access._sessions.clear()
    page.click("#save")                                                 # a change: refused and never repeated by itself
    expect(page.locator("#locked")).to_be_visible()
    page.goto(one_time_link(server))
    expect(page.locator("#capture-status")).to_contain_text("Locked")
    assert page.input_value("#note") == "A synthetic note" and len(server["app"].state.vault.search("", 60)) == before
    page.click("#save")
    expect(page.locator("#capture-status")).to_contain_text("saved locally")
    assert page.errors == []
    page.context.close()


def test_export_downloads_with_the_token_and_reports_a_refusal(browser, server, monkeypatch):
    page = open_page(browser, server)
    page.evaluate("showView('memory')")
    asked = []
    page.on("dialog", lambda d: (asked.append(d.message), d.accept()))
    with page.expect_download() as download:
        page.click("#export")
    assert "not the pictures" in asked[0]
    assert download.value.suggested_filename == "sovereign-export.json"
    assert len(json.loads(Path(download.value.path()).read_text("utf-8"))["records"]) == 3
    from sovereign import store
    monkeypatch.setattr(store, "MAX_BACKUP_BYTES", 10)
    page.click("#export")
    expect(page.locator("#capture-status")).to_contain_text("Nothing was exported")
    assert page.errors == []
    page.context.close()


def test_a_page_on_another_local_port_cannot_use_the_api(browser, server):
    page = raw_page(browser)
    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p>another local application</p>")

        def log_message(self, *_):
            pass
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    page.goto(f"http://127.0.0.1:{other.server_port}/")
    answer = page.evaluate("""async ([url, code]) => {
      const read = p => p.then(r => r.status, () => "blocked");
      return [await read(fetch(url + "/api/export")),
              await read(fetch(url + "/api/session", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({code})}))]
    }""", [server["url"], access.one_time_code(server["app"].state.access.secret)])
    assert answer == ["blocked", "blocked"] and server["app"].state.access._sessions == {}
    page.context.close()
    other.shutdown()
    other.server_close()


def test_playground_unlocks_on_first_use_of_the_api(browser, server):
    page = raw_page(browser)
    page.goto(server["url"] + "/playground")
    expect(page.locator("#response svg").first).to_be_visible()         # its synthetic examples need no token
    assert page.locator("#locked").count() == 0
    page.evaluate("void picker.open()")
    expect(page.locator("#locked")).to_be_visible()
    page.get_by_label("Or paste the link here").fill(one_time_link(server))
    page.keyboard.press("Enter")
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator(".model-dialog")).to_be_visible()
    assert page.errors == []
    page.context.close()


def test_a_hostile_page_cannot_keep_the_owner_from_unlocking(browser, server):      # F-7
    tried = []
    page = raw_page(browser)
    page.context.on("request", lambda r: tried.append(r.url) if r.url.endswith("/api/session") else None)
    page.route("http://hostile.invalid/", lambda route: route.fulfill(content_type="text/html", body="""<button onclick="
        const w=window.open('%s');let i=0;setInterval(()=>{w.location='%s/#code=1.bad.'+i+++'&key='+'0'.repeat(64)},40)">x</button>""" % ((server["url"],) * 2)))
    page.goto("http://hostile.invalid/")
    with page.context.expect_page() as popup:
        page.click("button")
    page.wait_for_timeout(2500)
    assert popup.value.evaluate("window.opener") is None                # Cross-Origin-Opener-Policy cuts the handle
    for i in range(30):                                                 # and bad codes, however sent, block nothing
        popup.value.evaluate(f"location.hash='#code=1.bad.{i}&key={'0' * 64}'")
    popup.value.wait_for_timeout(300)
    assert len(tried) >= 20
    popup.value.goto(one_time_link(server))
    expect(popup.value.locator("#locked")).to_be_hidden()
    page.context.close()


def test_another_program_on_the_port_receives_no_text(browser, server):             # F-8
    page = open_page(browser, server)
    page.fill("#message", "SYNTHETIC unsent draft")
    page.evaluate("showView('memory')")
    page.fill("#note", "SYNTHETIC unsent note")
    quiet(page)
    seen, answers = [], {"proof": {"proof": "0" * 64}, "status": 200}

    def impostor(route):                                                # stands for whatever took the address
        seen.append((route.request.method, route.request.url, route.request.post_data))
        route.fulfill(status=answers["status"], json=answers["proof"])
    page.route("**/api/**", impostor)
    before = page.evaluate("document.querySelector('#note').value")
    page.click("#save")
    expect(page.locator("#locked")).to_contain_text("Another program answered")
    assert [(m, u.rpartition("/api/")[2], body) for m, u, body in seen] == [("GET", "session/proof", None)]
    assert page.input_value("#note") == before and page.input_value("#message") == "SYNTHETIC unsent draft"
    page.unroute("**/api/**")
    page.goto(one_time_link(server))
    expect(page.locator("#locked")).to_be_hidden()
    for answers["status"], answers["proof"] in ((500, {}), (401, {}), (200, ["x"])):
        seen.clear()
        page.route("**/api/**", impostor)
        page.evaluate("showView('chat')")
        page.click("#send")
        expect(page.locator("#locked")).to_be_visible()
        assert not any(body for _, _, body in seen) and {u.rpartition("/api/")[2] for _, u, _ in seen} == {"session/proof"}
        page.unroute("**/api/**")
        page.goto(one_time_link(server))
        expect(page.locator("#locked")).to_be_hidden()
        page.fill("#message", "SYNTHETIC unsent draft")
    assert page.errors == []
    page.context.close()


def test_no_text_field_uses_the_browsers_spelling_or_correction(browser, server):   # F-15
    page = open_page(browser, server)
    say(page, "How does Lantern store readings?")
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("Reply 1")
    fields = """[...document.querySelectorAll("textarea, input:not([type]), input[type=text], input[type=search], [contenteditable]")]
      .map(f => [f.id || f.className, f.spellcheck, f.getAttribute("autocorrect"), f.autocomplete])"""
    for path in ("/", "/playground"):
        if path != "/":
            page.goto(server["url"] + path)
        found = page.evaluate(fields)
        assert len(found) >= 3 and not [f for f in found if f[1]], found
        personal = [f for f in found if f[0] in ("message", "note", "claim-text", "reval-note", "edit-text", "search", "chat-search", "prompt")]
        assert len(personal) == (7 if path == "/" else 1) and {(f[2], f[3]) for f in personal} == {("off", "off")}, found
    page.context.close()


def test_closing_while_a_change_waits_for_the_check_asks_first(browser, server):
    page = open_page(browser, server)
    quiet(page)
    leaving = "() => !dispatchEvent(new Event('beforeunload', {cancelable: true}))"
    held = []
    page.route("**/api/session/proof", lambda route: held.append(route))
    page.evaluate("void SovereignAccess.fetch('/api/memories')")
    page.wait_for_timeout(100)
    assert len(held) == 1 and page.evaluate(leaving) is False           # a read can be dropped
    page.evaluate("""void SovereignAccess.fetch('/api/preferences', {method: 'PUT', headers: {'Content-Type': 'application/json'},
                     body: '{"theme":"system"}'}).then(() => {document.title = "saved"})""")
    page.wait_for_timeout(100)
    assert len(held) == 2 and page.evaluate(leaving) is True
    for route in held:
        route.continue_()
    expect(page).to_have_title("saved")
    assert page.evaluate(leaving) is False
    page.context.close()


def test_another_program_cannot_unlock_the_page_with_an_old_link(browser, server):   # F-16
    page = open_page(browser, server)
    quiet(page)
    old = one_time_link(server)
    linked, forged = old.partition("&key=")[2], "k" * 64
    seen, answer = [], {}

    def impostor(route):
        request = route.request
        seen.append(f"{request.method} {request.url} {request.headers} {request.post_data}")
        if request.url.endswith("/api/session"):
            route.fulfill(json=answer["session"])
        elif answer["locks"]:
            route.fulfill(status=401, json={"detail": "x"})
        else:
            route.fulfill(json={"proof": access.server_proof(forged, request.headers[access.NONCE_HEADER])})
    page.route("**/api/**", impostor)
    page.fill("#message", "SYNTHETIC unsent draft")
    answer["locks"] = True
    page.click("#send")
    expect(page.locator("#locked")).to_be_visible()
    answer["locks"] = False
    for paste in (True, False):
        for proof in ({}, {"proof": access.server_proof(forged, f"t:{forged}")}, {"proof": None}):
            answer["session"] = {"token": "t", "proof_key": forged, **proof}
            page.evaluate("document.querySelector('#locked-note').textContent=''")
            if paste:
                page.fill("#locked-link", old)
                page.keyboard.press("Enter")
            else:
                page.goto(old)
            expect(page.locator("#locked-note")).to_contain_text("Another program answered")
            expect(page.locator("#locked")).to_be_visible()
    assert not any("SYNTHETIC" in s or linked in s for s in seen)
    page.unroute("**/api/**")
    sent = []
    page.on("request", lambda r: sent.append(f"{r.url} {r.headers} {r.post_data}"))
    fresh = one_time_link(server)
    page.goto(fresh)
    expect(page.locator("#locked")).to_be_hidden()
    quiet(page)
    assert sent and not any(fresh.partition("&key=")[2] in s for s in sent) and "key=" not in page.url    # never sent
    page.context.close()


def test_an_incomplete_link_is_named_and_removed_from_the_address(browser, server):
    page = raw_page(browser)
    page.goto(one_time_link(server)[:-1])
    expect(page.locator("#locked-note")).to_contain_text("not a complete Sovereign link")
    assert "#" not in page.url
    page.context.close()


def test_unlocking_needs_no_browser_cryptography_and_the_hmac_is_pythons(browser, server):   # F-17
    page = raw_page(browser)
    page.add_init_script("Object.defineProperty(Crypto.prototype, 'subtle', {value: undefined})")
    page.goto(one_time_link(server))
    expect(page.locator("#provider")).to_have_value("kimi")
    assert page.evaluate("crypto.subtle === undefined") and page.locator("#locked").count() == 0
    say(page, "Harbor sync interval", "local")
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    page.evaluate("showView('memory')")
    page.locator("#text-file").set_input_files({"name": "note.md", "mimeType": "text/plain", "buffer": b"Synthetic attached text"})
    expect(page.locator("#note")).to_have_value(re.compile(hashlib.sha256(b"Synthetic attached text").hexdigest()))
    cases = [["k" * n, "é中" * (n % 3) + "x" * n] for n in range(200)] + [["Jefe", "what do ya want for nothing?"], ["ключ", "y" * 100_000]]
    assert page.evaluate("cases => cases.map(([key, text]) => hmacSha256(key, text))", cases) == [
        hmac.new(key.encode(), text.encode(), "sha256").hexdigest() for key, text in cases]
    took = page.evaluate("() => {const t=performance.now();for(let i=0;i<200;i++)hmacSha256('k'.repeat(64),'n'.repeat(90));return (performance.now()-t)/200}")
    print(f"one challenge: {took:.3f} ms")
    assert took < 5 and page.errors == []
    page.context.close()
