"""End-to-end browser tests of the conversation UI (ADR-0008, PROPOSED). Synthetic data only.

These drive the real app in Chromium against a live server on 127.0.0.1:8765 (override with SOVEREIGN_TEST_PORT) with a mocked provider that records exactly what it receives. They need Playwright for
Python and a Chromium build (`pip install -e '.[browser]'` and `playwright install chromium`); without Playwright the
module is skipped locally. CI installs both and rejects missing/skipped browser suites. Set SOVEREIGN_UI_SCREENSHOTS to a
directory to also save screenshots.
"""
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")
expect = sync_api.expect

from sovereign import access, context, providers, replies, store   # noqa: E402
from sovereign.app import create_app   # noqa: E402

PORT = int(os.environ.get("SOVEREIGN_TEST_PORT", "8765"))
SHOTS = os.environ.get("SOVEREIGN_UI_SCREENSHOTS")
HOSTILE = "<img src=x onerror=\"document.title='pwned'\">"
STORAGE = "Lantern stores readings in SQLite on the device."
LONG = "LONG-REPLY"   # a question containing this gets a reply longer than the per-message bound, with emoji
_E1 = re.compile(r'"label": "E1",\s*"text": "([^"]*)"')


class Gate:
    """Holds the next call at one point until the test releases it (one-shot), to order asynchronous events."""
    def __init__(self):
        self._armed, self.entered, self._release = False, threading.Event(), threading.Event()
        self.resumed = threading.Event()

    def arm(self):
        self._armed = True
        self.entered.clear()
        self.resumed.clear()
        self._release.clear()

    def pause(self):
        if self._armed:
            self._armed = False
            self.entered.set()
            assert self._release.wait(30), "gate never released"
            self.resumed.set()

    def release(self):
        self._release.set()


def fake_generate(calls, gate):
    """A recording provider whose replies carry content forward the way a real model can: it quotes the record
    labelled E1 when one is in the context, and repeats the first line of its previous reply, so a later reply can
    contain a record's text without that record being in its own context (the F-1 dependency chain)."""
    def generate(provider, messages, **kwargs):
        calls.append({"provider": provider, "messages": messages})
        gate.pause()
        quoted = _E1.search(messages[-1]["content"])
        earlier = [m["content"] for m in messages[1:-1] if m["role"] == "assistant"]
        line = f"Reply {len(calls)} from {provider}."
        if quoted:
            line += f" From your records: {quoted.group(1)}"
        if earlier:
            line += " As I said before: " + earlier[-1].split("\n")[0][:300]
        if LONG in messages[-1]["content"]:
            return line + "\n\n" + "Long analysis 🙂 é " * 1200 + "THE-CONCLUSION 👨‍👩‍👧"
        return line + f"\n\n- **Lantern** keeps its readings on the device [E1]\n- A second point\n\n{HOSTILE} and `inline code`"
    return generate


def seed(vault):
    storage = vault.add("Lantern stores readings in SQLite on the device.")
    battery = vault.add("Lantern battery lasts about 14 days in the field test.")
    vault.add("Harbor syncs every 5 minutes.")
    claim = vault.add_claim("Lantern battery lasts about two weeks.", [battery["id"]], "human")
    vault.transition_claim(claim["id"], "approved", None, "proposed")
    return {"storage": storage, "battery": battery, "claim": claim}


@pytest.fixture
def server(tmp_path, monkeypatch):
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            pytest.fail(f"port {PORT} is in use; these tests need it (the server admits only that origin)")
    calls, provider_gate, compile_gate = [], Gate(), Gate()
    monkeypatch.setattr(providers, "available", lambda: [
        {"id": "local", "name": "Local evidence (no AI)", "cloud": False, "ready": True},
        {"id": "kimi", "name": "Kimi", "cloud": True, "ready": True},
        {"id": "openai", "name": "Openai", "cloud": True, "ready": True}])
    monkeypatch.setattr(providers, "generate", fake_generate(calls, provider_gate))
    monkeypatch.setattr(replies, "END_WAIT", .2)     # a stand-in held by its gate cannot be stopped as a real call can
    compile_context = context.compile_context

    def gated_compile(*args, **kwargs):           # the bundle is computed now; its response is held by the gate
        bundle = compile_context(*args, **kwargs)
        compile_gate.pause()
        return bundle
    monkeypatch.setattr(context, "compile_context", gated_compile)
    app = create_app(str(tmp_path / "vault.db"))
    seeded = seed(app.state.vault)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started:
        assert time.time() < deadline, "server did not start"
        time.sleep(0.05)
    yield {"url": f"http://127.0.0.1:{PORT}", "app": app, "calls": calls, "provider_gate": provider_gate,
           "compile_gate": compile_gate, **seeded}
    provider_gate.release()
    compile_gate.release()
    srv.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        chromium = p.chromium.launch()
        yield chromium
        chromium.close()


def one_time_link(server):
    return access.link(server["app"].state.access.secret, PORT)


def quiet(page):
    """Wait until the page has asked for nothing for a moment. `networkidle` is reached once per load, so after that it
    returns at once, even while requests are still running."""
    still = 0
    for _ in range(400):
        page.wait_for_timeout(50)
        still = 0 if page.pending else still + 1
        if still == 4:
            return
    raise AssertionError(f"still waiting for {[r.url for r in page.pending]}")


def open_page(browser, server, **context_options):
    context = browser.new_context(**{"viewport": {"width": 1280, "height": 860},
                                     "device_scale_factor": 2 if SHOTS else 1, **context_options})
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    # Script errors fail a test; Chromium's own log line for an HTTP error status (an expected 409) does not.
    page.on("console", lambda m: page.errors.append(m.text)
            if m.type == "error" and not m.text.startswith("Failed to load resource") else None)
    page.pending = set()
    page.on("request", lambda r: page.pending.add(r))
    page.on("requestfinished", lambda r: page.pending.discard(r))
    page.on("requestfailed", lambda r: page.pending.discard(r))
    page.goto(one_time_link(server))
    expect(page.locator(".empty-state")).to_be_visible()
    reload = page.reload

    def reload_and_reopen(**options):
        # A reload locks the page (ADR-0019); the person opens a new link, here in the same tab.
        reload(**options)
        expect(page.locator("#locked")).to_be_visible()
        page.goto(one_time_link(server))
        expect(page.locator("#locked")).to_be_hidden()
    page.reload = reload_and_reopen
    return page


@pytest.fixture
def page(browser, server):
    page = open_page(browser, server)
    yield page
    errors = page.errors
    page.context.close()
    assert errors == [], errors


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def say(page, text, provider=None):
    if provider:
        page.select_option("#provider", provider)
    page.fill("#message", text)
    page.press("#message", "Enter")


def approve(page):
    card = page.locator(".msg.review").last
    expect(card).to_be_visible()
    card.get_by_role("button", name="Approve & send").click()


def test_local_and_cloud_turns_carry_only_approved_conversation(page, server):
    calls = server["calls"]
    expect(page.locator("#provider")).to_have_value("kimi")            # the first configured cloud model
    say(page, "Where does Lantern store readings?", "local")
    local = page.locator(".msg.local")
    expect(local).to_contain_text("no model was called")
    expect(local).to_contain_text("Lantern stores readings in SQLite on the device.")
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    assert calls == []

    say(page, "How does Lantern store readings?", "kimi")
    card = page.locator(".msg.review")
    expect(card).to_contain_text("Review what leaves this device → Kimi")
    expect(card.locator(".review-summary")).to_contain_text("your message and 3 items from your memory")
    expect(card.locator(".review-summary")).not_to_contain_text("earlier message")   # a local turn is never history
    expect(page.locator("#send")).to_be_disabled()                       # one pending message at a time
    card.locator("summary", has_text="Exact payload").click()
    expect(card.locator(".payload pre")).to_contain_text("MESSAGE:\nHow does Lantern store readings?")
    shot(page, "1-review-before-sending")
    assert calls == []                                                   # nothing leaves before approval
    approve(page)

    reply = page.locator(".msg.assistant:not(.local)").last
    expect(reply).to_contain_text("Reply 1 from kimi.")
    expect(reply.locator(".md li")).to_have_count(2)
    expect(reply.locator("button.cite", has_text="E1")).to_be_visible()
    expect(reply).to_contain_text(HOSTILE)                               # model output is text, never markup
    assert page.locator("#messages img").count() == 0 and page.title() == "VELA"
    assert [m["role"] for m in calls[0]["messages"]] == ["system", "user"]

    say(page, "And what about the battery?")
    expect(page.locator(".msg.review .review-summary")).to_contain_text("2 earlier messages of this conversation")
    approve(page)
    expect(page.locator(".msg.assistant:not(.local)").last).to_contain_text("Reply 2 from kimi.")
    sent = calls[1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "How does Lantern store readings?" and sent[2]["content"].startswith("Reply 1 from kimi.")
    assert "Where does Lantern store readings?" not in str(sent)        # the local turn stayed local
    page.locator(".msg.assistant:not(.local)").last.locator(".reply-details > summary").click()
    shot(page, "2-reply-with-memory-used")

    page.locator(".msg.assistant:not(.local)").last.locator("button.cite").first.click()
    expect(page.locator("#prov-dialog")).to_be_visible()                # a citation opens its provenance
    page.click("#prov-close")


def test_a_record_named_dot_dot_can_be_opened_corrected_and_forgotten(page, server):
    """A browser rewrites a path segment of `.` or `..`, so these ids travel in the query (Issue #23)."""
    row = lambda ident: {"id": ident, "content": f"Imported <{ident}>", "source": "import", "sensitivity": "private", "status": "active",   # noqa: E731
                         "created_at": "2026-01-01T00:00:00+00:00", "supersedes_id": None}
    vault = server["app"].state.vault
    vault.import_untrusted({"schema": "sovereign.v0.records.3", "records": [row(i) for i in (".", "..", "a/b", "a%2Fb")],
                            "tombstones": [], "claims": [], "claim_tombstones": []})
    page.click("button[data-view=memory]")
    page.click("#refresh")
    for ident in (".", "..", "a/b", "a%2Fb"):
        item = page.locator(".record", has_text=f"Imported <{ident}>")
        item.get_by_role("button", name="Provenance").click()
        expect(page.locator("#prov-body")).to_contain_text(f"Imported <{ident}>")
        page.click("#prov-close")
    page.locator(".record", has_text="Imported <..>").get_by_role("button", name="Correct").click()
    page.fill("#edit-text", "Corrected dots")
    page.click("#edit-form button[type=submit]")
    expect(page.locator(".record", has_text="Corrected dots")).to_be_visible()
    page.on("dialog", lambda dialog: dialog.accept())
    page.locator(".record", has_text="Imported <.>").get_by_role("button", name="Forget").click()
    expect(page.locator(".record", has_text="Imported <.>")).to_have_count(0)
    assert vault.get(".") is None and vault.get("a/b") is not None


def test_carryover_is_shown_and_a_changed_vault_requires_a_new_review(page, server):
    calls = server["calls"]
    say(page, "How does Lantern store readings?", "kimi")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")

    say(page, "Summarise what we know about Lantern.", "openai")
    card = page.locator(".msg.review")
    expect(card.locator(".warn")).to_contain_text("Includes 1 earlier reply written by Kimi: approving sends it to OpenAI.")
    shot(page, "3-carryover-to-another-provider")
    # The vault changes after the preview: approval of the old plan must not send anything.
    vault = server["app"].state.vault
    vault.add("Lantern now stores readings in PostgreSQL.", supersedes_id=server["storage"]["id"])
    approve(page)
    card = page.locator(".msg.review")
    expect(card.locator(".notice")).to_contain_text("changed since the preview")
    assert len(calls) == 1                                               # the stale approval sent nothing
    expect(card.locator(".items").first).to_contain_text("PostgreSQL")   # the new context is shown for review
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from openai.")
    assert calls[1]["provider"] == "openai" and calls[1]["messages"][2]["content"].startswith("Reply 1 from kimi.")


def forget(page, text):
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".record", has_text=text).get_by_role("button", name="Forget").click()
    expect(page.locator(".record", has_text=text)).to_have_count(0)
    page.click("button[data-view=chat]")


def cloud_turn(page, text, reply_number, provider=None):
    say(page, text, provider)
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text(f"Reply {reply_number} from")


def payload_text(call) -> str:
    return json.dumps(call["messages"], ensure_ascii=False)


# --- F-1: Forget clears the dependent conversation suffix (ADR-0008 §6) ---------------------------------------

def test_forget_clears_every_turn_after_the_first_that_used_it_and_keeps_earlier_ones(page, server):
    calls = server["calls"]
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")                 # before: unaffected, kept
    cloud_turn(page, "How does Lantern store readings?", 2)                   # uses the record; quotes it
    cloud_turn(page, "Interesting, what follows from that?", 3)               # repeats reply 2 without retrieval
    cloud_turn(page, "And then?", 4)                                          # repeats reply 3: still the record
    assert STORAGE in payload_text(calls[3])                                  # the chain really carries it
    forget(page, "Lantern stores readings in SQLite")
    messages = page.locator("#messages")
    for gone in ("Reply 3 from", "Reply 4 from", STORAGE, "How does Lantern store readings?",
                 "Interesting, what follows", "And then?", "Reply 2 from"):
        expect(messages).not_to_contain_text(gone)                            # the dependent replies too
    cleared = page.locator(".msg.cleared")
    expect(cleared).to_have_count(1)
    expect(cleared).to_contain_text("3 messages")
    expect(messages).to_contain_text("Tell me about Harbor sync.")
    expect(messages).to_contain_text("Reply 1 from kimi.")
    # The next turn, to another provider, carries only the kept exchange.
    say(page, "Summarise where we are.", "openai")
    card = page.locator(".msg.review")
    expect(card.locator(".review-summary")).to_contain_text("2 earlier messages")
    expect(card.locator(".warn").first).to_contain_text("1 earlier reply written by Kimi")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 5 from openai.")
    sent = payload_text(calls[4])
    assert STORAGE not in sent and "Reply 2 from" not in sent and "Interesting, what follows" not in sent
    assert "Reply 1 from kimi." in sent and calls[4]["provider"] == "openai"


def test_a_reply_in_flight_when_its_chain_is_forgotten_never_appears(page, server):
    calls, gate = server["calls"], server["provider_gate"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    say(page, "Interesting, what follows from that?")                       # depends on reply 1 through history
    card = page.locator(".msg.review")
    expect(card).to_be_visible()
    gate.arm()
    card.get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)                                              # transmitted; the reply is held
    # Forget aborts the fetch; a successful response event must never be required.
    with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/ask")):
        forget(page, "Lantern stores readings in SQLite")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator("#messages")).not_to_contain_text("Reply 2 from")     # the late reply stays discarded
    expect(page.locator("#messages")).not_to_contain_text(STORAGE)
    expect(page.locator(".msg.cleared")).to_contain_text("1 message was cleared")    # what was saved; the late one never was
    cloud_turn(page, "Start again.", 3)
    assert [m["role"] for m in calls[2]["messages"]] == ["system", "user"]   # nothing cleared re-enters history


def test_a_message_not_sent_yet_stays_and_is_prepared_again_without_what_was_forgotten(page, server):
    calls = server["calls"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    say(page, "Interesting, what follows from that?")
    expect(page.locator(".msg.review")).to_be_visible()
    forget(page, "Lantern stores readings in SQLite")
    expect(page.locator(".msg.cleared")).to_contain_text("1 message was cleared")
    expect(page.locator(".msg.review")).to_contain_text("Your memory changed since this preview")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from kimi.")
    assert [m["role"] for m in calls[1]["messages"]] == ["system", "user"]   # no history: the exchange it followed is gone
    assert STORAGE not in payload_text(calls[1]) and "Reply 1" not in payload_text(calls[1])


def test_a_preview_completing_after_forget_is_discarded(page, server):
    gate = server["compile_gate"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    gate.arm()
    say(page, "Interesting, what follows from that?")
    assert gate.entered.wait(10)                                              # compiled with reply 1 as history
    forget(page, "Lantern stores readings in SQLite")
    with page.expect_response("**/api/context/compile"):
        gate.release()
    page.wait_for_timeout(300)
    expect(page.locator(".msg.review")).to_have_count(1)                      # compiled again, from what is left
    assert "Reply 1 from" not in held_state(page)
    expect(page.locator("#messages")).not_to_contain_text(STORAGE)
    expect(page.locator(".msg.cleared")).to_have_count(1)


def test_only_the_newest_preparation_of_a_turn_is_kept(page, server, tmp_path):
    # The turn stays in its conversation here, so only the sequence fence can tell its two preparations apart: a
    # vault change compiles the pending review again, and the first compile, completing last, must not replace it.
    calls, gate = server["calls"], server["compile_gate"]
    gate.arm()
    say(page, "How does Lantern store readings?", "kimi")
    assert gate.entered.wait(10)                                              # the first compile is held
    other = store.Vault(str(tmp_path / "other.db"))
    other.add("Lantern stores a second copy of readings on its SD card.")
    page.click("button[data-view=memory]")
    page.set_input_files("#import-file", files=[{"name": "export.json", "mimeType": "application/json",
                                                 "buffer": json.dumps(other.export()).encode()}])
    with page.expect_response("**/api/context/compile"):                      # the second compile, not held
        page.click("#import")
    expect(page.locator("#capture-status")).to_contain_text("Imported 1 records")
    page.click("button[data-view=chat]")
    card = page.locator(".msg.review")
    expect(card.locator(".items").first).to_contain_text("SD card")
    with page.expect_response("**/api/context/compile"):                      # the first compile completes last
        gate.release()
    page.wait_for_timeout(300)
    expect(card).to_have_count(1)
    expect(card.locator(".items").first).to_contain_text("SD card")         # the newer preview is kept
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")
    assert len(calls) == 1 and "SD card" in payload_text(calls[0])           # approved and sent without a 409


def test_a_regeneration_completing_after_invalidation_does_not_reintroduce_content(page, server):
    gate = server["provider_gate"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    page.locator(".msg.assistant").last.get_by_role("button", name="Regenerate").click()
    card = page.locator(".msg.review")
    expect(card).to_be_visible()
    gate.arm()
    card.get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    # Forget aborts the fetch; a successful response event must never be required.
    with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/ask")):
        forget(page, "Lantern stores readings in SQLite")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    for gone in ("Reply 1 from", "Reply 2 from", STORAGE):
        expect(page.locator("#messages")).not_to_contain_text(gone)
    expect(page.locator(".msg.cleared")).to_have_count(1)


def test_deleting_a_conversation_during_a_pending_reply_keeps_it_deleted(page, server):
    gate = server["provider_gate"]
    say(page, "How does Lantern store readings?", "kimi")
    gate.arm()
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    page.evaluate("window.__deleted = state.chats[0]")                       # keep a handle on the deleted object
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/ask")):
        page.locator(".chat-item").first.locator(".chat-delete").click()
    expect(page.locator(".chat-item")).to_have_count(0)
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator(".chat-item")).to_have_count(0)
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    assert page.evaluate("state.chats.length") == 0
    assert page.evaluate("window.__deleted.turns.every(t => !t.reply && t.status !== 'done')")   # nothing retained


def test_out_of_order_completions_land_in_their_own_conversations(page, server):
    gate = server["provider_gate"]
    say(page, "How does Lantern store readings?", "kimi")
    gate.arm()
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    page.click("#new-chat")
    say(page, "Harbor sync interval", "local")                               # completes first
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")    # not in the conversation on screen
    page.locator(".chat-open", has_text="How does Lantern").click()
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")


def test_deleting_a_claim_clears_the_turns_that_used_it(page, server):
    cloud_turn(page, "How long does the Lantern battery last?", 1, "kimi")   # approved claim becomes M1
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".claim", has_text="Lantern battery lasts about two weeks").get_by_role("button", name="Delete").click()
    expect(page.locator(".claim", has_text="Lantern battery lasts about two weeks")).to_have_count(0)
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("a claim you have since forgotten or deleted")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")


def test_a_trusted_restore_that_deletes_records_clears_conversations(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    backup = server["app"].state.vault.export()
    backup["records"] = [r for r in backup["records"] if r["id"] != server["storage"]["id"]]
    backup["tombstones"] = backup.get("tombstones", []) + [{"id": server["storage"]["id"],
                                                             "deleted_at": "2026-11-28T00:00:00+00:00"}]
    page.click("button[data-view=memory]")
    page.set_input_files("#import-file", files=[{"name": "backup.json", "mimeType": "application/json",
                                                 "buffer": json.dumps(backup).encode()}])
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#restore")
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("trusted restore")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")


def test_the_forget_dialog_says_how_many_saved_exchanges_go(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    cloud_turn(page, "And after that?", 2)
    page.click("button[data-view=memory]")
    seen = []
    page.once("dialog", lambda dialog: (seen.append(dialog.message), dialog.accept()))
    page.locator(".record", has_text=STORAGE).get_by_role("button", name="Forget").click()
    expect(page.locator("#capture-status")).to_contain_text("2 saved exchange(s); 1 conversation(s) changed")
    assert "2 saved exchange(s) will be deleted" in seen[0] and "In all, 1 conversation(s) will change" in seen[0]
    assert server["app"].state.vault.list_conversations()[0]["turns"] == 0


def test_a_reply_the_vault_refused_is_dropped_from_the_tab_and_does_not_block_the_conversation(page, server, monkeypatch):
    """GPT audit F-05: the vault refusing a late reply is an invalidation, not an ordinary failed save."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    vault = server["app"].state.vault
    with monkeypatch.context() as m:
        m.setattr(vault, "record_turn", lambda *a, **k: {"stored": False, "reason": "history_changed"})
        say(page, "Second question")
        approve(page)
        expect(page.locator(".msg.cleared")).to_contain_text("changed somewhere else")
    expect(page.locator("#messages")).not_to_contain_text("Reply 2 from")
    expect(page.locator("#messages")).to_contain_text("Reply 1 from")                 # what is saved stays
    say(page, "Third question")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 3 from")
    assert [m["content"] for m in server["calls"][2]["messages"] if m["role"] == "user"][:-1] == ["How does Lantern store readings?"]
    assert vault.list_conversations()[0]["turns"] == 2


def second_tab(page, server):
    """Another tab of the same browser, opened on the conversation the first tab holds."""
    other = page.context.new_page()
    other.goto(one_time_link(server))
    other.on("pageerror", lambda e: page.errors.append(str(e)))
    other.locator(".chat-item").first.click()
    expect(other.locator(".msg.assistant")).to_have_count(1)
    return other


def test_a_forget_in_one_tab_removes_the_text_from_another_tab_at_once(page, server):
    """GPT audit F-02, display side: the other tab does not keep showing what was forgotten."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = second_tab(page, server)
    expect(other.locator("#messages")).to_contain_text("SQLite on the device")
    forget(page, "Lantern stores readings")
    expect(other.locator("#messages")).not_to_contain_text("SQLite", timeout=5000)
    expect(other.locator(".msg.cleared")).to_be_visible()
    expect(other.locator("#chat-list")).not_to_contain_text("Lantern store readings")


def test_a_tab_that_missed_a_forget_reloads_the_conversation_before_anything_is_sent(page, server):
    """GPT audit F-02/F-04: a tab that was never told (another browser) cannot send the forgotten text as history."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = second_tab(page, server)
    other.evaluate("vaultChannel.onmessage = null; seenChanges.known = null")         # nor can it find out by itself
    forget(page, "Lantern stores readings")
    expect(other.locator("#messages")).to_contain_text("SQLite on the device")        # stale, and not told
    say(other, "And what about Harbor?", "kimi")
    card = other.locator(".msg.review")
    expect(card).to_contain_text("now shows what is saved")
    expect(other.locator("#messages")).not_to_contain_text("SQLite")
    expect(other.locator("#message")).to_have_value("")                               # the unsent message is kept as a turn
    card.get_by_role("button", name="Approve & send").click()
    expect(other.locator(".msg.assistant").last).to_contain_text("Reply 2 from")
    assert "SQLite" not in payload_text(server["calls"][1]) and "Reply 1" not in payload_text(server["calls"][1])


def restore_now(page, server):
    page.click("button[data-view=memory]")
    page.set_input_files("#import-file", files=[{"name": "backup.json", "mimeType": "application/json",
                                                 "buffer": json.dumps(server["app"].state.vault.export()).encode()}])
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#restore")
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    page.click("button[data-view=chat]")


def test_a_restore_leaves_no_title_of_a_conversation_the_vault_no_longer_holds(page, server):
    """GPT audit F-01: conversations that are not open hold a title, and a restore must not leave an old one behind."""
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.reload()
    expect(page.locator("#chat-list")).to_contain_text("Tell me about Harbor sync.")
    vault = server["app"].state.vault
    vault.delete_conversation(vault.list_conversations()[0]["id"])                    # gone, and this tab was not told
    restore_now(page, server)
    expect(page.locator("#chat-list")).not_to_contain_text("Harbor")
    assert page.evaluate("state.chats.length") == 0


def test_titles_stay_blank_when_the_list_cannot_be_read_after_a_restore(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.reload()
    expect(page.locator("#chat-list")).to_contain_text("Tell me about Harbor sync.")
    page.route("**/api/conversations", lambda route: route.abort())
    restore_now(page, server)
    expect(page.locator("#chat-list")).not_to_contain_text("Harbor")
    assert "Harbor" not in page.evaluate("JSON.stringify(state.chats)")
    page.unroute("**/api/conversations")


def test_a_late_answer_to_an_older_list_request_cannot_bring_a_title_back(page, server):
    """GPT audit F-03: only the newest reading of the conversation list is used."""
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.reload()
    expect(page.locator("#chat-list")).to_contain_text("Tell me about Harbor sync.")
    held = []

    def hold_the_first(route):
        if not held:
            held.append(route)                    # answered last, with what the list said before the second change
        else:
            route.continue_()
    page.route("**/api/conversations", hold_the_first)
    stale = server["app"].state.vault.list_conversations()
    stale[0]["first_message"] = "STALE-TITLE about Harbor"
    page.evaluate("refreshUnopened()")
    page.wait_for_timeout(100)
    page.evaluate("refreshUnopened()")
    expect(page.locator("#chat-list")).to_contain_text("Tell me about Harbor sync.")
    held[0].fulfill(json={"conversations": stale})
    page.wait_for_timeout(300)
    expect(page.locator("#chat-list")).not_to_contain_text("STALE-TITLE")
    page.unroute("**/api/conversations")


# --- Second independent audit of PR 36 (R2 to R6) -----------------------------------------------------------------

def other_tab(page, server):
    other = page.context.new_page()
    other.on("pageerror", lambda e: page.errors.append(str(e)))
    other.goto(one_time_link(server))
    expect(other.locator(".empty-state")).to_be_visible()
    return other


def told(tab, changes=1):
    """Wait until this tab has been told that the vault changed."""
    until(tab, f"vaultChanges >= {changes}")


def until(tab, expression):
    deadline = time.time() + 10
    while not tab.evaluate(expression):
        assert time.time() < deadline, expression
        tab.wait_for_timeout(50)


def test_approving_one_passage_of_an_earlier_exchange_does_not_cover_another_passage(page, server):
    """R2: recall quotes a passage chosen for each question, so the approval is bound to the text that was shown."""
    reply = ("cobalt glacier SENTINELFIRST " + "iceberg " * 90 + "\n\n" + "saffron comet SENTINELSECOND " + "planet " * 90)
    assert server["app"].state.vault.record_turn("earlier", "earlier-1", kind="cloud", message="Tell me two unrelated things.",
                                                 reply=reply, provider="kimi", model=None, reported_model=None, usage=None,
                                                 items=[])["stored"]
    page.reload()
    say(page, "cobalt glacier", "openai")
    card = page.locator(".msg.review")
    expect(card).to_be_visible()
    card.get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from")
    first = payload_text(server["calls"][0])
    assert "SENTINELFIRST" in first and "SENTINELSECOND" not in first
    say(page, "saffron comet", "openai")
    expect(page.locator(".msg.review")).to_contain_text("you have not reviewed in this conversation yet")
    assert len(server["calls"]) == 1                                                  # the second passage was not sent
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from")
    assert "SENTINELSECOND" in payload_text(server["calls"][1])


def test_a_conversation_approval_names_every_setting_sent_with_the_model(page, server):
    """R3: on a router the upstream decides who receives the conversation, so changing it ends the approval's cover."""
    say(page, "How does Lantern store readings?", "openai")
    page.locator(".msg.review").get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    same, other_upstream, back = page.evaluate("""() => {
      const chat = activeChat(), turn = chat.turns[0], to = options => ({provider: turn.provider, model: turn.model, options});
      chat.grant.settings = settingsKey({upstream: "SyntheticA"});
      return [sameTarget(chat, to({upstream: "SyntheticA"})), sameTarget(chat, to({upstream: "SyntheticB"})),
              sameTarget(chat, to({}))];
    }""")
    assert (same, other_upstream, back) == (True, False, False)
    say(page, "And the battery?", "openai")                                           # the settings no longer match
    expect(page.locator(".msg.review")).to_have_count(1)
    assert len(server["calls"]) == 1


def test_a_list_asked_for_before_a_forget_cannot_put_a_title_back_when_a_tab_opens(page, server):
    """R4: the first reading of the list is numbered like the later ones."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    held = []

    def hold_the_first(route):
        if not held:
            held.append((route, route.fetch()))    # the vault's answer as it was before the Forget
        else:
            route.continue_()
    other = page.context.new_page()
    other.on("pageerror", lambda e: page.errors.append(str(e)))
    other.route("**/api/conversations", hold_the_first)
    other.goto(one_time_link(server))
    deadline = time.time() + 10
    while not held:
        assert time.time() < deadline
        other.wait_for_timeout(50)
    forget(page, "Lantern stores readings")
    told(other)
    route, answer = held[0]
    assert "Lantern store readings" in answer.text()
    route.fulfill(response=answer)
    until(other, "listRead")
    expect(other.locator("#chat-list")).not_to_contain_text("Lantern store readings")
    assert "Lantern store readings" not in held_state(other)
    other.unroute("**/api/conversations")


def test_a_first_reply_saved_before_a_forget_elsewhere_is_not_shown_when_it_arrives(page, server):
    """R5: the reply was saved, another tab forgot its source, and only then did the answer reach this tab."""
    other = other_tab(page, server)
    held = []
    page.route("**/api/ask", lambda route: held.append((route, route.fetch())))
    say(page, "How does Lantern store readings?", "kimi")
    approve(page)
    deadline = time.time() + 10
    while not held:
        assert time.time() < deadline
        page.wait_for_timeout(50)
    assert server["app"].state.vault.list_conversations()[0]["turns"] == 1            # saved, not yet delivered
    forget(other, "Lantern stores readings")
    told(page)
    route, answer = held[0]
    route.fulfill(response=answer)
    expect(page.locator(".msg.cleared")).to_be_visible()
    expect(page.locator("#messages")).not_to_contain_text("SQLite")
    assert "SQLite" not in held_state(page)
    page.unroute("**/api/ask")


def test_stopping_a_reply_after_a_forget_elsewhere_leaves_nothing_of_it(page, server):
    """R5: Stop, like completion and failure, ends in what the vault holds."""
    gate = server["provider_gate"]
    other = other_tab(page, server)
    say(page, "How does Lantern store readings?", "kimi")
    gate.arm()
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    forget(other, "Lantern stores readings")
    told(page)
    assert "SQLite" not in held_state(page)                                           # its context left at once
    page.locator("#stop").click()
    gate.release()
    expect(page.locator(".msg.cleared")).to_be_visible()
    expect(page.locator(".msg.interrupted")).to_have_count(0)
    assert "SQLite" not in held_state(page)


def test_a_library_reading_asked_for_before_a_forget_is_thrown_away(page, server):
    """R6: a late answer to Refresh cannot put a forgotten record back in the library."""
    page.click("button[data-view=memory]")
    expect(page.locator(".record", has_text="Lantern stores readings")).to_have_count(1)
    held = []

    def hold_the_first(route):
        if not held and route.request.method == "GET":
            held.append((route, route.fetch()))
        else:
            route.continue_()
    page.route(re.compile(r"/api/memories(\?.*)?$"), hold_the_first)
    page.evaluate("() => { refresh().catch(() => {}) }")
    deadline = time.time() + 10
    while not held:
        assert time.time() < deadline
        page.wait_for_timeout(50)
    forget(page, "Lantern stores readings")
    route, answer = held[0]
    assert "Lantern stores readings" in answer.text()
    route.fulfill(response=answer)
    page.wait_for_timeout(400)                    # the view is not opened again: that would read the library afresh
    assert "Lantern stores readings" not in page.evaluate("JSON.stringify(state.records)")
    assert "Lantern stores readings" not in page.locator("#library").inner_text()
    page.unroute(re.compile(r"/api/memories(\?.*)?$"))


def test_a_review_in_a_new_conversation_is_compiled_again_after_a_forget_elsewhere(page, server):
    """R6: a preview in a conversation that was never saved does not keep the forgotten text."""
    other = other_tab(page, server)
    say(page, "How does Lantern store readings?", "kimi")
    expect(page.locator(".msg.review")).to_contain_text("SQLite on the device")
    forget(other, "Lantern stores readings")
    told(page)
    expect(page.locator(".msg.review")).to_contain_text("Your memory changed since this preview")
    expect(page.locator("#messages")).not_to_contain_text("SQLite")
    assert "SQLite" not in held_state(page) and "SQLite" not in page.evaluate("JSON.stringify(state.records)")
    assert server["calls"] == []


def test_the_correction_editor_closes_when_its_record_is_forgotten_elsewhere(page, server):
    """R6: the editor was filled from the record, so its copy goes with the record."""
    other = other_tab(page, server)
    page.click("button[data-view=memory]")
    page.locator(".record", has_text="Lantern stores readings").get_by_role("button", name="Correct").click()
    expect(page.locator("#edit-text")).to_have_value("Lantern stores readings in SQLite on the device.")
    forget(other, "Lantern stores readings")
    told(page)
    expect(page.locator("#edit-dialog")).not_to_be_visible()
    expect(page.locator("#edit-text")).to_have_value("")
    expect(page.locator("#capture-status")).to_contain_text("no longer in your vault")


# --- F-3: earlier messages left out are counted in full ---------------------------------------------------------

INJECT = """n => {
  const chat = {id: "acc-" + n, title: "Accounting " + n, turns: [], updated: Date.now()};
  for (let i = 0; i < n; i++) chat.turns.push({id: "t" + n + "-" + i, message: "Question " + i, provider: "kimi",
    pins: [], status: "done", reply: "Answer " + i, used: [], listed: [], seq: 1});
  state.chats.unshift(chat); state.activeId = chat.id; drawChatList(); drawChat();
}"""


@pytest.mark.parametrize("exchanges,sent,omitted,by_browser,by_server", [
    (40, 40, 40, 16, 24),   # the audit's case: 80 earlier messages, the browser sends 64, Sovereign keeps 40
    (41, 40, 42, 18, 24),
    (32, 40, 24, 0, 24),    # exactly the browser's limit
    (20, 40, 0, 0, 0),      # exactly the conversation budget
])
def test_omitted_earlier_messages_are_counted_across_browser_and_server(page, server, exchanges, sent, omitted,
                                                                         by_browser, by_server):
    for n in range(exchanges):                  # only exchanges the vault holds travel (ADR-0007 §20)
        assert server["app"].state.vault.record_turn(
            f"acc-{exchanges}", f"t{exchanges}-{n}", kind="cloud", message=f"Question {n}", reply=f"Answer {n}", provider="kimi",
            model=None, reported_model=None, usage=None, items=[])["stored"]
    page.evaluate(INJECT, exchanges)
    say(page, "Where are we now?", "kimi")
    card = page.locator(".msg.review")
    expect(card.locator(".review-summary")).to_contain_text(f"{sent} earlier messages of this conversation")
    if omitted:
        expect(card.locator(".omitted")).to_contain_text(
            f"{omitted} older messages of this conversation are not sent: {by_browser} left out by this browser")
        expect(card.locator(".omitted")).to_contain_text(f"{by_server} by VELA's conversation budget")
    else:
        expect(card.locator(".omitted")).to_have_count(0)


# --- F-2 / S3: Unicode-safe head-and-tail clipping ----------------------------------------------------------------

CLIP_CASES = """() => {
  const L = 16000, points = s => Array.from(s).length;
  const lone = s => /[\\ud800-\\udbff](?![\\udc00-\\udfff])|(?<![\\ud800-\\udbff])[\\udc00-\\udfff]/.test(s);
  const out = {};
  const emoji = "x".repeat(15919) + "😀" + "y".repeat(100);
  out.emoji = clip(emoji, L);
  out.combining = clip("e\\u0301".repeat(9000), L);
  out.family = clip("👨‍👩‍👧".repeat(4000), L);
  out.exact = clip("z".repeat(L), L) === "z".repeat(L);
  out.overBy1 = clip("z".repeat(L + 1), L);
  out.idempotent = clip(out.emoji, L) === out.emoji;
  out.loneIn = clip("a\\ud83d" + "b".repeat(20000), L);
  const report = {};
  for (const [k, v] of Object.entries(out)) report[k] = typeof v === "boolean" ? v :
    {points: points(v), lone: lone(v), head: v.slice(0, 2), tail: v.slice(-2), marker: v.includes("characters omitted by Sovereign")};
  const body = out.combining.replace(/\\n…\\[\\d+ characters omitted by Sovereign\\]…\\n/, "");
  report.combiningPairs = (body.match(/e\\u0301/g) || []).length === (body.match(/e/g) || []).length;   // no base cut from its mark
  report.familyIntact = !/\\u200d(?![\\ud83d])/.test(out.family) && out.family.replace(/\\n…\\[\\d+ characters omitted by Sovereign\\]…\\n/, "").split("👨‍👩‍👧").join("") === "";
  return report;
}"""


def test_clipping_is_unicode_safe_bounded_head_and_tail_and_idempotent(page, server):
    r = page.evaluate(CLIP_CASES)
    for key in ("emoji", "combining", "family", "overBy1", "loneIn"):
        assert r[key]["points"] <= 16000 and not r[key]["lone"] and r[key]["marker"], (key, r[key])
    assert r["emoji"]["head"] == "xx" and r["emoji"]["tail"] == "yy"             # head and tail both kept
    assert r["exact"] and r["idempotent"] and r["combiningPairs"] and r["familyIntact"]


def test_a_long_emoji_reply_becomes_valid_clipped_history_sent_exactly_as_previewed(page, server):
    calls = server["calls"]
    cloud_turn(page, f"Give me the {LONG} version please.", 1, "kimi")
    say(page, "Now summarise it.")
    card = page.locator(".msg.review")
    expect(card.locator(".review-summary")).to_contain_text("2 earlier messages")
    expect(card.locator(".omitted")).to_contain_text("1 earlier message was shortened")
    card.locator("summary", has_text="Exact payload").click()
    expect(card.locator(".payload pre")).to_contain_text("characters omitted by Sovereign")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from kimi.")
    reply = calls[1]["messages"][2]["content"]
    assert len(reply) <= 16000 and "THE-CONCLUSION" in reply and reply.startswith("Reply 1 from kimi.")


# --- S1: a missed search is not evidence of absence -------------------------------------------------------------

def test_a_local_search_with_no_match_does_not_claim_absence(page, server):
    say(page, "What did I decide about the sailing boat?", "local")
    expect(page.locator(".msg.local")).to_contain_text("No eligible record matched this message's words")
    expect(page.locator(".msg.local")).to_contain_text("can still exist")


def test_a_reply_stays_traceable_after_an_earlier_forget_removed_an_item_it_only_listed(page, server):
    server["app"].state.vault.add("Lantern sensitive prototype note.", "sensitive")
    say(page, "How does Lantern store readings?", "kimi")
    expect(page.locator(".msg.review")).to_contain_text("Considered but not used")   # the sensitive note stays here
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")
    forget(page, "Lantern sensitive prototype note.")       # the reply only listed it: the item goes, the reply stays
    expect(page.locator("#messages")).to_contain_text("Reply 1 from kimi.")
    expect(page.locator("#messages")).to_contain_text("1 item considered for this message was removed from this tab")
    expect(page.locator(".msg.assistant").last.locator("button.cite").first).to_be_visible()   # used items stay
    expect(page.locator("#messages")).not_to_contain_text("Lantern sensitive prototype note.")
    forget(page, "Lantern stores readings in SQLite")       # the reply used this one, so it is cleared
    expect(page.locator(".msg.cleared")).to_have_count(1)
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from kimi.")


def test_conversations_list_search_and_nothing_in_browser_storage(page, server):
    say(page, "Where does Lantern store readings?", "local")
    expect(page.locator(".msg.local")).to_be_visible()
    page.click("#new-chat")
    expect(page.locator(".empty-state")).to_be_visible()
    say(page, "Harbor sync interval", "local")
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    expect(page.locator(".chat-item")).to_have_count(2)
    page.fill("#chat-search", "harbor")
    expect(page.locator(".chat-item")).to_have_count(1)
    page.fill("#chat-search", "")
    page.locator(".chat-open", has_text="Where does Lantern").click()
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    shot(page, "4-conversations")
    stored = page.evaluate("async () => [localStorage.length, sessionStorage.length,"
                           " (await indexedDB.databases()).length, document.cookie]")
    assert stored == [0, 0, 0, ""]
    page.reload()                                                        # saved by the server, not the browser (ADR-0014)
    expect(page.locator(".empty-state")).to_be_visible()
    expect(page.locator(".chat-item")).to_have_count(2)
    page.locator(".chat-open", has_text="Harbor sync interval").click()
    expect(page.locator(".msg.user")).to_contain_text("Harbor sync interval")
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")   # items read from the vault
    assert page.evaluate("async () => [localStorage.length, sessionStorage.length,"
                         " (await indexedDB.databases()).length, document.cookie]") == [0, 0, 0, ""]


def test_vela_saved_conversations_archive_reopen_delete_and_follow_forget(page, server):
    say(page, "Where does Lantern store readings?", "local")
    expect(page.locator(".msg.local")).to_be_visible()
    page.keyboard.press("F2")
    page.get_by_label("Conversation title").fill("Lantern notes")
    page.get_by_label("Conversation title").press("Enter")
    page.click("#new-chat")
    say(page, "Harbor sync interval", "local")
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    page.wait_for_load_state("networkidle")                              # the list changes before the server has saved it
    page.reload()                                                        # yesterday's chats are still there
    expect(page.locator(".chat-item")).to_have_count(2)
    expect(page.locator(".chat-list")).to_contain_text("Lantern notes")     # the manual title was saved too
    page.get_by_role("button", name="Archive conversation: Harbor sync interval").click()
    expect(page.locator(".chat-item")).to_have_count(1)
    expect(page.get_by_role("button", name="Archived (1)")).to_be_visible()
    page.wait_for_load_state("networkidle")                              # the list changes before the server has saved it
    page.reload()                                                        # archiving is saved
    expect(page.locator(".chat-item")).to_have_count(1)
    page.get_by_role("button", name="Archived (1)").click()
    page.locator(".chat-open", has_text="Harbor sync interval").click()     # an archived conversation reopens
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    page.get_by_role("button", name="Unarchive conversation: Harbor sync interval").click()
    expect(page.get_by_role("button", name="Archived (1)")).to_have_count(0)
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Delete conversation: Harbor sync interval").click()
    page.wait_for_load_state("networkidle")                              # the list changes before the server has saved it
    page.reload()                                                        # deleting is permanent
    expect(page.locator(".chat-item")).to_have_count(1)
    expect(page.locator(".chat-list")).not_to_contain_text("Harbor")
    # Forget reaches a saved conversation: the turn that used the record goes, with the manual title.
    server["app"].state.vault.delete(server["storage"]["id"])
    page.reload()
    page.locator(".chat-open").first.click()
    expect(page.locator(".chat-list")).not_to_contain_text("Lantern notes")
    expect(page.locator(".msg.local")).to_have_count(0)
    expect(page.locator("#messages")).to_contain_text("cleared")
    assert server["calls"] == []


def test_phone_width_has_a_drawer_and_no_horizontal_scroll(browser, server):
    page = open_page(browser, server, viewport={"width": 390, "height": 844})
    try:
        assert page.locator("#sidebar").bounding_box()["x"] < 0
        page.click("#toggle-sidebar")
        expect(page.locator("#new-chat")).to_be_in_viewport()
        page.mouse.click(370, 420)                                       # tapping outside the drawer closes it
        expect(page.locator("#new-chat")).not_to_be_in_viewport()
        page.click("#toggle-sidebar")
        expect(page.locator("#new-chat")).to_be_in_viewport()
        page.click("#new-chat")
        say(page, "Where does Lantern store readings?", "local")
        expect(page.locator(".msg.local")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.click("#toggle-sidebar")
        page.click("button[data-view=memory]")
        expect(page.locator("#memory-view")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert page.errors == []
    finally:
        page.context.close()


# --- Remediation round 2 (Codex delta audit of cce666f) ----------------------------------------------------------

EXCLUDED_CLAIM = "Azimuth EXCLUDED_LOCAL_751"
SECRET = "Lantern SENSITIVE_EXCL_552 calibration secret."
ORCHID = "Azimuth SYNTHETIC_ORCHID_739"


def held_state(page) -> str:
    """Everything this tab keeps about its conversations, as text."""
    return page.evaluate("JSON.stringify(state.chats)")


def reseed(page, add):
    add()
    page.reload()                                  # the library and claims are loaded at start; no conversation yet
    expect(page.locator(".empty-state")).to_be_visible()


def restore(page, backup):
    page.click("button[data-view=memory]")
    page.set_input_files("#import-file", files=[{"name": "backup.json", "mimeType": "application/json",
                                                 "buffer": json.dumps(backup).encode()}])
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#restore")


def without(server, record):
    backup = server["app"].state.vault.export()
    backup["records"] = [r for r in backup["records"] if r["id"] != record["id"]]
    backup["tombstones"] = backup.get("tombstones", []) + [{"id": record["id"],
                                                             "deleted_at": "2026-11-28T00:00:00+00:00"}]
    return backup


def delete_claim(page, text):
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".claim", has_text=text).get_by_role("button", name="Delete").click()
    expect(page.locator(".claim", has_text=text)).to_have_count(0)
    page.click("button[data-view=chat]")


# F-4: a committed restore clears conversations before any other request, whatever happens next.

def test_f4_a_restore_clears_conversations_even_when_the_refresh_fails(page, server):
    calls = server["calls"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    cloud_turn(page, "Interesting, what follows from that?", 2)
    assert STORAGE in payload_text(calls[1])
    failing = {"on": False}                        # armed by the restore request itself: opening the Memory
                                                   # view refreshes the library too, and that one must succeed

    def memories(route):
        if failing["on"] and route.request.method == "GET":
            failing["on"] = False
            return route.fulfill(status=503, content_type="application/json", body='{"detail": "unavailable"}')
        return route.continue_()
    page.route("**/api/memories*", memories)
    page.route("**/api/restore", lambda route: (failing.update(on=True), route.continue_()))
    with page.expect_response(lambda r: r.url.endswith("/api/memories") and r.status == 503):
        restore(page, without(server, server["storage"]))
    page.wait_for_timeout(300)
    assert server["storage"]["id"] not in {r["id"] for r in server["app"].state.vault.export()["records"]}
    page.click("button[data-view=chat]")
    for gone in ("Reply 1 from", "Reply 2 from", STORAGE, "How does Lantern", "Interesting, what follows"):
        expect(page.locator("#messages")).not_to_contain_text(gone)
    assert STORAGE not in held_state(page) and "Reply 1 from" not in held_state(page)
    expect(page.locator(".msg.cleared")).to_contain_text("trusted restore")
    expect(page.locator("#capture-status")).to_contain_text("could not be refreshed")
    page.unroute("**/api/memories*")
    say(page, "Continue.", "openai")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 3 from openai.")
    assert STORAGE not in payload_text(calls[2]) and "Reply 1 from" not in payload_text(calls[2])
    assert [m["role"] for m in calls[2]["messages"]] == ["system", "user"]


def test_f4_conversations_are_cleared_before_a_delayed_refresh_answers(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    held, armed = [], []
    page.route("**/api/memories*", lambda route: held.append(route) if armed and route.request.method == "GET"
               and not held else route.continue_())
    page.route("**/api/restore", lambda route: (armed.append(True), route.continue_()))
    restore(page, without(server, server["storage"]))
    deadline = time.time() + 10
    while not held:
        assert time.time() < deadline, "the refresh never started"
        page.wait_for_timeout(50)
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("trusted restore")   # while the refresh is still held
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    held[0].continue_()
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    expect(page.locator(".msg.cleared")).to_have_count(1)
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")


def test_f4_any_restore_drops_a_reply_still_in_flight(page, server):
    gate = server["provider_gate"]
    say(page, "How does Lantern store readings?", "kimi")
    gate.arm()
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/ask")):
        restore(page, server["app"].state.vault.export())                 # abort even if nothing is deleted
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    page.click("button[data-view=chat]")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    expect(page.locator(".msg.cleared")).to_contain_text("trusted restore")
    assert "Reply 1 from" not in held_state(page)


def test_f4_a_restore_drops_a_local_search_still_in_flight(page, server):
    gate = server["compile_gate"]
    gate.arm()
    say(page, "Where does Lantern store readings?", "local")
    assert gate.entered.wait(10)
    restore(page, server["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.local")).to_have_count(0)
    expect(page.locator(".msg.cleared")).to_have_count(1)
    assert STORAGE not in held_state(page)


def test_f4_a_restore_closes_an_open_review(page, server):
    say(page, "How does Lantern store readings?", "kimi")
    expect(page.locator(".msg.review")).to_be_visible()
    restore(page, server["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.review")).to_have_count(0)
    expect(page.locator(".msg.cleared")).to_have_count(1)
    expect(page.locator("#send")).to_be_enabled()
    assert server["calls"] == []


def test_f4_repeated_restores_and_a_later_turn_to_another_provider(page, server):
    calls = server["calls"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    restore(page, without(server, server["storage"]))
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    restore(page, server["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_have_count(1)
    say(page, "Summarise where we are.", "openai")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from openai.")
    assert STORAGE not in payload_text(calls[1]) and [m["role"] for m in calls[1]["messages"]] == ["system", "user"]
    restore(page, server["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_have_count(1)
    expect(page.locator(".msg.cleared")).to_contain_text("2 messages")
    expect(page.locator("#messages")).not_to_contain_text("Reply 2 from")


def test_f4_an_unknown_restore_outcome_fails_closed_and_a_refusal_keeps_conversations(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    restore(page, {"format": "not a Sovereign backup"})                     # a definite refusal: nothing changed
    expect(page.locator("#capture-status")).not_to_contain_text("Restored")
    page.wait_for_timeout(300)
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_have_count(0)
    expect(page.locator("#messages")).to_contain_text("Reply 1 from kimi.")
    page.route("**/api/restore", lambda route: route.abort())               # no answer: the vault may have changed
    restore(page, server["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("outcome is unknown")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("could not confirm")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")


def test_a_restore_brings_saved_conversations_back_and_keeps_the_ones_already_here(page, server):
    """ADR-0020: the tab drops what it holds (F-4), but the vault's conversations are reopened, not lost."""
    vault = server["app"].state.vault
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    backup = vault.export()
    kept = vault.list_conversations()[0]["id"]
    vault.set_conversation(kept, title="Harbor notes")
    [lost] = backup["conversations"]
    lost["id"], lost["turns"][0]["id"], lost["custom_title"] = "from-backup", "from-backup-1", "Older research"
    page.reload()
    page.locator(".chat-open", has_text="Harbor notes").click()
    expect(page.locator("#messages")).to_contain_text("Reply 1 from kimi.")
    restore(page, backup)
    expect(page.locator("#capture-status")).to_contain_text("Restored 1 conversation (1 exchange).")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("Open the conversation again")
    for title in ("Older research", "Harbor notes"):
        page.locator(".chat-open", has_text=title).click()
        expect(page.locator("#messages")).to_contain_text("Reply 1 from kimi.")
        expect(page.locator(".msg.cleared")).to_have_count(0)
    assert vault.get_conversation(kept)["custom_title"] == "Harbor notes"


# F-5: a deletion of an item a turn only listed keeps the turn but removes the item from everything it keeps.

def add_excluded_claim(server):
    vault = server["app"].state.vault
    evidence = vault.add("Survey sheet 751, field notes.")
    vault.add_claim(EXCLUDED_CLAIM, [evidence["id"]], "human")                # proposed: listed, never used


def test_f5_deleting_a_claim_a_local_search_only_listed_keeps_the_result_stable(page, server):
    reseed(page, lambda: add_excluded_claim(server))
    say(page, "Azimuth", "local")
    local = page.locator(".msg.local")
    expect(local).to_contain_text("EXCLUDED_LOCAL_751")                      # considered, not used
    delete_claim(page, EXCLUDED_CLAIM)
    expect(local).to_be_visible()
    expect(local).to_contain_text("No eligible record matched")              # the result itself is kept
    expect(page.locator("#messages")).not_to_contain_text("EXCLUDED_LOCAL_751")
    assert "EXCLUDED_LOCAL_751" not in held_state(page)
    assert page.errors == []


def test_f5_a_late_local_result_cannot_bring_back_a_deleted_claim(page, server):
    reseed(page, lambda: add_excluded_claim(server))
    gate = server["compile_gate"]
    gate.arm()
    say(page, "Azimuth", "local")
    assert gate.entered.wait(10)                                              # compiled while the claim existed
    delete_claim(page, EXCLUDED_CLAIM)
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator(".msg.local")).to_be_visible()
    expect(page.locator("#messages")).not_to_contain_text("EXCLUDED_LOCAL_751")
    assert "EXCLUDED_LOCAL_751" not in held_state(page)


def test_a_correction_keeps_its_restriction_and_the_interface_says_why(page, server):
    """ADR-0007 §5 and §7.5: the dialog sends no classification; library, preview and Forget explain the restriction."""
    vault = server["app"].state.vault
    old = vault.add("Lantern casing drawing, first draft.")
    vault.add("Lantern casing drawing, second draft.", supersedes_id=old["id"])
    secret = vault.add("Lantern casing supplier.", "sensitive")
    reseed(page, lambda: vault.delete(old["id"]))                             # the second draft's history is now missing
    page.click("button[data-view=memory]")
    row = page.locator(".record", has_text="second draft")
    expect(row.locator(".tag")).to_have_text("SENSITIVE · INHERITED")
    expect(page.locator(".record", has_text="Lantern casing supplier.").locator(".tag")).to_have_text("SENSITIVE")
    page.locator(".record", has_text="Lantern casing supplier.").get_by_role("button", name="Correct").click()
    expect(page.locator("#edit-dialog")).to_contain_text("A correction keeps the restriction of the record it corrects.")
    page.fill("#edit-text", "Lantern casing supplier, corrected.")
    with page.expect_request("**/correct") as sent:
        page.get_by_role("button", name="Save correction").click()
    assert sent.value.post_data_json == {"content": "Lantern casing supplier, corrected."}
    expect(page.locator(".record", has_text="supplier, corrected").locator(".tag")).to_have_text("SENSITIVE")
    assert vault.get(secret["id"]) is None
    asked = []
    page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
    row.get_by_role("button", name="Forget").click()
    page.click("button[data-view=chat]")
    say(page, "What about the Lantern casing?", "kimi")
    card = page.locator(".msg.review")
    expect(card).to_contain_text("an earlier version is missing or its history cannot be verified — stays on this device")
    assert "stay restricted to this device" in asked[0]


def test_f5_a_late_cloud_reply_cannot_recache_a_forgotten_excluded_record(page, server):
    calls, gate = server["calls"], server["provider_gate"]
    reseed(page, lambda: server["app"].state.vault.add(SECRET, "sensitive"))
    say(page, "How does Lantern store readings?", "kimi")
    card = page.locator(".msg.review")
    expect(card).to_contain_text("SENSITIVE_EXCL_552")                       # listed as not sendable
    gate.arm()
    card.get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    forget(page, "SENSITIVE_EXCL_552")
    assert "SENSITIVE_EXCL_552" not in held_state(page)                      # not even in the approved preview kept
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")   # kept: it never used it
    expect(page.locator("#messages")).not_to_contain_text("SENSITIVE_EXCL_552")
    assert "SENSITIVE_EXCL_552" not in held_state(page)
    assert "SENSITIVE_EXCL_552" not in payload_text(calls[0])                # and it was never sent


def test_f5_listed_only_deletions_keep_the_turn_and_a_later_forget_of_a_used_record_still_clears(page, server):
    def add():
        vault = server["app"].state.vault
        vault.add(SECRET, "sensitive")
        vault.add_claim("Lantern PROPOSED_THOUGHT_318 might matter.", [server["battery"]["id"]], "human")
    reseed(page, add)
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    assert "SENSITIVE_EXCL_552" in held_state(page) and "PROPOSED_THOUGHT_318" in held_state(page)
    forget(page, "SENSITIVE_EXCL_552")
    delete_claim(page, "Lantern PROPOSED_THOUGHT_318")
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")
    expect(page.locator(".msg.cleared")).to_have_count(0)
    held = held_state(page)
    assert "SENSITIVE_EXCL_552" not in held and "PROPOSED_THOUGHT_318" not in held
    page.locator(".msg.assistant").last.locator("button.cite").first.click()   # the kept details still work
    expect(page.locator("#prov-dialog")).to_be_visible()
    page.click("#prov-close")
    forget(page, "Lantern stores readings in SQLite")                         # a used record: the turn is cleared
    expect(page.locator(".msg.cleared")).to_contain_text("1 message")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    assert STORAGE not in held_state(page)
    assert page.errors == []


# F-6: a title derived from a cleared message is cleared with it.

def test_f6_clearing_the_first_message_clears_the_title_everywhere(page, server):
    reseed(page, lambda: server["app"].state.vault.add(ORCHID))
    cloud_turn(page, ORCHID, 1, "kimi")
    expect(page.locator("#chat-title")).to_have_text(ORCHID)
    forget(page, "SYNTHETIC_ORCHID_739")
    expect(page.locator("#chat-title")).to_have_text("Conversation cleared")
    expect(page.locator("#chat-list")).not_to_contain_text("ORCHID")
    assert "ORCHID" not in (page.locator(".chat-delete").get_attribute("aria-label") or "")
    assert "ORCHID" not in (page.locator(".chat-open").get_attribute("title") or "")
    page.fill("#chat-search", "ORCHID")
    expect(page.locator("#chat-list")).to_contain_text("No conversation matches.")
    page.fill("#chat-search", "")
    assert "ORCHID" not in held_state(page)
    say(page, "Harbor sync interval", "local")                                # a new message names it again
    expect(page.locator("#chat-title")).to_have_text("Harbor sync interval")


def test_f6_a_kept_first_message_keeps_its_title_and_a_late_reply_cannot_restore_a_cleared_one(page, server):
    gate = server["provider_gate"]
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    cloud_turn(page, "How does Lantern store readings?", 2)
    forget(page, "Lantern stores readings in SQLite")
    expect(page.locator("#chat-title")).to_have_text("Tell me about Harbor sync.")   # its first message is kept
    page.click("#new-chat")
    say(page, "How long does the Lantern battery last?", "kimi")
    gate.arm()
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    assert gate.entered.wait(10)
    with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/ask")):
        forget(page, "Lantern battery lasts about 14 days")
    gate.release()
    assert gate.resumed.wait(10)
    page.wait_for_timeout(300)
    expect(page.locator("#chat-title")).to_have_text("Conversation cleared")
    expect(page.locator("#chat-list")).not_to_contain_text("Lantern battery")
    assert "How long does the Lantern battery" not in held_state(page)


STORED_DATES = """() => Object.fromEntries([
  "2026-11-28T03:00:00+00:00", "2024-02-29T10:00:00+00:00", "2026-01-31T23:59:59Z", "2026-07-01T12:00:00.250000+02:00",
  "2026-02-30T00:00:00Z", "2026-99-99INVALID", "２０２６-０２-３０", "2025-02-29T10:00:00+00:00", "2026-11-28T24:00:00+00:00",
  "2026-11-28T10:00:00+25:00", "2026-11-28", "2026-11-28T10:00:00+00:00 and more", 7,
].map(v => [String(v), storedDate(v)]))"""


def test_f8_the_ui_shows_a_date_only_for_a_valid_stored_timestamp(page):
    shown = page.evaluate(STORED_DATES)
    assert shown.pop("2026-11-28T03:00:00+00:00") == "2026-11-28 03:00"
    assert shown.pop("2024-02-29T10:00:00+00:00") == "2024-02-29 10:00"
    assert shown.pop("2026-01-31T23:59:59Z") == "2026-01-31 23:59"
    assert shown.pop("2026-07-01T12:00:00.250000+02:00") == "2026-07-01 12:00"
    assert all(value is None for value in shown.values()), shown


TOO_LONG = """() => {
  const big = "sovereigncontext".repeat(1000);           // valid (16,000 code points) but 31,000 once quoted
  const chat = {id: "too-long", turns: [{id: "big", message: big, provider: "kimi", pins: [], status: "done",
    reply: big, used: [], listed: [], seq: 1}], updated: Date.now()};
  state.chats.unshift(chat); state.activeId = chat.id; drawChatList(); drawChat();
}"""


def test_f7_a_history_too_long_once_quoted_is_refused_visibly_and_sends_nothing(page, server):
    page.evaluate(TOO_LONG)
    say(page, "Where are we now?", "kimi")
    failed = page.locator(".msg.failed")
    expect(failed).to_contain_text("longer than the conversation history budget")
    expect(failed).not_to_contain_text("sovereigncontext")
    expect(failed.get_by_role("button", name="Remove")).to_be_visible()
    assert server["calls"] == []



def test_f8_the_ui_and_the_compiler_agree_on_every_stored_timestamp(page):
    # Codex round 3: the compiler accepted normalised offsets the UI refused, and the UI refused valid years 0001-0099
    # (Date.UTC maps years 0-99 to 1900-1999). Both implementations must give the same verdict and date.
    from tests.test_conversation import INVALID_STAMPS, VALID_STAMPS
    cases = list(VALID_STAMPS) + INVALID_STAMPS + ["1600-02-29T00:00:00Z", "2100-02-29T00:00:00Z", "9999-12-31T23:59:59Z"]
    shown = page.evaluate("cases => cases.map(v => storedDate(v))", cases)
    for stamp, ui in zip(cases, shown):
        server = context.stored_date(stamp)
        assert (ui is None) == (server is None), (stamp, ui, server)
        assert ui is None or ui[:10] == server, (stamp, ui, server)
    assert dict(zip(cases, shown))["0050-01-01T00:00:00+00:00"] == "0050-01-01 00:00"


# F-9: a deletion whose outcome is unknown must end in a stable state, never an endless recompilation.

LOOP_CLAIM = "Azimuth LOOP_CANARY"


@pytest.mark.parametrize("failure", ["abort", "503"])
def test_f9_an_uncertain_deletion_of_a_listed_item_settles_without_recompiling_forever(page, server, failure):
    def add():
        vault = server["app"].state.vault
        evidence = vault.add("Survey sheet 913, field notes.")
        vault.add_claim(LOOP_CLAIM, [evidence["id"]], "human")                 # proposed: listed, never used
    reseed(page, add)
    say(page, "Azimuth", "kimi")
    expect(page.locator(".msg.review")).to_contain_text("LOOP_CANARY")
    compiles = []
    page.on("request", lambda r: compiles.append(r.url) if r.url.endswith("/api/context/compile") else None)

    def refuse(route):
        if route.request.method != "DELETE":
            return route.continue_()
        if failure == "abort":
            return route.abort()                                              # never reaches the server
        return route.fulfill(status=503, content_type="application/json", body='{"detail": "unavailable"}')
    page.route("**/api/claims/*", refuse)
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())                       # confirm; the alert is dismissed
    page.locator(".claim", has_text=LOOP_CLAIM).get_by_role("button", name="Delete").click()
    page.click("button[data-view=chat]")
    page.wait_for_timeout(1500)
    settled = len(compiles)
    page.wait_for_timeout(1500)
    assert len(compiles) == settled <= 1, len(compiles)                        # one compile, nothing more after
    failed = page.locator(".msg.failed")
    expect(failed).to_contain_text("still holds")
    assert any(c["text"] == LOOP_CLAIM for c in server["app"].state.vault.export()["claims"])   # not deleted
    expect(page.locator(".msg.review")).to_have_count(0)                      # nothing can be approved
    expect(page.locator("#send")).to_be_enabled()                            # the composer is not blocked
    assert "LOOP_CANARY" not in held_state(page) and server["calls"] == []
    page.unroute("**/api/claims/*")                                           # recovery: delete it for real,
    delete_claim(page, LOOP_CLAIM)
    failed.get_by_role("button", name="Try again").click()                   # then prepare the message again
    expect(page.locator(".msg.review")).to_be_visible()
    expect(page.locator(".msg.review")).not_to_contain_text("LOOP_CANARY")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")
    assert "LOOP_CANARY" not in payload_text(server["calls"][0])


def test_f9_an_uncertain_forget_of_a_used_record_clears_and_offers_nothing_that_still_holds_it(page, server):
    calls = server["calls"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    page.route("**/api/memories/*", lambda route: route.abort() if route.request.method == "DELETE" else route.continue_())
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".record", has_text="Lantern stores readings in SQLite").get_by_role("button", name="Forget").click()
    expect(page.locator("#capture-status")).to_contain_text("outcome is unknown")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_contain_text("could not confirm")   # fail closed: the chain is cleared
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    compiles = []
    page.on("request", lambda r: compiles.append(r.url) if r.url.endswith("/api/context/compile") else None)
    say(page, "How does Lantern store readings?", "openai")                  # the record still exists on the server
    page.wait_for_timeout(1500)
    settled = len(compiles)
    page.wait_for_timeout(1500)
    assert len(compiles) == settled <= 1, len(compiles)
    expect(page.locator(".msg.failed")).to_contain_text("still holds")
    expect(page.locator(".msg.review")).to_have_count(0)
    assert STORAGE not in held_state(page) and len(calls) == 1


# --- Post-merge corrections (automated Codex review of a939e2e, 2026-12-01) ------------------------------------
# PM-1: a vault change whose success response cannot be read is an unknown outcome, never an empty success.
# PM-2: a failed regeneration cannot be retried once the conversation has moved on.

UNREADABLE = {"empty": "", "truncated": '{"records_forgotten": 1, "record_ids": ["', "not json": "<html>gateway</html>"}


def unreadable(body):
    """Let a mutation really reach the server (and commit), then deliver a success status with a broken body."""
    def handle(route):
        if route.request.method not in ("DELETE", "POST"):
            return route.continue_()
        response = route.fetch()
        return route.fulfill(status=response.status, body=body, headers={
            "content-type": "application/json", "x-sovereign-changes": response.headers.get("x-sovereign-changes", "")})
    return handle


@pytest.mark.parametrize("body", sorted(UNREADABLE))
def test_pm1_a_committed_forget_whose_response_cannot_be_read_still_clears_its_chain(page, server, body):
    calls = server["calls"]
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    cloud_turn(page, "Interesting, what follows from that?", 2)
    page.route("**/api/memories/*", unreadable(UNREADABLE[body]))
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda r: r.request.method == "DELETE"):
        page.locator(".record", has_text="Lantern stores readings in SQLite").get_by_role("button", name="Forget").click()
    page.wait_for_timeout(300)
    page.unroute("**/api/memories/*")
    assert server["storage"]["id"] not in {r["id"] for r in server["app"].state.vault.export()["records"]}  # committed
    page.click("button[data-view=chat]")
    for gone in ("Reply 1 from", "Reply 2 from", STORAGE):
        expect(page.locator("#messages")).not_to_contain_text(gone)
    assert STORAGE not in held_state(page) and "Reply 1 from" not in held_state(page)
    say(page, "Continue.", "openai")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 3 from openai.")
    assert STORAGE not in payload_text(calls[2]) and "Reply 2 from" not in payload_text(calls[2])
    expect(page.locator(".msg.cleared")).to_contain_text("could not confirm")
    page.click("button[data-view=memory]")
    expect(page.locator("#capture-status")).to_contain_text("outcome is unknown")
    expect(page.locator("#capture-status")).not_to_contain_text("record_ids")             # names no body content


def test_pm1_a_committed_restore_whose_response_cannot_be_read_clears_without_a_script_error(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.route("**/api/restore", unreadable("{"))
    restore(page, without(server, server["storage"]))
    page.wait_for_timeout(500)
    page.click("button[data-view=chat]")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    expect(page.locator(".msg.cleared")).to_have_count(1)
    assert page.errors == []
    page.click("button[data-view=memory]")
    expect(page.locator("#capture-status")).to_contain_text("outcome is unknown")


def test_pm1_a_committed_claim_deletion_whose_response_cannot_be_read_clears_its_chain(page, server):
    cloud_turn(page, "How long does the Lantern battery last?", 1, "kimi")    # uses the approved claim
    page.route("**/api/claims/*", unreadable("not json"))
    page.click("button[data-view=memory]")
    alerts = []
    page.on("dialog", lambda dialog: (alerts.append(dialog.message), dialog.accept()))
    with page.expect_response(lambda r: r.request.method == "DELETE"):
        page.locator(".claim", has_text="Lantern battery lasts about two weeks").get_by_role("button", name="Delete").click()
    page.wait_for_timeout(300)
    page.unroute("**/api/claims/*")
    page.click("button[data-view=chat]")
    assert any("outcome is unknown" in a for a in alerts), alerts             # reported as unknown, not as success
    assert not any(c["id"] == server["claim"]["id"] for c in server["app"].state.vault.export()["claims"])
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    expect(page.locator(".msg.cleared")).to_have_count(1)
    assert "Reply 1 from" not in held_state(page)


def test_pm1_an_unreadable_preview_is_a_sanitised_error_and_sends_nothing(page, server):
    page.route("**/api/context/compile", lambda route: route.fulfill(
        status=200, content_type="application/json", body='{"outbound": {"messages": "PRIVATE-FRAGMENT'))
    say(page, "How does Lantern store readings?", "kimi")
    failed = page.locator(".msg.failed")
    expect(failed).to_contain_text("could not be read")
    expect(failed).not_to_contain_text("PRIVATE-FRAGMENT")
    expect(page.locator("#send")).to_be_enabled()
    assert server["calls"] == [] and page.errors == []


def test_pm2_a_failed_regeneration_cannot_be_retried_after_the_conversation_moved_on(page, server):
    calls, vault = server["calls"], server["app"].state.vault
    claim_key = f"claim:{server['claim']['id']}"
    cloud_turn(page, "How long does the Lantern battery last?", 1, "kimi")     # uses the approved claim (M1)
    assert claim_key in page.evaluate("state.chats[0].turns[0].used")
    page.select_option("#provider", "openai")                                    # regenerate with another provider,
    page.route("**/api/ask", lambda route: route.fulfill(status=502, content_type="application/json",
                                                        body='{"detail": "The model request failed."}'))
    page.locator(".msg.assistant").last.get_by_role("button", name="Regenerate with OpenAI").click()
    approve(page)
    expect(page.locator(".msg.failed")).to_be_visible()                          # which fails
    page.unroute("**/api/ask")
    cloud_turn(page, "Interesting, what follows from that?", 2, "kimi")         # the conversation moves on,
    assert "Reply 1 from kimi." in payload_text(calls[1])                       # carrying the original reply
    vault.transition_claim(server["claim"]["id"], "contested", "synthetic test", "approved")
    retry = page.get_by_role("button", name="Try again")
    if retry.count():                                                            # an old retry would now replace
        retry.first.click()                                                      # the exchange that used the claim
        approve(page)
        expect(page.locator(".msg.assistant", has_text="Reply 3 from openai.")).to_have_count(1)
    delete_claim(page, "Lantern battery lasts about two weeks")
    for gone in ("Reply 1 from", "Reply 2 from"):                               # the downstream reply goes too
        expect(page.locator("#messages")).not_to_contain_text(gone)
    assert "Reply 2 from" not in held_state(page)
    say(page, "Summarise where we are.", "openai")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("from openai.")
    assert "Reply 2 from" not in payload_text(calls[-1]) and "Reply 1 from" not in payload_text(calls[-1])
    expect(page.get_by_role("button", name="Try again")).to_have_count(0)


def test_pm2_a_failed_regeneration_can_still_be_retried_or_removed_while_it_is_the_last_exchange(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    page.route("**/api/ask", lambda route: route.fulfill(status=502, content_type="application/json",
                                                        body='{"detail": "The model request failed."}'))
    page.locator(".msg.assistant").last.get_by_role("button", name="Regenerate").click()
    approve(page)
    failed = page.locator(".msg.failed")
    expect(failed).to_be_visible()
    page.unroute("**/api/ask")
    failed.get_by_role("button", name="Try again").click()                      # still the last exchange: allowed
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from kimi.")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")        # it replaced the original
    expect(page.locator(".msg.user")).to_have_count(1)


@pytest.mark.parametrize("corruption", ["object", "null", "array", "empty_ids", "wrong_id", "duplicate_id", "wrong_count", "not_removed", "missing_claims"])
def test_forget_valid_json_must_match_the_confirmed_impact_before_history_survives(page, server, corruption):
    """F-1: valid JSON is not evidence that a successful mutation's result can be trusted."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")

    def corrupt_success(route):
        if route.request.method != "DELETE":
            return route.continue_()
        response = route.fetch()  # actually commit, then corrupt only the receipt
        result = response.json()
        assert response.status == 200 and result["removed"] is True
        if corruption == "object":
            result = {}
        elif corruption == "null":
            result = None
        elif corruption == "array":
            result = []
        elif corruption == "empty_ids":
            result.update(record_ids=[], claim_ids=[], records_forgotten=0, claims_forgotten=0)
        elif corruption == "wrong_id":
            result["record_ids"] = ["different-record"]
        elif corruption == "duplicate_id":
            result["record_ids"] *= 2
            result["records_forgotten"] *= 2
        elif corruption == "wrong_count":
            result["records_forgotten"] = "1"
        elif corruption == "not_removed":
            result["removed"] = False
        elif corruption == "missing_claims":
            del result["claim_ids"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(result))

    page.route("**/api/memories/*", corrupt_success)
    page.click("button[data-view=memory]")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".record", has_text=STORAGE).get_by_role("button", name="Forget", exact=True).click()
    expect(page.locator("#capture-status")).to_contain_text("outcome is unknown")
    expect(page.locator("#capture-status")).to_contain_text("response could not be verified")
    assert server["storage"]["id"] not in {r["id"] for r in server["app"].state.vault.export()["records"]}
    page.unroute("**/api/memories/*")
    page.click("button[data-view=chat]")
    expect(page.locator(".msg.cleared")).to_be_visible()
    assert STORAGE not in held_state(page)
    say(page, "Continue.", "openai")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from openai.")
    assert STORAGE not in payload_text(server["calls"][-1])


@pytest.mark.parametrize("label,phrase", [
    ("Explain a concept", "Explain the intuition"),
    ("Ask me questions", "one question at a time"),
    ("Guide a solution", "one hint at a time"),
    ("Practice independently", "without the solution"),
    ("Challenge my reasoning", "look for counterexamples"),
    ("Synthesize sources", "Do not imply that you browsed"),
])
def test_study_starters_are_editable_and_send_only_the_exact_approved_preview(page, server, label, phrase):
    expect(page.locator("#count")).to_have_text("3 shown")
    page.wait_for_load_state("networkidle")                         # the page's own start-up reads
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.locator("#study-starters summary").click()
    page.get_by_role("button", name=label, exact=True).click()
    message = page.locator("#message")
    expect(message).to_be_focused()
    original = message.input_value()
    assert phrase in original
    selection = message.evaluate("t => t.value.slice(t.selectionStart, t.selectionEnd)")
    assert selection.startswith("[") and selection.endswith("]")
    assert requests == [] and server["calls"] == []
    # Replace the selected placeholder, leaving the complete instruction visible and editable.
    page.keyboard.insert_text("numerical integration")
    edited = message.input_value()
    assert edited == original.replace(selection, "numerical integration")
    if label == "Explain a concept":
        shot(page, "study-starters-desktop")
    page.press("#message", "Enter")
    card = page.locator(".msg.review")
    expect(card).to_be_visible()
    card.locator("summary", has_text="Exact payload").click()
    expect(card.locator(".payload pre")).to_contain_text(edited)
    preview = page.evaluate("activeChat().turns.at(-1).plan.outbound.messages")
    assert server["calls"] == []
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from kimi.")
    assert server["calls"][0]["messages"] == preview


@pytest.mark.parametrize("draft", ["Keep my existing proof attempt.", " \n "])
def test_study_starter_never_overwrites_an_existing_draft(page, server, draft):
    page.fill("#message", draft)
    page.locator("#study-starters summary").click()
    page.get_by_role("button", name="Guide a solution", exact=True).click()
    expect(page.locator("#message")).to_have_value(draft)
    expect(page.locator("#message")).to_be_focused()
    expect(page.locator("#study-status")).to_contain_text("Your draft is unchanged")
    assert server["calls"] == []


def test_study_starters_are_disabled_while_a_preview_is_pending(page, server):
    page.locator("#study-starters summary").click()
    say(page, "Explain numerical integration", "kimi")
    expect(page.locator(".msg.review")).to_be_visible()
    for button in page.locator("#study-options button").all():
        expect(button).to_be_disabled()
    expect(page.locator("#study-status")).to_contain_text("Approve or cancel")
    page.locator(".msg.review").get_by_role("button", name="Cancel", exact=True).click()
    expect(page.get_by_role("button", name="Guide a solution", exact=True)).to_be_enabled()
    expect(page.locator("#message")).to_have_value("Explain numerical integration")
    assert server["calls"] == []


def test_study_starters_keyboard_phone_and_reload_without_persistence(page, server):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 390, "height": 844})
    page.select_option("#provider", "local")
    summary = page.locator("#study-starters summary")
    summary.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Explain a concept", exact=True)).to_be_visible()
    expect(page.locator("#study-starters")).to_contain_text("Local mode searches records only; it cannot tutor")
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Explain a concept", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_be_focused()
    page.keyboard.insert_text("the trapezoidal rule")
    assert "the trapezoidal rule" in page.input_value("#message")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    shot(page, "study-starters-phone")
    assert server["calls"] == []
    page.reload()
    expect(page.locator(".empty-state")).to_be_visible()
    expect(page.locator("#message")).to_have_value("")
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert server["calls"] == []


# VELA WP-01: conversation renaming, long input, scroll follow and the composer model selector.

def test_vela_conversation_title_can_be_renamed_by_keyboard_and_survives_new_turns(page, server):
    say(page, "Where does Lantern store readings?", "local")
    expect(page.locator(".msg.local")).to_be_visible()
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    page.keyboard.press("F2")
    title = page.get_by_label("Conversation title")
    expect(title).to_be_focused()
    title.fill("x" * 121)                                    # too long: refused with a reason, nothing cut
    title.press("Enter")
    expect(page.locator(".title-help")).to_contain_text("at most 120 characters")
    expect(title).to_have_value("x" * 121)
    title.fill("Field notes on Lantern")
    title.press("Escape")                                    # cancel keeps the earlier title
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    page.get_by_role("button", name="Rename conversation").click()
    page.get_by_label("Conversation title").fill("  Field   notes on Lantern ")
    page.get_by_label("Conversation title").press("Enter")
    expect(page.locator("#chat-title")).to_have_text("Field notes on Lantern")
    expect(page.locator(".chat-item.active")).to_contain_text("Field notes on Lantern")
    say(page, "Harbor sync interval", "local")               # a later turn never overwrites a manual title
    expect(page.locator(".msg.local")).to_have_count(2)
    expect(page.locator("#chat-title")).to_have_text("Field notes on Lantern")
    page.click("#new-chat")
    page.locator(".chat-open", has_text="Field notes").click()
    expect(page.locator("#chat-title")).to_have_text("Field notes on Lantern")
    page.get_by_role("button", name="Rename conversation").click()
    page.get_by_label("Conversation title").fill("")           # empty restores the automatic title
    page.get_by_label("Conversation title").press("Enter")
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert server["calls"] == []


def test_vela_long_pasted_input_is_kept_whole_and_refused_explicitly(page, server):
    bound = page.evaluate("SovereignAccess.fetch('/api/status').then(r => r.json()).then(s => s.conversation.max_question_chars)")
    assert bound == 16_000
    text = ("Proof sketch. " * (bound // 14 + 1))[:bound + 1]   # one character above the published bound
    page.focus("#message")
    page.keyboard.insert_text(text)                           # a paste goes through the same insertion path
    assert page.evaluate("document.getElementById('message').value.length") == len(text)
    assert page.locator("#message").get_attribute("maxlength") is None
    # the box grows with the text, up to 40% of the viewport, then scrolls inside itself
    assert page.evaluate("(t => t.clientHeight >= Math.min(220, innerHeight * 0.4) - 2 && t.scrollHeight > t.clientHeight)(document.getElementById('message'))")
    expect(page.locator("#composer-limit")).to_contain_text("/ 16,000")
    page.press("#message", "Enter")
    expect(page.locator("#composer-note")).to_contain_text("Nothing was sent and your text is kept")
    assert page.evaluate("document.getElementById('message').value.length") == len(text)
    expect(page.locator(".msg.user")).to_have_count(0)
    page.get_by_role("button", name="Compare models", exact=True).click()   # the same bound applies to comparisons
    expect(page.get_by_label("Comparison question")).to_have_count(0)
    expect(page.locator("#composer-note")).to_contain_text("Nothing was sent and your text is kept")
    assert page.evaluate("document.getElementById('message').value.length") == len(text)
    page.fill("#message", "Where does Lantern store readings?")
    expect(page.locator("#composer-note")).not_to_contain_text("Nothing was sent")
    assert server["calls"] == []


def test_vela_a_long_message_is_sent_whole_and_the_card_says_what_selected_memory(page, server):
    """ADR-0004 A1: a 3,000-character message is accepted and sent whole; only its first and last 1,000 select memory."""
    text = "Where does Lantern store readings? " + "Background paragraph for the question. " * 76
    assert 2_000 < len(text) < 16_000
    say(page, text, "kimi")
    card = page.locator(".msg.review").last
    expect(card.locator(".search-scope")).to_contain_text("first 1,000 and last 1,000 characters of this message")
    approve(page)
    expect(page.locator(".msg.assistant:not(.local)").last).to_contain_text("Reply 1 from kimi")
    assert text.strip() in server["calls"][-1]["messages"][-1]["content"]   # the whole message reached the provider
    say(page, "Lantern " * 300, "local")                            # local answers say the same, and call no model
    expect(page.locator(".msg.local").last.locator(".search-scope")).to_be_visible()
    say(page, "Where does Lantern store readings?", "local")       # short messages carry no note
    expect(page.locator(".msg.local").last).to_be_visible()
    expect(page.locator(".msg.local")).to_have_count(2)
    expect(page.locator(".msg.local").last.locator(".search-scope")).to_have_count(0)


def test_vela_reader_can_scroll_up_while_a_reply_is_pending_and_return_to_latest(page, server):
    for i in range(8):
        say(page, f"Where does Lantern store readings? {i}", "local")
        expect(page.locator(".msg.local")).to_have_count(i + 1)
    box = page.locator("#messages")
    assert page.evaluate("(b => b.scrollHeight > b.clientHeight * 1.5)(document.getElementById('messages'))")
    gate = server["provider_gate"]
    say(page, "How long does the Lantern battery last?", "kimi")
    gate.arm()
    approve(page)
    assert gate.entered.wait(10)                              # the provider is now holding the request
    box.evaluate("b => { b.scrollTop = 0; b.dispatchEvent(new Event('scroll')); }")
    expect(page.locator("#jump-latest")).to_be_visible()
    gate.release()
    expect(page.locator(".msg.assistant:not(.local)").last).to_contain_text("Reply 1 from kimi")
    assert box.evaluate("b => b.scrollTop") < 50              # the arriving reply did not pull the reader down
    page.locator("#jump-latest").click()
    assert box.evaluate("b => b.scrollHeight - b.scrollTop - b.clientHeight") < 40
    expect(page.locator("#jump-latest")).to_be_hidden()
    say(page, "Harbor sync interval", "local")                # following resumed: new output stays in view
    expect(page.locator(".msg.local")).to_have_count(9)
    assert box.evaluate("b => b.scrollHeight - b.scrollTop - b.clientHeight") < 40


def test_vela_model_selection_sits_in_the_composer_next_to_send(page, server):
    composer = page.locator(".composer-box")
    expect(composer.locator("#provider")).to_be_visible()
    expect(composer.locator("#model")).to_be_attached()
    right = page.locator(".composer-right > *")
    assert right.evaluate_all("nodes => nodes.map(n => n.querySelector('select')?.id || n.id)") == ["provider", "model", "effort", "send", "stop"]
    expect(page.locator("#effort")).to_be_hidden()                        # shown only for a model with effort levels
    expect(page.locator("#stop")).to_be_hidden()                          # Stop replaces Send only while a reply is due
    page.select_option("#provider", "local")
    expect(page.locator("#composer-note")).to_contain_text("No model is called")
    page.keyboard.press("Tab")
    assert server["calls"] == []


def _contrast(page, fg, bg):
    return page.evaluate("""([fg, bg]) => {
      const rgb = v => { const d = document.createElement('div'); d.style.color = v; document.body.append(d);
        const m = getComputedStyle(d).color.match(/[\\d.]+/g).map(Number); d.remove(); return m.slice(0, 3); };
      const lum = c => { const [r, g, b] = c.map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const [a, b] = [lum(rgb(fg)), lum(rgb(bg))]; return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    }""", [fg, bg])


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_vela_identity_and_themes_follow_the_system_and_keep_text_contrast(browser, server, scheme):
    page = open_page(browser, server, color_scheme=scheme)
    try:
        assert page.title() == "VELA"
        expect(page.locator("#brand-name")).to_have_text("VELA")
        expect(page.locator(".continuity")).to_contain_text("Saved on this computer")
        theme = "light" if scheme == "light" else "dark"
        assert page.locator("html").get_attribute("data-theme") == theme   # follows the system before any choice
        other = "dark" if scheme == "light" else "light"                    # the system switches (e.g. macOS Auto)
        page.emulate_media(color_scheme=other)
        expect(page.locator("html")).to_have_attribute("data-theme", other)
        expect(page.locator("#appearance")).to_have_text("Daylight appearance" if other == "dark" else "Blue Hour appearance")
        page.emulate_media(color_scheme=scheme)
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        assert page.evaluate("document.getElementById('chat-view').classList.contains('is-empty')")
        for _ in range(2):
            for fg, bg in [("var(--text-primary)", "var(--surface-canvas)"), ("var(--text-secondary)", "var(--surface-canvas)"),
                           ("var(--text-secondary)", "var(--surface-sidebar)"), ("var(--accent-text)", "var(--surface-panel)"),
                           ("var(--state-disclosure)", "var(--surface-panel)"), ("var(--state-error)", "var(--surface-panel)"),
                           ("var(--text-on-accent)", "var(--accent-primary)")]:
                assert _contrast(page, fg, bg) >= 4.5, (page.locator("html").get_attribute("data-theme"), fg, bg)
            label = page.locator("#appearance").inner_text()
            page.locator("#appearance").click()
            expect(page.locator("#appearance")).not_to_have_text(label)
            expect(page.locator("#appearance")).to_have_attribute("title", re.compile("Remembered on this computer"))
            page.reload()                                             # the choice is kept by the server, not the browser
            expect(page.locator("html")).to_have_attribute("data-theme", other if _ == 0 else theme)
            expect(page.locator("#brand-name")).to_have_text("VELA")
        assert page.locator("html").get_attribute("data-theme") == theme   # chosen explicitly, and still after reload
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        page.emulate_media(color_scheme=other)                         # an explicit choice no longer follows the system
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("""SovereignAccess.fetch('/api/preferences', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({theme: 'system'})}).then(r => r.status)""") == 200
        page.reload()                                                  # back to following the system
        expect(page.locator("#appearance")).to_have_attribute("title", re.compile("Follows your system"))
        say(page, "Where does Lantern store readings?", "local")       # the atmosphere leaves once there is reading
        expect(page.locator(".msg.local")).to_be_visible()
        assert not page.evaluate("document.getElementById('chat-view').classList.contains('is-empty')")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert page.errors == []
    finally:
        page.context.close()


def test_vela_untouched_rename_stores_nothing_and_forget_clears_a_manual_title(page, server):
    # Review finding 1: a title typed or kept from a cleared first message must not survive Forget (F-6).
    say(page, "Harbor syncs every 5 minutes. What else?", "local")
    expect(page.locator(".msg.local")).to_contain_text("Harbor syncs every 5 minutes.")
    page.keyboard.press("F2")
    page.get_by_label("Conversation title").press("Tab")                  # opened and left unchanged
    expect(page.locator("#chat-title")).to_have_text("Harbor syncs every 5 minutes. What else?")
    assert page.evaluate("activeChat().customTitle ?? null") is None
    page.get_by_role("button", name="Rename conversation").click()
    page.get_by_label("Conversation title").fill("Harbor syncs every 5 minutes")
    page.get_by_label("Conversation title").press("Enter")
    forget(page, "Harbor syncs every 5 minutes.")
    expect(page.locator(".msg.cleared")).to_be_visible()
    expect(page.locator("#chat-title")).to_have_text("Conversation cleared")
    expect(page.locator("#chat-list")).not_to_contain_text("Harbor")
    assert "Harbor syncs" not in held_state(page)
    page.click("#new-chat")                                                  # a later message counts too
    say(page, "An unrelated opening question", "local")
    expect(page.locator(".msg.local")).to_have_count(1)
    say(page, "Lantern stores readings in SQLite on the device?", "local")
    expect(page.locator(".msg.local")).to_have_count(2)
    page.get_by_role("button", name="Rename conversation").click()
    page.get_by_label("Conversation title").fill("Lantern stores readings in SQLite")
    page.get_by_label("Conversation title").press("Enter")
    forget(page, "Lantern stores readings in SQLite on the device.")
    expect(page.locator("#chat-title")).to_have_text("An unrelated opening question")
    assert "Lantern stores readings in SQLite\"" not in held_state(page)


def test_vela_an_open_title_editor_never_renames_another_conversation(page, server):
    # Review finding 2: switching or deleting conversations closes the editor without saving.
    say(page, "Where does Lantern store readings?", "local")
    expect(page.locator(".msg.local")).to_be_visible()
    page.keyboard.press("F2")
    page.get_by_label("Conversation title").fill("x" * 121)
    page.get_by_label("Conversation title").press("Enter")                # invalid: stays open
    page.click("#new-chat")
    expect(page.get_by_label("Conversation title")).to_have_count(0)
    expect(page.locator("#chat-title")).to_have_text("New conversation")      # closed without saving anywhere
    page.locator(".chat-open", has_text="Where does Lantern").click()
    expect(page.locator("#chat-title")).to_have_text("Where does Lantern store readings?")
    page.keyboard.press("F2")                                               # a valid edit, then a click elsewhere
    page.get_by_label("Conversation title").fill("Lantern storage")
    page.locator(".chat-open", has_text="New conversation").click()          # one click both saves and switches
    expect(page.locator("#chat-title")).to_have_text("New conversation")
    expect(page.locator(".chat-list")).to_contain_text("Lantern storage")
    assert server["calls"] == []


def test_vela_builder_view_is_read_only_and_honest_about_a_missing_ledger(page, server, tmp_path, monkeypatch):
    from sovereign import builder_view
    from sovereign_builder.ledger import Ledger
    monkeypatch.delenv(builder_view.ENV, raising=False)
    page.get_by_role("button", name="Builder read-only").click()
    view = page.locator("#builder-view")
    expect(view).to_be_visible()
    expect(view).to_contain_text("Not configured")
    expect(view).to_contain_text("never invents Builder activity")
    expect(view.locator("table")).to_have_count(0)
    path = tmp_path / "ledger.sqlite3"
    ledger = Ledger(path)
    ledger.intake([{"id": "T1", "objective": "Synthetic bounded task", "repo": "/synthetic/repo", "baseline": "a" * 40,
                    "write_scopes": ["t1.py"], "locks": [], "dependencies": [], "max_attempts": 2, "max_seconds": 60,
                    "lease_seconds": 30, "acceptance": "Synthetic", "protected_paths": [], "skills": [], "hold": None}],
                  "synthetic approval")
    ledger.close()
    monkeypatch.setenv(builder_view.ENV, str(path))
    page.get_by_role("button", name="Memory").click()
    page.get_by_role("button", name="Builder read-only").click()
    expect(view.locator("tbody tr")).to_have_count(1)
    expect(view.locator("tbody")).to_contain_text("Synthetic bounded task")
    expect(view.locator("tbody")).to_contain_text("READY")
    expect(view).to_contain_text("merge never authorized here")
    expect(view.locator(".builder-events li")).to_have_count(1)
    expect(view.get_by_role("button")).to_have_count(0)                     # nothing in the view can act
    assert page.errors == []


def test_vela_one_exchange_can_be_removed_and_the_rest_of_the_conversation_stays(page, server):
    for i in range(3):
        say(page, f"Where does Lantern store readings? number {i}", "local")
        expect(page.locator(".msg.local")).to_have_count(i + 1)
    page.keyboard.press("F2")
    page.get_by_label("Conversation title").fill("Lantern notes")
    page.get_by_label("Conversation title").press("Enter")
    expect(page.locator("#chat-title")).to_have_text("Lantern notes")
    page.once("dialog", lambda d: d.accept())
    page.locator(".msg.local").nth(1).get_by_role("button", name="Remove this message and its reply").click()
    expect(page.locator(".msg.local")).to_have_count(2)
    expect(page.locator(".msg.user")).to_have_count(2)
    expect(page.locator("#messages")).not_to_contain_text("number 1")
    expect(page.locator("#messages")).to_contain_text("number 2")
    expect(page.locator("#chat-title")).not_to_have_text("Lantern notes")   # clearing a message clears a manual title
    expect(page.locator(".chat-item")).to_have_count(1)                      # the conversation itself stays
    page.once("dialog", lambda d: d.dismiss())                                # cancelling the confirmation keeps it
    page.locator(".msg.local").first.get_by_role("button", name="Remove this message and its reply").click()
    expect(page.locator(".msg.local")).to_have_count(2)
    assert server["calls"] == [] and page.errors == []


def test_vela_memory_boxes_never_cut_a_paste(page, server):
    page.get_by_role("button", name="Memory").click()
    text = "Field note. " * 1000                                           # 12,000 characters: above one record
    page.focus("#note")
    page.keyboard.insert_text(text)
    assert page.evaluate("document.getElementById('note').value.length") == len(text)
    before = page.locator("#library").inner_text()
    page.locator("#save").click()
    expect(page.locator("#capture-status")).to_contain_text("one record holds at most 10,000")
    expect(page.locator("#capture-status")).to_contain_text("your text is kept")
    assert page.evaluate("document.getElementById('note').value.length") == len(text)
    assert page.locator("#library").inner_text() == before                # nothing was saved
    assert page.locator("#edit-text").get_attribute("maxlength") is None


# --- ADR-0015 (conversation recall) and ADR-0016 (approval per conversation), both PROPOSED -----------------------

def test_a_conversation_approval_sends_later_messages_without_a_review_until_it_is_withdrawn(page, server):
    say(page, "How does Lantern store readings?", "openai")
    card = page.locator(".msg.review")
    expect(card.get_by_role("button", name="Approve & send")).to_be_visible()      # the single-message path remains
    card.get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    say(page, "And how long does the Lantern battery last?", "openai")              # no review card this time
    expect(page.locator(".msg.assistant")).to_have_count(2)
    expect(page.locator(".msg.review")).to_have_count(0)
    expect(page.locator(".msg.assistant").nth(1)).to_contain_text("Sent under this conversation's approval")
    expect(page.locator(".msg.assistant").nth(1).locator("details.items summary").last).to_contain_text("Memory used")
    assert len(server["calls"]) == 2
    # Another provider is not covered: its reply would also carry the first provider's replies.
    say(page, "Compare the two.", "kimi")
    expect(page.locator(".msg.review")).to_have_count(1)
    assert len(server["calls"]) == 2
    page.locator(".msg.review").get_by_role("button", name="Cancel").click()
    # Withdrawing the approval brings the review back for the approved provider too.
    page.select_option("#provider", "openai")
    page.locator("#composer-note").get_by_role("button", name="Review each message again").click()
    say(page, "What syncs every 5 minutes?", "openai")
    expect(page.locator(".msg.review")).to_have_count(1)
    assert len(server["calls"]) == 2


def test_a_conversation_approval_does_not_cover_memory_the_person_has_not_reviewed_there(page, server):
    """GPT audit F-06: the review returns when something new would leave, and approving it covers it from then on."""
    say(page, "How does Lantern store readings?", "openai")
    page.locator(".msg.review").get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    server["app"].state.vault.add("The Quasar relay transmits on channel 77.")
    say(page, "Which channel does the Quasar relay transmit on?", "openai")
    card = page.locator(".msg.review")
    expect(card).to_contain_text("you have not reviewed in this conversation yet")
    expect(card).to_contain_text("Quasar relay transmits on channel 77")
    assert len(server["calls"]) == 1                                                  # nothing was sent
    card.get_by_role("button", name="Approve & send").click()
    expect(page.locator(".msg.assistant")).to_have_count(2)
    say(page, "Say again which channel the Quasar relay transmits on.", "openai")     # reviewed here now: covered
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 3 from")
    expect(page.locator(".msg.review")).to_have_count(0)
    assert len(server["calls"]) == 3


def test_an_approval_belongs_to_one_conversation_and_does_not_survive_a_reload(page, server):
    say(page, "How does Lantern store readings?", "openai")
    page.locator(".msg.review").get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    page.locator("#new-chat").click()
    say(page, "How long does the Lantern battery last?", "openai")
    expect(page.locator(".msg.review")).to_have_count(1)                             # a new conversation asks again
    page.locator(".msg.review").get_by_role("button", name="Cancel").click()
    page.reload()
    page.locator(".chat-item").last.click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    say(page, "And the battery?", "openai")
    expect(page.locator(".msg.review")).to_have_count(1)                             # the approval lived in the tab only
    assert len(server["calls"]) == 1


def test_a_new_conversation_shows_and_cites_the_earlier_conversation_it_quotes(page, server):
    say(page, "Explain the Zephyr turbine gearbox failure modes.", "kimi")
    page.locator(".msg.review").get_by_role("button", name="Approve & send").click()
    expect(page.locator(".msg.assistant")).to_have_count(1)
    page.locator("#new-chat").click()
    say(page, "Which Zephyr turbine gearbox failure modes matter most?", "openai")
    card = page.locator(".msg.review")
    expect(card.locator(".review-summary")).to_contain_text("passages from 1 earlier exchange")
    expect(card.locator(".warn")).to_contain_text("replies written by Kimi: approving sends them to OpenAI")
    expect(card.locator(".context-item.recalled")).to_contain_text("Reply 1 from kimi.")
    card.get_by_role("button", name="Send without earlier conversations").click()
    expect(card.locator(".context-item.recalled")).to_have_count(0)
    card.get_by_role("button", name="Search earlier conversations").click()
    expect(card.locator(".context-item.recalled")).to_have_count(1)
    card.get_by_role("button", name="Approve & send").click()
    reply = page.locator(".msg.assistant")
    expect(reply.locator(".reply-details > summary")).to_contain_text("quoted 1 earlier exchange")
    assert "EARLIER CONVERSATIONS" in server["calls"][-1]["messages"][-1]["content"]
    reply.locator(".reply-details > summary").click()
    reply.get_by_role("button", name="Open conversation").click()
    expect(page.locator("#chat-title")).to_contain_text("Explain the Zephyr turbine gearbox")


def test_the_usage_view_lists_each_model_used_and_the_conversation_it_was_used_in(page, server):
    page.click("button[data-view=usage]")
    view = page.locator("#usage-view")
    expect(view).to_be_visible()
    expect(page.locator("#chat-view")).to_be_hidden()                   # a view of its own, not a panel in the sidebar
    expect(view).to_contain_text("No model was used in the last 7 days.")
    page.click("button[data-view=chat]")
    say(page, "A synthetic question about tides.", "kimi")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_be_visible()
    page.click("button[data-view=usage]")
    models = view.locator(".usage-table").first
    expect(models.locator("tbody tr")).to_have_count(1)
    expect(models.locator("tbody tr")).to_contain_text("Kimi")
    assert models.locator("tbody tr td").nth(2).inner_text() == "1"     # one message
    view.get_by_role("button", name="5 hours").click()                  # the period switch redraws the same data
    expect(view.locator(".usage-table").first.locator("tbody tr")).to_have_count(1)
    talks = view.locator(".usage-table").nth(1)
    expect(talks.locator("tbody tr")).to_have_count(1)
    expect(view.locator(".usage-meter")).to_have_count(0)               # no plan is connected: no bar is drawn
    talks.get_by_role("button", name="A synthetic question about tides.").click()
    expect(page.locator("#chat-view")).to_be_visible()                  # the conversation opens from the table
    expect(page.locator("#messages")).to_contain_text("A synthetic question about tides.")
    assert page.errors == []


def test_plan_limits_are_drawn_only_from_what_the_provider_reported(page, server):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    plan = lambda route, figure, reported: {  # noqa: E731
        "id": route, "billing": "subscription", "ready": True, "vendor_figure": figure, "reported": reported,
        "limit_reached_at": None, "manage_url": "https://example.invalid/usage",
        "counted": {k: {"answers": 3, "input_tokens": 1200, "output_tokens": 300, "answers_without_token_counts": 0}
                    for k in ("five_hours", "seven_days", "thirty_days")}}
    said = [{"window": "five_hour", "status": "allowed", "utilization": 0.37, "at": now.isoformat(),
             "resets_at": (now + timedelta(hours=2, minutes=13, seconds=30)).isoformat()}]
    body = {"as_of": now.isoformat(), "counted_scope": "", "models": [], "conversations": [], "conversations_omitted": 0,
            "accounts": [plan("claude-subscription", "runtime", said), plan("chatgpt-subscription", "not_offered", [])]}
    page.route("**/api/usage", lambda route: route.fulfill(json=body))
    page.click("button[data-view=usage]")
    claude, chatgpt = page.locator("[data-account=claude-subscription]"), page.locator("[data-account=chatgpt-subscription]")
    session = claude.locator(".usage-row").first
    expect(session).to_contain_text("Current session")
    expect(session).to_contain_text("37% used")
    expect(session).to_contain_text("Resets in 2 hr 13 min")
    assert session.locator(".usage-meter i").evaluate("b => b.style.width") == "37%"
    weekly = claude.locator(".usage-row").nth(1)                        # nothing reported for it: no share is drawn
    expect(weekly).to_contain_text("Not reported yet")
    expect(weekly.locator(".usage-meter i")).to_have_count(0)
    expect(chatgpt.locator(".usage-row")).to_have_count(2)
    expect(chatgpt.locator(".usage-meter i")).to_have_count(0)          # OpenAI shares no figure: never a bar
    expect(chatgpt).to_contain_text("Not shared")
    expect(chatgpt).to_contain_text("From Sovereign: 3 messages in 5 hours")
    assert page.errors == []


def test_removing_the_exchange_that_used_a_memory_does_not_free_later_ones_from_forget_in_the_tab(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")           # uses the record
    cloud_turn(page, "Interesting, what follows from that?", 2)               # repeats reply 1 without retrieval
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Remove this message and its reply").first.click()
    expect(page.locator("#messages")).not_to_contain_text("How does Lantern store readings?")
    expect(page.locator("#messages")).to_contain_text("Reply 2 from")
    forget(page, "Lantern stores readings in SQLite")
    expect(page.locator("#messages")).not_to_contain_text("Reply 2 from")     # cleared in the tab as on the server
    expect(page.locator("#messages")).not_to_contain_text("Interesting, what follows")
    assert page.errors == []


def test_forget_clears_the_cached_title_and_first_message_of_a_conversation_that_is_not_open(page, server):
    say(page, "Where does Lantern store readings?", "local")
    expect(page.locator(".msg.local")).to_have_count(1)
    page.reload()                                                             # the conversation is listed but not opened
    expect(page.locator(".chat-item")).to_contain_text("Where does Lantern store readings?")
    page.click("#new-chat")
    forget(page, "Lantern stores readings in SQLite")
    expect(page.locator("#chat-list")).not_to_contain_text("Where does Lantern store readings?")
    page.fill("#chat-search", "Lantern store")
    expect(page.locator(".chat-item", has_text="Lantern")).to_have_count(0)   # not findable by the forgotten words either
    assert page.errors == []


@pytest.mark.parametrize("also", [False, True])
def test_forget_and_claim_deletion_keep_related_exchanges_unless_the_person_says_otherwise(page, server, also):
    vault, turn = server["app"].state.vault, dict(kind="cloud", provider="kimi", model="m", reported_model=None, usage=None)
    for n, (kind, used) in enumerate((("source", server["storage"]["id"]), ("claim", server["claim"]["id"]))):
        item = [{"id": used, "type": kind, "role": "evidence", "label": "E1", "pinned": False}]
        vault.record_turn(f"a{n}", f"a{n}1", message=f"Opening {n}?", reply=f"USED-{n}", items=item, **turn)
        vault.record_turn(f"a{n}", f"a{n}2", message=f"QUOTED-{n}", reply="As before.", items=[], **turn)
        vault.record_turn(f"b{n}", f"b{n}1", message=f"Compare {n}.", reply=f"Quoting reply {n}.", items=[],
                          recalled=[{"turn_id": f"a{n}2", "label": "C1"}], **turn)
    page.reload()
    for n in (0, 1):
        for name in (f"Compare {n}.", f"Opening {n}?"):
            page.locator(".chat-open", has_text=name).click()
        expect(page.locator("#messages")).to_contain_text(f"USED-{n}")
        page.click("button[data-view=memory]")
        row, name = (page.locator(".record", has_text=STORAGE), "Forget") if n == 0 else (page.locator(".claim", has_text="about two weeks"), "Delete")
        choice = page.locator(".choice-dialog")
        row.get_by_role("button", name=name, exact=True).click()
        expect(choice).to_contain_text("fewer than five digits can stay even when it matches exactly")
        assert all(x in choice.inner_text() for x in ("1 saved exchange(s) will be deleted", "In all, 1 conversation(s) will change", "2 other exchange(s)"))
        choice.get_by_role("button", name="Cancel, delete nothing").click()                     # cancelling deletes nothing
        expect(choice).to_have_count(0)
        expect(row).to_have_count(1)
        assert [t["id"] for t in vault.get_conversation(f"a{n}")["turns"]] == [f"a{n}1", f"a{n}2"]
        row.get_by_role("button", name=name, exact=True).click()
        choice.locator(f"[data-answer={'all' if also else 'keep'}]").click()
        expect(row).to_have_count(0)
        page.click("button[data-view=chat]")
        expect(page.locator(".msg.cleared")).to_contain_text("2 messages were" if also else "1 message was")
        expect(page.locator("#messages .msg.user")).to_have_count(0 if also else 1)
        held = held_state(page)
        assert f"USED-{n}" not in held and (f"QUOTED-{n}" in held) is not also and (f"Quoting reply {n}" in held) is not also
        assert [t["id"] for t in vault.get_conversation(f"b{n}")["turns"]] == ([] if also else [f"b{n}1"])
    assert page.errors == []

def test_after_a_forget_no_title_failed_reading_or_later_change_goes_unnoticed(page, server):
    """Related exchanges stay. A card's title that quotes the forgotten message goes, a regeneration of a forgotten message
    goes with it, a failed reading can be repeated, and what is added while the person decides is refused, never deleted."""
    vault, turn = server["app"].state.vault, dict(kind="cloud", provider="kimi", model="m", reported_model=None, usage=None)
    source = server["storage"]["id"]
    used = [{"id": source, "type": "source", "role": "evidence", "label": "E1", "pinned": False}]
    vault.record_turn("a", "a0", message="Rivers first", reply="Bridges.", items=[], **turn)
    vault.record_turn("s", "s1", message="SECRETWORD readings?", reply="Yes.", items=used, **turn)
    vault.record_turn("s", "s2", message="Garden", reply="Beans.", items=[], **turn)
    vault.record_turn("b", "b1", message="Compare them", reply="As in [C1].", items=[], recalled=[{"turn_id": "s2", "label": "C1"}], **turn)
    vault.record_turn("a", "a1", message="Opening", reply="Yes.", items=used, **turn)
    vault.record_turn("a", "a2", message="Is it SQLite?", reply="Right, SQLite.", items=[], **turn)
    page.reload()
    page.locator(".chat-open", has_text="Compare them").click()
    expect(page.locator("#messages")).to_contain_text("As in")
    assert "SECRETWORD" in held_state(page)
    page.locator(".chat-open", has_text="Rivers first").click()
    page.locator(".msg.assistant").last.get_by_role("button", name="Regenerate").click()
    expect(page.locator(".msg.review")).to_be_visible()
    page.click("button[data-view=memory]")
    row = page.locator(".record", has_text=STORAGE)

    def forget(answer, during=None):
        row.get_by_role("button", name="Forget", exact=True).click()
        expect(page.locator(".choice-dialog")).to_be_visible()
        if during:
            during()
        page.locator(f".choice-dialog [data-answer={answer}]").click()
        page.wait_for_timeout(600)
    forget("all", lambda: vault.record_turn("z", "z1", message="New one", reply="Kept text.", items=used, **turn))
    expect(page.get_by_text("changed since the preview; review it again")).to_be_visible()
    assert [t["id"] for t in vault.get_conversation("z")["turns"]] == ["z1"] and vault.get(source)
    page.route("**/api/conversations/a", lambda route: route.abort())
    forget("keep")
    expect(row).to_have_count(0)
    assert "SECRETWORD" not in held_state(page) and "SQLite?" not in held_state(page)
    page.unroute("**/api/conversations/a")
    page.errors.clear()                                                       # the aborted reading
    page.click("button[data-view=chat]")
    page.locator(".chat-open").filter(has_text="Compare them").click()
    page.evaluate("openChat(state.chats.find(c=>c.id==='a'))")
    expect(page.locator("#messages")).to_contain_text("Bridges.")
    expect(page.locator("#messages")).not_to_contain_text("SQLite")
    assert page.errors == []


def test_a_late_answer_from_before_a_forget_never_brings_anything_back(page, server):
    """Two Forgets while a conversation is read again, a typed title read before the second, and a reply on its way.

    That reply quotes s2, which the first Forget keeps although it follows what it removed. Nothing can compare a reply
    that did not exist yet with the text removed, so it is neither shown nor saved (F-13, ADR-0032)."""
    vault, turn = server["app"].state.vault, dict(kind="cloud", provider="kimi", model="m", reported_model=None, usage=None)
    harbor = next(r["id"] for r in vault.export()["records"] if "Harbor" in r["content"])

    def used(item):
        return [{"id": item, "type": "source", "role": "evidence", "label": "E1", "pinned": False}]
    vault.record_turn("a", "a1", message="First", reply="USED-ONE", items=used(server["storage"]["id"]), **turn)
    vault.record_turn("a", "a2", message="Second", reply="USED-TWO", items=used(harbor), **turn)
    vault.record_turn("a", "a3", message="Third", reply="Kept.", items=[], **turn)
    vault.record_turn("t", "t1", message="Roof", reply="Tiles.", items=used(harbor), **turn)
    vault.set_conversation("t", title="HARBOR title")
    vault.record_turn("s", "s1", message="SECRETWORD lantern readings?", reply="Yes.", items=used(server["storage"]["id"]), **turn)
    vault.record_turn("s", "s2", message="Garden tomatoes compost", reply="Tomatoes like compost in May.", items=[], **turn)
    page.reload()
    for name in ("HARBOR title", "First"):
        page.locator(".chat-open", has_text=name).click()
        expect(page.locator("#messages")).to_contain_text("Tiles." if name == "HARBOR title" else "Kept.")
    page.click("#new-chat")
    say(page, "garden tomatoes compost schedule?", "kimi")
    expect(page.locator(".msg.review")).to_be_visible()
    assert "SECRETWORD" in held_state(page)
    gate = server["provider_gate"]
    gate.arm()
    approve(page)
    assert gate.entered.wait(10)
    held = []

    def hold(route):
        if route.request.method == "GET" and len(held) < 2:
            held.append((route, route.fetch()))
        else:
            route.continue_()
    page.route(re.compile(r"/api/conversations/[at]$"), hold)
    page.click("button[data-view=memory]")
    for text in (STORAGE, "Harbor syncs"):
        row = page.locator(".record", has_text=text)
        row.get_by_role("button", name="Forget", exact=True).click()
        page.locator(".choice-dialog [data-answer=keep]").click()
        expect(row).to_have_count(0)
        page.wait_for_timeout(300)
    assert len(held) == 2
    for route, response in held:
        route.fulfill(response=response)
    gate.release()
    page.click("button[data-view=chat]")
    expect(page.locator("#messages")).to_contain_text("was forgotten, removed or restricted to this device meanwhile")
    page.wait_for_timeout(600)
    held_now = held_state(page) + page.content()
    assert "Reply 1" not in held_now and "Reply 1" not in json.dumps(vault.export())
    assert not [word for word in ("USED-ONE", "USED-TWO", "HARBOR title", "SECRETWORD") if word in held_now]
    assert "Kept." in held_now and page.errors == []


# --- third round, 31 December 2026: what stays in a tab, and what covers an approval ----------------------------------

def test_after_a_restore_the_next_message_still_carries_the_conversation_and_follows_a_forget(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = other_tab(page, server)
    restore_now(page, server)
    page.locator(".chat-open").first.click()
    page.evaluate("activeChat().loaded=false; activeChat().turns=[]; drawChat()")           # as a failed reading leaves it
    say(page, "And what follows?", "kimi")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from")
    assert [m["role"] for m in server["calls"][1]["messages"]] == ["system", "user", "assistant", "user"]
    forget(other, "Lantern stores readings")
    told(page)
    expect(page.locator("#messages")).not_to_contain_text("SQLite")


def test_an_open_provenance_view_goes_with_what_was_forgotten_elsewhere(page, server):
    other = other_tab(page, server)
    page.click("button[data-view=memory]")
    page.evaluate("id => openProvenance('record', id)", server["storage"]["id"])
    expect(page.locator("#prov-body")).to_contain_text("SQLite")
    forget(other, "Lantern stores readings")
    told(page)
    expect(page.locator("#prov-dialog")).not_to_be_visible()
    assert "SQLite" not in page.locator("#prov-body").text_content()


def test_a_conversation_that_opens_late_does_not_replace_the_new_one(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.reload()
    held = []
    page.route("**/api/conversations/*", lambda route: held.append(route))
    page.locator(".chat-open").first.click()
    until(page, "openSeq > 0")
    page.wait_for_timeout(200)
    page.click("#new-chat")
    page.fill("#message", "A new subject")
    with page.expect_response("**/api/conversations/*"):
        held[0].continue_()
    page.wait_for_timeout(200)
    assert page.evaluate("activeChat().saved") is not True
    expect(page.locator("#messages")).not_to_contain_text("Harbor")
    assert page.evaluate("state.chats.filter(c => c.saved).map(c => c.loaded)") == [True]    # what was read is kept


def test_the_correction_editor_stays_open_when_another_record_is_forgotten(page, server):
    """The library may be filtered, so a record that it does not list is not yet a record that is gone."""
    other = other_tab(page, server)
    page.click("button[data-view=memory]")
    page.locator(".record", has_text="Lantern stores readings").get_by_role("button", name="Correct").click()
    page.fill("#edit-text", "My half written correction")
    page.evaluate("document.querySelector('#search').value='Harbor'")
    forget(other, "Harbor syncs")
    told(page)
    page.wait_for_timeout(500)
    expect(page.locator("#edit-dialog")).to_be_visible()
    expect(page.locator("#edit-text")).to_have_value("My half written correction")


def test_deleting_a_conversation_reaches_the_other_tab(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    other = second_tab(page, server)
    page.evaluate("window.confirm = () => true")
    page.evaluate("deleteChat(activeChat())")
    told(other)
    expect(other.locator("#messages")).not_to_contain_text("Harbor", timeout=5000)
    expect(other.locator("#chat-list")).not_to_contain_text("Harbor")


def test_a_formula_in_a_reply_cannot_lie_over_the_next_review(page, server, monkeypatch):
    shifted = "\\rule{20em}{9em}"
    for _ in range(3):
        shifted = "\\smash{\\raisebox{-9em}{$%s$}}" % shifted
    monkeypatch.setattr(providers, "generate", lambda *args, **kwargs: "Here is the answer.\n\n\\(" + shifted + "\\)")
    say(page, "Tell me about Harbor sync.", "kimi")
    approve(page)
    expect(page.locator(".reply-actions")).to_have_count(1)
    expect(page.locator(".mixed-response .katex")).not_to_have_count(0)
    say(page, "How does Lantern store readings?")
    expect(page.locator(".msg.review")).to_be_visible()
    page.locator(".msg.review").scroll_into_view_if_needed()
    covered = """() => { const r = document.querySelector('.msg.review').getBoundingClientRect(); let n = 0;
      for (let y = r.top + 2; y < Math.min(r.bottom, innerHeight); y += 8) for (let x = r.left + 4; x < r.right; x += 40)
        if (document.elementFromPoint(x, y)?.closest('.mixed-response')) n++;
      return n; }"""
    assert page.evaluate(covered) == 0
    page.add_style_tag(content=".mixed-response{contain:none !important}")                # the formula would reach it
    assert page.evaluate(covered) > 0


def test_regenerating_a_reply_that_was_never_saved_keeps_the_new_one(page, server, monkeypatch):
    vault = server["app"].state.vault
    real = vault.record_turn

    def full(*args, **kwargs):
        raise sqlite3.OperationalError("disk is full")
    monkeypatch.setattr(vault, "record_turn", full)
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    expect(page.locator("#messages")).to_contain_text("This exchange was not saved")
    monkeypatch.setattr(vault, "record_turn", real)
    page.get_by_role("button", name="Regenerate").click()
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 2 from")
    page.wait_for_timeout(300)
    expect(page.locator("#messages")).to_contain_text("Reply 2 from")
    expect(page.locator("#messages")).not_to_contain_text("Reply 1 from")
    assert len(vault.get_conversation(vault.list_conversations()[0]["id"])["turns"]) == 1


def test_what_is_typed_while_the_conversation_is_read_again_is_what_is_sent(page, server):
    cloud_turn(page, "Tell me about Harbor sync.", 1, "kimi")
    page.evaluate("activeChat().loaded=false; activeChat().turns=[]; drawChat()")
    held = []
    page.route("**/api/conversations/*", lambda route: held.append(route))
    page.fill("#message", "And what")
    page.press("#message", "Enter")
    page.wait_for_timeout(200)
    page.fill("#message", "And what follows from it?")
    held[0].continue_()
    expect(page.locator(".msg.review")).to_be_visible()
    assert page.evaluate("activeChat().turns.at(-1).message") == "And what follows from it?"
