"""Model usage board: where each connected account stands, without presenting a guess as the account's own number.

Two kinds of figure, never merged:

* ``reported``: what the vendor's own software said about the plan (a window, a state, sometimes a fraction and a
  reset time). Only Claude's runtime reports this. It is kept in process memory, holds no content, and is gone on
  restart. OpenAI documents no remaining-usage figure for plan usage; its guidance is to link to ChatGPT's own
  usage settings, so that route carries the link and says so.
* ``counted``: answers and tokens Sovereign itself recorded on saved conversation turns. This is not the plan's
  total: use in the vendor's own apps and deleted conversations are not in it.

Nothing here makes a request and nothing here is stored.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import threading

WINDOWS = {"five_hours": timedelta(hours=5), "seven_days": timedelta(days=7), "thirty_days": timedelta(days=30)}
REPORTED_WINDOWS = {"five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet", "overage"}
REPORTED_STATUS = {"allowed", "allowed_warning", "rejected"}
# Where each vendor shows the account's own usage. ChatGPT's is the page OpenAI's plan-usage guidelines link to.
MANAGE = {"claude-subscription": "https://claude.ai/settings/usage",
          "chatgpt-subscription": "https://chatgpt.com/settings/usage",
          "grok-subscription": "https://grok.com/dashboard/usage"}
VENDOR_FIGURE = {"claude-subscription": "runtime", "chatgpt-subscription": "not_offered",
                 "grok-subscription": "not_read"}

_lock = threading.Lock()
_reported: dict[str, dict[str, dict]] = {}
_limit: dict[str, str] = {}


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def report(route: str, window, status, utilization=None, resets_at=None, now: datetime | None = None) -> None:
    """Keep the vendor's latest statement about one plan window. Anything not in the documented shape is dropped."""
    if window not in REPORTED_WINDOWS or status not in REPORTED_STATUS:
        return
    used = float(utilization) if isinstance(utilization, (int, float)) and not isinstance(utilization, bool) \
        and 0 <= utilization <= 1 else None
    resets = None
    if isinstance(resets_at, (int, float)) and not isinstance(resets_at, bool) and 0 < resets_at < 4102444800:
        resets = _stamp(datetime.fromtimestamp(resets_at, timezone.utc))
    with _lock:
        _reported.setdefault(route, {})[window] = {"window": window, "status": status, "utilization": used,
                                                   "resets_at": resets, "at": _stamp(now or datetime.now(timezone.utc))}


def limit_reached(route: str, now: datetime | None = None) -> None:
    """The vendor refused a request for a limit. That is all that is known: no window and no reset time is inferred."""
    with _lock:
        _limit[route] = _stamp(now or datetime.now(timezone.utc))


def reset() -> None:
    with _lock:
        _reported.clear()
        _limit.clear()


def _tokens(raw) -> tuple[int, int, bool]:
    try:
        usage = json.loads(raw) if raw else None
    except ValueError:
        usage = None
    if not isinstance(usage, dict):
        return 0, 0, False
    count = lambda key: usage[key] if isinstance(usage.get(key), int) and usage[key] >= 0 else None   # noqa: E731
    sent, received = count("input_tokens"), count("output_tokens")
    return sent or 0, received or 0, sent is not None and received is not None


def board(rows, accounts: list[dict], now: datetime | None = None) -> dict:
    """`rows`: (provider, usage JSON, created_at) of saved cloud turns in the longest window. `accounts`: providers.available()."""
    now = now or datetime.now(timezone.utc)
    counted: dict[str, dict] = {}
    for provider, raw, created in rows:
        try:
            at = datetime.fromisoformat(created)
        except (TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        sent, received, known = _tokens(raw)
        for name, span in WINDOWS.items():
            if now - span <= at <= now + timedelta(minutes=5):
                slot = counted.setdefault(provider, {}).setdefault(
                    name, {"answers": 0, "input_tokens": 0, "output_tokens": 0, "answers_without_token_counts": 0})
                slot["answers"] += 1
                slot["input_tokens"] += sent
                slot["output_tokens"] += received
                slot["answers_without_token_counts"] += 0 if known else 1
    empty = {"answers": 0, "input_tokens": 0, "output_tokens": 0, "answers_without_token_counts": 0}
    out = []
    with _lock:
        for account in accounts:
            route = account["id"]
            if not account.get("cloud") or not (account.get("ready") or route in counted):
                continue
            out.append({"id": route, "billing": account.get("billing"), "ready": bool(account.get("ready")),
                        "counted": {name: dict(counted.get(route, {}).get(name, empty)) for name in WINDOWS},
                        "vendor_figure": VENDOR_FIGURE.get(route, "not_available"),
                        "reported": sorted((dict(v) for v in _reported.get(route, {}).values()), key=lambda v: v["window"]),
                        "limit_reached_at": _limit.get(route), "manage_url": MANAGE.get(route)})
    return {"as_of": _stamp(now), "accounts": out,
            "counted_scope": "Saved conversations in Sovereign only. Use in the vendor's own apps and deleted conversations are not counted."}
