# VELA — product identity, design system and usability record

**Status:** implementation record for the VELA founder directive (Work Package 01) and its supplement. Approved design
requirements, implementation choices and open proposals are marked separately. It does not change the Constitution,
architecture, security thresholds or any ADR.

Branch `vela/wp01-identity-usability`, started from PR #32 head `d41826e`. The canonical tokens live in
`src/sovereign/static/style.css` (top of file) and the identity record in `src/sovereign/static/brand.js`. If this
document and those files disagree, the code is authoritative and this document is out of date.

**Review scope note.** This branch edits UI files (`app.js`, `index.html`, `style.css`) whose hashes the README
records as preserved from the reviewed UI `b8d3ddc`, and adds `brand.js`. That earlier review therefore no longer covers
these files. Their review status is the second review recorded in §7, and the independent audit is still pending.

The founder decisions of 2026-12-04 (§6) widen that audit beyond the UI. It now also covers:
- `context.py` and `app.py`: the message bound and retrieval prefix (ADR-0004 Amendment A1), `/api/builder` and
  `/api/preferences`;
- the new `builder_view.py`;
- the reviewed launcher `scripts/sovereign-dev.py`, which now sets the Builder ledger path;
- `model-selector.js` and `playground.html`;
- ADR-0004 itself.

The decisions of 2026-12-05 add:
- `store.py` schema 6 (saved conversations, ADR-0014: a Tier 2 storage and deletion change);
- `identity.py` v2 (ADR-0013 revision).

Saved conversations had one independent review by a fresh model session; its findings are recorded in ADR-0014.
That review does not replace the pending audit.

## 1. Identity

| Item | Decision | Status |
| --- | --- | --- |
| Display name | **VELA** (wordmark, browser title, visible copy) | Approved (directive §1, §4) |
| Expansion | E = Ecosystem. Candidates: *Verifiable* or *Vertex* Ecosystem for Learning and Agency | **Provisional**: held as metadata in `brand.js`, never hard-coded in the interface |
| Engineering codename | Sovereign: packages, APIs, database, `sovereign-ui` fence, export formats | Unchanged (directive §4) |
| Model-facing identity | `identity.py` (`sovereign.application-identity.v1`) still says "You are Sovereign" | **Unchanged on purpose.** It is a versioned, hashed part of approved model context. Renaming it is a separate provider/context change (Tier 2) that needs founder approval |
| Mark | A three-point vertex (two upper points and an accented lower point joined by thin lines): sails, a constellation and a graph vertex, with no mascot | Implementation choice |

VELA is the application. The model that executes a request is always named separately: provider, selected model and
reported model.

## 2. Tokens

The semantic tokens are defined once on `:root`. The legacy `--ui-*` and `--v-*` names are aliases, so native visuals
and model dialogs follow the theme without separate styling for each provider.

| Group | Tokens |
| --- | --- |
| Surfaces | `--surface-canvas`, `-sidebar`, `-panel`, `-active`, `-hover` |
| Text | `--text-primary`, `--text-secondary`, `--text-on-accent` |
| Lines | `--border-default` (structure), `--border-control` (input boundaries, ≥3:1) |
| Accent | `--accent-primary` (fills), `--accent-text` (accent used as text), `--accent-secondary` |
| States | `--state-positive`, `-warning`, `-error`, `-disclosure` (what leaves the device), `--focus-ring` |
| Motion | `--motion-primary`, `-secondary`, `-highlight`, `-tertiary`, `--motion-orbit`, `--motion-wave` |
| Visualization | `--viz-1` … `--viz-6`, in semantic order: primary quantity, comparison, secondary, natural or positive, supporting, accent |
| Atmosphere | `--atmosphere` (one static radial gradient per theme) |
| Type | `--font-ui`, `--font-editorial`, `--font-mono`, `--text-xs … --text-lg` |
| Space and geometry | `--space-1…7` = 4/8/12/16/24/32/48px; `--radius-sm/md/lg` = 3/4/6px, `--radius-composer` = 10px; `--reading-width` = 760px |

### Themes

- **Blue Hour** (dark) uses the directive §9 values unchanged.
- **Daylight** (light) uses the §8 values, with three documented deviations for WCAG AA text contrast. The measured
  ratios come from `test_vela_identity_and_themes_follow_the_system_and_keep_text_contrast`.

| Daylight token | Directive | Used | Reason |
| --- | --- | --- | --- |
| `--text-secondary` | `#717570` | `#62665F` | `#717570` measures 4.45:1 on canvas and 3.75:1 on active. The new value measures 5.56:1 on canvas |
| `--accent-text` | `#BC5832` | `#A94C29` | Ember as text measures 4.35:1. Ember is still used for fills, and white on Ember measures 4.58:1 |
| visualization series 2 to 6 | Sea Mist, Sage, Earth, Afterglow | `#247BA8`, `#A67C12`, `#A8497A`, `#4F7F3A`, `#6A62BE` | See below |

**Series colors (proposed, 2026-12-31).** The muted series could not be told apart in a chart: on both themes three or more of
them were near-grey, and neighbours differed by as little as ΔE 0.7 for a red-green color-blind reader. Both themes now use
clearer hues in the same order (orange, blue, gold, rose, green, violet). Each set was checked by script for lightness,
chroma, neighbour separation in normal and color-blind vision (lowest ΔE 19.4 and 8.3) and 3:1 contrast on its canvas.
Blue Hour: `#DD7A44`, `#459CCB`, `#B8932A`, `#C56A97`, `#6FA052`, `#8280D8`. Reverting is the two `--viz-*` lines.

**Theme persistence (founder decision 2026-12-04):** the theme follows the system appearance until you choose one.
An explicit choice is remembered on this computer by the local server, in `ui-preferences.json` beside the vault
(owner-only, validated, `{"theme": "system" | "light" | "dark"}` and nothing else). The interface still uses no
browser storage (ADR-0008 §6, enforced by `test_policy_invariants.py`). The saved theme is applied once status
loads, so a page can briefly show the system theme first.

## 3. Typography and layout

- **Interface:** Geist → Inter → the system sans (SF Pro on macOS). **Editorial:** Source Serif 4 → Iowan Old Style →
  Charter → Georgia, used for reply headings, the empty-state question, Memory and visual titles. Message body text
  stays sans. **Technical:** Geist Mono → IBM Plex Mono → SF Mono, used for model identifiers, counters, tags,
  payloads and code. Tabular numerals apply to metadata, tables and metrics.
- **No font files are bundled yet.** The stacks name the preferred faces and fall back to good system faces.
  Bundling OFL-licensed Geist, Source Serif 4 and Geist Mono files is a follow-up: it adds vendored binaries, so it
  needs the same review as `static/vendor`.
- **Mathematics:** KaTeX, unchanged.
- **Layout:** 256px sidebar, a 760px reading column, a 4px spacing grid, borders instead of shadows, and no nested
  cards. Below 860px the sidebar becomes a drawer. Below 600px the composer drops the attachment label.
- **Atmosphere:** a static radial glow at about 9% (Blue Hour) or 7.5% (Daylight) peak opacity. It appears only
  behind an empty conversation workspace and the Memory introduction. It never sits behind reading, tables, figures,
  code or operational controls, is not animated, and costs nothing during streaming.

### Replies (2026-12-31)

- **Lists** keep the spacing the model wrote: a tight list has no paragraph gaps. `- [x]` items show a box that is not a control.
- **Tables** span the column inside one border. A column of figures aligns right unless the model aligned it.
- **Code** has a header with its language and a Copy button for that block alone.
- **Prices and formulas** can share a sentence. A `$` before a digit opens a formula only when the next `$` can close it.
- **Arriving text** never shows unfinished markup (`settleMarkdown` in `render.js`). It is display only; the stored reply is untouched.
- **Web sources** and searches sit in one closed line under the reply; only a held-back task stays in view. A link in the text is a small tag.
- **Under a reply** there is one line of actions with the model's name, then one line that says what was sent. The reported
  model, tokens and the memory and conversations used open from that line. What was sent, a Forget notice and a different answering model are visible without a click.
- **Charts** have round axis steps, grouped bars, named categories, axis names, a value readout for pointer and arrow keys, and a
  data table. Long names turn the bars sideways. A regression draws its fitted line. **Diagrams** flow downwards
  with arrowheads, and no link passes behind a box.

## 4. Motion

| Indicator | Shown when (observable application state) | Text always shown |
| --- | --- | --- |
| Orbit | vault search; compiling context; request pending at the provider; text arriving | "Searching your vault…", "Compiling the context…", "Waiting for {provider} · {model}…", "Streaming from {provider} · {model}" |
| Wave | an opened native visual specification (` ```sovereign-ui `) is arriving and not yet closed | "Receiving a visual specification…" |

- Orbit is two orbital paths (Solar or Ember, plus Mist or Pacific) with nodes that travel exactly on their
  ellipses, and a centre point. It is 28px.
- Wave is three sinusoids (primary, secondary, tertiary) over a dashed reference axis. It is 42×14px.
- Both are built with SVG and `createElementNS`, with no HTML parsing and no dependency.
- Both are phase-locked to page time, so the 100ms streaming redraw never restarts them.
- Under `prefers-reduced-motion: reduce` both become static figures. Neither carries `role="status"`: the log is
  rebuilt during streaming, and a live region there would repeat its announcement (second review, finding 7).
- While Wave is shown, the unfinished specification is hidden; the text before it stays, and the visual appears when
  its fence closes.
- Neither shows invented reasoning steps or percentages. Both disappear on completion, failure or Stop.

## 5. Conversation usability fixes (founder findings)

| Finding | Root cause | Fix |
| --- | --- | --- |
| Titles cannot be changed | Titles were always derived from the first message (F-6) | Rename button, double-click or F2. Enter saves, Esc cancels, an empty title restores the automatic one, and a title over 120 characters is refused with a reason. A manual title is user text held in the tab like the conversation; it is never derived from or sent with messages, and later turns never overwrite it |
| Cannot scroll up while generating | Every redraw (every 100ms during streaming) forced `scrollTop = scrollHeight`, plus `scroll-behavior: smooth` | Follow output only while the reader is at the bottom. Redraws keep the reader's position. A **↓ Latest** button returns to the bottom and resumes following |
| Pasted text silently cut | `<textarea maxlength="2000">` truncates on paste | Removed. The server publishes `max_question_chars`; the browser counts against it, refuses an over-long message with an explanation, keeps the text and suggests the Memory text-source route (10,000 characters per record). Since decision 1 the bound is 16,000 |
| Composer collapsed with long text | Inherited `flex: 1` in the column layout | The textarea grows to 40% of the viewport, then scrolls inside itself |
| Model selector far from Send | Provider and model selects sat in the header | Moved into the composer bar, next to Send (same element IDs and behaviour) |
| Streaming tail not shown during a pause | The redraw was throttled without a trailing call | A trailing redraw at 110ms |
| Raw visual JSON shown while streaming | The partial ` ```sovereign-ui ` block rendered as code | Hidden until the fence closes; Wave names what is arriving |

**Persistence (ADR-0014, 2026-12-05):** completed conversations, their manual titles and archive state are saved in the
vault on this computer and survive closing the tab. The sidebar's continuity panel says so. Memory admission is still
never automatic, and a saved conversation is never memory.

## 6. Founder decisions (2026-12-04)

| # | Question | Decision | Implementation |
| --- | --- | --- | --- |
| 1 | Messages above 2,000 characters | **Raise the limit** (2026-12-04); **search start and end** (2026-12-05) | 16,000 code points per message (ADR-0004 Amendment A1), equal to the bound on an earlier message. Memory search reads a message of up to 2,000 whole; a longer one by its first 1,000 and last 1,000, so a question typed after a pasted document is searched while a long paste still cannot widen what is retrieved or disclosed. The review card says so. The context policy stays `v0` because shorter inputs are byte-identical; `v1` stays reserved for D15 |
| 2 | Model-facing identity | **VELA, with Sovereign as the backend codename** (2026-12-05) | `sovereign.application-identity.v2` (ADR-0013 revision): "You are VELA…"; Sovereign named as the engineering codename behind the backend and the `SOVEREIGN CONTEXT` block |
| 3 | Theme persistence | **Accepted** | Server-side preference file, §2 |
| 4 | Builder | **Approved: read-only ledger view** (2026-12-04); **load the real VELA backlog** (2026-12-05) | `GET /api/builder` and the Builder page, below this table. The backlog is six open tasks the founder enters with the Builder tool (`~/Sovereign/vela-builder/`); four carry founder holds |
| 5 | Manual titles and Forget | **Keep clearing.** Clearing any message, by Forget or by Remove, clears a manual title; you can rename again | Unchanged rule, also applied to Remove |
| — | Deleting a single message | "Should probably be able to delete a message, but not the whole conversation" (low priority) | Each finished exchange has **Remove**, with a confirmation; the rest of the conversation stays |
| 6 | Delete, or keep in the backend | **Archive, reopenable; and see yesterday's chats after closing the tab** (2026-12-05) | Saved conversations (ADR-0014, schema 6): completed turns are saved by the server; **Archive** hides a conversation and **Archived** reopens it; **×** deletes it permanently. Forget removes saved turns that depended on what was forgotten, with the manual title |

**Builder view.**
- The server reads the ledger named by `SOVEREIGN_BUILDER_LEDGER`. The launcher sets this to
  `builder/ledger.sqlite3` in the state folder. A request can never supply the path.
- The ledger is opened `mode=ro` after its table signature is checked. Nothing is created, and the vault or any
  other database is refused.
- The view shows tasks (objective, phase, attempts, founder holds, unaccepted dependencies, candidate), plus the kinds
  and times of the latest 50 evidence events.
- It never returns lease tokens, workspace or repository paths, acceptance text or event bodies.
- It has no buttons. Merge is never authorized there.
- With no ledger, the page says so and shows nothing invented.
- Reading a WAL-mode ledger can leave SQLite's standard `-wal` and `-shm` files beside it.
- A ledger is created only by the operator's own Builder tooling (`python -m sovereign_builder --state …`).

## 7. Work-package ledger (this branch)

| Commit | Package | Scope |
| --- | --- | --- |
| `0213524` | WP-01 | title editing, scroll follow, composer limits and selector placement |
| `400b9e0` | WP-02 | identity, tokens, themes, typography, geometry, atmosphere, continuity panel |
| `2443ba5` | WP-03 | Orbit, Wave, streaming tail redraw |
| `3ec615f` | WP-01/05 | composer growth fix; Builder shown as not connected (superseded by `cd4d8c7`) |
| `b6ad36d` | WP-03 | unfinished visual specification hidden while it streams |
| `20ca695` | decision 1 | 16,000-character messages; retrieval on the first 2,000 (ADR-0004 A1) |
| `cd4d8c7` | WP-05, decision 4 | read-only Builder ledger view |
| `4ef21be` | decision 3 | theme remembered by the local server |
| `eb4c690` | — | Remove one exchange |
| `cce029f` | decision 1 | memory search reads the first and last 1,000 characters |
| `2935dcb`, `8abd5f8` | decision 6 | saved conversations: schema 6 and the interface (ADR-0014) |
| `8bd9a95` | decision 2 | identity v2 |
| `34fb0ed`, then the recheck commit | review | second-review fixes and recheck fixes, listed below |

### Second review (same model, fresh session; **not** the independent audit DEVELOPMENT.md requires for Tier 2)

The reviewer drove the live preview and the code. Its nine findings and the responses:

1. **Blocker, fixed.** Opening Rename and leaving the title unchanged stored the automatic title, which then survived
   Forget of the first message. Now only an edited value is stored. The recheck found that a typed title could still
   repeat a later forgotten message, so clearing **any** message of a conversation now clears its manual title (a
   conservative reading of the Forget rule; the founder may relax it). Regression tests cover both cases.
2. **Fixed.** An editor left open could rename another conversation after a switch. It now closes on any switch or
   deletion. Regression test added.
3. **Fixed.** The appearance button reported the opposite state through `aria-pressed`. The label now names the
   target theme and the tooltip names the current one.
4. **Fixed.** The limit counter overlapped the provider select at 390px.
5. **Fixed.** The composer note said "arriving" while still waiting.
6. **Mitigated.** Focus was lost to the streaming redraw. Stop (and Esc) now live in the composer, which is never
   rebuilt. The rebuild-per-redraw pattern inside the log predates this branch and remains.
7. **Fixed.** Repeated announcements: `role=status` was removed from the rebuilt indicator and `aria-live` from the
   counter.
8. **Fixed.** The over-limit advice now states that pinning offers eligible excerpts under review.
   The recheck found the over-limit note still re-announced on every keystroke. The note is now count-free; the
   count is shown only in the non-live counter.
9. **Fixed.** Wave now requires the fence at a line start. Rename is hidden with no conversation. The provider select
   is wider. The stale draw timer was already guarded by `current()` and the `sending` status.

Not started: WP-04 beyond token adoption (chart internals, legends, axis units), WP-05 Builder actions beyond the read-only view (they need the
ADR-0009 decisions on runtime, containment and budgets), and font bundling.

Recheck at `34fb0ed`: seven findings resolved and two partial (1 and 7, both fixed since). It raised three new nits,
all fixed:
- (A) Focus moves to the message box when Stop disappears.
- (B) Esc stops a reply from anywhere outside dialogs and the title editor.
- (C) A click on another conversation while editing a title both saves and switches, in one click.
