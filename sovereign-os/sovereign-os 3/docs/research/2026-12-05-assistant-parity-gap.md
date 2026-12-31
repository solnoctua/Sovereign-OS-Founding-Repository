# Assistant parity gap: VELA (Sovereign) against ChatGPT and Claude, December 2026

**Status:** research record. It proposes nothing and approves nothing. It does not change any ADR, roadmap order,
Security Gate threshold or founder decision. Slice names (A2, D1, D2/SB-3, D5, PR C, PR E, SB-2b, K3, Thresholds 3–5,
local-inference track) are the ones used in `ROADMAP.md` §H and `docs/SECURITY-GATE.md`.

**Date:** 2026-12-05. **Branch read:** `vela/readiness-prep`, which carries the VELA commits through `5ce3d6d`.

**Founder goal being measured:** "as good as ChatGPT and Claude are as of now", while keeping exact cloud-disclosure
previews, governed memory, Forget, no browser storage and the Security Gate.

## 0. Method and honesty notes

- **Sovereign today** means code on this branch, cited by file and ADR. Much of the newest work is on the unmerged,
  unaudited local VELA branch: saved conversations (ADR-0014, schema 6, PROPOSED), identity v2 (ADR-0013 revision),
  the 16,000-character message limit (ADR-0004 Amendment A1) and the Builder view. Nothing below is on `main` unless
  it says so. ADR-0010, 0011, 0012, 0013 and 0014 are all **PROPOSED**. The Security Gate is **NOT PASSED**, so every
  "exists" below means "exists for synthetic or deliberately non-sensitive use".
- **ChatGPT and Claude** come from pages read on 2026-12-05: the ChatGPT release notes [OAI-RN], the Claude changelog
  [CL-CHG], the Claude memory and chat-search help article [CL-MEM] and four Claude announcement posts [CL-WEB],
  [CL-RES], [CL-FILES], [CL-CHROME]. Release-note pages were long and only partly readable in one pass. Where a
  feature is stated from secondary sources, or from prior knowledge without a page read this session, the table says
  **"not verified this session"** or **"secondary source"**.
- Plan tiers matter: many features are paid-only, beta or region-limited. The table lists capability, not plan.
- Gap size: **none** (comparable), **S** (small UI work), **M** (a contract plus implementation), **L** (a new
  subsystem or a Security Gate threshold), **XL** (a different product surface, e.g. native mobile).

## 1. Feature table

Labels in the last column: a slice from ROADMAP §H, a Security Gate threshold, or **unplanned**.

| Capability | ChatGPT (Dec 2026) | Claude.ai (Dec 2026) | Sovereign / VELA today (evidence) | Gap | What governance requires | Roadmap mapping |
| --- | --- | --- | --- | --- | --- | --- |
| **Chat with frontier models** | GPT-6 in Chat since 2026-10-07; GPT-6 Astra, Sol, Luna [OAI-RN] | Opus/Sonnet/Haiku family (not enumerated this session) | OpenAI, Anthropic, Kimi, OpenRouter and local Ollama adapters with discovery (`providers.py`, `registry.py`, ADR-0010, ADR-0012). Kimi stays single-turn: continuation is refused (`providers.py:195`) | none for breadth; Kimi multi-turn S–M | Every cloud request is an exact, token-bound disclosure (ADR-0004, ADR-0008) | PR B (implemented, unmerged) |
| **Long answers** | No small fixed cap visible to users | No small fixed cap visible to users | **Capped at 2,048 output tokens and 16,000 characters** (`providers.py:21-22`). Long code, long reports and full documents are cut | **L for daily use** | A changed cap changes provider profiles and wire bodies, so it is a provider-contract change | ADR-0010 (PROPOSED); unplanned as a change |
| **Streaming, Stop, Markdown, math, code highlighting** | Yes | Yes | Yes: bounded streaming, Stop/Esc, Markdown, KaTeX and highlight.js (ADR-0010, ADR-0011, `render.js`) | none | Raw HTML disabled; images inert; CSP forbids image and object sources (ADR-0011) | Implemented, unmerged |
| **Generative / interactive UI in replies** | "Intelligent UI" combining text, visuals and interactive elements, 2026-10-07 [OAI-RN]. Canvas was **removed** from GPT-5.5 on 2026-05-28 in favour of interactive code blocks [OAI-RN] | Artifacts; desktop install of an artifact (beta, 2026-11-24) [CL-CHG]; in-place artifact editing (secondary source) | Native `sovereign-ui.v1` visuals: charts, tables, metrics, functions, diagrams, regression, with local controls (ADR-0012, `visuals.js`, `GENERATIVE-UI.md`). No persistent or shareable artifacts | S–M (no persistence, no in-place edit) | Model output never executes or fetches; component state is transient; persistence needs its own artifact lifecycle contract (`FOUNDER-DECISIONS.md`, Proposed) | ADR-0012 (PROPOSED); artifact persistence unplanned |
| **Code execution / data analysis** | Advanced data analysis (Go plan since 2025-10-30 [OAI-RN]); interactive code blocks with previews (2026-02-19) [OAI-RN] | Create and edit Excel, Word, PowerPoint and PDF files in a sandbox, GA for paid plans since 2025-10-21 [CL-FILES] | Prototype only: user-clicked Run of JavaScript in an opaque-origin sandboxed worker, 750 ms deadline, no network, no files (`artifact-host.js`, `GENERATIVE-UI.md` "Executable prototype"). No Python, no file outputs | L | No automatic execution; no network/file permissions; any wider sandbox is a new security boundary | Unplanned |
| **File / PDF upload into the chat** | Up to 20 files per message (2026-02-13); File Library (2026-03-23); long pastes become attachments; audio upload (2026-10-06) [OAI-RN] | File upload incl. PDF (long-standing; not re-verified this session); upload inspection hooks (beta, 2026-12-04) [CL-CHG] | **Not in chat.** One `.txt`/`.md` file ≤48 KB becomes a *Memory draft* (`loadTextAttachment` in `app.js`; ADR-0011). It reaches a model only by saving it as a record and pinning it into a separately approved request. ADR-0011 states PDF, OCR and large papers need "a bounded parser/excerpt contract and canonical schema decision" | **L** | Parser is a new dependency (dependency review); excerpts must enter the exact preview; Forget must reach any derived text | ADR-0011 follow-up; multi-record documents need a schema ADR (ADR-0005 §3); unplanned |
| **Image input (vision)** | Yes; editing messages with image attachments (2026-02-27) [OAI-RN] | Yes (long-standing; not re-verified this session) | **None.** No image path in `providers.py`; CSP forbids image sources (ADR-0011) | M–L | Images are content: the preview must show exactly what leaves; CSP change; provider wire-body change | Unplanned |
| **Image generation** | ChatGPT Images 2.5 (2026-09-08), 2.6 (2026-11-04) [OAI-RN] | Not a native Claude.ai feature (not verified this session) | None | M | Generated images are model output, not memory; CSP | Unplanned |
| **Voice** | GPT-Live voice (2026-07-08), Voice integrated in chat; CarPlay (2026-04-02); legacy voice modes retire 2026-12-11 [OAI-RN] | Voice; Claude on Apple Watch (2026-12-01) [CL-CHG] | None. (macOS system dictation into the composer works today but is outside VELA) | L | Audio is raw personal data (ROADMAP A.4 "raw audio retention"); browser speech APIs may send audio to a vendor, so local transcription is the governed route | Capture lane (dictation) and local-inference track; unplanned for spoken replies |
| **Web search with citations** | Yes; search responses in Voice improved (2026-01-26) [OAI-RN] | Web search GA on all plans since 2025-05-27 [CL-WEB] | **None.** "No external tool calling enabled" (`SECURITY-GATE.md`); the provider adapters disable tools (ADR-0010 line 5) | **L** | A search query is a disclosure (it may carry vault context); results are untrusted content; no cloud query rewriting outside an exact plan (AGENTS.md) | Unplanned; needs its own ADR (read-only tool, no K3 side effects) |
| **Deep research** | Deep research with editable plans and trusted-source focus (2026-02-10) [OAI-RN] | Research (2025-04-15) [CL-RES]; Claude Science in beta (2026-12-02) [CL-CHG] | None | XL | Multi-step, budgeted, tool-using runs; cost and disclosure budget per run | Unplanned (after web search) |
| **Memory: what it knows about you** | Automatic memory updates (2026-06-04); memory sources showing what shaped a reply (2026-05-05); "Delete and turn off memory" (2026-06-12) [OAI-RN] | Automatic topic memory; Topics view to read, edit, delete; background merge with a History section; per-project memory [CL-MEM] | **Governed, human-written memory.** Source records with correction, Forget preview and Forget; MemoryClaims that are authoritative only when `approved`, `supported` and evidence `committed` (ADR-0003, ADR-0006, `claims.py`); provenance navigation (SB-2a, `provenance.py`). **Nothing is learned automatically**; a saved conversation is "never memory" (ADR-0014) | Different by design; M for *assisted* capture | Model output may only become a `proposed` claim with `origin = model`; no autonomous promotion (AGENTS.md; ADR-0005) | PR E (governed contribution workflow, ADR-0014); D4/SB-6 |
| **Which memory shaped this answer** | Memory sources (2026-05-05) [OAI-RN] | Chat search appears as tool calls [CL-MEM] | **Exact pre-send preview** of every record, claim and earlier message, bound by a context token; per-turn used and listed items (ADR-0004, ADR-0008) | **Sovereign ahead** | Already the core contract | Implemented (ADR-0004 on `main`) |
| **Reference past chats** | Retrieval from past chats as sources (2026-01-15) [OAI-RN] | Chat search across non-project chats or within a project [CL-MEM] | **None for the model.** Saved conversations are not a retrieval source (ADR-0014) | L | Discovery never admits context by itself; use-once pins with fresh approval (founder N1) | D1 (discovery), D5 (use-once pins) |
| **Saved history, archive, delete** | Yes; locked chats with PIN (2026-10-20) [OAI-RN] | Yes | Saved conversations, Archive, permanent delete, per-exchange Remove (ADR-0014, schema 6, **unmerged, unaudited**) | none (once merged); lock M | Forget removes dependent turns (suffix rule); backups never contain conversations (ADR-0014) | A2 direction, implemented as ADR-0014 candidate |
| **Search your chats (UI)** | Search across chats, projects and files (2026-07-14) [OAI-RN] | Yes (not re-verified this session) | Sidebar filter over loaded chats' titles, messages and replies, client-side (`drawChatList` in `app.js`) | S | No new index of personal text; Forget must reach any index | None needed now; D1 for archive-scale discovery |
| **Edit, regenerate, branch** | Edit and regenerate; "branch conversations" from any message (2025-09-04) [OAI-RN] | Edit and retry (long-standing; branch navigation not verified this session) | **Regenerate** replaces a reply; **Edit** only on the **last** turn (`editLast`, `app.js:322,437`); no editing of earlier turns, no branches, no version history | M | A branch is new conversation state: ADR-0014 schema; each branch's history is a new exact disclosure | Unplanned (would extend ADR-0014) |
| **Projects / workspaces** | Projects with files, sources and project-only memory; shared projects (2025-10-23) [OAI-RN] | Projects with their own memory [CL-MEM]; new Projects beta for Team/Enterprise (2026-11-30) [CL-CHG] | **None.** "Projects, concepts, decisions and multi-record documents do not exist in the canonical schema" (AGENTS.md) | **L** | Schema ADR; membership grants neither authority nor disclosure (ROADMAP §H D2) | D2 / SB-3 |
| **Custom instructions / personalization** | Yes (Settings → Personalization) [OAI-RN] | Yes (not re-verified this session) | None user-editable. Fixed, hashed `identity.py` v2; six study starters | S–M | A system-message change changes the exact disclosure token; must be shown in the preview (ADR-0013) | Unplanned (ADR-0013 extension) |
| **Temporary / incognito chat** | Temporary chats (2026-05-05, 2026-08-27) [OAI-RN] | Incognito [CL-MEM] | Not as a mode. Local evidence mode never calls a provider (`SECURITY-GATE.md`); saved conversations always store completed turns | S–M | Conversation retention changes need the founder (memory: "ask before retention changes") | Unplanned |
| **Multi-model choice and comparison** | Model picker within OpenAI | Model picker within Anthropic | **Five providers incl. local Ollama**, favourites, pins, price-aware recommendation, and a side-by-side comparison needing two separate approvals (ADR-0012, `model-selector.js`) | **Sovereign ahead** | Each provider switch is a new disclosure review; cross-provider carryover warning (ADR-0008) | Implemented, unmerged |
| **Connectors (Drive, Gmail, Notion, MCP …)** | Plugin Directory (2026-07-09), multi-account plugins (2026-09-17), send email from chat (2026-06-08) [OAI-RN] | Connectors/MCP; MCP elicitation GA (2026-11-24); auto-connect GA (2026-12-01) [CL-CHG] | None | XL | Read-only connectors are ingestion (capture lane, sensitivity); writes are side effects (K3) | Threshold 5 / K3 for actions; capture lane for ingestion; D3 benchmark for channels |
| **Agents, browser and computer use** | ChatGPT Work agent (2026-07-09); Lockdown Mode (2026-06-04) [OAI-RN] | Claude in Chrome GA [CL-CHROME]; Cowork desktop file agent (secondary source) | None in the product. Builder is a separate, read-only ledger view (`builder_view.py`) | XL | K3 broker, grants, receipts, idempotency, injection tests | Threshold 5 / K3 |
| **Scheduled tasks / proactive** | Scheduled tasks replace Pulse (2026-06-17) [OAI-RN] | Monthly recap / Reflect (secondary source and [CL-CHG] 2026-11-24) | None | L | Level 5 always-on is deferred (ADR-0005 §10); no crons | SB-9 / deferred |
| **Mobile and desktop apps** | iOS, Android, macOS/Windows desktop; new mobile experience (2026-11-19) [OAI-RN] | iOS, Android, desktop, Apple Watch [CL-CHG] | **Desktop browser on the same Mac only** (loopback `127.0.0.1:8765`, no authentication) (`SECURITY-GATE.md`); responsive below 860px but unreachable from a phone | XL | Bearer token on every `/api` route, device binding, encrypted vault; "no remote exposure permitted" | Threshold 3 (token) and Threshold 4 (device identity); capture lane |
| **Share a chat by link** | One-click share (2026-06-18); memory sources hidden in shared chats [OAI-RN] | Yes (not re-verified this session) | None. Explicit transcript **download** (`exportConversation`, `sovereign.transcript.v0`) with a warning that Forget cannot reach downloaded copies | L | A hosted link is a disclosure outside the device; Forget cannot reach it | Unplanned; blocked by loopback-only posture |
| **Export your data** | Data export (not re-verified this session) | Data export (not re-verified this session) | Canonical backup export and trusted restore (format 3); transcript download; **backups never contain conversations** (ADR-0014) | S–M | Every backup must be coherent and restorable (AGENTS.md) | A2 follow-up; SB-2b for the Obsidian view |
| **Collaboration / group chats** | Group chats pilot (2025-11-13); shared projects [OAI-RN] | Team projects [CL-CHG] | None (single owner by design) | n/a | Third-party content is out of scope before the Security Gate | Not a goal |
| **Account security** | Locked chats with PIN or device auth (2026-10-20) [OAI-RN] | Enterprise controls [CL-CHG] | None: no app login, no at-rest encryption (`SECURITY-GATE.md`) | L | Thresholds 3–4 | Thresholds 3–4 |

## 2. Top ten gaps by daily-use value

Labels (several can apply; a Tier 2 item is never labelled (a) alone):

- **(a)** buildable now without touching `store.py`, `context.py`, `claims.py` or `app.py`;
  *Correction 2026-12-05:* `static/app.js`, `index.html` and `style.css` are also changed by the VELA branch and by
  its uncommitted in-flight edits, so any (a) item that edits those files must wait for that work to land, like
  `app.py`. Only (a) items confined to `providers.py` or new files are independent today;
- **(b)** needs those files, so it waits until the VELA branch lands;
- **(c)** needs a Tier 2 contract or ADR, or a founder decision;
- **(d)** blocked by the Security Gate.

| # | Gap | Why it matters daily | Labels | Notes |
| --- | --- | --- | --- | --- |
| 1 | **Output cap (2,048 tokens / 16,000 characters)** | Long answers, code files and reports are cut. Users of ChatGPT and Claude never meet this | **(a)+(c)** | Only `providers.py` changes (no other `src/` file references `MAX_OUTPUT_TOKENS`/`MAX_OUTPUT_CHARS`; checked by grep), but it alters provider profiles and wire bodies under ADR-0010. Raise per profile with a bounded maximum and an honest "cut at N" notice. The stored reply bound is already 400,000 (`store.py:339`) |
| 2 | **Per-message approval friction** | Every cloud message needs a click on an exact preview. Neither competitor asks | **(c)** | Not a bug; it is the governance price. The governed option is a *narrow* standing approval, for example "approve automatically when the plan adds no vault item and the provider, model and settings are unchanged", still showing the preview inline. That is a disclosure-policy change (ADR-0004/0008, Tier 2, founder). Never (a) |
| 3 | **PDF and document attachments in chat** | The most common thing people hand an assistant | **(b)+(c)** | Needs a bounded parser (dependency review), an excerpt contract that puts exact text into the preview, and Forget reach. Multi-record documents need a schema ADR (ADR-0011; ADR-0005 §3) |
| 4 | **Web search with citations** | Current-events and fact checks; table stakes since 2025 | **(c)** | New ADR: a read-only tool whose query and returned snippets are shown or bounded in the plan; results untrusted; no vault text in queries without an exact plan. Provider-hosted search tools (Anthropic, OpenAI) change the wire body, so they are a disclosure change too. Not K3 (no side effects) |
| 5 | **Edit any earlier message, and branch** | Fixing a prompt mid-conversation is constant | **(a)** for edit-and-truncate; **(b)+(c)** for branches | Editing an earlier turn can reuse the existing per-turn DELETE (`app.py:487`) and `editLast` pattern in `app.js` only (remove later turns after confirmation, then resend through the normal preview). Truncating several turns is a series of non-atomic per-turn DELETEs, so a failure partway leaves the tab and the vault out of step; an atomic "truncate from turn N" endpoint would be (b). Keeping both versions as branches is new conversation state: an ADR-0014 schema extension |
| 6 | **Projects (grouping chats, sources and instructions)** | How heavy users organize work | **(b)+(c)** | D2 / SB-3 schema ADR. A UI-only "folder" of conversations would still be new persisted state (ADR-0014 schema), so not (a) |
| 7 | **Image input** | Screenshots, photos of documents and whiteboards | **(b)+(c)** | Provider wire-body change, preview of exactly which image leaves, CSP change for local display (ADR-0011), Forget and retention of image bytes |
| 8 | **Assisted memory capture** ("remember this", suggested facts) | Competitors learn automatically; VELA only learns what the person types into Memory | **(b)+(c)** | Governed route exists in principle: model suggestions become `proposed` claims with `origin = model`, never authoritative without human approval (AGENTS.md; ADR-0005). This is PR E's contribution workflow. A first-class "Save reply to Memory" button is also PR E: it would turn model output into a source record, which counts as the person's own evidence (ADR-0014: replies "become memory only through a governed contribution workflow (PR E), never by being saved"). Manual copy-and-paste into Memory is already possible |
| 9 | **Reference past conversations** | "What did we decide last week?" | **(b)+(c)** | D1 discovery, then D5 use-once pins with fresh approval (founder N1). Discovery must never admit context by itself |
| 10 | **Phone access (and voice)** | Most assistant use is on phones | **(d)** (+(c)) | Loopback-only and no authentication. Needs Threshold 3 (bearer token on every `/api` route, Keychain keys, encrypted backups) before any remote exposure; voice additionally needs a local transcription decision (local-inference track) |

**Next tier** (lower daily value or larger): code execution with files (unplanned, new sandbox boundary, (c)); custom
instructions ((b)+(c): the system message is rendered in `context.py` (ADR-0013), persisting it needs `/api/preferences` in `app.py`, and it changes the disclosure token); temporary chat mode ((b)+(c):
a retention decision for the founder); Kimi multi-turn ((b)+(c) likely: preserved reasoning state must be stored with the turn and replayed in history, not only unblocked at `providers.py:195`); share links ((c)+(d));
connectors and agents ((c)+(d), Threshold 5 / K3); deep research and scheduled tasks (unplanned, after web search;
SB-9 for proactive use).

**Small (a) items that close visible gaps without any contract** (all in `app.js`, `index.html`, `style.css`,
`render.js`): per-code-block Copy; keyboard shortcuts list; Edit on earlier turns as edit-and-truncate (item 5); bundled fonts (needs the vendor-binary review noted in
`VELA-DESIGN-SYSTEM.md` §3). These do not touch disclosure, storage or authority.

## 3. Where Sovereign can plausibly be better

The memory gap has narrowed. ChatGPT now shows memory sources and offers delete-and-turn-off [OAI-RN]; Claude shows
editable Topics, a History section, per-project memory and incognito [CL-MEM]. "We let you see your memory" is no
longer unique. What remains distinctive:

| Advantage | Why competitors do not match it today | What would make it visible to the user |
| --- | --- | --- |
| **Exact disclosure, before sending** | Competitors show which memories *shaped* an answer after the fact [OAI-RN]; VELA shows the exact bytes that will leave, bound by a token, and refuses with 409 if anything changes (ADR-0004) | A compact inline "Leaves this Mac" line on every turn (provider, model, *n* records, *n* earlier messages, characters), expandable to the full preview, using `--state-disclosure`. Keep the full preview one click away, not hidden |
| **Memory you authorize, with evidence** | Competitor memory is written automatically by the model; VELA memory is authoritative only when the person approved it and its evidence is present and unchanged (ADR-0003, ADR-0006) | Per-claim badges already exist ("Approved by you, and every piece of evidence it cites is present and unchanged", `app.js:873`). Surface them in the reply's used-items list so the person sees *why* a fact was trusted |
| **Forget that reaches derived content** | Competitors delete a memory item; past chats remain. VELA's Forget previews impact, then removes dependent saved turns and manual titles in the same transaction (ADR-0014 triggers; ADR-0008 suffix rule) | Show the Forget preview's count of affected conversations and turns, then a post-Forget notice in each affected conversation ("3 turns cleared because they used a forgotten item"). Must not become a residual disclosure ledger (founder U3), and must not use browser storage |
| **Multi-provider, including local** | Each competitor offers only its own models | Make comparison a first-class action (it exists behind "Compare models"); show per-turn provider and reported model, which are already recorded; show which turns could run locally on Ollama with no cloud disclosure at all |
| **Portable, owned record** | Competitor exports are account dumps | One-way Obsidian snapshot (SB-2b, planned) and canonical backup/restore (on `main`). Say plainly in the UI that conversations are not in backups yet (ADR-0014), which is an honest gap rather than a feature |
| **Honest limits** | — | The design rule that indicators never invent steps or percentages (`VELA-DESIGN-SYSTEM.md` §4), and that missing usage shows "unavailable", is a trust feature worth naming on the empty state |

What would **not** be an honest claim today: privacy for sensitive data (Security Gate NOT PASSED; no at-rest
encryption, no login), "local AI" (only if the person runs Ollama; Sovereign cannot prove a loopback process makes no
external calls, `GENERATIVE-UI.md`), or that Forget reaches provider copies or downloaded exports (it does not).

## 4. Summary

VELA already matches the competitors on the core chat surface for a single desktop user: multi-provider chat,
streaming, Markdown and math, native interactive visuals, saved conversations (unmerged), and it leads on exact
disclosure, governed memory, Forget reach and multi-provider comparison. It trails most on: long answers (a hard
2,048-token cap), friction of per-message approval, documents and images in chat, web search, editing and branching,
projects, recall of past chats, and phone access. Items 1 and 5 can start now with UI or provider-profile
work (with a Tier 2 review where noted); the rest wait for the VELA branch, new contracts, or Security Gate Threshold 3.

## Sources

- [OAI-RN] OpenAI, *ChatGPT release notes*, read 2026-12-05: <https://help.openai.com/en/articles/6825453-chatgpt-release-notes>
- [CL-CHG] Anthropic, *Claude changelog* (entries 2026-11-24 to 2026-12-04), read 2026-12-05: <https://claude.com/changelog>
- [CL-MEM] Anthropic, *Use Claude's chat search and memory to build on previous context*, read 2026-12-05: <https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context>
- [CL-WEB] Anthropic, *Claude can now search the web* (2025-03-20; global 2025-05-27): <https://claude.com/blog/web-search>
- [CL-RES] Anthropic, *Research and Google Workspace* (2025-04-15): <https://claude.com/blog/research>
- [CL-FILES] Anthropic, *Create and edit files* (2025-09-09; GA for paid plans 2025-10-21): <https://claude.com/blog/create-files>
- [CL-CHROME] Anthropic, *Claude in Chrome* (pilot 2025-08-25; now generally available): <https://claude.com/blog/claude-for-chrome>
- Secondary (not primary; dates conflict between them): Cowork launch, The Decoder <https://the-decoder.com/anthropics-new-cowork-feature-brings-claude-codes-agent-capabilities-to-people-who-dont-write-code/>; MarkTechPost <https://www.marktechpost.com/2026/01/13/anthropic-releases-cowork-as-claudes-local-file-system-agent-for-everyday-work/>; in-place artifact editing, Suprmind <https://suprmind.ai/hub/claude/features/>.
- Repository evidence: `src/sovereign/providers.py`, `src/sovereign/app.py`, `src/sovereign/static/app.js`,
  `docs/SECURITY-GATE.md`, `ROADMAP.md` §H, `docs/FOUNDER-DECISIONS.md`, `docs/design/VELA-DESIGN-SYSTEM.md`,
  `docs/engineering/GENERATIVE-UI.md`, ADR-0003, 0004, 0005, 0006, 0008, 0010, 0011, 0012, 0013, 0014.
