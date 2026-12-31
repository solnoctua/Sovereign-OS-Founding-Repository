# Generative UI and model registry — implementation guide

Status: isolated integration candidate on `codex/generative-ui-model-registry`, locally joined with frozen operational reconciliation `2cf2dc1` at `984c975`. ADR-0012 is proposed. No merge, deployment or Security Gate approval is implied.

## Test the application

The unified application preview is at http://127.0.0.1:8766/. The developer-only testing route remains at `/playground`, outside product navigation. Use a separate synthetic database, not the core workstream's database or port. The supplied desktop `Start Sovereign Candidate.command` opens this checkout on port 8766 without cloud credentials. It runs in the foreground; Control-C stops it. If the port is occupied, it refuses to replace the existing process. The app also remains usable offline with its vendored assets.

From the canonical project directory, with its existing dependencies installed:

```sh
export PYTHONPATH="$PWD/src"
export SOVEREIGN_DB_PATH=/absolute/path/outside/git/NON-SENSITIVE-VISUAL-LAB.sqlite3
python -m uvicorn sovereign.app:create_app --factory --host 127.0.0.1 --port 8766 --no-access-log
```

Python 3.11+ is required; this candidate was tested with Python 3.12 and the existing dependency runtime. For a fresh runtime use the existing reviewed requirements lock/setup instructions in LOCAL-RUN.md. No frontend build, npm install, CDN or new runtime dependency is required. The existing managed launcher intentionally remains on port 8765 and only supports its original three providers; do not use it to replace the active core development instance.

## Five representative experiences

| Experience | What to exercise | Evidence class |
| --- | --- | --- |
| Financial analysis | Adjust capital and return; line series, metrics and checkpoint table recalculate | Synthetic educational fixture; no investment forecast |
| Mathematics | Change amplitude, frequency and phase; equation, derivative and sampled sine plot update | Deterministic fixture |
| Econometrics | Change noise; OLS slope, intercept, R² and conventional slope standard error recompute; inspect scatter/distribution | Synthetic observations; no causal inference |
| Company research | Compare fictional companies; revenue bars, metric comparisons, table and operating-model diagram | Fictional report |
| Sovereign resources | Adjust concurrency/token assumptions; throughput, cost metrics and allocation display update | Simulated resource dashboard, not real machine telemetry or agent control |

Open **Example conversations** in the ordinary sidebar. Each fixture uses the same composer and model selector, carries a synthetic label, and is excluded from model history. **Use this question** fills an empty composer without sending it. Ask any question through the normal composer: native visuals are available by default, chosen by the model when useful. The real Context Compiler still requires exact request approval. The developer route also offers fixture stream replay and specification editing. Eligible vault records may be included even when no source is explicitly pinned. Comparison prepares two independent disclosures; each must be approved separately. Results are not silently inserted into the conversation.

## Provider setup and discovery

Credentials belong only in the backend process. Never put them in the browser, Git, prompts, screenshots or saved model metadata. A process environment is not a secure credential vault. In a terminal, use your own secret manager or a hidden prompt; do not paste keys into command history. Start the server with only the providers you intend to enable.

| Connection | Credential / enablement | Model overrides | Discovery / transport |
| --- | --- | --- | --- |
| Direct OpenAI | OPENAI_API_KEY | OPENAI_MODEL, OPENAI_MODELS | /v1/models; Responses API |
| Direct Anthropic | ANTHROPIC_API_KEY | ANTHROPIC_MODEL, ANTHROPIC_MODELS | /v1/models; Messages API |
| Direct Moonshot/Kimi | KIMI_API_KEY | KIMI_MODEL, KIMI_MODELS | api.moonshot.ai/v1/models; Chat Completions |
| Optional OpenRouter | OPENROUTER_API_KEY | OPENROUTER_MODEL, OPENROUTER_MODELS | /api/v1/models; Chat Completions |
| Local Ollama | SOVEREIGN_OLLAMA_ENABLED=1 | OLLAMA_MODEL, OLLAMA_MODELS | fixed 127.0.0.1:11434/api/tags; /api/chat ([ADR-0028](../adr/0028-local-only-operation.md)) |

The plural overrides are comma-separated IDs. Overrides are optional: open Browse models and explicitly Refresh the desired catalog. No provider calls happen automatically on opening the page, except that an enabled Ollama route lists the models installed on this computer. Refresh sends credentials to the fixed provider endpoint but sends no conversation or vault content. Catalogs are memory-only, bound to the credential fingerprint, atomically replaced and bounded to 20 seconds, 10 pages, 2,500 models and 4 MiB. Redirects, automatic retries and proxy inheritance are disabled. A discovery failure preserves the previous catalog; a removed selected model remains visibly unavailable rather than changing targets.

Unknown prices/capabilities stay unknown. Catalog visibility is not proof that a model accepts this adapter, that the account can generate with it, or that it emits valid visuals. Discovery includes identifiers beyond curated metadata. OpenAI and Kimi documented metadata augments exact known IDs; Claude reasoning efforts are read from supported flags in its current catalog. Unsupported reasoning parameters fail validation. Kimi uses an explicit Sovereign default of low (the provider default can differ). OpenRouter requires the user to name an exact upstream, with fallback disabled and required-parameter support enforced. This pins the routing request; it cannot cryptographically attest the provider's execution.

Local inference requires an already-running Ollama service and locally downloaded models. Known cloud model names/remote tags are excluded. Setup and local-only mode: [LOCAL-MODELS.md](LOCAL-MODELS.md). Sovereign cannot prove that an independently managed loopback process makes no external calls. The same exact request review remains in place for that process.

Favorites, pinning, task assignments and selected options last for this browser tab. A pin covers provider, model and settings and survives chat selection. Task assignments are inspectable preferences for conversation/research/coding/analysis/visualization, not an agent scheduler. The routing button recommends the lowest known output price among connected favorites; it never changes selection, sends context, evaluates quality or starts agents. Switching providers in a conversation preserves portable completed text history and requires a new exact disclosure review. The inherited Kimi adapter rejects continuation requiring preserved reasoning state; start a new Kimi conversation until that separate contract is approved.

Completed responses retain requested provider/model, available provider-reported model/upstream, effective options, request ID and usage. The transcript export includes those fields and the visual contract version. Missing usage/identity is shown as unavailable; requested identities are not presented as independently verified actual identities. Interrupted or failed replies do not enter subsequent history.

## Shared contracts and architecture

`GET /api/status` exposes the shared `sovereign.models.v1` records consumed by both interfaces. `POST /api/models/{provider}/refresh` is a metadata-only action. `GET /api/ui/schema` publishes the Draft 2020-12 `sovereign.ui.v1` schema. These are additive contracts; no database or memory-authority migration exists.

A model writes ordinary Markdown with complete fenced `sovereign-ui` JSON objects between paragraphs. Text can stream before and after each block. Incomplete blocks remain inert Markdown; complete invalid blocks show a readable validation failure and their inert source. Only a confirmed provider completion enters the portable conversation. The same fenced text survives provider changes and transcript export. Controls are local transient state; changing one never calls a provider, tool or backend and is not automatically added to future context. Values survive view redraw and navigation within their owning turn, but not reload or turn removal. Expand visual widens that same message in place. Conversation, memory and visual components share the same light/dark theme.

```text
question + portable history + selected model/options + default visual capability
  -> existing Context Compiler snapshot
  -> deterministic provider wire body (including UI instructions)
  -> exact disclosure preview + bound context token
  -> sole providers.generate dispatch
  -> bounded provider stream + identity/usage receipt
  -> Markdown and strict native visual validator
  -> local DOM/SVG components; no model-issued actions
```

Compile/ask requests add `options` and `visuals`. A changed target, effective settings, credential, selected capability metadata, visual instructions or ordinary context invalidates approval. No provider-native conversation IDs become canonical state. Configuration receipts are distinct from stored personal memory. Vault mutation suspension and Forget invalidation abort comparison requests, dispose captured histories, clear prompts/results and fence late catalog/preview responses. Same-tab lifecycle follows the inherited contract; cross-tab invalidation is not newly claimed.

Native blocks are markdown, metric, line/bar/scatter/distribution chart, mathematical function, table, diagram, group and regression. Expressions are bounded arrays of arithmetic/trigonometric operations and declared numeric variables. The JSON Schema describes shape; runtime also checks cross-references, unique IDs, row widths, numeric ranges and nesting. Limits: 128,000 serialized characters per object, 40 total blocks/depth 4, 12 controls, expression depth 12, 6 series/500 points, 100 table rows/12 columns and 12 diagram nodes/24 edges. These are display limits; the inherited provider response limit is smaller (16,000 characters/2,048 output tokens), so models should emit compact visuals.

## Executable prototype

The inspectable damped-oscillator example and editable JavaScript run only after an explicit local Run action. The host creates an opaque-origin iframe with `sandbox=allow-scripts`, no same-origin permission, a nonce-protected bootstrap and CSP denying network. A blob worker within that origin evaluates the code without DOM access. Messages require the expected frame, null origin and random token. Output is revalidated as native UI data. Input is capped at 16,000 characters; execution deadline is 750 ms after worker startup, with a 5-second startup limit and explicit Terminate. Frames/workers are removed after completion, error or deadline.

This provides a contained computation prototype, not unrestricted executable HTML applications. Timers are best effort and there is no browser-enforced memory quota or OS process boundary. Arbitrary generated DOM, package downloads, file/network/tool permissions and automatic execution remain outside this prototype. Do not enable those capabilities by weakening the main application's CSP.

## Integration and rollback

Read ADR-0012, GENERATIVE-UI-DEPENDENCIES.md, GENERATIVE-UI-SECURITY.md and the reviewer-owned findings. Coordinate the two versioned interfaces with core before resolving overlapping changes to app.py/providers.py/app.js. Retain the compiler and sole dispatch; do not implement a second client-side API route to model providers. Add future components through both the schema and runtime validator, bounded fixtures and negative tests. Future agent execution must consume an explicitly approved task assignment and the existing authorization boundary.

Review the net UI branch against frozen core 2cf2dc1 in an isolated checkout, run the commands in GENERATIVE-UI-VALIDATION.md, and obtain exact-head independent review and founder approval. No automatic merge is authorized. Roll back by reverting the feature commits and discarding existing preview tokens. There is no data migration, new durable browser store or canonical schema change.
