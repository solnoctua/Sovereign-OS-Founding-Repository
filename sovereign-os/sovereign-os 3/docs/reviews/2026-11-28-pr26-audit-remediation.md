# PR #26 Codex audits: builder remediation record (round 1: 2026-11-28; rounds 2 and 3: 2026-11-29)

**Status:** builder-authored evidence. This is **not** an independent review, not a findings artifact and not the audit.

- **Source of the findings.** The builder did not have the audit's report, JSON findings or reproduction artifacts. It worked from the founder's directive of 2026-11-28, which summarizes the three findings and approves hardening items S1–S4.
- **Who owns what.** The finding IDs below are Codex's. The descriptions are the builder's reading of the founder's summary. Codex's report and findings artifact should be committed unchanged by their author or by the founder, following the convention in [the PR #10 record](2026-10-22-pr10-audit-remediation.md).
- **No finding is closed by this record.** Closing one needs Codex's review of the new head.
- **Layout.** The sections up to *Remaining limitations* record round 1, Codex's audit of `488431b`. [Round 2](#round-2-codex-delta-audit-of-cce666f-2026-11-29) records Codex's delta audit of `cce666f`. [Round 3](#round-3-codex-audit-of-d0f0b5b-2026-11-29) records Codex's audit of `d0f0b5b`. A later round supersedes an earlier one where they differ, and superseded statements are marked.

**Environment:**

- Audited head: `488431b0f3ae1a960e91c53e0fa5a6b9ad26fb51`, confirmed as the PR head before any change. Base: `main` at `ab93036`.
- Python 3.13.18, SQLite 3.53.1, FastAPI 0.165.0, pydantic 2.14.4, uvicorn 0.54.0, Playwright for Python 1.63.0, Chromium 158.0.8127.36.
- Synthetic vaults only.

## Root causes

- **F-1.** The audited UI redacted only the replies whose own compiled context *used* a forgotten item. A later reply that repeated a redacted reply survived. So did the person's messages and previews in the dependent chain, and the survivors could be sent again as history, including to another provider.

  Asynchronous completions were accepted when they arrived without checking that their turn was still valid. A reply arriving after a Forget was shown and joined later history. The same happened to a reply for a deleted conversation, which was written into the detached conversation object.
- **F-2.** The browser clipped long earlier messages with `String.slice`, which counts UTF-16 code units. A cut in the middle of an emoji left an unpaired surrogate.

  pydantic refused that string (`string_unicode`). FastAPI's default 422 handler echoes the submitted value (`input`), and encoding that echo failed. The result was an HTTP 500 whose traceback contained the text.

  The same 500 followed when a model reply itself contained an unpaired surrogate. In that case it came after the disclosure.
- **F-3.** The review showed only the server's `omitted_messages`. Earlier messages that the browser dropped to stay within `max_request_messages` were never counted.

## Reproduction on `488431b`

Method: the remediated test files were run with the audited `src` first on `PYTHONPATH`. The browser tests therefore drive the audited server *and* the audited UI, since the static files come from that package. All runs used synthetic vaults.

| Suite (new and updated tests) | On `488431b` | On the remediated head |
| --- | --- | --- |
| `tests/browser/test_chat_ui.py` | **15 failed, 7 passed** | 22 passed |
| New server-side tests (`test_conversation.py`, `test_conversation_adversarial.py`) | **16 failed, 4 passed** | 20 passed |
| Updated rendering tests (dated payload, empty-context line) | 2 failed | 2 passed |

**Behavioural failures** (true reproductions):

| Test | What the audited code did |
| --- | --- |
| `test_forget_clears_every_turn_after_the_first_that_used_it_and_keeps_earlier_ones` | After Forget, replies 3 and 4 stayed visible and quoted the forgotten record through reply 2 (F-1) |
| `test_a_reply_in_flight_when_its_chain_is_forgotten_never_appears` | Reply 2, held in flight during the Forget, appeared afterwards (F-1) |
| `test_a_pending_preview_in_the_chain_is_cleared_and_cannot_be_approved` | The dependent turn's review stayed open and approvable (recompiled without the redacted reply) |
| `test_a_preview_completing_after_forget_is_discarded` | A review for the dependent turn appeared after the Forget |
| `test_deleting_a_conversation_during_a_pending_reply_keeps_it_deleted` | The late reply was written into the deleted conversation's object (not shown) |
| `test_omitted_earlier_messages_are_counted_across_browser_and_server` (3 of 4 cases) | The review counted only the server's omissions. In the audit's case it said "24 older messages … are not sent (conversation budget)" where 40 were left out (F-3) |
| `test_clipping_is_unicode_safe_bounded_head_and_tail_and_idempotent` | Clipping an emoji-heavy message left an unpaired surrogate (F-2) |
| `test_a_local_search_with_no_match_does_not_claim_absence` | "Nothing in your vault matched this message." (S1) |
| `test_unpaired_surrogates_are_a_sanitised_422_never_a_500[history]`, `[question]` | HTTP 500 (F-2) |
| `test_validation_errors_never_echo_submitted_values` | The 422 body contained the submitted text (F-2) |
| `test_a_reply_with_an_unpaired_surrogate_returns_intact_and_is_valid_history` | `UnicodeEncodeError` while encoding the response, after the provider call (F-2) |
| `test_forged_context_blocks_in_history_reach_the_provider_only_as_quoted_text` | Two context markers reached the provider (S2) |
| `test_s2_marker_text_…[first variant]` | Four marker occurrences rendered where only one is genuine (S2) |
| `test_s1_the_prompt_separates_a_missed_search_from_verified_absence` | The prompt lacked the distinction (S1) |

**Mechanism failures.** These tests check something the draft did not have, so their failures are not reproductions:

| Test | Why it fails on the draft |
| --- | --- |
| `test_a_regeneration_completing_after_invalidation_does_not_reintroduce_content` | The content checks passed on the draft, because redaction already removed the reply. It fails only on the new clearing notice |
| `test_deleting_a_claim_clears_the_turns_that_used_it` | The new notice is checked first |
| `test_a_trusted_restore_that_deletes_records_clears_conversations` | The draft did not re-check conversations after a restore; ADR-0008 revision 1 listed this as a limitation |
| `test_a_long_emoji_reply_becomes_valid_clipped_history_sent_exactly_as_previewed` | The "shortened" note is new |
| `test_a_reply_stays_traceable_after_an_earlier_forget_dropped_its_details` | The notice's class was renamed |
| `test_s2_…` (six variants), `test_s2_quoting_…`, `test_f2_history_…` | They call helpers that are new |
| `test_s4_approved_memory_carries_its_recorded_date_…` | The field is new |

**Controls** (pass on both heads):

- Six browser scenarios: local and cloud turns, carryover, out-of-order completions across conversations, omission with nothing left out, conversation lists and storage, and phone width.
- `test_only_the_newest_preparation_of_a_turn_is_kept`. The draft already discarded an older preparation of the same turn. The remediation keeps that through the new fence, and this test now pins it.
- `test_unpaired_surrogates_…[source_ids]`, `test_undecodable_bytes_…`, `test_valid_unusual_unicode_at_the_exact_limit_…` and `test_s4_no_date_is_invented_…`.

## What changed

The full policy text is ADR-0008 revision 2, §2, §3 and §6.1–§6.4.

- **F-1, conservative suffix invalidation** (`static/app.js`). Turns are cleared in every conversation, from the earliest turn whose compiled context included the item, onwards. That covers the person's messages, replies, stored context, previews, pending approvals and requests in flight. It happens on:
  - a Forget through this tab (with the claims Forget removes);
  - a claim deletion;
  - a trusted restore whose backup carries tombstones or that forgets claims. A restore clears every conversation, because the tab cannot tell which turns used the deleted records. *(Superseded in round 2: any successful restore clears every conversation, before the refresh.)*

  Earlier turns stay. One notice takes the cleared turns' place. It gives the count and the reason, says that later text cannot be traced, and says that provider copies are outside Sovereign's control. Turns keep kind-qualified keys (`record:<id>`, `claim:<id>`) for the items they used and listed. A turn that only listed a forgotten item loses its stored preview, and every pending review is compiled again. *(Superseded in round 2: the item is removed from what the turn keeps, and the turn keeps its other details.)*
- **F-1, fences** (`static/app.js`):
  - Every local search, preview and model request a turn starts carries the turn's sequence number (`begin`).
  - A completion is accepted only while three things hold (`current`): the conversation exists, it holds the turn, and the number is unchanged.
  - Clearing, cancelling, editing, deleting and any newer preparation move the number on (`retire`).
  - A completion whose context used an item forgotten meanwhile clears its suffix on arrival. A preview that lists one is compiled again.
- **F-2, client** (`static/app.js`). Clipping is head-and-tail with a visible marker. Lengths are counted in code points. Cuts fall on grapheme-cluster boundaries (`Intl.Segmenter`), and any unpaired surrogate is first replaced with U+FFFD. The result is bounded and idempotent. The review says how many earlier messages were shortened.
- **F-2, server** (`app.py`, `context.py`):
  - Every text field (question, earlier messages, pinned ids) must be valid Unicode.
  - A custom `RequestValidationError` handler returns only `type`, `loc` and `msg`, never `input` or `ctx`.
  - Codec errors map to a fixed 422.
  - A model reply has unpaired surrogates replaced before the response is encoded.
- **F-3** (`static/app.js`). The review reports:
  - the messages sent;
  - the total left out, split into the browser's share ("counted here, not verified by Sovereign") and the server's.

  No request or token field was added; local accounting is enough.
- **S1** (`context.py`, `static/app.js`):
  - The conversation system message says the context comes from a bounded keyword search limited to what may be shared, and that a missing item is never evidence of absence.
  - The empty-context line says the same.
  - The local "no match" reply no longer claims the vault holds nothing relevant.
- **S2** (`context.py`). Text in earlier turns and in the current message that imitates the context marker is rewritten to `Sovereign context (quoted text)`. Case, spacing, punctuation and underscores between the two words are ignored. The system message says that only the block opening the latest message is genuine. The rewritten text is what the preview shows and the token binds.
- **S3.** See F-2, client.
- **S4** (`context.py`, `static/app.js`). In conversation turns only, approved memory carries `recorded`, the claim's ISO creation date. Evidence already carried `captured`.
  - No date is invented.
  - There is no date weighting.
  - The single-question payload is unchanged; the golden digests are identical.
  - Claim *approval* dates need a compiler contract change and are recorded as follow-up work.
- **Conversation policy version.** The label stays `sovereign.conversation.v0` and is reconciled explicitly in ADR-0008 §2. It has never been merged or released, nothing was persisted under it, and the token binds the rendered messages. A token minted by `488431b` therefore cannot approve a revision 2 plan.

## Mutation check (browser remediation)

Each mutant was injected into `static/app.js` alone, and `tests/browser/test_chat_ui.py` was run with `-x`.

| Mutant | Result | First failing test |
| --- | --- | --- |
| Only the first affected turn is cleared, not the suffix | caught | `test_forget_clears_every_turn_after_the_first_that_used_it_and_keeps_earlier_ones` |
| In-flight reply: membership check only (no sequence, no live-conversation check) | caught | `test_deleting_a_conversation_during_a_pending_reply_keeps_it_deleted` |
| Preview: membership check only | caught | `test_only_the_newest_preparation_of_a_turn_is_kept` |
| Preview: no sequence check (live conversation and membership kept) | caught | `test_only_the_newest_preparation_of_a_turn_is_kept` |
| Fence without the live-conversation check | **missed: equivalent** | none. Deleting a conversation also retires each of its turns, so the sequence check still drops the late reply. The two guards are layered on purpose |
| Deleting a conversation retires nothing, and the fence has no live-conversation check | caught | `test_deleting_a_conversation_during_a_pending_reply_keeps_it_deleted` |
| Item keys not kind-qualified (a record and a claim share an id) | caught | `test_forget_clears_every_turn_after_the_first_that_used_it_and_keeps_earlier_ones` |
| Browser-side omissions not counted | caught | `test_omitted_earlier_messages_are_counted_across_browser_and_server[40-40-40-16-24]` |
| Clipping by UTF-16 code units | caught | `test_clipping_is_unicode_safe_bounded_head_and_tail_and_idempotent` |
| A trusted restore with deletions does not clear | caught | `test_a_trusted_restore_that_deletes_records_clears_conversations` |

**Result: 9 of 10 caught; the 10th is equivalent.**

An earlier run had 8 mutants and caught 5. The new tests close the three it missed:

- the deletion test now checks the deleted conversation object (`window.__deleted`);
- `test_only_the_newest_preparation_of_a_turn_is_kept` overlaps two preparations of the same turn.

This record does not repeat the server-side mutation check of revision 1 (25 of 25 caught).

## Verification at the new head

| Command | Result |
| --- | --- |
| `pytest -q` (browser tests included) | **904 passed** (audited head: 868) |
| `pytest -q tests/adversarial` | **678 passed** (audited head: 670) |
| `pytest -q tests/browser` | **22 passed**, run locally in Chromium |
| `pytest -q` with Playwright unavailable (as in CI) | 882 passed, 1 module skipped with its reason |
| `python -m evaluation.retrieval --check` | exit 0: Benchmark 0003 artifacts unchanged |
| v0 golden digests (tokens, messages, `describe()`, receipts for local, kimi and openai) | identical to the baseline computed on `ab93036` |
| `python -m compileall -q src tests evaluation` | ok |
| `node --check src/sovereign/static/app.js` | ok |
| `scripts/check_repository_hygiene.py` | no forbidden paths |
| `git diff --check` | clean |

The browser tests ran locally only: 22 scenarios in Chromium 158 with Playwright 1.63. CI skips them, because Playwright is not installed there, so a CI pass is not evidence that they ran.

## Proposed browser CI job (not applied)

`.github/` is founder-owned (CODEOWNERS), and Playwright would be a new CI dependency, which needs founder approval. This is a proposal only.

The proposal is a separate workflow file. It is advisory, not a required check, so it never blocks unrelated work. It runs only when the UI or the conversation boundary changes. It has no `if:` conditions, so when it runs it executes. The import check makes it fail rather than skip if Playwright is missing.

```yaml
# .github/workflows/sovereign-browser.yml (proposed)
name: Sovereign browser UI (advisory)
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
    paths:
      - "sovereign-os/sovereign-os 3/src/sovereign/static/**"
      - "sovereign-os/sovereign-os 3/src/sovereign/app.py"
      - "sovereign-os/sovereign-os 3/src/sovereign/context.py"
      - "sovereign-os/sovereign-os 3/tests/browser/**"
  workflow_dispatch:
permissions:
  contents: read
jobs:
  browser-ui:
    name: browser-ui
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: "sovereign-os/sovereign-os 3"
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: "sovereign-os/sovereign-os 3/pyproject.toml"
      - name: Install Sovereign, Playwright and Chromium
        run: |
          python -m pip install --upgrade pip
          python -m pip install -e '.[dev]' 'playwright==1.63.0'
          python -m playwright install --with-deps chromium
      - name: Run the browser tests (fail, never skip, if Playwright is missing)
        run: |
          python -c "import playwright.sync_api, uvicorn"
          pytest -q -p no:cacheprovider tests/browser
```

A path-filtered workflow does not run at all on other changes. That is why it suits an advisory check but cannot be a required one: GitHub would wait for a required check that never starts. If the founder later makes it required, drop `paths:`.

## Choices for the founder

The founder resolved these on 2026-11-29: used stays the trigger, any restore clears every conversation, and the cross-tab limitation is accepted for the non-sensitive prototype. See round 2.

These are consequential, and the directive did not settle them:

1. **Trigger: used, not listed.** A turn whose context only *listed* a forgotten item (excluded, so its text was not sent) keeps its message and reply. It loses only its stored preview. The alternative is to clear from the earliest turn that listed the item, which is more conservative and clears more.
2. **A trusted restore clears every conversation** when its backup carries tombstones or forgets claims. The tab cannot map the backup's deletions to turns.
3. **Forget made elsewhere is not detected.** A Forget from another tab, the API directly or an earlier session does not reach this tab's conversations (ADR-0008 §6.4). Server-held conversations (T3, PR A2) are the remedy. Until then, the tab could re-check its turns' item keys against the vault's tombstones whenever it refreshes. That would be a small follow-up if the founder wants it before A2.
4. **Claim approval dates (S4)** are deferred to a compiler contract change.

## Remaining limitations

- Sovereign does not identify semantic dependencies in arbitrary language. Turns kept before the first affected one, or kept because they only listed the item, may contain related text. So may text the person typed.
- Copies outside the tab are outside Sovereign's control: provider copies, *Copy*, screenshots, and browser memory before garbage collection.
- S2 is visible neutralization of one pattern, not a security boundary. A model can still be misled by text that avoids the pattern.
- The browser's omission count is local accounting. It is not bound or verified.
- The browser tests do not run in CI.
- The Security Gate is NOT PASSED: synthetic or deliberately non-sensitive data only.


## Round 2: Codex delta audit of `cce666f` (2026-11-29)

**Source.** This round works from [Codex's reviewer-owned audit comment](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/26#issuecomment-7250158762), which has five reproductions, and from the founder's directive of 2026-11-29. Codex's full report, findings JSON and scripts were delivered to the founder and are not available to the builder. The builder wrote its own regression tests from the comment's reproductions. Codex's dispositions stand until Codex reviews the new head:

- F-2, F-3, S1 and S3: fixed.
- F-1, S2 and S4: partly fixed.
- F-4 to F-8: open.

**Environment.** The reviewed head is `cce666f14af14bae5807347ba3a89fc334a44117`, confirmed as the PR head and local `HEAD` before any change. The toolchain is the same as in round 1.

### Shared invariants

The five findings break five properties. The fixes enforce the properties, not only the examples:

1. **Mutation boundary.** A vault change the server confirmed invalidates client-held state synchronously, before any other fallible work. An unknown outcome counts as a change. (F-4)
2. **Derived state.** Clearing or forgetting reaches everything the tab derives from the content: context, preview, local result and title. (F-5, F-6)
3. **Asynchronous boundary.** An accepted completion is checked against the current forgotten set, not only against the fence. (F-5)
4. **Model-payload boundary.** Budgets measure the final text that is sent, after every transformation, and that text is what the preview shows and the token binds. (F-7)
5. **Metadata boundary.** Only a complete, valid stored timestamp is shown or sent as a date. (F-8)

### Root causes and fixes

| Finding | Root cause | Fix |
| --- | --- | --- |
| **F-4** (P1) | The restore handler awaited the library refresh *before* deciding to clear conversations. It cleared only when the backup carried tombstones, and a failed refresh threw past both the clearing and the review invalidation | `loadFile` clears every conversation synchronously as soon as `/api/restore` succeeds, then invalidates reviews, and only then refreshes. A failed refresh is reported ("could not be refreshed") and brings nothing back. Any successful trusted restore clears every conversation (founder decision), and the backup is not inspected. `vaultChange` gives restore, Forget and claim deletion one rule for unknown outcomes (below) |
| **F-5** (P2) | `purgeForgotten` set a listed-only turn's `context` to `null`, and `localView` then dereferenced it. `finish` checked only *used* keys, so a late local or cloud completion re-cached, and for local turns displayed, a listed item forgotten meanwhile | One helper, `scrub(turn)`, removes forgotten items from a turn's `context` and `plan` and records how many it removed, while keeping the `used` and `listed` keys. It runs in `purgeForgotten` for every kept turn and in `finish` for every completion. `localView` tolerates a missing context, and the local and reply views say how many items were removed. A listed-only turn keeps its reply and its citations |
| **F-6** (P2) | The title was stored once, from the first message, and clearing never touched it | `chatTitle(chat)` derives the title from the first message still present. Otherwise it is "Conversation cleared" or "New conversation". Nothing stores a title, so the header, the list (name, tooltip, delete label) and search follow the turns, and no late completion can restore an old title |
| **F-7** (P2) | `select_history` and `sent_chars` measured raw text, and `render_conversation` quoted markers afterwards: 16 code points became 31 | `select_history` quotes first and selects complete, contiguous exchanges by their quoted size. `sent_chars` is the quoted size. `build_bundle` checks the rendered history against the budget once more before the token exists. If even the latest exchange does not fit once quoted, the request is a 422 that names no content (`LATEST_TOO_LONG`, founder preference). `quote_markers` is idempotent, leaving the quoted form as it is. The raw history stays bound |
| **F-8** (P3) | The `recorded` date used `_ISO_DATE.match`: a prefix test, and `\d` also matches other digit forms. There was no calendar check | In conversation turns, `stored_date` requires the full stored timestamp format in ASCII digits and a valid `datetime.fromisoformat` parse. This applies to both `recorded` and `captured`; anything else gives no date. The UI's `storedDate` applies the same rule and otherwise says "date not available". The single-question rule is unchanged (golden digests identical). *(Superseded in round 3: `fromisoformat` normalised malformed offsets, and `Date.UTC` remapped early years. Both checks now validate every field explicitly.)* |

**Unknown outcomes (proposed under F-4).** This is the smallest fail-closed rule, with no transaction protocol:

- **Refusal.** A 4xx answer to a restore, Forget or claim deletion is a refusal. The vault is unchanged, because ADR-0006 D-B refuses invalid operations rather than partly applying them, so nothing is cleared.
- **Unknown.** Any other failure is an unknown outcome: no answer, a dropped connection or a 5xx. The tab acts as if the change happened before it reports the error:
  - a restore clears every conversation;
  - a Forget purges every record and claim in the plan its preview showed;
  - a claim deletion purges that claim.
- **Cost.** Purged items count as forgotten in that tab until it is reloaded, even if the change did not happen.
- *(Round 3, F-9: a preview that still lists such an item now ends in a stable, content-free error. It no longer recompiles without end.)*

### Changed contracts

These are the changes since `cce666f`, all in ADR-0008 revision 3:

- **Trusted restore.** It clears every conversation in the tab whenever it succeeds. It used to clear only when the backup carried deletions.
- **Unknown outcomes.** A restore, Forget or claim deletion whose outcome is unknown is treated as completed (new).
- **Listed-only deletions.** The turn keeps its context minus the forgotten items, with a count of what was removed. Its displayed details used to be dropped whole.
- **History budget.** It is measured after marker quoting. "The latest exchange always fits" no longer holds once quoting expands it: such a request is refused with a 422.
- **Quoting.** It is idempotent: text already in the quoted form is no longer quoted again.
- **Dates.** In conversation turns, dates require a valid stored timestamp. The UI says "date not available" otherwise.
- **Titles.** A title is derived from the conversation and never stored.
- **Policy version.** The label stays `sovereign.conversation.v0` (unmerged; ADR-0008 §2). The ADR's earlier claim that an old token can *never* approve a new plan was too broad. A cloud token approves a later plan only when the plan's messages, items and history are identical, and a local plan sends nothing.

### Reproduction on `cce666f`

The method is the same as in round 1. The remediated test files ran with `cce666f`'s `src` first on `PYTHONPATH`, so the browser tests drove `cce666f`'s server and UI.

| Run (`test_conversation.py`, `test_conversation_adversarial.py`, `tests/browser/test_chat_ui.py`) | Result |
| --- | --- |
| On `cce666f` | **43 failed, 126 passed** |
| On the new head | **169 passed** |

All 43 failures are new or updated tests:

| Finding | Failures on `cce666f` | Behaviour reproduced |
| --- | --- | --- |
| F-4 | 6 browser tests | Forgotten replies survive a 503 on the refresh and reach the next approved OpenAI payload. Conversations are not cleared while the refresh is held. Any restore without deletions keeps an in-flight reply, an in-flight local search and an open review. An aborted restore keeps everything |
| F-5 | 4 browser tests | `localView` throws on a null context, so a claim deletion cannot complete its refresh. A late local result redisplays the deleted claim. A late cloud reply re-caches the forgotten sensitive record. A listed-only Forget drops the reply's citations |
| F-6 | 2 browser tests | The cleared first message stays in the header, the list and search, including after a late reply |
| F-7 | 10 unit, 2 adversarial and 1 browser tests | 62,000 code points sent under a 32,000 limit. `sent_chars` reports the raw size. Repeated quoting grows the text. No refusal for an oversized latest exchange. No final check |
| F-8 | 13 unit, 3 adversarial and 1 browser tests | Impossible, full-width, Arabic-Indic, trailing-text and partial timestamps become dates, also after a real trusted restore |
| Updated round-1 test | 1 browser test | A listed-only Forget now keeps the reply's used details and says how many items were removed |

Controls that pass on both heads:

- the repeated-restores test (each backup there carries the earlier tombstone);
- the raw-versus-quoted token test;
- valid dates, including a valid date through trusted restore;
- every round-1 test.

### Mutation check

Each mutant was injected alone. The browser mutants ran against `tests/browser/test_chat_ui.py` with `-x`. The server mutants ran against `tests/test_conversation.py` and `tests/adversarial/test_conversation_adversarial.py`.

| Mutant | Result | First failing test |
| --- | --- | --- |
| Restore clears only after a successful refresh (old order) | caught | `test_f4_a_restore_clears_conversations_even_when_the_refresh_fails` |
| Restore clears only when the backup carries deletions (old rule) | caught | `test_f4_any_restore_drops_a_reply_still_in_flight` |
| An unknown outcome is not failed closed | caught | `test_f4_an_unknown_restore_outcome_fails_closed_and_a_refusal_keeps_conversations` |
| A 4xx refusal treated as an unknown outcome | caught | same |
| `scrub` does nothing | caught | `test_a_reply_stays_traceable_after_an_earlier_forget_removed_an_item_it_only_listed` |
| `scrub` cleans the context but not the preview | caught (after a test fix) | `test_f5_a_late_cloud_reply_cannot_recache_a_forgotten_excluded_record`. The first run missed it: the test checked only after the reply arrived. It now also checks while the request is in flight, when the forgotten item was still held in that turn's approved preview |
| A completion is not scrubbed | caught | `test_f5_a_late_local_result_cannot_bring_back_a_deleted_claim` |
| `purgeForgotten` does not scrub kept turns | caught | `test_a_reply_stays_traceable_…` |
| `scrub` drops the used keys (tracking lost) | caught | `test_a_reply_stays_traceable_…` |
| `localView` without its missing-context guard | **missed: equivalent** | A local turn now always keeps a (scrubbed) context, so the guard is defensive only |
| A stored title that survives clearing | caught | `test_f6_clearing_the_first_message_clears_the_title_everywhere` |
| UI dates by prefix | caught | `test_f8_the_ui_shows_a_date_only_for_a_valid_stored_timestamp` |
| Budget measured on raw text (old rule) | caught | `test_f7_sent_chars_is_the_size_of_the_history_actually_sent[several pairs…]` |
| An oversized latest exchange gives an empty history instead of a 422 | caught | `test_f7_the_history_budget_applies_to_the_quoted_text_actually_sent` |
| No final rendered-size check | caught | `test_f7_bundle_refuses_rendered_history_over_the_budget_even_if_selection_were_wrong` |
| Quoting not idempotent (old rule) | caught | `test_s2_marker_text_…` |
| Stored dates accept any Unicode digit (`\d`) | **missed: equivalent** *(superseded in round 3: without `fromisoformat`, `[0-9]` is the only guard, and this mutant is re-run there)* | `datetime.fromisoformat` also rejects non-ASCII digits, so the full-width and Arabic-Indic cases still give no date. The two checks are layered |
| Stored dates skip the calendar check | caught | `test_f8_an_invalid_stored_timestamp_…[2026-02-30T00:00:00Z]` |
| Conversation capture dates keep the prefix rule | caught | same |

**Result: 17 of 19 caught; the other 2 are equivalent.**

### Verification at the new head

| Command | Result |
| --- | --- |
| `pytest -q` (browser tests included) | **957 passed** (`cce666f`: 904) |
| `pytest -q tests/adversarial` | **685 passed** (`cce666f`: 678) |
| `pytest -q tests/browser` | **37 passed**, run locally in Chromium 158 (`cce666f`: 22) |
| `pytest -q` with Playwright unavailable (as in CI) | 920 passed, 1 module skipped with its reason |
| `python -m evaluation.retrieval --check` | exit 0: Benchmark 0003 artifacts unchanged |
| v0 golden digests (tokens, messages, `describe()`, receipts for local, kimi and openai) | identical to the baseline computed on `ab93036` |
| `python -m compileall -q src tests evaluation` | ok |
| `node --check src/sovereign/static/app.js` | ok |
| `scripts/check_repository_hygiene.py` | no forbidden paths |
| `git diff --check` | clean |

**What CI runs:**

- `full-test-suite` runs everything except the browser module, which it skips: the 920 tests above.
- `memory-adversarial` runs the 685 adversarial tests, including the 7 new ones for F-7 and F-8.
- **None of the 37 browser scenarios runs in CI.** That includes every F-4, F-5 and F-6 regression and the UI parts of F-7 and F-8. They ran locally only.
- The advisory browser workflow proposed in round 1 is still not applied.

### Remaining limitations (round 2)

- **Unknown outcomes are conservative.** After an unknown outcome, a tab may clear conversations, and treat items as forgotten, for a change that did not happen. A reload resets it.
- **Forgets made elsewhere are still not detected.** Another tab, the API directly or an earlier session can forget an item without this tab knowing (ADR-0008 §6.4). The founder accepted this for the non-sensitive prototype only.
- **The single-question path keeps its prefix date rule.** ADR-0004's `captured` date still accepts a date-shaped prefix. Changing it would change ADR-0004's output, so it belongs to a separate storage or policy decision.
- **The UI's other date displays are unchanged.** The library and claims panels still print stored timestamps as they are. The strict rule covers the conversation views this PR added.
- **The current message is not budgeted after quoting.** Quoting can make the current message (2,000 code points as input) up to about 3,900 long. It is shown in the preview and bound. The history budget does not cover it, and no other outbound limit applies to it.
- **Earlier limits still apply.** Browser tests run locally only. There are no live provider calls. Only Chromium was tested. The Security Gate is NOT PASSED.

## Round 3: Codex audit of `d0f0b5b` (2026-11-29)

**Source.** This round works from [Codex's reviewer-owned round-3 comment](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/26#issuecomment-7250765509). Codex's report, findings JSON and evidence archive were delivered to the founder and are not available to the builder. Codex's dispositions stand until Codex reviews the new head:

- F-4, F-5, F-6 and F-7: fixed.
- F-8: partly fixed.
- F-9: open.

**Environment.** The reviewed head is `d0f0b5b3dad1658ce8b59ef982c8276c723e45ca`, confirmed as the PR head and local `HEAD` before any change. The toolchain is the same as in round 1.

### Root causes and fixes

| Finding | Root cause | Fix |
| --- | --- | --- |
| **F-9** (P2) | An unknown-outcome deletion records the item as forgotten while the server may still hold it. `prepare()` recompiled whenever a plan listed a forgotten item, so it looped without end: 427 to 496 compiles in three seconds in the builder's tests. The turn never settled and the composer stayed blocked | A plan that lists an item the tab treats as forgotten now ends the turn in a stable, content-free error (`STILL_HELD`). The plan, request and item keys are discarded. Nothing is approvable, the turn is never recompiled on its own, and *Try again* and *Remove* are offered. The tab does not drop its record of the deletion: repeating the deletion, or reloading, resolves it. The round-1 "compile once more" retry was removed because it is unreachable for a confirmed Forget. Every compile pending at that moment is re-prepared by the purge, and its older result is dropped by the fence, so a plan that still lists the item can only come from a server that still holds it |
| **F-8** (P3), residue | `stored_date` trusted `datetime.fromisoformat`, which normalises offset minutes and hours (`+00:60`, `-12:99`). The UI's `storedDate` used `Date.UTC`, which maps years 0–99 to 1900–1999, so it refused valid years 0001–0099. The round-2 UI test wrongly listed 0050 as invalid | Both now check every field explicitly, with no parser normalisation: ASCII digits, year 0001–9999, a real day under the Gregorian leap-year rule, hour at most 23, minutes and seconds at most 59, and offset hours at most 23 and minutes at most 59. The server's calendar check is `datetime.date(y, m, d)`. A browser test checks that the UI and the compiler give the same verdict and date for all 38 cases. The 0050 expectation is corrected. The single-question rule is unchanged |

### Changed contracts

These are the changes since `d0f0b5b`, all in ADR-0008 revision 4:

- A preview that still lists an item this tab treats as forgotten is not offered. It ends in a stable error, where it used to recompile.
- A stored timestamp with a malformed offset gives no date, and valid years 0001–0099 are dated in the UI as on the server.
- ADR-0008 §6.4 now says that an unknown *restore* outcome affects every turn, while an unknown Forget or claim deletion clears the dependent suffix.

The uncertain-outcome rule itself is unchanged. It is listed in the founder decision register as part of revision 4 for ratification, not as an approved decision.

### Reproduction on `d0f0b5b`

The remediated test files ran with `d0f0b5b`'s `src` first on `PYTHONPATH`.

| Run (the three conversation test files) | Result |
| --- | --- |
| On `d0f0b5b` | **9 failed, 182 passed** |
| On the new head | **191 passed** |

The 9 failures are exactly the new round-3 tests:

- **F-9:** three browser tests (an aborted and a 503 claim deletion, and an unknown Forget of a used record). Each counted 427 to 496 compile requests within three seconds.
- **F-8:** five server tests and one browser test, covering the `+00:60` and `-12:99` offsets (also through a real trusted restore and an approved provider payload) and the UI–compiler agreement.

### Mutation check

| Mutant | Result | First failing test |
| --- | --- | --- |
| A still-listed item recompiles (round-2 rule) | caught | `test_f9_…[abort]` |
| The end state keeps the content-bearing plan | caught | `test_f9_…[abort]` |
| A still-listed item stays approvable | caught | `test_f9_…[abort]` |
| UI dates accept any offset | caught | `test_f8_the_ui_shows_a_date_only_for_a_valid_stored_timestamp` |
| UI dates accept year 0000 | caught | `test_f8_the_ui_and_the_compiler_agree_on_every_stored_timestamp` |
| UI leap year every fourth year | caught | same |
| UI dates by `Date.UTC` (round-2 rule) | caught | same |
| Server offsets unchecked (round-2 behaviour) | caught | `test_f8_an_invalid_stored_timestamp_…[…+25:00]` |
| Server times unchecked | caught | `test_f8_…[…T24:00:00+00:00]` |
| Server calendar unchecked | caught | `test_f8_…[2026-02-30T00:00:00Z]` |
| Server dates accept any Unicode digit (`\d`; equivalent in round 2) | caught | `test_f8_…[full-width]`. Without `fromisoformat`, `[0-9]` is the only guard, because Python's `int()` accepts other digit forms |

**Result: 11 of 11 caught.**

### Verification at the new head

| Command | Result |
| --- | --- |
| `pytest -q` (browser tests included) | **979 passed** (`d0f0b5b`: 957) |
| `pytest -q tests/adversarial` | **689 passed** (`d0f0b5b`: 685) |
| `pytest -q tests/browser` | **41 passed**, run locally in Chromium 158 (`d0f0b5b`: 37) |
| `pytest -q` with Playwright unavailable (as in CI) | 938 passed, 1 module skipped with its reason |
| `python -m evaluation.retrieval --check` | exit 0: Benchmark 0003 artifacts unchanged |
| v0 golden digests | identical to the baseline computed on `ab93036` |
| `compileall`, `node --check`, repository hygiene, `git diff --check` | ok / clean |

**What CI runs:**

- `full-test-suite`: the 938 tests above.
- `memory-adversarial`: the 689 adversarial tests.
- **None of the 41 browser scenarios runs in CI.** That includes the three F-9 tests and the UI–compiler date agreement test.

### Remaining limitations (round 3)

- **Recovering an unknown outcome is manual.** A conversation whose message matches an item still held after an unknown-outcome deletion cannot be sent until that deletion is repeated or the page is reloaded. That is the intended fail-closed cost.
- **Local searches clear on arrival.** A local search whose result uses such an item is cleared when it arrives, with the generic Forget notice.
- **Earlier limits still apply:**
  - Forgets made outside the tab are not detected;
  - the single-question date rule and the Memory panels' date displays are unchanged;
  - the current message is not budgeted after quoting;
  - browser tests run locally only;
  - there are no live providers, and only Chromium was tested;
  - the Security Gate is NOT PASSED.
- **Browser CI.** Codex recommends executed browser evidence for future conversation UI changes, through a separate, always-starting required check in its own workflow PR. The round-1 proposal needs these changes first:
  - pin the OS image, actions and dependencies;
  - widen the path filters to include `store.py`, `claims.py`, `providers.py`, dependency files, shared fixtures and the workflow itself.

  It does not block these runtime fixes.
