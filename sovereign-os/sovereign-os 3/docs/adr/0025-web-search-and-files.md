# ADR-0025 — Web search and attached files in a conversation (schema 7)

- Status: **PROPOSED.** Tier 2: a new disclosure path, a provider-contract change, a schema change and a new
  dependency. It needs an independent review and the founder's approval before merge. Not yet run against a live
  provider: that needs the founder's own signed-in accounts.
- Date: 2026-12-31.
- Decision owner: founder. Directives of 2026-12-30 (§3, an exceptional product) and 2026-12-31 ("continue with the
  major builds").
- Amended by: ADR-0031 (separate searchers). Where decisions 3 to 5 and the consequences below say that the answering model searches,
  ADR-0031 replaces that.
- Amends: ADR-0010 (tool events in the stream), ADR-0011 (KaTeX strict mode), ADR-0014 (three tables), ADR-0016 (what a conversation approval covers),
  ADR-0017 decision 2 and ADR-0018 decision 4 (both said "no tools").

## Context

A conversation could not look anything up or read a document, the largest gap against ChatGPT and Claude. The
constraints are ADR-0004 (one egress call, exact preview, a token that binds it), local mode never reaching the
internet, and imported content being data, never instructions.

## Decision

### Web search

1. **The provider runs the search, never Sovereign.** Sovereign names the provider's own search tool in the one approved
   request. It fetches no page and contacts no search service, so no new network code, key or destination is added.
2. **Four routes:** Claude API (`web_search_20250305`), OpenAI API (`web_search`), Claude subscription (the runtime's
   `WebSearch`) and ChatGPT plan (`web_search`). Every other route refuses it: Kimi and OpenRouter would need a tool
   loop or a second destination (OpenRouter's `:online` models are refused for the same reason, wherever the word stands in the name; some OpenRouter models search by
   themselves without saying so in their name, and those are not recognised), and a local model must not reach the internet through a search.
3. **Available by default, and the model decides.** On these routes every request offers the tool, and the model uses it
   when the message needs it, as ChatGPT and Claude do. The founder decided this on 2026-12-31: "it should
   automatically know to go on the web or not based on what i ask in the prompt". The Web button switches it off for a
   conversation, and the review can send one message without it. The switch lives in the tab, like approvals: after a
   reload search is available again and the next message is reviewed again. Whether search is available is part of the
   previewed and token-bound request. A conversation approval (ADR-0016) covers search only if the approved review
   showed it; turning it on later brings the review back. Clients that do not ask for `web` still get none.
4. **How much:** see ADR-0031 for the ceilings. The ChatGPT plan route rejects a limit field, so only time and stream
   limits bound a searcher there. The request carries today's date.
5. **Queries are written by a model that sees only its task** (ADR-0031). The founder first accepted queries written with private memory in view
   ("anything i search up is based on my request so thats fine", 2026-12-31) and then asked for this separation the same
   day. Queries, and pages opened by address, are shown as they run or finish and listed with the reply. On the Claude
   subscription that is the query given to the helper, which can word its own searches differently.
   Turning search off also withdraws it from the conversation approval, and it cannot be switched during a review.
6. **Links:** an address in a reply is a live link only if the provider returned it as a source for that turn. Every
   other address stays inert text, except a live flight search holding only codes and dates (ADR-0031, decision 9). Links open a new tab with no opener and no referrer, and nothing is preloaded.
7. **Claude subscription:** `WebSearch` is the only tool offered and only while search is on. The start-up report must
   list exactly that tool, or the request is refused. With search off the list must still be empty.

### Files

8. **Read on this computer.** PDF, Word, Excel, PowerPoint, text and code become plain text. Each PDF page, and each
   attached picture, also becomes a new JPEG of at most 1,568 pixels a side, because extraction garbles equations and
   loses figures and scans (the founder's first test showed it). The original is never sent and never kept, and a
   photo's metadata, such as its location, is dropped. Office, PDF (`pypdfium2`) and picture (`Pillow`) parsing runs in a separate process with an
   empty environment, so no provider key is in reach, with a 60-second limit and size limits. Pages are drawn in a
   second such process with 30 seconds, so a page too slow to draw costs its picture and never the text.
9. **In the request:** the text travels in its own labelled block (`[F1]`, `[F2]`...), marked as untrusted data. It is
   part of the exact preview and the token. It is not memory, not evidence and not authority.
   Page pictures follow the message, each announced by its label and page, on the four routes that accept them. The
   review shows them; its text form names each by size and SHA-256 instead of printing base64, and the token binds the
   full content. Other routes get the text only, and the review and the model are told so.
10. **Budget:** 200,000 characters of file text per request, 40,000 for Ollama. A larger file sends its opening and the
    passages closest to the message. The review and the model are both told that it is partial, and what extraction
    could not read (scanned pages, for example). A file keeps its number for the life of the conversation.
    At most 20 page pictures (20 MB) go with a request: all of them when they fit, else each file's first page and the
    pages whose text is closest to the message. A PDF keeps pictures of its first 40 pages.
11. **Limits:** 25 MB and 1,000,000 characters per file, 20 files and 5,000,000 characters per request.
12. **Local-only stays local:** in local mode nothing is sent, and there is no fallback to another route.

### Replies and refusals

13. **Layout.** The visual instructions now also ask for a readable answer: main point first, headings and tables where
    they help, every formula in LaTeX. KaTeX's strict mode is off, because it refused valid formulas holding an accent
    or a dash; `trust` stays off (ADR-0011).
14. **Refusals say why.** A provider's machine-readable error code is shown, with OpenAI's documented meaning on the
    ChatGPT plan route. Its free text is never shown or logged.

### Storage

**Versions** (`PRAGMA user_version`): 6 = the ADR-0014 schema; 7 = this schema. Schema 7 adds three tables and changes no
existing one: `conversation_turn_files` (name, kind and extracted text), `conversation_turn_file_pages` (page pictures) and `conversation_turn_web` (queries and
sources). All belong to a turn and are deleted with it by cascade, so Forget and conversation deletion reach them.
Forget also removes a later exchange whose files, tasks, queries or page titles repeat the item (ADR-0015, decision 6): the preview
lists it first, and the person's own copy of the file is not touched.

## Sources

Read on 2026-12-31: Anthropic's web search and server tools pages, its article on its multi-agent research system, and its Agent SDK reference; OpenAI's Responses web search guide, and
OpenAI's ChatGPT plan-usage pages. The Claude runtime's behaviour was observed by running the bundled runtime against a
local stand-in for its API.

## Alternatives considered

- **A separate classifier or keyword rule that decides when to search.** A second model call or a brittle list. The model
  that answers already knows what it lacks.
- **Withholding search whenever private memory is in the request.** Every vault item is at least `private`, so search would
  almost never be available.
- **Sovereign fetches pages or calls a search API.** Gives control over each query, and works on every route. It adds a
  network client reading hostile pages, a second destination and a key. Revisit it with the permission broker.
- **Sending the PDF itself.** The providers would read it well, but hidden text, comments and metadata would leave with
  it, the review could not show exactly what is sent, and a part could not be chosen. Page pictures give the model the
  same view.
- **Letting the model page through a file with a tool.** It would send text the preview never showed.

## Consequences and risks

- **A hostile page or file can try to steer the model** into putting private context into a search. ADR-0031 leaves only the short
  text of the search tasks as a path. OpenAI's hosted search can open live pages. Turning web search off is the full control.
- The Claude runtime adds some environment text of its own to the system prompt; the preview does not show it.
- Files are sent again with every later message of the conversation, which uses tokens each time.
- A Claude API reply that pauses for a very long search ends as incomplete and is not saved.
- Draft files, like the draft message, stay in the composer when the person switches conversation.
- Pictures cost far more tokens than text: up to about 2,500 a page, again with every later message. On a plan this
  uses the shared limit faster.
- PDFium and Pillow's decoders are native code that parses hostile files. They run only in the parser process.
- Hidden text in a file (white text, hidden slides, sheets or columns) is read and sent like the rest, without a note. The exact
  request in the review shows it.
- Direction marks are removed from file names, so a name cannot show another ending than it has.
- Excel dates appear as day numbers. Pictures and charts inside Office files are not read.
- Claude API search is billed separately ($10 per 1,000 searches when read), beyond the token price shown.
- The parser process has no keys and is limited in time and size, but it runs as the same user, with file and network
  access. It is not a sandbox.
- Forget compares the words of a later exchange's files (name and text), searches and page titles as it does its message and
  reply (ADR-0015, decision 6). It cannot read a word that is only in a page picture.
- A file from an earlier message is sent again only while its exchange is still saved in that conversation, also when that
  exchange no longer fits the history. Otherwise the request is refused, like changed history (ADR-0007 §20).
- Extracted text is stored unencrypted in the vault, like the conversation. A copy at the provider cannot be recalled.

## Migration and reversibility

The migration from 6 to 7 is additive and runs in one transaction. Software at schema 6 refuses a schema 7 vault, so
going back means restoring a copy made before the upgrade. To remove the feature: drop the three tables, `web.py`,
`attachments.py`, `pypdfium2` and `Pillow`; conversations and memory are unaffected. Backups hold files as text and web lines from
format 5 on, without page pictures (ADR-0020, decision 10).

## Validation

- `tests/test_attachments.py`: extraction, limits, hostile files, partial selection and the isolated parser.
- `tests/test_web_search.py`: request shape per route, refusal elsewhere, approval binding, trails, storage and Forget.
- `tests/test_claude_subscription.py`: the real bundled runtime offers only `WebSearch`, and its search call receives
  the query and not the compiled context.
- `tests/browser/test_files_and_web.py`: both features in the interface, on desktop and phone sizes.
- Still open: one real search on each route the founder uses, and a repeat of the Security Gate checks.
