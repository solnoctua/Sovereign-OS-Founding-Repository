"""Model usage board. Synthetic data only.

The board shows two kinds of figure and never merges them: what a vendor's own software reported about the plan, and
what Sovereign itself counted on saved turns. Where a vendor reports nothing, the board says so rather than estimate.
"""
import time
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os

from fastapi.testclient import TestClient
import pytest

from sovereign import providers, usage
from sovereign.app import create_app

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
ACCOUNTS = [{"id": "local", "cloud": False, "ready": True},
            {"id": "claude-subscription", "cloud": True, "ready": True, "billing": "subscription"},
            {"id": "chatgpt-subscription", "cloud": True, "ready": True, "billing": "subscription"},
            {"id": "openai", "cloud": True, "ready": False, "billing": "api"},
            {"id": "kimi", "cloud": True, "ready": False, "billing": "api"}]


@pytest.fixture(autouse=True)
def clean():
    usage.reset()
    yield
    usage.reset()


def row(provider, hours_ago, tokens=(100, 20)):
    at = (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
    return provider, json.dumps({"input_tokens": tokens[0], "output_tokens": tokens[1]}) if tokens else None, at


def account(board, route):
    return next(a for a in board["accounts"] if a["id"] == route)


def test_counts_fall_into_their_windows_and_say_when_a_token_count_is_missing():
    rows = [row("claude-subscription", 1), row("claude-subscription", 30), row("claude-subscription", 24 * 20, None),
            row("claude-subscription", 24 * 40), row("openai", 2), ("claude-subscription", "{not json", "never")]
    board = usage.board(rows, ACCOUNTS, NOW)
    claude = account(board, "claude-subscription")["counted"]
    assert claude["five_hours"] == {"answers": 1, "input_tokens": 100, "output_tokens": 20, "answers_without_token_counts": 0}
    assert claude["seven_days"]["answers"] == 2 and claude["seven_days"]["input_tokens"] == 200
    assert claude["thirty_days"]["answers"] == 3 and claude["thirty_days"]["answers_without_token_counts"] == 1
    assert [a["id"] for a in board["accounts"]] == ["claude-subscription", "chatgpt-subscription", "openai"]   # kimi: unused, not ready
    assert "not counted" in board["counted_scope"]


def test_a_vendor_that_reports_nothing_is_shown_as_such_and_never_given_a_number():
    board = usage.board([row("chatgpt-subscription", 1)], ACCOUNTS, NOW)
    chatgpt = account(board, "chatgpt-subscription")
    assert chatgpt["vendor_figure"] == "not_offered" and chatgpt["reported"] == [] and chatgpt["limit_reached_at"] is None
    assert chatgpt["manage_url"] == "https://chatgpt.com/settings/usage"
    assert "utilization" not in json.dumps(chatgpt)
    assert account(board, "claude-subscription")["vendor_figure"] == "runtime"


def test_only_the_documented_shape_of_a_vendor_report_is_kept():
    usage.report("claude-subscription", "five_hour", "allowed_warning", 0.82, 1798722000, now=NOW)
    usage.report("claude-subscription", "seven_day", "allowed", None, None, now=NOW)
    usage.report("claude-subscription", "made_up_window", "allowed", 0.1, None)
    usage.report("claude-subscription", "five_hour", "surprising", 0.1, None)
    usage.report("claude-subscription", "overage", "allowed", 7, "soon", now=NOW)      # out-of-range values are dropped
    reported = {r["window"]: r for r in account(usage.board([], ACCOUNTS, NOW), "claude-subscription")["reported"]}
    assert set(reported) == {"five_hour", "seven_day", "overage"}
    assert reported["five_hour"] == {"window": "five_hour", "status": "allowed_warning", "utilization": 0.82,
                                     "resets_at": "2026-12-31T13:00:00+00:00", "at": "2026-12-31T12:00:00+00:00"}
    assert reported["overage"]["utilization"] is None and reported["overage"]["resets_at"] is None


def test_the_claude_runtime_report_reaches_the_board(monkeypatch):
    sdk = pytest.importorskip("claude_agent_sdk")
    monkeypatch.setenv("SOVEREIGN_CLAUDE_SUBSCRIPTION", "1")
    from sovereign import subscription
    for name in [n for n in os.environ if n.startswith(subscription.ROUTING)]:   # a developer's own shell must not decide
        monkeypatch.delenv(name)
    info = sdk.RateLimitInfo(status="allowed_warning", resets_at=int(time.time()) + 3600, rate_limit_type="five_hour", utilization=0.9)

    async def query(*, prompt, options):
        yield sdk.SystemMessage(subtype="init", data={"tools": [], "mcp_servers": [], "apiKeySource": "none"})
        yield sdk.RateLimitEvent(rate_limit_info=info, uuid="u", session_id="s")
        yield sdk.AssistantMessage(content=[sdk.TextBlock(text="A reply.")], model="claude-x")
        yield sdk.ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                                session_id="s", usage={"input_tokens": 7, "output_tokens": 3})
    monkeypatch.setattr(sdk, "query", query)
    profile = providers.resolve_profile("claude-subscription", None, True, {}, False)

    async def collect():
        return [e async for e in providers.generate("claude-subscription", [{"role": "system", "content": "S"}, {"role": "user", "content": "q"}],
                                                    profile=profile, stream=True)]
    assert asyncio.run(collect())[-1]["type"] == "done"
    (reported,) = account(usage.board([], ACCOUNTS), "claude-subscription")["reported"]
    assert (reported["window"], reported["status"], reported["utilization"]) == ("five_hour", "allowed_warning", 0.9)


def test_the_api_counts_saved_turns_and_records_a_refusal_for_a_limit_without_inventing_a_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "openai-synthetic")
    monkeypatch.delenv("OPENAI_MODELS", raising=False)
    state = {"limit": False}

    async def events(provider, profile):
        if state["limit"]:
            raise providers.ProviderError("rate_limit")
        yield {"type": "delta", "text": "A scripted reply."}
        yield {"type": "done", "provider": provider, "model": profile["model"], "reported_model": profile["model"],
               "complete": True, "usage": {"input_tokens": 11, "output_tokens": 5}, "request_id": "r", "finish_reason": "stop"}
    monkeypatch.setattr(providers, "generate", lambda p, m, *, profile, stream: events(p, profile))
    client = TestClient(create_app(str(tmp_path / "vault.db")))

    def say(turn):
        body = {"question": "A synthetic question about tides.", "provider": "openai", "stream": True,
                "conversation": {"history": []}, "conversation_id": "tides"}
        plan = client.post("/api/context/compile", json=body).json()
        return client.post("/api/ask", json={**body, "context_token": plan["context_token"],
                                             "approve_cloud_disclosure": True, "turn_id": turn}).text
    say("tides-0")
    openai = account(client.get("/api/usage").json(), "openai")
    assert openai["counted"]["five_hours"] == {"answers": 1, "input_tokens": 11, "output_tokens": 5, "answers_without_token_counts": 0}
    assert openai["limit_reached_at"] is None and openai["reported"] == []
    state["limit"] = True
    assert '"rate_limit"' in say("tides-1")
    openai = account(client.get("/api/usage").json(), "openai")
    assert openai["limit_reached_at"] and openai["reported"] == [] and openai["counted"]["five_hours"]["answers"] == 1
    board = client.get("/api/usage").json()
    assert "synthetic question" not in json.dumps(board)                       # no message, reply or title on the board
    (model,) = board["models"]
    assert (model["provider"], model["model"], model["counted"]["thirty_days"]["answers"]) == ("openai", "openai-synthetic", 1)
    (talk,) = board["conversations"]                                           # named by id only; the tab has the title
    assert talk["conversation_id"] == "tides" and talk["answers"] == 1 and talk["input_tokens"] == 11
    assert talk["models"] == [{"provider": "openai", "model": "openai-synthetic", "answers": 1}]


def test_usage_is_broken_down_by_model_and_by_conversation_and_a_long_list_is_capped():
    rows = [("claude-subscription", json.dumps({"input_tokens": 10, "output_tokens": 2}), (NOW - timedelta(hours=1)).isoformat(), "opus", "research"),
            ("claude-subscription", json.dumps({"input_tokens": 10, "output_tokens": 2}), (NOW - timedelta(days=2)).isoformat(), "opus", "research"),
            ("chatgpt-subscription", None, (NOW - timedelta(hours=2)).isoformat(), "gpt-x", "research"),
            ("grok", json.dumps({"input_tokens": 5, "output_tokens": 1}), (NOW - timedelta(days=9)).isoformat(), "grok-y", "jobs")]
    board = usage.board(rows, ACCOUNTS, NOW)
    models = {(m["provider"], m["model"]): m for m in board["models"]}
    assert list(models)[0] == ("claude-subscription", "opus")                # most used first
    opus = models[("claude-subscription", "opus")]
    assert opus["counted"]["five_hours"]["answers"] == 1 and opus["counted"]["seven_days"]["answers"] == 2
    assert opus["last_used"] == "2026-12-31T11:00:00+00:00"
    assert ("grok", "grok-y") in models                                       # a provider added later shows up by itself
    research, jobs = board["conversations"]                                   # most recently active first
    assert research["conversation_id"] == "research" and research["answers"] == 3 and research["answers_without_token_counts"] == 1
    assert research["models"][0] == {"provider": "claude-subscription", "model": "opus", "answers": 2}
    assert jobs["conversation_id"] == "jobs" and board["conversations_omitted"] == 0
    many = [("openai", None, (NOW - timedelta(minutes=n)).isoformat(), "m", f"c{n}") for n in range(usage.MAX_CONVERSATIONS + 5)]
    capped = usage.board(many, ACCOUNTS, NOW)
    assert len(capped["conversations"]) == usage.MAX_CONVERSATIONS and capped["conversations_omitted"] == 5


def test_what_the_provider_said_survives_a_restart_and_a_window_that_has_reset_is_no_longer_shown(tmp_path):
    vault = str(tmp_path / "vault.db")
    usage.configure(vault)
    usage.report("claude-subscription", "five_hour", "allowed", 0.4, (NOW + timedelta(hours=2)).timestamp(), now=NOW)
    usage.report("claude-subscription", "seven_day", "allowed_warning", 0.8, (NOW + timedelta(days=3)).timestamp(), now=NOW)
    usage.limit_reached("chatgpt-subscription", now=NOW)
    stored = tmp_path / "usage-reported.json"
    assert stored.stat().st_mode & 0o777 == 0o600
    usage.reset()                                                      # the server stops
    assert account(usage.board([], ACCOUNTS, NOW), "claude-subscription")["reported"] == []
    usage.configure(vault)                                             # and starts again
    assert [r["window"] for r in account(usage.board([], ACCOUNTS, NOW), "claude-subscription")["reported"]] == ["five_hour", "seven_day"]
    assert account(usage.board([], ACCOUNTS, NOW), "chatgpt-subscription")["limit_reached_at"] == "2026-12-31T12:00:00+00:00"
    later = usage.board([], ACCOUNTS, NOW + timedelta(hours=3))        # the session window has reset by now
    assert [r["window"] for r in account(later, "claude-subscription")["reported"]] == ["seven_day"]


def test_a_tampered_or_unreadable_file_is_ignored_and_holds_no_content(tmp_path):
    vault = str(tmp_path / "vault.db")
    (tmp_path / "usage-reported.json").write_text(json.dumps({"reported": {
        "claude-subscription": {"five_hour": {"status": "allowed", "utilization": 9, "at": "2026-12-31T12:00:00+00:00"},
                                "made_up": {"status": "allowed", "at": "2026-12-31T12:00:00+00:00"},
                                "seven_day": {"status": "allowed", "utilization": 0.5, "at": "not a time", "note": "text"}},
        "someone-else": {"five_hour": {"status": "allowed", "at": "2026-12-31T12:00:00+00:00"}}}, "limit": {"x": "y"}}))
    usage.configure(vault)
    assert all(a["reported"] == [] and a["limit_reached_at"] is None for a in usage.board([], ACCOUNTS, NOW)["accounts"])
    (tmp_path / "usage-reported.json").write_text("{not json")
    usage.configure(vault)
    assert usage.board([], ACCOUNTS, NOW)["accounts"]
    usage.report("claude-subscription", "five_hour", "allowed", 0.1, None, now=NOW)
    assert set(json.loads((tmp_path / "usage-reported.json").read_text())) == {"reported", "limit"}
