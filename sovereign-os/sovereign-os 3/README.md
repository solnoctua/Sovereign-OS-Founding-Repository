# SOVEREIGN

**More life. Less interface.** · Founding prototype v0.1 · October 18, 2026

Sovereign is a proposed long-lived, personal-first AI operating environment designed to increase independent human capability, agency and presence. The Constitution defines enduring values; the Architecture and code are deliberately replaceable.

**Governance:** [`CONSTITUTION.md`](CONSTITUTION.md) is a **v0.3 candidate awaiting explicit ratification**. Do not call it approved. See [`ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/SOURCE-RECONCILIATION.md`](docs/SOURCE-RECONCILIATION.md), and [`docs/adr/0002-first-vertical-slice.md`](docs/adr/0002-first-vertical-slice.md).

**Development:** shared AI coding instructions live in [`AGENTS.md`](AGENTS.md); the lightweight multi-model workflow is in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md). Model/vendor roles are provisional and are not part of Sovereign's Constitution or permanent architecture.

## What's working in the first build

1. A real local browser interface to capture and search source notes.
2. SQLite persistence independent of a model provider.
3. Source revisions/corrections, active-record deletion with tombstones, JSON export and import.
4. Ask through a deterministic Context Compiler: it selects approved memory and evidence for a question, shows exactly what would leave the device, and sends a cloud model only that approved, exact context ([ADR-0004](docs/adr/0004-governed-retrieval-context-compiler.md)).
5. Offline, non-generative evidence inspection without any API key.
6. Optional Kimi/Moonshot or OpenAI API integration with explicit per-request consent. **There are no automatic provider requests or model-driven tool actions.**
7. **Conversations** ([ADR-0008](docs/adr/0008-conversation-threads.md), revision 4 ACCEPTED): a chat-first interface with several conversations per session. Each message gets fresh, governed memory from your vault; a cloud message is sent only after you review and approve exactly what leaves the device, including the conversation's earlier turns and any reply another provider wrote. Conversations live only in the open browser tab (reloading clears them) until a storage contract is approved. Forgetting a record or deleting a claim clears, in this tab, each affected conversation from the first message that used the item onward, and a trusted restore clears every conversation in the tab; a notice says why. Copies already sent to a provider are outside Sovereign's control.

### Critical safety warning

This is **prototype software for synthetic or deliberately non-sensitive sample data only**. There is no login, encrypted database, authenticated mobile access, background scheduler, secure wipe of backups, hardened threat model or independent security review. Running it on `127.0.0.1` is not a guarantee of secrecy against local malware or a compromised browser. Do **not** expose the server on a public host or store actual private life records yet. See [`docs/SECURITY-GATE.md`](docs/SECURITY-GATE.md).

## Run it on your Mac

Python 3.11+ required. Open Terminal inside the repository folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m sovereign
```

Open **http://127.0.0.1:8765** in your Mac's browser. The server creates a local SQLite database in `./data/sovereign.db`. The root `.gitignore` excludes vault databases and generated artifacts, and CI checks that none are tracked (see [`docs/SECURITY-GATE.md`](docs/SECURITY-GATE.md)). **Never commit a vault database or secrets**; check `git status` before every commit. Ignore rules do not remove data from Git history. Press Ctrl+C in Terminal to stop it.

Run checks:

```bash
pytest -q
```

The browser tests in `tests/browser/` run only where Playwright for Python and a Chromium build are installed (`pip install playwright`, then `playwright install chromium`); elsewhere, CI included, they are skipped, so a CI pass is not evidence that they ran. An advisory browser CI job is proposed, not applied, in [`docs/reviews/2026-11-28-pr26-audit-remediation.md`](docs/reviews/2026-11-28-pr26-audit-remediation.md).

## Optional cloud model connection

Cloud is OFF unless you choose a model in the conversation header, review the context compiled for a message and approve that exact payload. Only the private items shown in the review are sent, together with your message and, in a conversation, its earlier cloud exchanges; sensitive items never leave, and any change before sending requires a new review. Model API usage can incur provider charges.

Kimi and OpenAI APIs have distinct API keys/billing from their respective chat or coding subscriptions. Configure only what you intend to use; find a current supported model identifier in the provider's own API account:

```bash
export KIMI_API_KEY='...'
export KIMI_MODEL='<model-id-from-your-Moonshot-API-account>'
# or
export OPENAI_API_KEY='...'
export OPENAI_MODEL='<model-id-from-your-OpenAI-API-account>'
python -m sovereign
```

No key is stored in the database; **never paste secrets into chat or commit `.env` files**. Kimi API base URL is `https://api.moonshot.ai/v1`. A future model provider should be added through a similarly scoped adapter, not scattered across feature code. Provider behavior is not independently certified; research their actual retention/terms before real data use.

## Git and public/private state

This folder is the canonical active project. `main` carries the prototype, MemoryClaim authority (PR #1) and the Context Compiler (PR #2); the Constitution here is the **v0.3 candidate, not ratified**. The original v0.1 founding drafts that used to sit one level up (`sovereign-os/*.md`) are retained only in Git history — added unchanged in commit `37553c0` (for example `git show 37553c0:sovereign-os/CONSTITUTION.md`) — and are not live instructions. Push only to a **private** GitHub repository after review. Vault data, secrets, images, recordings, and personal archives must never enter the source code repository.

## Next development tickets

- `SOV-002`: threat model, encrypted vault, auth boundary, recovery and deletion guarantee tests.
- `SOV-003`: explicit evidence/claim/intention states with approval workflow.
- `SOV-004`: evaluated memory retrieval + context policy / disclosure receipt. Context Compiler V0 (ADR-0004) provides deterministic retrieval, the context policy and a request-scoped receipt; Benchmark 0003 evaluation exists; improved production retrieval and durable disclosure receipts remain.
- `SOV-005`: first meaningful use case (project commitment → reason → propose → human approve → observe outcome).
- `SOV-006`: iPhone local/offline capture and authenticated sync.

The Pocket hardware and sophisticated world model remain important research tracks, not blockers to a useful, safe software baseline.

## Governed second brain — planned Level 3–4 extension

Sovereign's next knowledge capability is a **governed second brain**, combining structured project/wiki views (Levels 1–2), local hybrid semantic discovery (Level 3; embeddings deferred by the founder's approval of ADR-0005 §12.2 on 2026-10-21 — the first user-visible slice is SB-2a, provenance navigation in the existing UI, followed by SB-2b, an Obsidian snapshot export) and source-backed provenance/domain graphs (Level 4). It must preserve the existing canonical vault, MemoryClaim authority, the Context Compiler and exact disclosure approvals. **Level 5 always-on agents and continuous ingestion are deferred** pending demonstrated value, security, and operating-cost budgets.

An **Obsidian-compatible, one-way Markdown snapshot export** — made on request as a ZIP or a new folder, labeled with its snapshot time and not kept in sync — is an explicit future interface requirement ([export spec](docs/second-brain/OBSIDIAN-PROJECTION.md)). For an immediately viewable **synthetic** Obsidian graph, copy [`docs/second-brain/obsidian-demo-vault/`](docs/second-brain/obsidian-demo-vault/) out of the repository, open it as an Obsidian vault and start at `_Navigation/Start Here`. This is a demonstration, **not** a working exporter or a place to put personal memory.

Read [ADR-0005](docs/adr/0005-governed-second-brain-architecture.md) (architectural direction approved 2026-10-21; D15 direction updated 2026-11-05, implementation pending), [the five-level guide](docs/second-brain/LEVELS-AND-OBSIDIAN.md) and [the second-brain validation specification](docs/second-brain/SECOND-BRAIN-VALIDATION.md). Retrieval evaluation is Benchmark 0003, delivered by [PR #4](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/4) and merged to `main` on 2026-10-22 (`eeed753`) as evaluation infrastructure only. SB-2a provenance navigation is implemented; semantic retrieval, snapshot export and sync remain planned. The consolidated execution plan, enforcement-kernel boundaries and decision register are in [`docs/engineering/BUILD-AND-INTEGRATION-PLAN.md`](docs/engineering/BUILD-AND-INTEGRATION-PLAN.md), [`ARCHITECTURE.md` §14](ARCHITECTURE.md) and [`docs/FOUNDER-DECISIONS.md`](docs/FOUNDER-DECISIONS.md).

## Operational status — 2026-12-01

Current baseline is `f8457a4`: schema 5 and SB-2a are implemented, and ADR-0008 revision 4 was explicitly ratified in that merge commit. Its old PROPOSED references elsewhere in history are not the current decision. Post-merge conversation safety fixes through local candidate `f945c27` (based on `a50d485`) have independent PASS, including the additional valid-JSON Forget-response case; founder approval and merge remain pending before cloud-use expansion. Study starters at local candidate `ae03b3f` have independent PASS and are not merged.

Continue in the existing interface: Markdown/code/tables already work; math rendering, streaming, persistent conversations, project entities and document parsing need their own reviewed slices. “Local evidence” is not a generative local model. Use a separate disposable synthetic database via `SOVEREIGN_DB_PATH` for development. No real-data threshold follows from a successful launch.

[ROADMAP §H](ROADMAP.md#h-consolidated-execution-sequence-updated-2026-12-01) now permits bounded Builder development in parallel with security and interface work. Detailed execution choices remain [proposed](docs/adr/0009-bounded-builder-execution.md). The repository is public and has a persistent role bypass at inspection; private-first guidance and protections require founder reconciliation before further pushes. No account settings were changed.
