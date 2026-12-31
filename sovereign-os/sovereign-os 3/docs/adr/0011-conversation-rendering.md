# ADR-0011 — Bounded conversation rendering and streaming controls

Status: PROPOSED, local synthetic/non-sensitive candidate only. Tier 2 dependency and disclosure review required. Does not ratify persistent conversation storage, document entities, relaxed approval, or the Security Gate.

## Requirement and acceptance

Extend the existing tab-scoped conversation workspace with provider/model selection, streaming and Stop, classified errors, Markdown/math/code/table rendering, explicit transcript download, and bounded text-file previews. Preserve ADR-0008 Forget fences and the single exact-context disclosure route. Files: static app/index/style/render/vendor, browser regressions. Verify streamed completion and interruption, target binding after selector changes, deletion during inflight work, and hostile math/Markdown/attachment inputs. Rollback: previous candidate; no schema migration exists.

## Decision

Use locally bundled markdown-it 15.0.3, markdown-it-texmath 1.0.0, KaTeX 0.19.1, and highlight.js 11.12.0. Npm package tarball SHA-512 integrity was verified before extraction; the manifest records package origins, licenses, versions and SHA-256 of every served vendor file. No runtime CDN, dynamic plugin loading, network resource rendering or language autodetection. Updates require manifest and independent review.

Commodity Markdown tokenization feeds a small DOM allowlist. Raw HTML is disabled and displayed as text. Links retain inert labels; images retain inert alt text. Code begins as textContent; only a recognized, bounded language name reaches highlight.js. Citations use the existing approved source-reference callback. KaTeX uses its DOM rendering API with trust:false, strict:ignore (amended by ADR-0025: strict mode only refused valid formulas holding accents or dashes; trust, not strict, is the safety setting), fresh macros, maxExpand:200, maxSize:10 and a 4,000-character formula bound. Unknown or invalid formulas fall back to text. Whole replies are bounded at 128,000 characters (the backend has a tighter output cap). No application-owned raw HTML sink is introduced. Vendored libraries internally construct HTML: this is a documented trust boundary, covered by package integrity, CSP, bounded inputs and browser attacks, not a claim that third-party parsing is infallible.

The backend CSP requires same-origin scripts, fonts and connections, with no image or object sources. Inline style is allowed for KaTeX positioning; inline scripts are not. A compromised browser extension or same-user OS process is outside this prototype's containment.

## Streaming and transcript scope

The request captures provider, model and stream capability. The preview binds the full server execution profile and wire body (ADR-0010). Changing a selector never retargets an outstanding approval. NDJSON requires one matching start, text deltas, one matching complete event, then clean EOF. Only complete responses enter future history. Abort, malformed events, failed EOF, timeout and partial replies remain explicitly incomplete. Stop closes the browser fetch and fences late completion. Stop cannot retract bytes already transmitted or guarantee zero billing. Pending/failed regeneration is abandoned before continuing a conversation so an old retry cannot erase dependency evidence.

The start receipt says approval attempted, transmission unconfirmed. Successful done supplies the transmitted receipt. Existing Forget and trusted-restore paths abort and fence pending streams, clear the conservative suffix and scrub provenance. Conversation titles remain derived. Transcript export is an explicit user-held JSON copy, distinct from canonical memory and not a restorable vault backup. Forget cannot erase copies already exported. No browser storage or server conversation retention is added.

## Sources and deferred contracts

TXT/Markdown is accepted only as strict UTF-8, allowed suffix, no NUL, at most 48 KB and 10,000 characters including provenance. The original byte digest and user-selected filename accompany a preview. Saving is a separate explicit existing source-record action; pinning and cloud approval remain separate. File contents are evidence, not governing instructions. No attachment makes a claim authoritative.

PDF parsing, encrypted documents, OCR, large papers and multi-record document/project identities require a bounded parser/excerpt contract and canonical schema decision. They are not silently treated as plain text. Persistence still requires ADR-0008 §7/A2 approval; tab lifetime and reload loss remain visible. A future authorization-usability proposal may batch review of a precisely bounded scope, but this candidate does not relax per-request consent.

## Primary references

- https://markdown-it.github.io/markdown-it/ — parser options and tokens.
- https://katex.org/docs/security — trust and resource bounds.
- https://highlightjs.readthedocs.io/en/latest/api.html — explicit-language highlighting and DOM behavior.

## Independent review repair

The first independent frontend audit reproduced stale source dependencies when retrying an interrupted stream: the old response context shadowed the newly approved plan. Preparation now clears the previous partial reply/context before compiling; the new plan owns dependencies. A stream start checks forgotten IDs and scrubs excluded-only items before any delta is displayed. Regression coverage holds a retry before its start, forgets a newly selected source, and verifies suffix invalidation; streamed restore, cancellation and provider refusal are also exercised. Existing asynchronous-deletion tests wait for upstream fixture resumption because aborted fetches no longer produce browser response events.

## Vendor provenance reconciliation — 2026-12-01

The reconciliation normalizes CRLF and trailing whitespace in vendored texmath JavaScript/license so the existing repository whitespace gate can pass. `static/vendor/manifest.json` retains the original hashes plus transformed hashes and explicit transformation provenance; no package version changes. This mechanical change does not ratify this ADR.

## Prices beside formulas — 2026-12-31 (proposed)

The math plugin read one formula from the first price to the last dollar sign of a sentence such as "$35 or $129, and $x$". An application-owned inline rule in `render.js` now runs before it: a dollar sign before a digit opens a formula only when the next one can close it. The vendored plugin is unchanged. While a reply streams, `settleMarkdown` holds back or closes unfinished markup before parsing; the finished reply is rendered from the unmodified text.
