# ADR-0031 — Parallel research by searchers that never see private context

- Status: **PROPOSED.** Tier 2: it changes what an approval covers and how many model calls one message makes. It needs
  an independent review and the founder's approval before merge. Not yet run with a live provider.
- Date: 2026-12-31.
- Decision owner: founder. Requests of 2026-12-31: parallel agents "for research most definitely", and "the model should
  only really have the information necessary to the search [...] without losing any strength in the research itself".
- Amends: ADR-0004 (one model call per approval), ADR-0010 (stream events), ADR-0016 (what a conversation approval
  covers), ADR-0025 decisions 3 to 5 (which model searches, and how much).

## Context

With ADR-0025 the model that answers also searched. It held memory, files and earlier conversations while it wrote the
queries, and only an instruction kept private details out of them. It also searched alone, one line of enquiry at a time.

## Decision

1. **Two roles that never mix.** The *lead* receives the approved request with all its private context and has no search
   tool. A *searcher* has the search tool and receives a fixed instruction, today's date and its task, and nothing else.
   `resolve_profile` refuses a call that would be both.
2. **The lead decides.** It answers directly (one call, as before), or replies with a `sovereign-research` block: up to six
   tasks of at most 480 characters. Searchers run at the same time, four at once. The lead then receives the same
   request again with the findings after it, and answers or asks for one more round of up to three tasks.
3. **Same destination.** Every call goes to the approved provider and model through the one dispatch in `providers.py`.
   There is no other provider, no fallback and no fetch by Sovereign.
4. **Every task is checked before it leaves** (`research.Guard`). It is held back when it repeats, from memory, files or
   quoted conversations:
   - eight words in a row, or five to seven of which at least three are not everyday words (for scripts without spaces, eight
     characters);
   - an amount of money of three digits or more, also when it is shortened (`€48.2k`, `1.2M EUR`), or another figure of four digits or more. Plain years, and round numbers
     (one or two digits, then zeros) without a currency, are allowed. Common currency signs, codes and names are known;
   - seven digits in a row of a longer number or full numeric date, however they are grouped: telephone, card, account, identity;
   - a house number with its street, for the English, Spanish, French, Italian, Portuguese, German and Dutch street words in
     `research.py` (also written together, as in `Bergstrasse`, and with a sign such as `nº` before the number); or an e-mail address;
   - since 2027-01-02 also: an address after words such as "my house is at" without a street word, a British or Canadian postcode, and a telephone
     number of any grouping after a word such as `tel` or `call`.

   Of the model's own earlier replies it checks the same figures, numbers and street addresses, eight words in a row and e-mail
   addresses. Figures on a line that links to a web page and cites no record are public. Anything the person wrote themselves in this
   conversation is allowed. **Pictures cannot be read**, so when the request holds one, a telling figure that is in neither the
   person's words nor a finding is held back. A held task is never sent to a searcher. The lead is told why, and the person can
   put the task in their own next message with one button, change it and send it.
5. **Everything is shown.** Each task appears while it runs with its state and latest query. All tasks, held ones
   included, and the queries the provider reports are listed with the reply and saved with it, also shown when a reply is stopped.
   **Stopping and saving.** Stop ends the searchers and the lead, and what was listed so far stays on the page. A reply that is
   stopped is not saved. Stop is not a promise about a save that has begun: then the reply is saved, and the page says so.
   When something the reply was written from is forgotten, deleted or restricted to this device while it runs, the server ends it, makes no
   further call and refuses to save it (ADR-0007 §20).
6. **What the approval covers.** The preview shows the lead's first request exactly, and the token binds it with the
   searchers' whole profile, the number of rounds and tasks, the version of this contract and a hash of the lead's and searchers' instructions. A reply still running at midnight goes on. The tasks and the findings
   do not exist yet at that moment, so they cannot be previewed; the review says that search tasks and the same payload with
   the findings may follow. A conversation approval covers this only if the approved review showed it.
7. **Findings are untrusted.** They travel as JSON strings after the message. An address in the reply becomes a link only
   if a search returned it (ADR-0025 decision 6). A hostile page can steer a searcher, which holds nothing private.
8. **Limits:** 15 minutes a searcher, 14,000 characters of findings a task, and at most nine tasks in a reply. Searches, by route:

   | Route | Asked of the searcher | Enforced |
   | --- | --- | --- |
   | Claude API | 12 | 10, by Anthropic |
   | OpenAI API | 12 | 36 tool calls, by OpenAI; opening a page counts as one |
   | Claude plan | 12 | 12, by the local program |
   | ChatGPT plan | 12 | 36 reported queries, by Sovereign, which then ends that searcher |

   Sovereign counts to 36 on every route. It can count only what the provider reports, and after the fact, so a provider could run a
   few more or leave some out of its report. The saved list holds up to 360 lines, which is nine tasks with every counted query. One failed
   searcher is reported to the lead; if no search of the whole reply succeeds, the reply ends with the provider's reason. Stopping the reply stops
   every searcher.

9. **One link no search returned** (addition after the founder's first live test, 2026-12-31). Search engines hold no live fares, so a
   researched reply may link to a Google Flights search. `web.fares` accepts only that exact address with two three-letter codes and
   one or two real dates; every other address stays plain text. The lead writes it and `Guard` does not check it, so those codes and
   dates could repeat private travel plans. Nothing is contacted until the person clicks; Google then receives them. The address format was
   not tested with Google from the build environment.

## What this does not prevent

- **A private detail in other words, a name, a phrase of fewer than five words (such as a diagnosis), a date in words, a number in words, a street written in lower case
  without a street word ("9 station place"), a street name without its number, "M3 8GB" as a postcode on a line that does not speak of
  a place, a figure of one to three digits without a currency, or words copied from a picture.** The guard finds copies, not meaning. The lead is told to leave such
  details out, and that is an instruction, not a control. The remaining path from private context to the web is the text of
  at most nine short tasks, all visible afterwards.
- **A hostile file, or a page in the first round's findings, steering the lead** into such a task. The same guard applies.
- **Disclosure to the provider itself.** It receives the private context with the approved request, as before.

## Consequences

- A question that needs one search now takes three model calls and somewhat longer. Research takes many more: Anthropic
  reports about 15 times the tokens of a chat for its multi-agent system, against about 4 times for a single agent. On a
  subscription this uses the plan's limits faster. On an API key it costs money.
- The lead sees findings, not the pages. Something a searcher leaves out is lost, which is why it may ask once more.
- On the Claude subscription each searcher is a separate Claude Code process on this computer.
- Reported token counts add up the calls that reported them. A failed searcher's use is not in them.
- Copies of ordinary things are held back too, such as the four-digit model number on a private quote. The button exists for that.

## Alternatives considered

- **One model with context and search, plus a query filter.** Not possible with provider-run search: queries never pass
  through Sovereign before they run.
- **Asking the person to approve each task list.** The strongest control, and a stop in the middle of every search. It can be
  added as an option.
- **A second model that judges whether a task is private.** It would need the private context, costs a call, and is not a
  guarantee either.

## Sources

Read on 2026-12-31: Anthropic's article on its multi-agent research system and its web search tool page; OpenAI's web search guide.

## Reversibility

Remove `research.py` and pass `web` instead of `research` to `resolve_profile` in `app.py`. No stored format changes.

## Validation

`tests/test_research.py` (isolation, the guard, rounds, failures, stopping), `tests/test_web_search.py`,
`tests/test_claude_subscription.py` (a searcher in the real bundled runtime) and `tests/browser/test_files_and_web.py`.
