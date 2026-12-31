# Third review of PR 36: attack test at `fdcc9d7`, 31 December 2026

Four fresh sessions that did not write the code each attacked one area on their own copy, with synthetic data and stand-in
providers on Linux. They are the same model family as the builders, so this does not replace the review by a different model.
Nothing here passes the [Security Gate](../SECURITY-GATE.md), which stays **NOT PASSED**.

Result: no P0, two P1, thirteen P2 and about twenty P3. Regressions are in `tests/adversarial/test_pr36_audit_round3.py`,
`tests/test_claude_subscription.py` and `tests/browser/`.

## Repaired

| Finding | Severity | Repair |
| --- | --- | --- |
| D1 A formula in a reply could cover the approval review | P1 | A reply draws only inside its own box |
| D2 After a restore or a failed reload, an open conversation ignored a Forget from another tab | P1 | It is read again, also before a message is sent |
| A1 A permanent restriction was lost when the quoted exchange was absent at a restore | P2 | The restriction is written on the turn (ADR-0020, decision 4) |
| A2 A removed picture could be sent again under another picture's name | P2 | Pictures are compared by content |
| A3 A reply finishing during a long Forget was lost, and the application froze | P2 | It waits in the background, up to three minutes |
| P2-1 An exchange deleted while being regenerated came back | P2 | Not saved, and the reply is stopped |
| P2-2 The same finished request reached the provider twice | P2 | Refused before a call |
| C1 A killed or stopped server left a Grok prompt on disk | P2 | Cleaned at stop; after a kill, at the next start (ADR-0030) |
| C2 The Claude plan route could use a stored paid key | P2 | Refused before the start, and again from what the runtime reports (ADR-0017) |
| C3 The search guard missed forms of streets, telephone numbers and amounts | P2 | Recognised (ADR-0031) |
| C4 Later passages of an attached file under a conversation approval | P2 | Behaviour kept and written down (ADR-0016, addendum 3) |
| D3 Provenance, file, usage and rename windows kept forgotten text | P2 | Closed or emptied at once |
| D4 A conversation that opened late replaced the current one | P2 | The last one asked for opens |
| D5 Compare models did not say what it sends | P2 | Shown before the approval |
| D6 Deleting did not reach other tabs | P2 | They are told |
| A4 to A7, C7 to C10, D7 to D10, P3-1, P3-5 | P3 | Repaired; for C10, models that search without saying so in their name remain |

## Review of the repairs

A fifth fresh session reviewed the repairs at `768891f` and found one P2 (regenerating a reply that was never saved lost both
replies) and nine P3. The P2 and the P3 defects are repaired and the missing regressions added. Among them: stopping Sovereign no longer
waits for a page that is reading a reply. That session did not see these last changes.

## Open, all P3

- **A8:** a claim with the id `.` or `..`, possible only from a hand-made backup, cannot be opened or deleted by its address.
- **A9:** the Forget dialog does not say that the files, searches and pictures of a removed exchange go with it.
- **C5:** hidden text in a file is sent without a note (ADR-0025).
- **D11:** a conversation title that repeats a forgotten item stays when nothing else in that conversation does.
- **P3-2:** the list of running replies carries all page pictures, which is slow on a phone.
- **P3-3:** API requests without streaming escape Stop and the limit of eight (ADR-0032).
- **P3-4:** the readiness check can examine a vault other than the one the running server uses.

## Not checked

macOS, Safari, a real iPhone or Tailscale, signed-in providers, live search, the real recall model and real Ollama.
