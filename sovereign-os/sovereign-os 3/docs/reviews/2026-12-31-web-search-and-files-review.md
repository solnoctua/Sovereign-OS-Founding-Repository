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
| 6 | Parallel research by searchers without private context, commit `0c4619a` | Isolation, approval and stopping sound. Not ready: 3 P1, 9 P2, about 10 P3 | P1 and P2 fixed, except that short phrases are documented as a limit. Most P3 fixed |
| 7 | Those fixes, commit `6ef1d20` | Not ready: 2 P1, 6 P2, 5 P3 | All fixed afterwards, with tests but no further independent review |
| 8 | The merge with PR 41, backup format 5, live fare links, commits `87eedb8` and `2a6e916` | No P1: 2 P2, 7 P3. Nothing of either side lost in the merge, except a title kept after an edit | All fixed afterwards, with tests for most but no further independent review |
| 9 | Live lookups and opened pages (ADR-0033), before commit | 1 P1 (the review text left out part of what a lookup sends), 6 P2, 7 P3 | All fixed afterwards with tests; the fixes had no further independent review |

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
- (Review 6, P1) A telephone, card or account number written with other spacing passed the check on search tasks.
- (Review 6, P1) Figures in the model's own earlier replies were not checked.
- (Review 6, P1) Figures read from a picture were not checked, and nothing said so.
- (Review 6) A pasted message marker could switch the check off for a single question through the API.
- (Review 6) A failed second round threw away a good first one, and a reply running at midnight failed.
- (Review 6) Ordinary phrases and round numbers held useful searches back.
- (Review 7, P1) Two amounts side by side, as in a bank statement, were read as one number, so neither was checked.
- (Review 7, P1) One very long run of characters in a file could stall the app for minutes.
- (Review 7) Dates in words, measures and version numbers were held back as private numbers or streets.
- (Review 8) An encrypted backup's note said conversations were missing when they were there.
- (Review 8) After a reload, pages a reply did not cite looked like its sources.

Known remainder of review 6: text the model writes after a research block is dropped without telling it, and a block in another
format is shown as written.
