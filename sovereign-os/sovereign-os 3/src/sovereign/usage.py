"""Model usage board: where each connected account stands, without presenting a guess as the account's own number.

Two kinds of figure, never merged:

* ``reported``: what the vendor's own software said about the plan (a window, a state, sometimes a fraction and a
  reset time). Only Claude's runtime reports this, and only when the state changes, so the last statement is kept
  beside the vault (``usage-reported.json``, like the interface preferences) to survive a restart. It holds no
  content: windows, fractions and times only. A window whose reset time has passed is no longer shown. OpenAI documents no remaining-usage figure for plan usage; its guidance is to link to ChatGPT's own
  usage settings, so that route carries the link and says so.
* ``counted``: answers and tokens Sovereign itself recorded on saved conversation turns. This is not the plan's
  total: use in the vendor's own apps and deleted conversations are not in it.

Nothing here makes a request, and no message, reply, title or identifier is stored.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import threading

WINDOWS = {"five_hours": timedelta(hours=5), "seven_days": timedelta(days=7), "thirty_days": timedelta(days=30)}
REPORTED_WINDOWS = {"five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet", "overage"}
REPORTED_STATUS = {"allowed", "allowed_warning", "rejected"}
# Where each vendor shows the account's own usage. ChatGPT's is the page OpenAI's plan-usage guidelines link to.
MANAGE = {"claude-subscription": "https://claude.ai/settings/usage",
          "chatgpt-subscription": "https://chatgpt.com/settings/usage",
          "grok-subscription": "https://grok.com/dashboard/usage"}
MAX_CONVERSATIONS = 40        # most recently active conversations listed; the rest are counted, not listed
VENDOR_FIGURE = {"claude-subscription": "runtime", "chatgpt-subscription": "not_offered",
                 "grok-subscription": "not_read"}

_lock = threading.Lock()
_reported: dict[str, dict[str, dict]] = {}
_limit: dict[str, str] = {}


_path: Path | None = None


def configure(vault_path: str) -> None:
    """Keep vendor statements beside this vault and load the ones already there. Anything malformed is ignored."""
    global _path
    path = Path(vault_path).expanduser().resolve().with_name("usage-reported.json")
    try:
        stored = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        stored = {}
    with _lock:
        _path = path
        _reported.clear()
        _limit.clear()
        if not isinstance(stored, dict):
            return
        for route, windows in (stored.get("reported") or {}).items() if isinstance(stored.get("reported"), dict) else ():
            for window, entry in windows.items() if isinstance(windows, dict) else ():
                if (route in VENDOR_FIGURE and window in REPORTED_WINDOWS and isinstance(entry, dict)
                        and entry.get("status") in REPORTED_STATUS and _time(entry.get("at"))
                        and (entry.get("resets_at") is None or _time(entry.get("resets_at")))
                        and (entry.get("utilization") is None or (isinstance(entry.get("utilization"), (int, float))
                                                                  and 0 <= entry["utilization"] <= 1))):
                    _reported.setdefault(route, {})[window] = {
                        "window": window, "status": entry["status"], "utilization": entry.get("utilization"),
                        "resets_at": entry.get("resets_at"), "at": entry["at"]}
        for route, at in (stored.get("limit") or {}).items() if isinstance(stored.get("limit"), dict) else ():
            if route in VENDOR_FIGURE and _time(at):
                _limit[route] = at


def _time(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else None


def _persist() -> None:
    """Called with the lock held. A failure to write never reaches a reply: the figures stay in memory."""
    if _path is None:
        return
    try:
        tmp = _path.with_name(_path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"reported": _reported, "limit": _limit}, out)
        os.replace(tmp, _path)
    except OSError:
        pass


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
        _persist()


def limit_reached(route: str, now: datetime | None = None) -> None:
    """The vendor refused a request for a limit. That is all that is known: no window and no reset time is inferred."""
    with _lock:
        _limit[route] = _stamp(now or datetime.now(timezone.utc))
        _persist()


def reset() -> None:
    """Forget everything held in this process and stop writing (tests)."""
    global _path
    with _lock:
        _path = None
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
    """`rows`: (provider, usage JSON, created_at[, model, conversation id]) of saved model turns in the longest window.
    `accounts`: providers.available().

    Besides the accounts, the result breaks the same turns down by model and by conversation. A conversation is the
    closest thing to "what it was used for" that Sovereign records: there is no task label on a turn, and none is
    invented here. Only the conversation's id is returned; its title stays wherever the interface already has it."""
    now = now or datetime.now(timezone.utc)
    counted: dict[str, dict] = {}
    by_model: dict[tuple, dict] = {}
    by_conversation: dict[str, dict] = {}
    blank = lambda: {"answers": 0, "input_tokens": 0, "output_tokens": 0, "answers_without_token_counts": 0}   # noqa: E731

    def add(slot, sent, received, known):
        slot["answers"] += 1
        slot["input_tokens"] += sent
        slot["output_tokens"] += received
        slot["answers_without_token_counts"] += 0 if known else 1

    for provider, raw, created, *more in rows:
        model = more[0] if more and isinstance(more[0], str) else None
        conversation = more[1] if len(more) > 1 and isinstance(more[1], str) else None
        try:
            at = datetime.fromisoformat(created)
        except (TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        sent, received, known = _tokens(raw)
        if not now - max(WINDOWS.values()) <= at <= now + timedelta(minutes=5):
            continue
        used = by_model.setdefault((provider, model), {"provider": provider, "model": model, "last_used": _stamp(at),
                                                       "counted": {name: blank() for name in WINDOWS}})
        used["last_used"] = max(used["last_used"], _stamp(at))
        for name, span in WINDOWS.items():
            if now - span <= at:
                add(counted.setdefault(provider, {}).setdefault(name, blank()), sent, received, known)
                add(used["counted"][name], sent, received, known)
        if conversation:
            talk = by_conversation.setdefault(conversation, {"conversation_id": conversation, "last_used": _stamp(at),
                                                             **blank(), "models": {}})
            talk["last_used"] = max(talk["last_used"], _stamp(at))
            add(talk, sent, received, known)
            talk["models"][(provider, model)] = talk["models"].get((provider, model), 0) + 1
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
                        # A window that has reset since the vendor last spoke is no longer what the account shows.
                        "reported": sorted((dict(v) for v in _reported.get(route, {}).values()
                                            if not v["resets_at"] or _time(v["resets_at"]) > now), key=lambda v: v["window"]),
                        "limit_reached_at": _limit.get(route), "manage_url": MANAGE.get(route)})
    models = sorted(by_model.values(), key=lambda m: (-m["counted"]["thirty_days"]["answers"], m["provider"], m["model"] or ""))
    talks = sorted(by_conversation.values(), key=lambda t: t["last_used"], reverse=True)[:MAX_CONVERSATIONS]
    for talk in talks:
        talk["models"] = [{"provider": p, "model": m, "answers": n}
                          for (p, m), n in sorted(talk["models"].items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1] or ""))]
    return {"as_of": _stamp(now), "accounts": out, "models": models, "conversations": talks,
            "conversations_omitted": max(0, len(by_conversation) - MAX_CONVERSATIONS),
            "counted_scope": "Saved conversations in Sovereign only. Use in the vendor's own apps and deleted conversations are not counted."}
