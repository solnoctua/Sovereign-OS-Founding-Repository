# Review record: web search and attached files (ADR-0025)

Three read-only reviews by separate Claude Opus agents that did not write the code, on 2026-12-31. They are not a human
or founder review, and this summary was written by the builder. No reviewer contacted a live provider.

| Review | Scope | Verdict | Outcome |
| --- | --- | --- | --- |
| 1 | Python, commit `d6a9337` | Conditional, no P1 | 4 P2 and 6 P3 fixed, except a paused Claude API reply, documented as a limit |
| 2 | Browser interface, commit `d6a9337` | Conditional, no P1 | 3 P2 and 4 P3 fixed, except that draft files stay in the composer across conversations, documented |
| 3 | The fixes, commit `d9444ab` | Not ready: 2 P2, 3 P3 | All 5 fixed afterwards. Those last fixes have tests but no further independent review |

P2 findings, all fixed:

- The Claude subscription route did not hold the 8-search limit when the model asked for many searches at once.
- The model was told a file was complete when scanned pages could not be read.
- A small spreadsheet could make the parser use very large amounts of memory.
- A reply still arriving could bring back a deleted conversation.
- Editing or cancelling a message could swap its files for the draft's.
- Web search looked off during a review while the approval still included it.
- A file citation could open another file after an earlier exchange was removed.
- (Review 3) Blank spreadsheet cells used up the limit, so rows were dropped without notice.
- (Review 3) Retrying an older message could give two files one number and block the conversation.
