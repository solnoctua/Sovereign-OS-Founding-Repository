"""Real-browser stream/disclosure/rendering regressions; synthetic providers only."""
import asyncio
import json
import threading

import pytest

from test_chat_ui import SHOTS, browser, server, page, open_page, quiet, say, approve, expect, forget, restore
from sovereign import providers

REAL_AVAILABLE = providers.available   # the shared server fixture replaces it


@pytest.fixture
def streamed(server, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "synthetic-model")
    monkeypatch.setenv("ANTHROPIC_MODEL", "synthetic-claude")
    monkeypatch.setattr(providers, "available", lambda: [
        {"id": "local", "name": "Local", "cloud": False, "ready": True, "models": []},
        *[{"id": p, "name": p, "cloud": True, "ready": True, "default_model": m,
           "models": [{"id": m, "capabilities": {"streaming": True, "history": True}}]}
          for p, m in [("openai", "synthetic-model"), ("anthropic", "synthetic-claude")]]])
    cancelled = threading.Event()

    async def events(provider, messages, profile):
        server["calls"].append({"provider": provider, "messages": messages, "profile": profile})
        try:
            yield {"type": "delta", "text": "A synthetic reply. "}
            question = messages[-1]["content"]
            if "HOLD-STREAM" in question:
                await asyncio.sleep(25)
            if "BAD-STREAM" in question:
                raise providers.ProviderError("incomplete")
            if "REFUSED-STREAM" in question:
                raise providers.ProviderError("refusal")
            yield {"type": "delta", "text": "**Complete** with $x^2$."}
            yield {"type": "done", "provider": provider, "model": profile["model"], "complete": True,
                   "usage": {"input_tokens": 10, "output_tokens": 8}, "request_id": "synthetic-id", "finish_reason": "stop"}
        finally:
            cancelled.set()

    def generate(p, m, *, profile, stream):
        server["provider_gate"].pause()
        return events(p, m, profile)
    monkeypatch.setattr(providers, "generate", generate)
    server["cancelled"] = cancelled
    return server


@pytest.fixture
def stream_page(browser, streamed):
    page = open_page(browser, streamed)
    yield page
    errors = page.errors
    page.context.close()
    assert errors == [], errors


def test_stream_completion_has_model_receipt_and_approved_history(stream_page, streamed):
    page = stream_page
    say(page, "Explain a synthetic square.")
    expect(page.locator(".msg.review")).to_contain_text("synthetic-model")
    assert streamed["calls"] == []
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_contain_text("Complete")
    expect(page.locator(".katex")).to_have_count(1)
    assert page.evaluate("activeChat().turns[0].receipt.transmitted") is True
    say(page, "Continue this example.")
    assert len(streamed["calls"]) == 1
    approve(page)
    expect(page.locator(".msg.assistant .md")).to_have_count(2)
    assert any(m["role"] == "assistant" and "Complete" in m["content"] for m in streamed["calls"][-1]["messages"])


def test_stop_closes_stream_and_excludes_partial_from_future_history(stream_page, streamed):
    page = stream_page
    say(page, "HOLD-STREAM first request")
    approve(page)
    expect(page.locator(".streaming .mixed-response")).to_contain_text("synthetic reply")
    page.get_by_role("button", name="Stop generation").click()
    expect(page.locator("#messages")).to_contain_text("incomplete reply is excluded")
    assert streamed["cancelled"].wait(5)
    say(page, "New complete request")
    approve(page)
    expect(page.locator("#messages")).to_contain_text("Complete")
    assert not any(m["role"] == "assistant" for m in streamed["calls"][-1]["messages"])


def test_broken_stream_never_enters_completed_history(stream_page, streamed):
    page = stream_page
    say(page, "BAD-STREAM request")
    approve(page)
    expect(page.locator("#messages")).to_contain_text("interrupted")
    assert page.evaluate("activeChat().turns[0].status") == "interrupted"
    assert page.evaluate("historyBefore(activeChat(),{}).history") == []


def test_refused_stream_discards_partial_text(stream_page):
    say(stream_page, "REFUSED-STREAM synthetic request")
    approve(stream_page)
    expect(stream_page.locator("#messages")).to_contain_text("Partial text was discarded")
    expect(stream_page.locator("#messages")).not_to_contain_text("A synthetic reply")
    assert stream_page.evaluate("historyBefore(activeChat(),{}).history") == []


def test_retry_tracks_new_sources_and_forget_fences_late_stream_start(stream_page, streamed):
    page = stream_page
    first = streamed["app"].state.vault.add("HOLD-STREAM Orbitproof original source")
    say(page, "HOLD-STREAM Orbitproof")
    approve(page)
    expect(page.locator(".streaming .mixed-response")).to_contain_text("synthetic reply")
    assert "record:" + first["id"] in page.evaluate("activeChat().turns[0].used")
    page.get_by_role("button", name="Stop generation").click()
    second = streamed["app"].state.vault.add("HOLD-STREAM Orbitproof newly selected source")
    page.get_by_role("button", name="Retry with fresh approval").click()
    expect(page.locator(".msg.review")).to_be_visible()
    assert "record:" + second["id"] in page.evaluate("activeChat().turns[0].used")
    gate = streamed["provider_gate"]
    gate.arm()
    approve(page)
    assert gate.entered.wait(5)
    forget(page, "Orbitproof newly selected source")
    gate.release()
    assert gate.resumed.wait(5)
    page.wait_for_timeout(200)
    expect(page.locator("#messages")).to_contain_text("cleared from this conversation")
    expect(page.locator("#messages")).not_to_contain_text("A synthetic reply")
    assert page.evaluate("activeChat().turns.every(t=>t.status==='cleared')")


def test_restore_aborts_stream_and_clears_partial(stream_page, streamed):
    page = stream_page
    say(page, "HOLD-STREAM before restore")
    approve(page)
    expect(page.locator(".streaming .mixed-response")).to_contain_text("synthetic reply")
    restore(page, streamed["app"].state.vault.export())
    expect(page.locator("#capture-status")).to_contain_text("Restored")
    assert streamed["cancelled"].wait(5)
    page.click("button[data-view=chat]")
    expect(page.locator("#messages")).not_to_contain_text("A synthetic reply")
    assert page.evaluate("activeChat().turns.every(t=>t.status==='cleared')")


def test_selector_changes_do_not_retarget_an_existing_approval(stream_page, streamed):
    page = stream_page
    say(page, "Target stays bound")
    expect(page.locator(".msg.review")).to_be_visible()
    page.select_option("#provider", "anthropic")
    approve(page)
    expect(page.locator("#messages")).to_contain_text("Complete")
    assert streamed["calls"][0]["provider"] == "openai"
    assert streamed["calls"][0]["profile"]["model"] == "synthetic-model"


def test_renderer_math_tables_code_and_hostile_content_are_inert(page):
    attempted = []
    page.on("request", lambda r: attempted.append(r.url) if "attacker.invalid" in r.url else None)
    hostile = r'''# Useful heading

Inline $x^2$ and display:

\[\int_0^1 x^2\,dx=\frac{1}{3}\]

| A | B |
|---|---|
| 1 | 2 |

```python
def square(x):
    return x*x
```

<script>window.pwned=1</script><img src="https://attacker.invalid/a" onerror="window.pwned=1">
[click](javascript:alert(1)) ![remote](https://attacker.invalid/img)
$\href{https://attacker.invalid}{click}$
$\includegraphics{https://attacker.invalid/img}$
$\htmlClass{danger}{test}$
'''
    quiet(page)              # the page draws its own messages when it has started, which would replace these
    page.evaluate("text=>document.getElementById('messages').append(renderMarkdown(text))", hostile)
    expect(page.locator(".md-table td")).to_have_count(2)
    expect(page.locator(".md-code .hljs-keyword").first).to_be_visible()
    assert page.locator(".katex").count() >= 2
    assert page.locator("#messages script,#messages img,#messages a,#messages iframe,#messages .danger").count() == 0
    assert page.evaluate("window.pwned") is None
    assert attempted == []


def test_text_attachment_is_preview_only_and_export_is_explicit(page, server):
    page.set_input_files("#text-file", {"name": "synthetic.md", "mimeType": "text/markdown", "buffer": b"Synthetic note: a square has four sides."})
    expect(page.locator("#note")).to_have_value(__import__('re').compile("SHA-256"))
    assert "synthetic.md" in page.input_value("#note")
    assert len(page.request.get(server["url"]+"/api/memories", headers={"Authorization": "Bearer "+server["app"].state.access.secret}).json()["records"]) == 3
    assert server["calls"] == []
    page.get_by_role("button", name="Conversations", exact=True).click()
    say(page, "Synthetic export example", "local")
    expect(page.locator("#messages")).to_contain_text("no model was called")
    page.on("dialog", lambda d: d.accept())
    with page.expect_download() as download:
        page.locator("#export-chat").click()
    data = json.loads(__import__('pathlib').Path(download.value.path()).read_text())
    assert data["format"] == "sovereign.transcript.v0"
    assert data["messages"][0]["user"] == "Synthetic export example"


def test_content_security_policy_and_no_remote_runtime_assets(page, server):
    response = page.request.get(server["url"]+"/")
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert "object-src 'none'" in response.headers["content-security-policy"]
    scripts = page.locator("script[src]").evaluate_all("nodes=>nodes.map(n=>n.src)")
    assert all(s.startswith(server["url"]+"/") for s in scripts)


# VELA WP-03: motion indicators state only observable activity, keep phase across redraws and respect reduced motion.

def test_vela_orbit_and_wave_reflect_observable_streaming_states(stream_page, streamed, monkeypatch):
    page = stream_page
    release = threading.Event()
    spec = '{"version":"sovereign.ui.v1","title":"Line","blocks":[{"type":"chart","kind":"line","series":[{"name":"s","points":[[0,1],[1,2]]}]}]}'

    async def events(provider, messages, profile):
        yield {"type": "delta", "text": "Intro text. "}
        while not release.is_set():
            await asyncio.sleep(0.05)
        yield {"type": "delta", "text": "\n\n```sovereign-ui\n" + spec[:30]}
        while release.is_set():
            await asyncio.sleep(0.05)
        yield {"type": "delta", "text": spec[30:] + "\n```\n\nDone."}
        yield {"type": "done", "provider": provider, "model": profile["model"], "complete": True,
               "usage": {"input_tokens": 1, "output_tokens": 1}, "request_id": "r", "finish_reason": "stop"}
    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(p, m, profile))
    say(page, "Plot a line.")
    approve(page)
    status = page.locator(".msg.streaming .activity")
    expect(status).to_have_attribute("data-activity", "orbit")            # text is arriving
    expect(status).to_contain_text("Streaming from")
    expect(status).to_contain_text("synthetic-model")                       # the selected model is named, not VELA
    expect(page.locator("#composer-note")).to_contain_text("A reply is arriving")
    page.locator("#messages").evaluate("b => { b.scrollTop = 0; }")
    expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()   # reachable while reading earlier text
    first = status.locator(".orbit-spin").first.evaluate("n => n.style.animationDelay")
    release.set()
    expect(status).to_have_attribute("data-activity", "wave")              # a visual specification is arriving
    expect(status).to_contain_text("Receiving a visual specification")
    streaming = page.locator(".msg.streaming")
    expect(streaming).to_contain_text("Intro text.")                       # text before the specification stays
    expect(streaming).not_to_contain_text("sovereign.ui.v1")                # the unfinished JSON is never shown raw
    expect(streaming).not_to_contain_text("sovereign-ui")
    assert first.startswith("-") and first.endswith("ms")                   # phase-locked to page time
    release.clear()
    expect(page.locator(".msg.streaming")).to_have_count(0)
    expect(page.locator(".activity")).to_have_count(0)                      # completion removes every indicator
    expect(page.locator(".v-chart").first).to_be_visible()


def test_vela_motion_is_static_under_reduced_motion_and_keeps_its_label(browser, streamed):
    page = open_page(browser, streamed, reduced_motion="reduce")
    try:
        gate = streamed["provider_gate"]
        say(page, "Explain a synthetic square.")
        gate.arm()
        approve(page)
        assert gate.entered.wait(10)
        line = page.locator(".activity")
        expect(line).to_have_attribute("data-activity", "orbit")
        expect(line).to_contain_text("Waiting for")
        assert line.locator(".orbit-spin").first.evaluate("n => getComputedStyle(n).animationName") == "none"
        expect(page.locator("#composer-note")).to_contain_text("Waiting for")   # not "arriving" before any text
        page.locator("#message").press("Escape")                                # Esc in the composer stops it
        expect(page.locator(".msg.interrupted")).to_be_visible()
        expect(page.locator(".activity")).to_have_count(0)
        gate.release()
        assert page.errors == []
    finally:
        page.context.close()


def test_local_only_offers_no_cloud_route_and_says_where_the_message_goes(browser, server, monkeypatch):
    """ADR-0028. The mode is set without its audit hook, which could never be removed from the test process."""
    from sovereign import local, registry
    monkeypatch.setattr(local, "_active", True)
    monkeypatch.setenv("SOVEREIGN_OLLAMA_ENABLED", "1")
    monkeypatch.setattr(providers, "refresh_local", lambda: None)
    monkeypatch.setattr(providers, "available", REAL_AVAILABLE)
    monkeypatch.setattr(providers, "CATALOGS", {"ollama": {
        "credential": providers.credential_fingerprint("ollama"), "fetched_at": 1, "cloud_disabled": True,
        "models": {"small:1b": registry.model("ollama", "small:1b", {"context_length": 8192, "digest": "a" * 64}, "provider_catalog")}}})
    page = open_page(browser, server)
    expect(page.locator("#local-only")).to_be_visible()
    assert page.locator("#provider option").evaluate_all("all=>all.map(o=>o.value)") == ["local", "ollama"]
    expect(page.locator("#provider")).to_have_value("ollama")
    expect(page.locator("#composer-note")).to_contain_text("runs on this computer")
    say(page, "A synthetic question.")
    expect(page.locator(".msg.review")).to_contain_text("Goes to the model on this computer")
    expect(page.locator(".msg.review .review-title")).not_to_contain_text("leaves this device")
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/local-only.png")
    page.context.close()
    assert page.errors == [], page.errors


def test_a_comparison_says_what_it_sends_before_it_is_approved(page, streamed):
    page.fill("#message", "How does Lantern store readings?")
    page.get_by_role("button", name="Compare models").click()
    dialog = page.locator("dialog[open]")
    dialog.get_by_label("Comparison model 1").select_option(index=1)
    dialog.get_by_role("button", name="Preview this target").first.click()
    expect(dialog.locator(".review-summary")).to_contain_text("from your memory")
    expect(dialog.locator(".live-review")).to_contain_text("Memory: Lantern stores readings in SQLite on the device.")
