"""Live data that search engines do not hold (ADR-0033, PROPOSED): fares, room prices, weather, exchange rates.

The lead of a researched reply (research.py) may ask for a lookup beside its search tasks. A lookup is a small typed form,
not a text: codes, dates, whole numbers and at most one place name. Sovereign checks the form, asks the one service named for
it, and hands back chosen fields. The service receives the form and nothing else: no question, no memory, no account, no key.

Every answer is untrusted. Text that a service adds for a model (trivago sends instructions) is dropped, because only the
fields named here are read. This module is the only place where Sovereign itself contacts such a service.
"""
from __future__ import annotations

import asyncio
import contextlib
from datetime import date, datetime, timedelta, timezone
import ipaddress
import json
import os
import re
import socket
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from . import local
from . import web as websearch

VERSION = "sovereign.live.v1"
SETTING = "SOVEREIGN_LIVE_DATA"           # "off" turns every lookup off
MAX_LOOKUPS = 3                           # in one round
MAX_BYTES = 6_000_000                     # trivago sends pictures along
MAX_RANGE = 10                            # days
TIMEOUT = httpx.Timeout(40.0, connect=10.0)

# Who receives a lookup, shown in the review and bound by the approval.
SOURCES = {
    "flights": {"company": "Kiwi.com", "hosts": ["mcp.kiwi.com"]},
    "hotels": {"company": "trivago", "hosts": ["geocoding-api.open-meteo.com", "mcp.trivago.com"]},
    "weather": {"company": "Open-Meteo", "hosts": ["api.open-meteo.com", "geocoding-api.open-meteo.com"]},
    "rates": {"company": "Frankfurter", "hosts": ["api.frankfurter.dev"]},
}

# Told to the lead. An example value is a form's documentation; `?` marks what may be left out.
GUIDE = (
    "Search engines hold old copies of pages. For what changes by the hour, ask for live lookups in the same block, beside the tasks "
    'or alone: {"tasks": [...], "live": [...]}, at most ' + str(MAX_LOOKUPS) + " in a round. Each goes to one service, which sees only these fields. Forms (? = may be left out):\n"
    '- {"source": "flights", "from": "TYO", "to": "SYD", "depart": "2030-02-01", "depart_to?": "2030-02-07", "return?": "2030-02-20", '
    '"return_to?": "2030-02-22", "adults?": 1, "children?": 0, "checked_bags?": 2, "cabin?": "economy", "currency?": "JPY"} '
    "Bookable fares. Use the city's code (TYO, LON, NYC) to cover all its airports. A range of days is at most " + str(MAX_RANGE) + ". checked_bags is for each "
    "adult, 0 to 2, and sports gear counts as one; the fare covers the number of bags, so check overweight and sports-gear fees with a task. Children are 2 to 11 years; babies cannot be priced here.\n"
    '- {"source": "hotels", "place": "Sydney", "country?": "AU", "arrive": "2030-02-03", "leave": "2030-02-06", "adults?": 2, "child_ages?": [7], "rooms?": 1, '
    '"currency?": "JPY"} Room prices in a town or district; for a landmark give the district it is in. Adults are 18 or older.\n'
    '- {"source": "weather", "place": "Sydney", "country?": "AU", "from?": "2030-02-03", "to?": "2030-02-06"} Forecast, at most 16 days ahead.\n'
    '- {"source": "rates", "from": "AUD", "to": ["JPY", "EUR"]} Exchange rates of the last working day.\n'
    "Always use the matching lookup for flights, hotels, a forecast or a conversion, and tasks for what it cannot know: rules, fees, quality, "
    "schedules and sellers it does not list. Fill the fields from what the person wrote in this conversation. If a date or place is only in their records, ask them before you use it. A place is a town or district, never an address.\n")


class Refused(Exception):
    """A form that may not be sent, or a service that gave nothing usable. The text is for the lead and the person."""


def enabled() -> bool:
    return not local.active() and os.getenv(SETTING, "").strip().casefold() not in ("off", "0", "no", "false")


def describe() -> dict:
    """What an approval binds: the services a lookup may reach."""
    return {"version": VERSION, "sources": SOURCES} if enabled() else {}


# ---- forms -----------------------------------------------------------------------------------------------------------

_CODE = re.compile(r"[A-Z]{3}", re.ASCII)
_COUNTRY = re.compile(r"[A-Z]{2}", re.ASCII)
_PLACE = re.compile(r"(?=.*[^\W\d_])(?:[^\W\d_]|[ .,'\u2019()&/-]){2,60}")       # no digit: no house number
CABINS = {"economy": "M", "premium economy": "W", "business": "C", "first": "F"}


def _day(form: dict, name: str, needed: bool = True) -> date | None:
    value = form.get(name)
    if value is None and not needed:
        return None
    try:
        if not isinstance(value, str) or not re.fullmatch(r"20\d\d-\d\d-\d\d", value, re.ASCII):
            raise ValueError
        day = date.fromisoformat(value)
    except ValueError:
        raise Refused(f"\"{name}\" must be a date such as 2030-02-01") from None
    if not date.today() - timedelta(days=1) <= day <= date.today() + timedelta(days=365):      # a day back: another time zone
        raise Refused(f"\"{name}\" must lie within the next year")
    return day


def _count(form: dict, name: str, default: int, low: int, high: int) -> int:
    value = form.get(name)
    value = default if value is None else value
    if type(value) is not int or not low <= value <= high:
        raise Refused(f"\"{name}\" must be a whole number from {low} to {high}")
    return value


def _match(form: dict, name: str, pattern, default=None) -> str | None:
    value = form.get(name)
    value = default if value is None else value
    if value is None:
        return None
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused(f"\"{name}\" is not in the form that is needed")
    return value


def _range(form: dict, first: str, last: str, needed: bool = True) -> tuple[date | None, date | None]:
    start, end = _day(form, first, needed), _day(form, last, False)
    if end and (start is None or not 0 <= (end - start).days <= MAX_RANGE):
        raise Refused(f"\"{last}\" must be at most {MAX_RANGE} days after \"{first}\"")
    return start, end if end != start else None


def _flights_form(form: dict) -> tuple[dict, str]:
    out = {"from": _match(form, "from", _CODE, ""), "to": _match(form, "to", _CODE, "")}
    (out["depart"], out["depart_to"]), (out["return"], out["return_to"]) = _range(form, "depart", "depart_to"), _range(form, "return", "return_to", False)
    if out["return"] and out["return"] < out["depart"]:
        raise Refused("\"return\" must not be before \"depart\"")
    out |= {"adults": _count(form, "adults", 1, 1, 9), "children": _count(form, "children", 0, 0, 8), "bags": _count(form, "checked_bags", 0, 0, 2),
            "currency": _match(form, "currency", _CODE, "EUR"), "cabin": "economy" if form.get("cabin") is None else form["cabin"]}
    if not isinstance(out["cabin"], str) or out["cabin"] not in CABINS:
        raise Refused(f"\"cabin\" must be one of {', '.join(CABINS)}")
    span = lambda a, b: f"{a} to {b}" if b else f"{a}"      # noqa: E731
    text = (f"{out['from']} to {out['to']}, {span(out['depart'], out['depart_to'])}, " + (f"back {span(out['return'], out['return_to'])}" if out["return"] else "one way")
            + f", {out['adults']} adult{'s' * (out['adults'] > 1)}" + (f", {out['children']} children" if out["children"] else "")
            + (f", {out['bags']} checked bag{'s' * (out['bags'] > 1)} each" if out["bags"] else "") + f", {out['cabin']}, {out['currency']}")
    return out, text


def _place_form(form: dict) -> dict:
    return {"place": _match(form, "place", _PLACE, ""), "country": _match(form, "country", _COUNTRY)}


def _hotels_form(form: dict) -> tuple[dict, str]:
    out = {**_place_form(form), "arrive": _day(form, "arrive"), "leave": _day(form, "leave"), "adults": _count(form, "adults", 2, 1, 12),
           "rooms": _count(form, "rooms", 1, 1, 6), "currency": _match(form, "currency", _CODE, "EUR"), "ages": form.get("child_ages") or []}
    if not 1 <= (out["leave"] - out["arrive"]).days <= 30:
        raise Refused("\"leave\" must be 1 to 30 days after \"arrive\"")
    if not isinstance(out["ages"], list) or len(out["ages"]) > 6 or any(type(a) is not int or not 0 <= a <= 17 for a in out["ages"]):
        raise Refused("\"child_ages\" must be a list of ages from 0 to 17")
    out["currency"] = out["currency"] if out["currency"] in _TRIVAGO else "USD"
    if out["rooms"] > out["adults"] or out["adults"] + len(out["ages"]) > 8 * out["rooms"]:
        raise Refused("each room needs an adult and holds at most 8 people")
    return out, (f"{out['place']}{', ' + out['country'] if out['country'] else ''}, {out['arrive']} to {out['leave']}, {out['adults']} adult{'s' * (out['adults'] > 1)}"
                 + (f", children aged {', '.join(map(str, out['ages']))}" if out["ages"] else "") + f", {out['rooms']} room{'s' * (out['rooms'] > 1)}, {out['currency']}")


def _weather_form(form: dict) -> tuple[dict, str]:
    start = _day(form, "from", False) or date.today()
    end = _day(form, "to", False) or min(start + timedelta(days=6), date.today() + timedelta(days=15))
    if end < start:
        raise Refused("\"to\" must not be before \"from\"")
    if end > date.today() + timedelta(days=15):
        raise Refused("a forecast reaches 16 days ahead; use a search task for the usual climate instead")
    out = {**_place_form(form), "from": start, "to": end}
    return out, f"{out['place']}{', ' + out['country'] if out['country'] else ''}, {start} to {end}"


def _rates_form(form: dict) -> tuple[dict, str]:
    to = form.get("to")
    to = [to] if isinstance(to, str) else to
    if not isinstance(to, list) or not 1 <= len(to) <= 8 or not all(isinstance(c, str) and _CODE.fullmatch(c) for c in to):
        raise Refused("\"to\" must be a list of currency codes")
    out = {"from": _match(form, "from", _CODE, ""), "to": [c for c in dict.fromkeys(to) if c != form.get("from")]}
    if not out["to"]:
        raise Refused("\"to\" must name another currency")
    return out, f"{out['from']} to {', '.join(out['to'])}"


def read(form) -> dict:
    """A checked lookup: {"source", "form", "title", "task"}. `task` is what the person sees, every field that leaves included."""
    if not isinstance(form, dict) or not isinstance(form.get("source"), str) or form["source"] not in _READ:
        raise Refused("there is no such live source")
    source = form["source"]
    checked, text = _READ[source][0](form)
    return {"source": source, "form": checked, "place": checked.get("place", ""), "title": f"Live {_READ[source][2]}", "task": f"Live {_READ[source][2]} from {SOURCES[source]['company']}: {text}"}


# ---- the services ----------------------------------------------------------------------------------------------------

def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False, headers={"User-Agent": "sovereign-local/1"})


async def _send(client, source: str, method: str, url: str, **more) -> dict:
    if urlsplit(url).hostname not in SOURCES[source]["hosts"] or not enabled():
        raise Refused("this address is not one of the approved live sources")
    try:
        async with client.stream(method, url, **more) as response:
            body = b""
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise Refused("the service sent too much")
            if response.status_code == 429 or b"limit exceeded" in body[:300]:
                raise Refused("the service's limit is reached for now")
            if response.status_code != 200:
                raise Refused(f"the service answered with an error ({response.status_code})")
            text = body.decode("utf-8", "replace")
            if response.headers.get("content-type", "").startswith("text/event-stream"):
                text = next((x[5:] for x in reversed(re.split(r"\r?\n", text)) if x.startswith("data:")), "")
    except httpx.HTTPError:
        raise Refused("the service could not be reached") from None
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise Refused("the service's answer could not be read")
    return data


async def _tool(client, source: str, url: str, name: str, arguments: dict) -> dict:
    """One call of a public MCP tool, without a session. Only its structured result is used, never its text."""
    data = await _send(client, source, "POST", url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
                       headers={"Accept": "application/json, text/event-stream"})
    result = data.get("result")
    found = result.get("structuredContent") if isinstance(result, dict) and not result.get("isError") else None
    if not isinstance(found, dict) or found.get("error"):
        raise Refused("the service refused this lookup")
    return found


def _list(value) -> list[dict]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _number(value) -> float | None:
    return value if type(value) in (int, float) and 0 <= value < 1e12 else None


def _link(value, host: str) -> str | None:
    url = websearch.address(value)
    name = (urlsplit(url).hostname or "") if url and url.startswith("https://") else ""
    return url if name == host or name.endswith("." + host) else None


async def _all(*calls) -> tuple[list, int]:
    """Every answer that came, and how many did not; the first reason when none came."""
    done = await asyncio.gather(*calls, return_exceptions=True)
    for x in done:
        if isinstance(x, BaseException) and not isinstance(x, Refused):
            raise x
    good = [x for x in done if not isinstance(x, Refused)]
    if done and not good:
        raise done[0]
    return good, len(done) - len(good)


def _leg(leg) -> dict | None:
    if not isinstance(leg, dict) or not (parts := _list(leg.get("segments"))):
        return None
    minutes = int(_number(leg.get("durationSeconds")) or 0) // 60
    word = lambda v, n=40: websearch.line(v, n)      # noqa: E731
    return {"depart": word(leg.get("departureTime"), 16).replace("T", " "), "arrive": word(leg.get("arrivalTime"), 16).replace("T", " "),
            "duration": f"{minutes // 60}h {minutes % 60:02}m", "stops": len(parts) - 1,
            "route": "-".join([word(parts[0].get("from"), 3)] + [word(p.get("to"), 3) for p in parts]),
            "flights": [f"{word(p.get('carrierName'))} {word(p.get('flightNumber'), 8)}" for p in parts[:6]]}


def _fare(item: dict) -> dict | None:
    price, out, back, link = _number(item.get("price")), _leg(item.get("outbound")), _leg(item.get("inbound")), _link(item.get("bookingUrl"), "kiwi.com")
    if price is None or out is None or link is None:
        return None
    bags = item.get("baggage") if isinstance(item.get("baggage"), dict) else {}
    return {"total_price": round(price, 2) if price < 1000 else round(price), "included_in_total": {"cabin_bags": int(_number(bags.get("cabinBag")) or 0), "checked_bags": int(_number(bags.get("checkedBag")) or 0)},
            **out, **({"back": back} if back else {}), "book": link}


async def _flights(client, f: dict) -> dict:
    form = lambda d: d.strftime("%d/%m/%Y")      # noqa: E731
    base = {"flyFrom": f["from"], "flyTo": f["to"], "departureDate": form(f["depart"]), "adults": f["adults"], "children": f["children"], "currency": f["currency"],
            "cabinClass": CABINS[f["cabin"]], **({"departureDateTo": form(f["depart_to"])} if f["depart_to"] else {}),
            **({"returnDate": form(f["return"])} if f["return"] else {}), **({"returnDateTo": form(f["return_to"])} if f["return_to"] else {})}

    slots = asyncio.Semaphore(5)

    async def ask(bags, **more):
        async with slots:
            found = await _tool(client, "flights", "https://mcp.kiwi.com", "search-flight", {**base, **({"adults_hold_bags": [bags] * f["adults"]} if bags else {}), **more})
        if (found.get("currency") or f["currency"]) != f["currency"]:
            raise Refused("the service answered in another currency")
        return [x for i in _list(found.get("itineraries")) if (x := _fare(i))]
    price, direct, short = {"sort": "price"}, {"sort": "price", "max_sector_stopovers": 0}, {"sort": "duration"}
    cheapest, missing, reason, groups = lambda x: x["total_price"], 0, None, []      # noqa: E731
    try:
        groups, missing = await _all(*(ask(f["bags"], **k) for k in (price, direct, short)))
        if f["bags"] and f["depart_to"] and not any(groups):      # seen on 2026-12-31: two bags over a range of days gave nothing, day by day it did
            days = [f["depart"] + timedelta(days=n) for n in range((f["depart_to"] - f["depart"]).days + 1)]
            by_day, missing = await _all(*(ask(f["bags"], **k, departureDate=form(d), departureDateTo=None) for k in (price, direct) for d in days))
            groups = [sorted(sum(by_day, []), key=cheapest), sorted((x for x in sum(by_day, []) if not x["stops"]), key=cheapest)]
    except Refused as exc:
        reason = exc
    more = []
    if f["bags"]:           # the same trip with fewer bags: shows what bags cost, and airlines whose second bag is not sold here
        with contextlib.suppress(Refused, TimeoutError):
            more, _ = await asyncio.wait_for(_all(*(ask(n, **k) for n in range(f["bags"]) for k in (price, direct))), 20)
    seen, need = set(), f["bags"] * f["adults"]

    def pick(groups, most):
        key = lambda x: (*x["flights"], x["depart"], *(x["back"]["flights"] + [x["back"]["depart"]] if "back" in x else []), str(x["included_in_total"]))      # noqa: E731
        fresh = [[x for x in g if (k := key(x)) not in seen and not seen.add(k)][:most] for g in groups]
        return sorted(sum(fresh, []), key=cheapest)
    full = lambda x: x["included_in_total"]["checked_bags"] >= need      # noqa: E731 - the service's label is checked, not trusted
    fares = pick([[x for x in g if full(x)] for g in groups], 5)
    fewer = pick([[x for x in g if not full(x)] for g in [*groups, *more]], 3)
    if not fares and not fewer:
        raise reason or Refused("the service lists no fare for these dates")
    notes = [f"No fare with {f['bags']} checked bag{'s' * (f['bags'] > 1)} each could be priced."] if f["bags"] and not fares else []
    if missing or reason:
        notes.append("Some of the searches failed, so a cheaper or more direct flight may exist. Do not call a fare the cheapest without saying so.")
    return {"currency": f["currency"], "price_is_for": "all travellers together", ("fares_with_all_bags" if f["bags"] else "fares"): fares,
            **({"fares_with_fewer_bags": fewer} if f["bags"] else {}),
            "notes": [*notes, "Kiwi.com does not list every airline: one that is missing here may still fly.",
                      "A stop between different airlines can mean separate tickets: bags are collected and checked in again.",
                      "Only the bags in included_in_total are paid for. Weight limits and sports gear follow each airline's rules."]}


async def _locate(client, source: str, f: dict) -> dict:
    data = await _send(client, source, "GET", "https://geocoding-api.open-meteo.com/v1/search?" + urlencode({"name": f["place"], "count": 10, "language": "en"}))
    found = [x for x in _list(data.get("results")) if type(x.get("latitude")) in (int, float) and type(x.get("longitude")) in (int, float)
             and (f["country"] is None or x.get("country_code") == f["country"])]
    if not found:
        raise Refused("this place was not found")
    return {"latitude": found[0]["latitude"], "longitude": found[0]["longitude"],
            "name": websearch.line(", ".join(x for x in (found[0].get("name"), found[0].get("admin1"), found[0].get("country")) if isinstance(x, str)), 120)}


_TRIVAGO = frozenset("AED ARS AUD AZN BGN BHD BRL CAD CHF CLP CNY COP CZK DKK DZD EGP EUR GBP HKD HRK HUF IDR ILS INR JOD JPY KRW KWD KZT LBP MAD MDL MXN MYR NGN "
                     "NOK NZD OMR PEN PHP PLN QAR RON RSD RUB SAR SEK SGD THB TND TRY TWD UAH USD UYU VND ZAR".split())


def _room(item: dict) -> dict | None:
    word, deals = (lambda v, n=60: websearch.line(v, n)), []
    for deal in _list(item.get("deals"))[:3]:
        if link := _link(deal.get("deal_url"), "trivago.com"):
            kept = {k: v[0] for k, v in parse_qs(urlsplit(link).query).items() if k in ("search", "currencyCode")}       # without the tracking part
            deals.append({"site": word(deal.get("advertiser")), "per_night": word(deal.get("price_per_night"), 20), "whole_stay": word(deal.get("price_per_stay"), 20),
                          "terms": [word(a.get("name"), 40) for a in _list(deal.get("price_attributes"))[:4]], "see": link.split("?")[0] + "?" + urlencode(kept)})
    if not deals or not word(item.get("accommodation_name")):
        return None
    cost = lambda d: int(re.sub(r"\D", "", re.sub(r"[.,]\d\d$", "", d["whole_stay"])) or 10**9)      # noqa: E731
    deals.sort(key=cost)
    return {"name": word(item.get("accommodation_name"), 90), "stars": item.get("hotel_rating") if type(item.get("hotel_rating")) is int else None, "guest_rating": word(item.get("review_rating"), 5),
            "reviews": word(item.get("review_count"), 10), "where": word(item.get("distance"), 80), "has": word(item.get("top_amenities"), 100), **deals[0],
            "other_sites": [f"{d['site']} {d['whole_stay']}" for d in deals[1:]], "cost": cost(deals[0])}


async def _hotels(client, f: dict) -> dict:
    spot = await _locate(client, "hotels", f)
    found = await _tool(client, "hotels", "https://mcp.trivago.com/mcp", "trivago-accommodation-radius-search",
                        {"latitude": spot["latitude"], "longitude": spot["longitude"], "arrival": str(f["arrive"]), "departure": str(f["leave"]), "adults": f["adults"], "rooms": f["rooms"],
                         "currency": f["currency"], **({"children": len(f["ages"]), "children_ages": "-".join(map(str, f["ages"]))} if f["ages"] else {})})
    rooms = [r for x in _list(found.get("accommodations")) if (r := _room(x))]
    if not rooms:
        raise Refused("the service lists no room for these dates")
    cheap = sorted(rooms, key=lambda r: r["cost"])[:8]
    rows = [{k: v for k, v in r.items() if k != "cost"} for r in cheap + [r for r in rooms if r not in cheap][:7]]
    return {"near": spot["name"], "currency": f["currency"], "price_is_for": "the whole party", "rooms": rows,
            "notes": ["The first are the cheapest of what was returned; trivago does not list every place to stay.", "Taxes paid at the hotel may come on top."]}


_WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle",
            57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
            80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}
_DAILY = {"temperature_2m_max": "high_c", "temperature_2m_min": "low_c", "precipitation_sum": "rain_mm", "precipitation_probability_max": "rain_chance_percent",
          "snowfall_sum": "snow_cm", "wind_speed_10m_max": "wind_kmh"}


async def _weather(client, f: dict) -> dict:
    spot = await _locate(client, "weather", f)
    data = await _send(client, "weather", "GET", "https://api.open-meteo.com/v1/forecast?" + urlencode(
        {"latitude": spot["latitude"], "longitude": spot["longitude"], "daily": ",".join(["weather_code", *_DAILY]), "timezone": "auto", "start_date": f["from"], "end_date": f["to"]}))
    daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
    at = lambda name, i: v[i] if isinstance(v := daily.get(name), list) and i < len(v) and type(v[i]) in (int, float) else None      # noqa: E731
    days = [{"date": websearch.line(day, 10), "sky": _WEATHER.get(at("weather_code", i)), **{ours: at(name, i) for name, ours in _DAILY.items()}}
            for i, day in enumerate((daily.get("time") if isinstance(daily.get("time"), list) else [])[:16])]
    if not days:
        raise Refused("the service has no forecast for these days")
    return {"near": spot["name"], "days": days, "cite": "https://open-meteo.com/", "notes": ["A forecast more than about a week ahead is uncertain."]}


async def _rates(client, f: dict) -> dict:
    data = await _send(client, "rates", "GET", "https://api.frankfurter.dev/v1/latest?" + urlencode({"base": f["from"], "symbols": ",".join(f["to"])}))
    rates = {k: v for k, v in (data.get("rates") if isinstance(data.get("rates"), dict) else {}).items() if k in f["to"] and _number(v)}
    if not rates:
        raise Refused("the service has no rate for these currencies")
    return {"date": websearch.line(data.get("date"), 10), f"one_{f['from']}_is": rates, "cite": "https://frankfurter.dev/",
            "notes": ["Reference rates of central banks. A bank or card charges its own rate and fees."]}


_READ = {"flights": (_flights_form, _flights, "fares"), "hotels": (_hotels_form, _hotels, "room prices"), "weather": (_weather_form, _weather, "forecast"),
         "rates": (_rates_form, _rates, "exchange rates")}


def _pages(source: str, found: dict) -> list[tuple[str, str]]:
    company = SOURCES[source]["company"]
    if source == "flights":
        return [(x["book"], f"{', '.join(x['flights'])}, {x['depart'][:10]} ({company})") for name in ("fares", "fares_with_all_bags", "fares_with_fewer_bags") for x in found.get(name, [])]
    if source == "hotels":
        return [(x["see"], f"{x['name']} ({company})") for x in found["rooms"]]
    return [(found["cite"], company)]


_WRAPPED = [ipaddress.ip_network(n) for n in ("::/96", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "fec0::/10")]      # may hold an inner IPv4 address, or are local


def _outside(ip) -> bool:
    return ip.is_global and not ip.is_multicast and not any(ip.version == n.version and ip in n for n in _WRAPPED)


async def public(url) -> bool:
    """Whether an address leads to the public web, not to this computer or its network. The name is looked up once here, so a
    server that changes its answer afterwards is not caught."""
    url = websearch.address(url)
    try:
        parts = urlsplit(url or "")
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.port not in (None, 80, 443):
            return False
        found = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM), 10)
        return bool(found) and all(_outside(ipaddress.ip_address(x[4][0].split("%")[0])) for x in found)
    except (OSError, ValueError, TimeoutError):
        return False


async def fetch(lookup: dict) -> tuple[dict, list[tuple[str, str]]]:
    """(the findings, the pages the reply may link to). Raises Refused with a reason."""
    if not enabled():
        raise Refused("live data is turned off")
    async with _client() as client:
        try:
            found = await asyncio.wait_for(_READ[lookup["source"]][1](client, lookup["form"]), 75)
        except TimeoutError:
            raise Refused("the service took too long") from None
        except Refused:
            raise
        except Exception:            # an answer of another shape than documented, or a broken connection: it must not end the reply
            raise Refused("the service's answer could not be read") from None
    return ({"live_from": SOURCES[lookup["source"]]["company"], "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), **found},
            _pages(lookup["source"], found))
