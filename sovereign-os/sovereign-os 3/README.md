# SOVEREIGN

**Focused operational milestone (2026-12-02):** see the [implementation and acceptance record](docs/engineering/OPERATIONAL-MILESTONE.md) for the new launcher, identity, browser CI, unreadable-text and retrieval-evaluation changes, and the [security completion register](docs/engineering/SECURITY-COMPLETION-REGISTER.md). New engineering work is distinct from the historical combined-candidate evidence below.

**Historical combined candidate (2026-12-01):** this branch joins completed UI `b8d3ddc` with reconciled core `229fce5`, including the Linux launcher repair and accepted metadata correction. Executable source was tested at `e55d378`: 1,163 tests including 108 browser tests, plus six native checks. Changes from that source through `6334010` were documentation/review only; final independent attestation and CI are recorded in the publication handoff. This remains an unmerged candidate; the running application is unchanged.

**More life. Less interface.** A personal-first AI operating environment with durable human-controlled knowledge, replaceable models and a native engineering capability.

**Current status (2026-12-31):** this branch is the one combined candidate for daily use. It adds saved conversations, memory and recall across chats, files, web search, subscription and local models, and an iPhone view to what `main` holds. All of it is PROPOSED until the independent audit and the founder's approval. Earlier dated records below are history.

The [Constitution v1.0](CONSTITUTION.md) was ratified on 31 December 2026. The [Security Gate](docs/SECURITY-GATE.md) is **NOT PASSED**. Use synthetic or explicitly authorized non-sensitive content only. There is no authenticated private-data boundary, encrypted vault or reviewed production recovery setup. Localhost alone provides no such guarantee.

## Canonical navigation

- [Architecture](ARCHITECTURE.md), [Roadmap](ROADMAP.md), [founder decisions](docs/FOUNDER-DECISIONS.md) and [systems registry](docs/architecture/systems-registry.toml).
- [Builder capability matrix and implementation roadmap](docs/engineering/BUILDER-CAPABILITY-MATRIX.md), [complete Builder history](docs/engineering/BUILDER-HISTORY.md), [original Builder 1 archive](docs/engineering/history/builder1-11affa3/README.md), [execution guide](docs/engineering/BUILDER-RUN.md).
- [VELA design system, usability findings and open founder decisions](docs/design/VELA-DESIGN-SYSTEM.md) (branch `vela/wp01-identity-usability`; display identity only, codename unchanged).
- [Generative UI/model registry integration](docs/engineering/GENERATIVE-UI-INTEGRATION.md), [study starters and exact prompts](docs/engineering/STUDY-STARTERS.md).
- [Use it from your iPhone](docs/engineering/PHONE-SETUP.md) (ADR-0032, PROPOSED).
- [Run with a local model only](docs/engineering/LOCAL-MODELS.md).
- [Build and integration plan](docs/engineering/BUILD-AND-INTEGRATION-PLAN.md), [development governance](docs/DEVELOPMENT.md), [agent instructions](AGENTS.md).

## Implemented operational candidate

The loopback web application captures and searches source notes, governs MemoryClaims, corrects and forgets records, exports and restores canonical state, and shows deterministic SB-2a provenance. One SQLite vault (schema 8) holds sources, claims and conversations independently of any provider. Each item below is PROPOSED in its ADR:

- **Conversations** are saved in the vault with their files and web sources until deleted ([ADR-0014](docs/adr/0014-saved-conversations.md)), and backups contain them, without pictures of file pages ([ADR-0020](docs/adr/0020-backups-with-conversations.md)).
- **Every message** can use approved memory and passages of earlier conversations, found by words and, once `scripts/recall_model.py` has installed the local model, by meaning ([ADR-0015](docs/adr/0015-conversation-recall.md), [ADR-0022](docs/adr/0022-recall-by-meaning.md)). The search reads the current message only, so a short follow-up finds less.
- **Approval** is per message or for the rest of one conversation ([ADR-0016](docs/adr/0016-conversation-approval.md)). Sensitive items never leave the computer.
- **Models:** API keys, or a Claude, ChatGPT or Grok plan ([ADR-0017](docs/adr/0017-claude-subscription-route.md), [ADR-0018](docs/adr/0018-chatgpt-subscription-route.md), [ADR-0030](docs/adr/0030-grok-subscription-route.md)), or only a model on this computer ([guide](docs/engineering/LOCAL-MODELS.md)).
- **Files and web search:** PDF, Office, picture and text files, and on Claude and ChatGPT a web search by separate searchers that see only a short task ([ADR-0025](docs/adr/0025-web-search-and-files.md), [ADR-0031](docs/adr/0031-private-parallel-research.md)). Today's flight fares, room prices, weather and exchange rates come from four free services that get what the lookup needs, such as a route or place, dates, people and bags ([ADR-0033](docs/adr/0033-live-data.md)). Web can be switched off.
- **iPhone:** off until paired, through your own Tailscale network ([ADR-0032](docs/adr/0032-phone-access.md)).

Forget reaches saved conversations, recall vectors and files. It cannot recall what a provider already received or an exported copy.

Real HTTP adapters support OpenAI Responses, Anthropic Messages and Kimi Chat Completions. Anthropic and Kimi each passed one authorized synthetic request. OpenAI is **user-confirmed working** after two assistant-observed authentication/permission failures; the successful model was not independently captured. OpenAI/Anthropic support content-only continuation; Kimi is single-turn. A configured key or model is not a live verification result. See [provider setup and limits](docs/engineering/PROVIDER-SETUP.md).

The operational build selects explicitly configured individual models. Dynamic discovery, reasoning controls, capability metadata, native interactive visuals and an executable-artifact prototype from completed UI `b8d3ddc` are **included in this combined candidate**. All 20 reviewed UI source hashes are preserved alongside the core launcher repair. The [combined record](docs/engineering/COMBINED-CANDIDATE-2026-12-01.md) scopes tests, review and publication; this is not the running application or main. Artifact persistence and complete portable round trips are not implemented.

Builder is the broader research, creation, delegation, verification and engineering system described in the matrix. Its current native CLI records bounded contracts, holds, evidence and independent review. Two real operator-assisted tasks reached `READY_FOR_FOUNDER`; autonomous coding adapters, OS containment and spend enforcement remain blocked. Builder 1's Git-first context compiler now has a separate unmerged candidate at `6623163`, awaiting independent review/full acceptance; it is not yet part of this application branch. The workflow is useful without claiming the full vision has shipped.

## Run and verify

From this canonical folder, use the [local run guide](docs/engineering/LOCAL-RUN.md). Its checked lock targets Python 3.12 on Apple Silicon macOS:

```sh
python3.12 scripts/sovereign-dev.py setup
python3.12 scripts/sovereign-dev.py start
python3.12 scripts/sovereign-dev.py status
```

Open the one-time link that `start` prints; `open` makes a new one after a reload. Or run `python -m sovereign`. Dedicated development state stays outside Git. Enter credentials only through the launcher's hidden local prompt; keys remain in the backend environment and must be re-entered after restart. Never paste them into a chat, browser field, file or shell command.

For a separate development environment, install `.[dev]`, then run from this folder:

```sh
PYTHONPATH=src pytest -q
PYTHONPATH=src pytest -q tests/adversarial
python -m compileall -q src tests evaluation
git diff --check
```

Browser tests require Python Playwright and Chromium and a free port; set `SOVEREIGN_TEST_PORT` to avoid the running application (the combined run used 8894). They skip where those dependencies are absent. The new milestone CI installs Chromium and Node and fails if any required browser module is skipped; actual Linux execution still needs observation. Earlier PR29/30 CI omitted browsers. Do not run the browser fixture against a live user instance. Current reconciliation checks and the earlier 1,118-test operational run are recorded separately in the report.

## Knowledge and long-term interfaces

The second-brain direction preserves L1/L2 readable views, target L3/L4 semantic/hybrid retrieval and evidence-backed graphs, and deferred L5 always-on intelligence. SB-2a provenance exists; the [Obsidian snapshot exporter](docs/second-brain/OBSIDIAN-PROJECTION.md), production semantic retrieval, dossiers and typed knowledge relations remain planned. The [synthetic Obsidian demo](docs/second-brain/obsidian-demo-vault/) is a viewable example, not an exporter or personal vault. See [ADR-0005](docs/adr/0005-governed-second-brain-architecture.md), the [five-level guide](docs/second-brain/LEVELS-AND-OBSIDIAN.md), and Benchmark 0003 for retrieval evaluation.

The roadmap retains secure phone capture/sync, local generative inference, cognitive postures, governed agents, voice, computer control, Pocket, Optical Keyhole and Virtual Window. Useful software and recovery precede hardware. Strategic Slack / Capacity Sovereignty is [proposed candidate G](docs/CONSTITUTIONAL-AMENDMENT-CANDIDATES.md), not a ratified policy or enforced utilization target.

## Repository governance

This is the canonical active project; obsolete founding v0.1 files remain in Git at `37553c0`, not as live authority. The repository is public. The founder authorized publishing this reconciliation through the established process: agents use `owlbuilder`; founder `solnoctua` approves and merges. For this workstream only, the founder subsequently authorized temporary publication as `solnoctua`; normal D-F remains the default and founder-authored PR review limitations remain unresolved. No automatic merge, bypass change, private-data publication or constitutional ratification is authorized.

Never commit API keys, credentials, runtime databases, personal records, recordings or private exports. Ignore rules do not remove already tracked data or replace a content/history check. Required tests, independent review, founder decisions and the [GitHub governance record](docs/engineering/GITHUB-GOVERNANCE-SETUP.md) remain applicable.
