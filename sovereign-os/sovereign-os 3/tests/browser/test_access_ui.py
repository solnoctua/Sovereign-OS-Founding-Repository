"""ADR-0019 (PROPOSED) in a real browser: opening, reloading, reopening, and the export. Synthetic data only."""
import http.server
import json
from pathlib import Path
import threading

from test_chat_ui import browser, server, open_page, one_time_link, say, approve, expect, shot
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
    expect(page.locator("#locked-note")).to_contain_text("not a Sovereign link")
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
    server["app"].state.access._sessions.clear()                        # idle limit reached
    page.locator("#usage summary").click()                              # a read: refused, then repeated after unlocking
    expect(page.locator("#locked")).to_contain_text("This session ended")
    page.goto(one_time_link(server))
    expect(page.locator("#locked")).to_be_hidden()
    expect(page.locator("#message")).to_have_value("An unsent synthetic draft")
    expect(page.locator("#usage-body")).not_to_be_empty()
    expect(page.locator("#usage-body")).not_to_contain_text("Locked")

    before = len(server["app"].state.vault.search("", 60))
    page.evaluate("showView('memory')")
    page.fill("#note", "A synthetic note")
    page.wait_for_load_state("networkidle")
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
    with page.expect_download() as download:
        page.click("#export")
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
