"""Real-browser stream/disclosure/rendering regressions; synthetic providers only."""
import asyncio
import json
import threading

import pytest

from test_chat_ui import browser, server, page, open_page, say, approve, expect
from sovereign import providers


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
            yield {"type": "delta", "text": "**Complete** with $x^2$."}
            yield {"type": "done", "provider": provider, "model": profile["model"], "complete": True,
                   "usage": {"input_tokens": 10, "output_tokens": 8}, "request_id": "synthetic-id", "finish_reason": "stop"}
        finally:
            cancelled.set()

    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(p, m, profile))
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
    assert len(page.request.get(server["url"]+"/api/memories").json()["records"]) == 3
    assert server["calls"] == []
    page.get_by_role("button", name="Conversations", exact=True).click()
    say(page, "Synthetic export example", "local")
    expect(page.locator("#messages")).to_contain_text("Local evidence")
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
