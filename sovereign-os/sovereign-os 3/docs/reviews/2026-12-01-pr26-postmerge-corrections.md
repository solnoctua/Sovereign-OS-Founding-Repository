# PR #26 post-merge corrections: builder record (2026-12-01)

**Status:** builder-authored evidence. This is **not** an independent review, not a findings artifact and not the audit.

- **Who owns what.** The two concerns come from an [automated Codex review](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/26#issuecomment-7323242920) of `a939e2e`, posted after PR #26 merged. They are labelled PM-1 and PM-2 here for reference only. The reviewer owns their wording and disposition.
- **No concern is closed by this record.** Closing one needs Codex's delta audit of this branch's final head.
- **Sources.** The work follows the founder's post-merge directive of 2026-12-01.

**Baseline.** `main` at merge commit `f8457a468d820cac9d158b1accf584f85772213e`: PR #26 merged on 2026-12-01, after the final independent delta audit of `a939e2e` returned PASS (as reported by the founder). This branch is `fix/conversation-postmerge-safety`, cut from that commit. It does not rewrite or revert PR #26. The environment and toolchain are unchanged from the PR #26 record: Python 3.13.18, Chromium 158, Playwright for Python 1.63.0, synthetic vaults only.

## Builder disposition of each concern

| Concern | Reproduced on `f8457a4`? | Builder disposition |
| --- | --- | --- |
| **PM-1** (P1): a successful mutation whose response body cannot be read | **Yes, for Forget.** A Forget really commits, but its 200 response body is empty, truncated or not JSON. `api()` returned `null`, so `vaultChange` saw a success and never ran its unknown-outcome callback. The handler then failed on `r.record_ids` before `purgeForgotten`. The replies that used the record stayed in the tab, and a later approved OpenAI turn could carry them as history. **Restore:** conversations were already cleared, because clearing runs before the body is read, but the handler then threw a script error and reported nothing. **Claim deletion:** already safe, because it purges without reading the body; it was reported as a success, though. **Previews:** an unreadable preview became a `TypeError` message | **Confirmed P1 for Forget; robustness defect for restore and previews. Fixed** |
| **PM-2** (P1): a regeneration retry removes an exchange that downstream replies may repeat | **Yes.** The sequence:<br>1. An exchange uses the approved claim.<br>2. Regenerating it with OpenAI fails, leaving the original exchange.<br>3. A new exchange repeats the original reply.<br>4. The claim is contested.<br>5. The old regeneration's *Try again* succeeds and removes the original exchange, with its record that it used the claim.<br>6. Deleting the claim only scrubs it from the regenerated turn's considered items.<br>The downstream reply, which still contains "Reply 1 from kimi…", stays visible and eligible for history | **Confirmed. Fixed** |

## Fixes

- **PM-1** (`static/app.js`, `api`):
  - A non-2xx response keeps its existing handling. The server's `detail` is shown, so 4xx refusal semantics are unchanged.
  - A 2xx response whose body cannot be read is now an error, never an empty result. Its message is "The server's response (HTTP 200) could not be read", with no response content, and its status is the 2xx status.
  - Because the status is not a 4xx, `vaultChange` treats the mutation as an unknown outcome:
    - a Forget purges every item in its preview's plan;
    - a claim deletion purges that claim;
    - a restore clears every conversation.
  - Every API response carries a JSON body, so no caller relied on the old `null`.
- **PM-2** (`static/app.js`, `send`). This is a restriction, not a dependency-graph change. A failed regeneration can be retried only while it is the conversation's last exchange. Sending a new message abandons every failed regeneration in that conversation: it is retired and removed, and the exchange it would have replaced stays.
  - **Why this closes it.** A regeneration in progress already blocks the composer. So the only way for later exchanges to follow an unfinished regeneration was a failed one, and that is the state now removed. No retry can therefore remove an exchange that later replies may repeat. The exchange keeps its record of what it used, and a later Forget or claim deletion clears everything after it, as ADR-0008 §6.2 requires.
  - **Alternatives considered:**
    - **Copying the replaced exchange's keys into the regeneration.** This would clear the regeneration, or keep it wrongly, in cases where its own context never used the item.
    - **Clearing the suffix on retry.** This loses the person's later exchanges for an action they may not expect to be destructive.

## Reproduction on `f8457a4`

`tests/browser/test_chat_ui.py` was run with `main`'s source first on `PYTHONPATH`, so the merged UI and server were exercised.

| Run (`test_conversation.py`, `test_conversation_adversarial.py`, `tests/browser/test_chat_ui.py`) | Result |
| --- | --- |
| On `f8457a4` | **7 failed, 192 passed**, plus 1 teardown error from the restore test's page script error |
| On this branch | **199 passed** |

All 7 failures are new tests:

| Test | What `f8457a4` did |
| --- | --- |
| `test_pm1_a_committed_forget_whose_response_cannot_be_read_still_clears_its_chain[empty]`, `[truncated]`, `[not json]` | **Behavioural.** The record was forgotten on the server, yet "Reply 1" and "Reply 2", which repeat it, stayed in the tab, ready to be sent as history to the next provider |
| `test_pm1_a_committed_restore_whose_response_cannot_be_read_clears_without_a_script_error` | Conversations were cleared, then `Cannot read properties of null (reading 'records_skipped')` was thrown, and the outcome was never reported |
| `test_pm1_a_committed_claim_deletion_whose_response_cannot_be_read_clears_its_chain` | Cleared correctly. It fails only because the deletion was reported as a success rather than an unknown outcome |
| `test_pm1_an_unreadable_preview_is_a_sanitised_error_and_sends_nothing` | The turn failed with an internal `TypeError` message rather than the sanitized one. Nothing was sent |
| `test_pm2_a_failed_regeneration_cannot_be_retried_after_the_conversation_moved_on` | **Behavioural.** After the retry and the claim deletion, the downstream reply, which still contains "Reply 1 from kimi…", stayed visible |

Controls that pass on both heads:

- every earlier F-1 to F-9 test;
- `test_pm2_a_failed_regeneration_can_still_be_retried_or_removed_while_it_is_the_last_exchange`.

## Mutation check

Each mutant was injected alone into `static/app.js`, and `tests/browser/test_chat_ui.py` was run with `-x`.

| Mutant | Result | First failing test |
| --- | --- | --- |
| An unreadable success body becomes an empty result (`f8457a4` rule) | caught | `test_pm1_a_committed_forget_…[empty]` |
| An unreadable success body is reported as a 4xx refusal | caught | `test_pm1_a_committed_forget_…[empty]` |
| Sending keeps a failed regeneration (`f8457a4` rule) | caught | `test_pm2_a_failed_regeneration_cannot_be_retried_after_the_conversation_moved_on` |

**Result: 3 of 3 caught.**

## Verification at this branch's head

| Command | Result |
| --- | --- |
| `pytest -q` (browser tests included) | **987 passed** (`f8457a4`: 979) |
| `pytest -q tests/adversarial` | **689 passed** (unchanged) |
| `pytest -q tests/browser` | **49 passed**, run locally in Chromium 158 (`f8457a4`: 41) |
| `pytest -q` with Playwright unavailable (as in CI) | 938 passed, 1 module skipped with its reason |
| `python -m evaluation.retrieval --check` | exit 0: Benchmark 0003 artifacts unchanged |
| v0 golden digests (ADR-0004 single question) | identical to the baseline computed on `ab93036` |
| `compileall`, `node --check`, repository hygiene, `git diff --check` | ok / clean |

**What CI runs.** CI runs the full suite without the browser module, plus the adversarial suite. **None of the browser scenarios runs in CI**, so all the PM-1 and PM-2 regressions are local-only evidence until a browser CI check exists. That check is a separate PR, as Codex recommended in round 3.

## Effects on ADR-0008 and governance

- **ADR-0008 revision 5 (PROPOSED)** adds two things to §6.2:
  - an unreadable success response is an unknown outcome;
  - the regeneration rule.

  Nothing else in the contract changes. The exact preview, the approval token, the conversation policy, rendering and selection are untouched. ADR-0004's single question stays byte-identical, and Benchmark 0003 is unchanged.
- **Governance status, flagged for the founder.** ADR-0008 revision 4 reached `main` with status **PROPOSED**, and `docs/FOUNDER-DECISIONS.md` records no ratification. The merge is not a ratification, and this branch does not infer one. The minimal reconciliation is one founder-authorized change, by the founder or at their explicit instruction, that does all of the following:
  1. records the ratification, with its date and the exact text ratified (revision 4 as merged, or revision 5 if this PR merges first), under *Approved* in `docs/FOUNDER-DECISIONS.md`;
  2. changes ADR-0008's status line from PROPOSED to ACCEPTED;
  3. updates the ROADMAP §H row.

  Until then, the conversation contract is implemented on `main` but unratified.

## Remaining limitations

- **Unknown-outcome costs (accepted).** An unreadable response to a mutation that did *not* commit still clears conversations conservatively and marks items as forgotten until reload. A message that matches such an item then ends in the F-9 error state.
- **Abandoned regenerations cannot be recovered.** A failed regeneration is lost once a new message is sent; the person can regenerate again from the last exchange.
- **Earlier limits still apply:**
  - Forgets made outside the tab are not detected;
  - browser tests run locally only;
  - there are no live providers, and only Chromium was tested;
  - the Security Gate is NOT PASSED: synthetic or deliberately non-sensitive data only.
