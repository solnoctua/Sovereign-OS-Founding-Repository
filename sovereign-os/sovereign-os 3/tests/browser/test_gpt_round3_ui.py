"""The independent GPT audit's own cases for the page (round 3, PR 36 at `fdcc9d7`), kept as it wrote them apart from their
layout; the others are in `tests/adversarial/test_pr36_audit_gpt_round3.py`. Synthetic data only."""
import asyncio

import pytest

from sovereign import providers, replies
from test_chat_ui import approve, browser, cloud_turn, expect, forget, open_page, page, say, second_tab, server  # noqa: F401

actual_available = providers.available


def turn(vault, conv, turn_id, *, used=(), kind="cloud"):
    return vault.record_turn(conv, turn_id, kind=kind, message="And then?", reply="Fine.", provider="kimi", model="m",
                             reported_model=None, usage=None,
                             items=[{"id": i, "type": "source", "role": "evidence", "label": "E1", "pinned": False} for i in used])


def restricted(vault):
    with vault.connection() as db:
        return vault._restricted(db, 200)


def test_usage_title_clears_with_sidebar(page, server):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = second_tab(page, server)
    other.click("button[data-view=usage]")
    expect(other.locator("#usage-body")).to_contain_text("Lantern store readings")
    forget(page, "Lantern stores readings")
    expect(other.locator("#chat-list")).not_to_contain_text("Lantern store readings")
    other.wait_for_timeout(700)
    assert "Lantern store readings" not in other.locator("#usage-body").inner_text()


def test_regeneration_respects_restricted_attachment(page, server):
    v = server["app"].state.vault
    note = v.add("indigo tulip private", "sensitive")["id"]
    turn(v, "orchard", "local1", used=[note], kind="local")
    v.record_turn("orchard", "orig", kind="cloud", message="Please summarize the agenda", reply="new agenda", provider="kimi",
                  model="m", reported_model=None, usage=None, items=[],
                  files=[dict(name="agenda.txt", text="morrow agenda fieldtrip", kind="text", number=1, note="")])
    v.delete_turn("orchard", "local1")
    assert "orig" in restricted(v)
    page.reload()
    page.locator(".chat-item").first.click(timeout=4500)
    page.select_option("#provider", "kimi")
    page.get_by_role("button", name="Regenerate").first.click(timeout=3500)
    expect(page.locator(".msg.review").last).to_be_visible()
    button = page.locator(".msg.review").last.get_by_role("button", name="Approve & send")
    if button.is_enabled():
        approve(page)
        expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from")
    assert "morrow agenda fieldtrip" not in str(server["calls"])


def test_separate_browser_context_revalidates_on_return(browser, server, page):
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = open_page(browser, server)
    try:
        other.locator(".chat-item").first.click()
        expect(other.locator("#messages")).to_contain_text("SQLite on the device")
        forget(page, "Lantern stores readings")
        other.bring_to_front()
        other.wait_for_timeout(1700)
        assert "SQLite on the device" not in other.locator("#messages").inner_text()
    finally:
        other.context.close()


def test_openrouter(server, browser, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-no-account")
    monkeypatch.setenv("OPENROUTER_MODEL", "mock/fixture")
    monkeypatch.setattr(providers, "available", actual_available)
    seen = []

    def scripted(p, m, profile, stream, **_):
        seen.append(providers.payload(profile, m))

        async def events():
            yield {"type": "delta", "text": "Synthetic counter reply"}
            yield {"type": "done", "provider": p, "model": profile["model"], "configuration": profile["options"],
                   "complete": True}

        return events() if stream else "Synthetic counter reply"

    monkeypatch.setattr(providers, "generate", scripted)
    page = open_page(browser, server)
    page.set_default_timeout(3800)
    try:
        for route in ["SampleA", "SampleB"]:
            page.get_by_role("button", name="Browse models").click()
            dialog = page.locator("dialog[open]").first
            dialog.locator(".model-search").fill("mock/fixture")
            dialog.locator('input[aria-label^="OpenRouter upstream"]').fill(route)
            dialog.get_by_role("button", name="Use model").first.click()
            if dialog.is_visible():
                dialog.get_by_role("button", name="Close").click()
            say(page, "Say hello " + route)
            expect(page.locator(".msg.review")).to_be_visible()
            assert len(seen) == (0 if route == "SampleA" else 1)
            assert route in page.locator(".msg.review").text_content()
            if not seen:
                page.get_by_role("button", name="Approve for this conversation").click()
            else:
                approve(page)
            expect(page.locator(".msg.assistant").last).to_contain_text("Synthetic counter reply")
        assert [x["provider"]["only"] for x in seen] == [["SampleA"], ["SampleB"]]
    finally:
        page.context.close()


def test_editing_a_restricted_message_does_not_bring_its_files_back_as_new_ones(page, server):
    vault = server["app"].state.vault
    note = vault.add("indigo tulip private", "sensitive")["id"]
    turn(vault, "orchard", "local1", used=[note], kind="local")
    vault.record_turn("orchard", "orig", kind="cloud", message="Please summarize the agenda", reply="new agenda", provider="kimi",
                      model="m", reported_model=None, usage=None, items=[],
                      files=[dict(name="agenda.txt", text="morrow agenda fieldtrip", kind="text", number=1, note="")])
    vault.delete_turn("orchard", "local1")
    page.reload()
    page.locator(".chat-item").first.click()
    page.on("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Edit").first.click()
    expect(page.locator("#composer-note")).to_contain_text("were not put back")
    assert page.evaluate("state.draftFiles.length") == 0 and page.input_value("#message") == "Please summarize the agenda"
    assert page.errors == []


def test_a_page_in_another_browser_keeps_its_own_removals_quiet_and_does_not_lose_a_draft(browser, page, server):
    """What this page removed itself is not read again as if someone else had; a removal elsewhere leaves a draft alone."""
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    page.evaluate("window.reread = 0; const before = vaultChangedElsewhere; vaultChangedElsewhere = () => { reread++; before() }; 0")
    forget(page, "Lantern stores readings")
    page.wait_for_timeout(1500)
    assert page.evaluate("reread") == 0
    page.fill("#message", "A draft that stays")
    vault = server["app"].state.vault
    turn(vault, "elsewhere", "e1")
    vault.delete_turn("elsewhere", "e1")
    page.wait_for_timeout(2800)
    assert page.evaluate("reread") == 1 and page.input_value("#message") == "A draft that stays" and page.errors == []


def test_the_forget_question_shows_its_three_answers(page, server):
    vault = server["app"].state.vault
    used = server["storage"]["id"]
    turn(vault, "a", "a1", used=[used])
    turn(vault, "a", "a2")
    page.reload()
    page.click("button[data-view=memory]")
    page.locator(".record", has_text="Lantern stores readings").get_by_role("button", name="Forget", exact=True).click()
    dialog = page.locator(".choice-dialog")
    expect(dialog.get_by_role("button", name="Cancel, delete nothing")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert vault.get(used) and len(vault.get_conversation("a")["turns"]) == 2


@pytest.mark.parametrize("how", ["lost", "late"])
def test_files_of_an_edited_message_wait_for_the_vaults_word(page, server, how):
    """The deletion happens, but its answer is lost or still on its way when the person presses Send."""
    vault = server["app"].state.vault
    note = vault.add("indigo tulip private", "sensitive")["id"]
    turn(vault, "orchard", "local1", used=[note], kind="local")
    vault.record_turn("orchard", "orig", kind="cloud", message="Please summarize the agenda", reply="new agenda", provider="kimi",
                      model="m", reported_model=None, usage=None, items=[],
                      files=[dict(name="agenda.txt", text="morrow agenda fieldtrip", kind="text", number=1, note="")])
    vault.delete_turn("orchard", "local1")
    page.reload()
    page.locator(".chat-item").first.click()
    page.on("dialog", lambda d: d.accept())
    page.select_option("#provider", "kimi")
    held = []

    def answer(route):
        if route.request.method != "DELETE":
            return route.continue_()
        held.append((route, route.fetch()))
        if how == "lost":
            route.abort()
    page.route("**/api/conversations/orchard/turns/orig", answer)
    page.get_by_role("button", name="Edit").first.click()
    page.wait_for_timeout(600)
    if how == "late":                                            # it does not leave without its file either
        expect(page.locator("#send")).to_be_disabled()
        page.press("#message", "Enter")
        assert page.locator(".msg.review").count() == 0
        held[0][0].fulfill(response=held[0][1])
    expect(page.locator("#send")).to_be_enabled()
    page.press("#message", "Enter")
    expect(page.locator(".msg.review")).to_be_visible()
    approve(page)
    expect(page.locator(".msg.assistant").last).to_contain_text("Reply 1 from")
    assert "morrow agenda fieldtrip" not in str(server["calls"]) and page.evaluate("state.draftFiles.length") == 0
    page.errors.clear()


def test_a_page_waiting_for_a_reply_in_one_piece_still_hears_of_a_forget(browser, page, server, monkeypatch):
    monkeypatch.setattr(replies, "END_WAIT", .2)                 # the stand-in cannot be stopped as a real call can
    cloud_turn(page, "How does Lantern store readings?", 1, "kimi")
    other = open_page(browser, server)
    try:
        other.locator(".chat-item").first.click()
        expect(other.locator("#messages")).to_contain_text("SQLite on the device")
        say(other, "And the battery?", "kimi")
        expect(other.locator(".msg.review")).to_be_visible()
        gate = server["provider_gate"]
        gate.arm()
        approve(other)
        assert gate.entered.wait(5)
        forget(page, "Lantern stores readings")
        expect(other.locator("#messages")).not_to_contain_text("SQLite on the device", timeout=3000)
        gate.release()
    finally:
        other.context.close()


def test_a_reply_that_was_ended_leaves_nothing_of_itself_on_the_page(page, server, monkeypatch):
    """It rests on an exchange a Forget keeps, so the page itself has no reason to clear it (found in the final run)."""
    vault = server["app"].state.vault
    record = vault.add("Zephyr kites need amber line")["id"]
    vault.record_turn("s", "s1", kind="cloud", message="SECRETWORD kites?", reply="Amber.", provider="kimi", model="m", reported_model=None,
                      usage=None, items=[{"id": record, "type": "source", "role": "evidence", "label": "E1", "pinned": False}])
    vault.record_turn("s", "s2", kind="cloud", message="Garden tomatoes compost", reply="Tomatoes like compost in May.", provider="kimi",
                      model="m", reported_model=None, usage=None, items=[])

    def generate(provider, messages, *, profile, stream, **_):
        async def events():
            yield {"type": "delta", "text": "PARTIAL tomatoes"}
            await asyncio.sleep(30)
        return events()
    monkeypatch.setattr(providers, "generate", generate)
    page.reload()
    say(page, "garden tomatoes compost schedule?", "kimi")
    expect(page.locator(".msg.review")).to_be_visible()
    page.evaluate("const t=activeChat().turns.at(-1);t.stream=true;t.model=t.plan.target.model;t.status='';prepare(activeChat(),t);0")       # as a streaming model
    approve(page)
    expect(page.locator("#messages")).to_contain_text("PARTIAL")
    assert page.evaluate("async id=>{const p=await api('/api/memories/forget-preview?id='+id);"
                         "return (await api(`/api/memories?id=${id}&expected_impact=${p.impact_token}`,{method:'DELETE'})).removed}", record)
    expect(page.locator("#messages")).to_contain_text("was forgotten, removed or restricted")
    held = page.evaluate("JSON.stringify(state.chats)") + page.content()
    assert "PARTIAL" not in held and "SECRETWORD" not in page.evaluate("JSON.stringify(activeChat())") and vault.has_turn("s2")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".msg.review")).to_be_visible()
