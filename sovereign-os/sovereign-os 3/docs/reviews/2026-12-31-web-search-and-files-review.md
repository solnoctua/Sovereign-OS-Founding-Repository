# Review record: web search and attached files (ADR-0025)

Five read-only reviews by separate Claude Opus agents that did not write the code, on 2026-12-31. They are not a human
or founder review, and this summary was written by the builder. No reviewer contacted a live provider.

| Review | Scope | Verdict | Outcome |
| --- | --- | --- | --- |
| 1 | Python, commit `d6a9337` | Conditional, no P1 | 4 P2 and 6 P3 fixed, except a paused Claude API reply, documented as a limit |
| 2 | Browser interface, commit `d6a9337` | Conditional, no P1 | 3 P2 and 4 P3 fixed, except that draft files stay in the composer across conversations, documented |
| 3 | The fixes, commit `d9444ab` | Not ready: 2 P2, 3 P3 | All 5 fixed afterwards. Those last fixes have tests but no further independent review |
| 4 | Page pictures, reply layout and refusal reasons, commit `f5410ed` | Not ready: 6 P2, 5 P3 | All 11 fixed afterwards, with tests but no further independent review |
| 5 | The model decides when to search, commit `49301e9` | No P1: 4 P2, 8 P3 | All fixed afterwards, with tests for most but no further independent review |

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
- (Review 4) A photo's comment stayed in the picture that is sent.
- (Review 4) A vault opened by the earlier draft of this change no longer opened.
- (Review 4) One slow page made a whole PDF unreadable.
- (Review 4) Filled form fields were missing from PDF pages.
- (Review 4) 16-bit pictures turned white, and only the first page of a scanned TIFF was read, without notice.
- (Review 5) On the Claude subscription, a 31st search used the last turn and the whole reply was lost.
- (Review 5) Retrying a stopped or failed message ignored Web being switched off since.
- (Review 5) The conversation approval did not say that later search queries could include private details.
- (Review 5) The two API routes kept the old output limit, too small for a researched reply.
