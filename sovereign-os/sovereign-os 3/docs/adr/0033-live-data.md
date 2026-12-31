# ADR-0033 — Live data and opened pages for research

- Status: **PROPOSED.** Tier 2: Sovereign itself contacts new outside services. It needs an independent review and the
  founder's approval before merge.
- Date: 2026-12-31.
- Decision owner: founder. Requests of 2026-12-31: "build it" (live fares from Kiwi.com), "and extrapolate for tasks not merely related
  to travel but similar web search scenarios, so that we have a better search mechanism".
- Amends: ADR-0025 (Sovereign fetches nothing; `WebSearch` is the only Claude tool) and ADR-0031 decisions 2, 3 and 9.

## Context

Two live tests of a flight question gave no fare for the dates asked, after 56 searches. Search engines hold old copies of pages, so
the same happens for room prices, shop prices, timetables, scores and rates. More searches do not help. Current values come
from a service that has them, or from the page itself.

## Decision

1. **Live lookups.** The lead may ask for up to three lookups a round beside its search tasks. A lookup is a typed form, never a text. Sovereign
   checks every field and sends it to one fixed service:

   | Lookup | Service | What it receives |
   |---|---|---|
   | Flights | Kiwi.com (`mcp.kiwi.com`) | airport or city codes, dates, travellers, bags, cabin, currency |
   | Hotels | trivago (`mcp.trivago.com`), after Open-Meteo's place search | place name; then coordinates, dates, guests with children's ages, rooms, currency |
   | Weather | Open-Meteo (`api.open-meteo.com`, `geocoding-api.open-meteo.com`) | place name; then coordinates and dates |
   | Exchange rates | Frankfurter (`api.frankfurter.dev`) | currency codes |

   Each also sees this computer's internet address. No account, key, question, memory or identity is sent. All are free today; none
   promises to stay so. Adding a service means a new entry in `live.py` and in this table.
2. **Checks on a form.** Codes match a pattern, dates lie within the next year, numbers have limits, and unknown fields are dropped. The one free text is a place name
   of at most 60 characters without digits; it passes `research.Guard`. The other fields do not: a date or city from a private record can leave
   if the lead ignores its instruction to use only what the person wrote in the conversation. It is listed with the reply.
3. **Checks on an answer.** Untrusted. Only named fields are read, cut to length. Text a service adds for a model is dropped (trivago sends
   formatting orders). Links must be https on the service's own domain. No redirect is followed. Size and time are limited.
4. **Opened pages.** On the Claude subscription a searcher also has the runtime's `WebFetch`, for at most ten pages. The runtime asks Sovereign before
   each one, and only an address whose name leads to public internet addresses on the normal ports is allowed. The page is opened **from this
   computer**, so the site sees its internet address. A searcher holds only its task. On OpenAI and ChatGPT the provider's search tool
   already opens pages on its side. The Claude API route still only searches.
5. **What the approval covers.** The profile bound by the token names the services and their hosts. The review names the services and what they get.
6. **Off:** `SOVEREIGN_LIVE_DATA=off` removes lookups. Local-only mode and "Send without web search" exclude them as well.
7. **Answers.** For any best-or-cheapest question the lead ranks by the total for exactly what was described, extras included, says when prices were
   checked, and marks a figure from an unopened page as older.

## What this does not prevent

- A server that answers the address check with a public address and the page request with a private one. The runtime's own description says it upgrades http to https and
  hands redirects to another site back to the model, which would ask again. Neither was tested.
- A service that is wrong, incomplete or paid to rank. Kiwi.com did not list Japan Airlines or ANA nonstops on 2026-12-31. The answer is "cheapest found".
- Prices that change between the lookup and the click.

## Alternatives considered

- **Let the provider's runtime connect to these services as tools.** The searcher would work on Claude only, and free text could reach them.
- **An agent that drives a browser.** Slower, and often blocked by travel sites. A later step for checking the last two options.
- **Google Flights through SerpApi.** Better airline coverage; needs an account and a key, and is free for 250 searches a month.

## Reversibility

Remove `live.py`, its three calls in `research.py` and `providers.py`, and `WebFetch` from `subscription.TOOLS`. No stored format changes.

## Validation

`tests/test_live.py`, `tests/test_research.py`, `tests/test_claude_subscription.py` (the real runtime asks before opening a page). Tried against the real
services on 2026-12-31 with made-up trips: fares, rooms and rates answered. The weather service refused this shared machine for its daily limit,
so its forecast was tested only against its documented format. Kiwi.com's and trivago's links were not opened.
