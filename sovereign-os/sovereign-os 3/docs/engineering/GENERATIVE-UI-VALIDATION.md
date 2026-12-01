# Generative UI validation record

Date: 2026-12-01. Candidate implementation: `6bf8352` plus `3ede178` (reviewed core security repair `d59c1c8`, adapted to this branch), plus the final comparison-refusal regression. Final handoff identifies the frozen documentation/test commit. No runtime dependency change or canonical schema migration.

## Executed checks

| Check | Result | Scope |
| --- | --- | --- |
| `PYTHONPATH=src python -m pytest -q --ignore=tests/browser` | **1,047 passed**, 57.07 seconds | Entire backend, provider, context, policy, storage, Builder and adversarial suite |
| `PYTHONPATH=src SOVEREIGN_TEST_PORT=8877 python -m pytest -q tests/browser` | **95 passed**, 86.16 seconds | All real Chromium browser tests, including conversation/Forget/restore, streaming, selector, comparisons, five scenarios and sandbox |
| `node --test tests/visuals-unit.cjs` | **6 passed** | Invalid schemas/expressions/limits, deterministic math and regression ground truth |
| `pytest -q tests/adversarial` | **689 passed** in separate earlier run; also included in final full backend run | Existing adversarial invariants |
| Six screenshot cases | **6 passed** | Five desktop experiences and mathematics in dark mode at 390px width |
| `git diff --check`, Python compileall, JavaScript syntax, repository hygiene | Passed | No whitespace/conflict/syntax/hygiene failure |
| Local packaged launcher | Passed | Occupied port refused without changing existing process; own server started/restarted; health and catalog readable; valid simulation displayed |

Runtime: Python 3.12.14, pytest 9.2.0, FastAPI 0.165.0, HTTPX 0.29.0, Playwright 1.65.2, Node 24.19.0. The existing FastAPI/Starlette TestClient emits one deprecation warning about HTTPX; this candidate did not change dependencies to silence it. Tests run on isolated loopback ports and disposable synthetic databases, not the core server at 8765.

The original browser tests had stale assumptions: successful response events after fetch cancellation, an ambiguous `.payload pre` selector, relative APIRequestContext URLs without a base URL, a wrapped record-response shape and outdated local-result text. The candidate/core repair updates those expectations while retaining deletion/late-result assertions. Cancellation tests additionally assert both request failure and provider-gate resumption. The streaming selector now targets rendered Markdown rather than the replaced plaintext stream node.

## Added behavioral evidence

Dynamic discovery tests use IDs absent from curated metadata for all five inference connections; pagination, credential invalidation, redirect denial, local cloud-tag exclusion and exact request binding are exercised. Claude effort flags populate supported choices; changed capability metadata invalidates approval. Kimi's documented efforts are low/high/max and its effective default is recorded. OpenRouter requests pin one explicit upstream and disable fallback. Requested and reported identities remain separate.

Browser tests prove pinning does not drift with a research-task assignment or chat switch; removed models stay visibly unavailable; late catalog replies cannot revive closed comparisons; Forget disposes comparisons and mutation suspension prevents new ones. A synthetic model stream interleaves prose, JSON visuals and LaTeX, renders a reactive control, completes with identity/usage, and carries portable fenced history to a second provider only after a second approval. Comparison results require two separate approvals, receive the same supplied history, remain out of the conversation, and discard refused partial text.

Native execution tests cover unknown properties/components, arbitrary calls, expression depth, missing variables, invalid ranges/edges/table widths, oversize points/text and known OLS coefficients. Browser hostile-input checks verify inert HTML/script text. The opaque worker renders a valid simulation, denies IndexedDB and terminates a busy loop; the independent reviewer additionally checked fetch, OPFS and cross-origin BroadcastChannel isolation.

## Live model reliability: not measured

No usable provider credentials or enabled local inference service were configured. No live API generation was performed; there is no justified provider success rate, quality ranking, latency claim or billing estimate. Catalog transport tests and synthetic streamed responses are integration tests, not evidence that GPT, Claude, Kimi or local weights reliably satisfy the visual schema.

A repeatable account-side evaluation is available through the actual playground: configure one chosen provider, explicitly refresh its catalog, select and pin an exact model/effort, and preview a synthetic request for each of the five examples. Review the entire outbound body before each send. For every response record exact requested/reported model, effective options, usage, completion/error, valid versus invalid visual fences, correct numeric behavior and observed latency. Start with one request per experience and an explicit spending limit; do not auto-retry or switch providers. Run the same prompts through independently approved comparison columns for a fairer comparison. Failed/truncated/invalid outputs must count as failures, not be replaced by fixture visuals. Keep raw transcripts only in user-controlled non-sensitive test exports.

Suggested prompts: (1) compound 25,000 at an adjustable 7% over 20 years with a line and checkpoints; (2) explain an adjustable sine amplitude/frequency/phase with derivative and plot; (3) regress y on x for a small explicitly supplied synthetic dataset and show slope/R²/standard error; (4) compare three clearly fictional companies using supplied metrics and a system diagram; (5) simulate a local resource budget with adjustable concurrency and tokens, explicitly label it simulated telemetry.

## Review and integration status

The independent reviewer reproduced four findings and accepted their fixes. Its unchanged artifact is CONDITIONAL PASS for recorded source hashes, not the final commit. Afterward the builder fixed early comparison close, finalized reasoning/default receipts, and integrated the core refusal/retry-Forget repair. The reviewer reached an external usage limit before exact-head binding. A fresh independent review of the frozen commit and founder approval remain required before merge. The repository Security Gate remains NOT PASSED.

Core coordination: branch began at e0ee3a1, then incorporated d59c1c8 as 3ede178. Conflict resolution retained portable visual rendering and identity/configuration receipts, core refusal handling/retry-source reset/late-start Forget fences, and isolated-port tests. It also clears refused comparison output. The unrelated Builder-verification commit f58e270 was not imported. Canonical README/ARCHITECTURE/ROADMAP/FOUNDER-DECISIONS changes are handed to the coordinating reconciliation workstream; this branch only adds feature-specific documentation and ADR-0012. Do not blindly replay the duplicated core repair onto a branch already containing d59c1c8.
