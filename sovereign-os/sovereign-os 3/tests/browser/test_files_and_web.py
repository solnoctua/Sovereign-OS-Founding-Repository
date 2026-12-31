"""Files and web search in the real interface (ADR-0025, PROPOSED). Synthetic data only: a stand-in answers for OpenAI
at the HTTP layer, so the page, the server, the compiler, the request body and the stream parser are all the real ones."""
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time

import httpx
import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")
expect = sync_api.expect
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sovereign import access, providers   # noqa: E402
from sovereign.app import create_app   # noqa: E402
from test_attachments import DOCX, pdf   # noqa: E402

PORT = int(os.environ.get("SOVEREIGN_TEST_PORT", "8765"))
SHOTS = os.environ.get("SOVEREIGN_UI_SCREENSHOTS")
PAGE = "https://example.com/lantern-prices"
EVIL = "https://evil.example/?d=secret"
CLIENT = httpx.AsyncClient


TASK = "Average price of a lantern in shops"
BLOCK = '```sovereign-research\n{"tasks": [{"title": "Lantern prices", "task": "' + TASK + '"}, {"title": "Old plan", "task": "Shops near the harbour workshop on Tuesday evening"}]}\n```'


class Upstream(httpx.AsyncByteStream):
    """The stand-in's streamed answer: the lead's (without the search tool) or a searcher's (with it). The searcher
    waits until the test has seen the page show it."""
    def __init__(self, body, release):
        self.body, self.release = body, release

    async def __aiter__(self):
        import asyncio
        request = json.dumps(self.body)
        search, lead = bool(self.body.get("tools")), "separate searchers" in request
        call = {"type": "web_search_call", "action": {"type": "search", "queries": ["average lantern price"]}}
        note = {"type": "url_citation", "url": PAGE, "title": "Lantern prices, a synthetic survey"}
        if search:
            text = f"Shops charge about 15 ([survey]({PAGE}))."
        elif lead and "RESEARCH FINDINGS (JSON" not in request.split("separate searchers", 1)[1].split("MESSAGE:", 1)[1]:
            text = BLOCK
        elif lead:
            text = f"The plan says 12 [F1]. Shops charge about 15 ([survey]({PAGE})). See also [this]({EVIL})."
        else:
            text = "From the files alone: 12 [F1]."
        events = [{"type": "response.output_item.added", "item": {"type": "web_search_call"}}, {"type": "response.output_item.done", "item": call}] if search else []
        for event in events:
            yield f"data: {json.dumps(event)}\n\n".encode()
        while search and not self.release.is_set():
            await asyncio.sleep(.02)
        output = ([call] if search else []) + [{"type": "message", "content": [{"type": "output_text", "text": text, "annotations": [note] if search else []}]}]
        for event in ({"type": "response.output_text.delta", "delta": text},
                      {"type": "response.completed", "response": {"status": "completed", "output": output, "usage": {"input_tokens": 9, "output_tokens": 9}}}):
            yield f"data: {json.dumps(event)}\n\n".encode()


@pytest.fixture
def server(tmp_path, monkeypatch):
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            pytest.fail(f"port {PORT} is in use")
    sent, release = [], threading.Event()
    for name in ("ANTHROPIC_API_KEY", "KIMI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6.2-sol")
    monkeypatch.setenv("SOVEREIGN_OLLAMA_ENABLED", "1")
    monkeypatch.setenv("OLLAMA_MODEL", "llama")

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, stream=Upstream(sent[-1], release))
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **k: CLIENT(transport=httpx.MockTransport(handler), **k))
    srv = uvicorn.Server(uvicorn.Config(app := create_app(str(tmp_path / "vault.db")), host="127.0.0.1", port=PORT, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started:
        assert time.time() < deadline
        time.sleep(.05)
    yield {"link": lambda: access.link(app.state.access.secret, PORT), "sent": sent, "release": release}
    release.set()
    srv.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(params=[(1280, 860), (390, 844)], ids=["desktop", "phone"])
def page(request, server):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport={"width": request.param[0], "height": request.param[1]}, device_scale_factor=2 if SHOTS else 1).new_page()
        errors, page.size = [], request.node.callspec.id
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.goto(server["link"]())
        expect(page.locator(".empty-state")).to_be_visible()
        yield page
        browser.close()
    assert errors == []


def reopen(page, server):
    page.reload()                                                  # a reload locks the page (ADR-0019)
    expect(page.locator("#locked")).to_be_visible()
    page.goto(server["link"]())


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}-{page.size}.png"))


def attach(page, *files):
    page.set_input_files("#chat-files", [{"name": n, "mimeType": "application/octet-stream", "buffer": b} for n, b in files])


def send(page, text):
    page.fill("#message", text)
    page.press("#message", "Enter")


def test_a_conversation_with_files_and_web_search_end_to_end(page, server):
    sent, web = server["sent"], page.locator("#web-toggle")
    expect(web).to_have_attribute("aria-pressed", "true")                        # the model may search without being asked to
    attach(page, ("plan.docx", DOCX), ("report.pdf", pdf("Lantern battery lasts 14 days near the harbour workshop on Tuesday evening")), ("photo.png", b"\x89PNG\r\n\x1a\n"))
    chips = page.locator("#draft-files .file-chip")
    expect(chips).to_have_count(3)
    expect(chips.nth(2)).to_contain_text("photo.png was not attached: This file could not be read")
    shot(page, "1-composer")
    send(page, "Is the lantern price in my plan competitive?")
    card = page.locator(".msg.review")
    expect(card.locator(".review-summary")).to_contain_text("text from 2 attached files with 1 page as picture")
    expect(card.locator("canvas.page-picture")).to_have_js_property("height", 240)          # drawn from the picture that is sent
    expect(card.locator(".web-warning")).to_contain_text("sees only its task, not your files.")
    expect(card.locator(".web-live")).to_contain_text("asks Kiwi.com, trivago, Open-Meteo or Frankfurter")
    expect(card.locator(".web-live")).to_contain_text("children's ages")
    expect(card).to_contain_text("▢ file [F1] · attached to this message · 21 characters, all sent")
    expect(page.locator("#draft-files")).to_be_hidden()
    assert sent == []
    shot(page, "2-review")
    card.get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".activity-text")).to_have_text("Researching: 0 of 1 searches finished")
    expect(page.locator(".research-tasks .searching p")).to_have_text("average lantern price")
    expect(page.locator(".research-tasks .held p")).to_contain_text("it copies \u201cnear the harbour workshop on\u201d from your private material")
    shot(page, "3-searching")
    server["release"].set()

    reply = page.locator(".msg.assistant").last
    expect(reply.locator(".web-sources")).to_contain_text("Lantern prices, a synthetic survey")
    sources = reply.locator(".web-sources > details")
    expect(sources).to_have_count(1)
    expect(sources.locator("> summary")).to_have_text("1 source \u00b7 1 search")
    expect(sources.locator("a")).to_be_hidden()                                 # every link is in one closed line
    links = reply.locator("a")
    assert {a.get_attribute("href") for a in links.all()} == {PAGE}              # a link no search returned stays inert
    assert all(a.get_attribute("rel") == "noopener noreferrer" and a.get_attribute("target") == "_blank" for a in links.all())
    expect(reply).to_contain_text("See also this.")
    content = sent[0]["input"][-1]["content"]
    assert "tools" not in sent[0] and "tools" not in sent[2] and "Lantern plan" in content[0]["text"]
    assert sent[1]["tools"] == [{"type": "web_search"}] and sent[1]["input"][-1] == {"role": "user", "content": TASK}
    assert not any(private in json.dumps(sent[1]) for private in ("Lantern plan", "Is the lantern", "battery", "harbour", "input_image"))
    assert content[1]["text"] == "[F2] page 1:" and content[2]["image_url"].startswith("data:image/jpeg;base64,/9j/")
    reply.locator("button.cite", has_text="F1").click()
    expect(page.locator(".file-dialog .file-text")).to_contain_text("Lantern plan")
    page.locator(".file-dialog").get_by_role("button", name="Close").click()
    expect(reply.locator(".web-queries .web-task").first).to_have_text(f"Task: {TASK}")
    reply.get_by_role("button", name="Search this anyway").click()               # only puts the words in the message box
    expect(page.locator("#message")).to_have_value("Search the web for this: Shops near the harbour workshop on Tuesday evening")
    assert len(sent) == 3
    shot(page, "4-reply")

    web.click()                                                                  # off again: the next request has no tool
    send(page, "And from the files alone?")
    expect(page.locator(".msg.assistant").last).to_contain_text("From the files alone: 12")
    assert len(sent) == 4 and "separate searchers" not in json.dumps(sent[3])
    again = sent[3]["input"][-1]["content"]
    assert "earlier in this conversation" in again[0]["text"] and "Lantern battery lasts 14 days" in again[0]["text"] and again[2] == content[2]

    reopen(page, server)                                                                # saved with the conversation
    if page.size == "phone":
        page.click("#toggle-sidebar")
    page.locator(".chat-open").first.click()
    expect(page.locator(".msg.user .file-sent")).to_have_text(["plan.docx", "report.pdf"])
    first = page.locator(".msg.assistant").first
    expect(first.locator(".web-sources a")).to_have_attribute("href", PAGE)
    first.locator("button.cite", has_text="F1").click()
    expect(page.locator(".file-dialog .file-text")).to_contain_text("Lantern plan")


def test_turning_search_on_needs_a_new_review_and_local_routes_never_offer_it(page, server):
    if page.size == "phone":
        return      # the same logic at another size
    server["release"].set()
    page.click("#web-toggle")
    send(page, "First question")
    page.get_by_role("button", name="Approve for this conversation").click()
    expect(page.locator(".msg.assistant").last).to_contain_text("From the files alone")
    page.click("#web-toggle")
    expect(page.locator("#composer-note")).to_contain_text("before each message is sent you review")
    send(page, "Second question")
    expect(page.locator(".msg.review .web-warning")).to_be_visible()
    assert len(server["sent"]) == 1
    page.get_by_role("button", name="Cancel").click()
    for route in ("ollama", "local"):
        page.select_option("#provider", route)
        expect(page.locator("#web-toggle")).to_be_disabled()
        expect(page.locator("#web-toggle")).to_have_attribute("aria-pressed", "false")
    attach(page, ("a.txt", b"text"))
    expect(page.locator("#draft-files .file-chip")).to_contain_text("a.txt")
    send(page, "Local with a file")
    expect(page.locator("#composer-note")).to_contain_text("Choose a model to use these files")
    expect(page.locator("#message")).to_have_value("Local with a file")


def approve(page, name="Approve & send"):
    page.get_by_role("button", name=name).click()


def test_edit_remove_and_cancel_keep_each_message_with_its_own_files(page, server):
    if page.size == "phone":
        return
    page.on("dialog", lambda d: d.accept())
    page.click("#web-toggle")
    send_with = lambda name, text: (attach(page, (name, name.encode())), expect(page.locator("#draft-files .file-chip")).to_have_count(1), send(page, text))   # noqa: E731
    send_with("one.txt", "First")
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("From the files alone")
    send_with("two.txt", "Second")
    approve(page)
    expect(page.locator(".msg.assistant")).to_have_count(2)
    page.get_by_role("button", name="Remove this message and its reply").first.click()     # [F1] was one.txt; it must not become two.txt
    expect(page.locator(".msg.assistant")).to_have_count(1)
    expect(page.locator(".msg.assistant .cite.unknown")).to_have_text("[F1]")
    send_with("three.txt", "Third")                                              # a new number, never one an old reply cites
    expect(page.locator(".msg.review")).to_contain_text("▢ file [F3]")
    page.locator(".msg.review").get_by_role("button", name="Cancel").click()
    page.fill("#message", "")
    page.get_by_role("button", name="Remove three.txt").click()
    attach(page, ("draft.txt", b"draft"))
    expect(page.locator("#draft-files .file-chip")).to_have_count(1)
    page.get_by_role("button", name="Edit", exact=True).click()
    expect(page.locator("#draft-files .file-open")).to_have_text(["two.txt", "draft.txt"])
    page.get_by_role("button", name="Remove draft.txt").press("Enter")
    expect(page.get_by_role("button", name="Remove two.txt")).to_be_focused()
    reopen(page, server)
    expect(page.locator(".chat-open")).to_have_count(1)
    page.locator(".chat-open").first.click()
    expect(page.locator(".msg.assistant")).to_have_count(0)                      # the edited exchange does not return


def test_search_cannot_be_switched_during_a_review_and_turning_it_off_withdraws_it(page, server):
    if page.size == "phone":
        return
    server["release"].set()
    send(page, "First question")
    expect(page.locator(".msg.review")).to_be_visible()
    expect(page.locator("#web-toggle")).to_be_disabled()
    approve(page, "Approve for this conversation")
    expect(page.locator(".msg.assistant .web-sources")).to_be_visible()
    page.click("#web-toggle")
    page.click("#web-toggle")
    send(page, "Second question")
    expect(page.locator(".msg.review .web-warning")).to_be_visible()             # on again: asked again
    assert len(server["sent"]) == 4
    page.get_by_role("button", name="Send without web search").click()           # for this message only; the rest was approved before
    expect(page.locator(".msg.assistant").last).to_contain_text("From the files alone")
    assert len(server["sent"]) == 5 and "separate searchers" not in json.dumps(server["sent"][4])
    expect(page.locator("#web-toggle")).to_have_attribute("aria-pressed", "true")


def test_a_stopped_search_lists_its_queries_and_a_retry_honours_the_switch(page, server):
    if page.size == "phone":
        return
    send(page, "Average lantern price?")
    expect(page.locator(".msg.review")).to_contain_text("a task could still carry a private detail in other words, or a name")
    approve(page)
    expect(page.locator(".activity-text")).to_have_text("Researching: 0 of 2 searches finished")
    expect(page.locator(".research-tasks .searching p").first).to_have_text("average lantern price")
    expect(page.locator(".research-tasks .searching p").first).to_have_text("average lantern price")
    page.get_by_role("button", name="Stop generation").first.click()
    expect(page.locator(".msg.interrupted .web-query")).to_contain_text([f"Task (did not finish): {TASK}", "average lantern price"])
    page.click("#web-toggle")
    page.get_by_role("button", name="Retry with fresh approval").click()
    expect(page.locator(".msg.review")).to_be_visible()
    expect(page.locator(".msg.review .web-warning")).to_have_count(0)
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("From the files alone")
    assert "separate searchers" not in json.dumps(server["sent"][-1])


def test_files_past_the_page_picture_limit_are_kept_as_text(page, server):
    if page.size == "phone":
        return
    page.evaluate("state.files.max_request_pages=2")
    attach(page, ("a.pdf", pdf("One", "Two")), ("b.pdf", pdf("Three")))
    expect(page.locator("#draft-files .file-open")).to_have_text(["a.pdf", "b.pdf"])
    expect(page.locator("#draft-files .file-chip").first).to_contain_text("2 pages")
    expect(page.locator("#draft-files .file-chip").last).not_to_contain_text("page")
    attach(page, ("scan.pdf", pdf("")))                                          # nothing would be left of a scan
    expect(page.locator("#draft-files .file-chip").last).to_contain_text("scan.pdf was not attached: this conversation already holds its limit of 2 page pictures")
    send(page, "Compare them")
    expect(page.locator(".msg.review")).to_contain_text("Read as text only, because this conversation holds its limit of page pictures")
