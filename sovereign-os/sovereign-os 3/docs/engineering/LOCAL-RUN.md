# Run Sovereign locally on a Mac

The application uses **http://127.0.0.1:8765/**. One backend serves both the interface and API. Starting it makes no model request. The Security Gate remains **NOT PASSED**: use synthetic or deliberately approved non-sensitive material only.

There are two ways to run it. Both need a one-time link to open the page ([ADR-0019](../adr/0019-local-session-token.md), PROPOSED).

## Start with `python -m sovereign`

From the project folder, with the environment where Sovereign is installed:

```sh
python -m sovereign
```

To use your subscriptions, put their settings in front:

```sh
SOVEREIGN_CLAUDE_SUBSCRIPTION=1 SOVEREIGN_CHATGPT_SUBSCRIPTION=1 python -m sovereign
```

It prints a link and opens it in your browser. The link works once, for 60 seconds. Ctrl-C or closing the terminal stops the server. Only one Sovereign runs at a time; a second start tells you to use `open`.

**The page says "Locked".** This happens after a reload, in a new tab, after a restart, and after 12 hours without use. Do one of these:

- Press Enter in the terminal where Sovereign is running.
- Run `python -m sovereign open` in another terminal, in the project folder. It needs none of the settings above.
- Paste a fresh link into the locked page.

A reload loses an unsent draft, a reply that is still arriving and conversation approvals. Saved conversations and memory stay.

**The first start after this change.** The vault moved out of the clone, to `~/Library/Application Support/Sovereign.noindex/sovereign.db` (Linux: `~/.local/share/sovereign/sovereign.db`). If there is an earlier `./data/sovereign.db`, Sovereign stops and asks. Stop any older Sovereign first, then choose:

```sh
python -m sovereign --copy-existing   # copy it to the private folder; the original stays
python -m sovereign --start-fresh     # begin with an empty vault
```

Put the same settings in front if you use them. After copying, check that your conversations are there, then delete the original yourself: Forget does not reach it.

**It refuses to start.** The folder, the vault or one of its side files can be read by other accounts, is a link, or belongs to someone else. When the permissions are the cause, the message gives the `chmod` command to run.

- `SOVEREIGN_DB_PATH=/path/to/vault.db` names another vault. The same checks apply to it and its folder, and it must be outside every Git worktree.
- `SOVEREIGN_STATE_DIR` names another folder for the running server's private files. Use the same value for `open`.
- `--no-browser` prints the link without opening it.
- For `encrypted_backup.sh`, pass `--header-file` with the `authorization.header` file in the private folder. It exists only while the server runs.

## Start with the development launcher

Run these commands from the canonical project folder, `sovereign-os/sovereign-os 3/`. Python 3.12 is required for the checked runtime lock. The provided desktop launch wrapper may select the already available Python executable for you; no privileged installation or background service is required.

```sh
python3.12 scripts/sovereign-dev.py setup
python3.12 scripts/sovereign-dev.py start      # prints a one-time link
python3.12 scripts/sovereign-dev.py open       # a new link, for example after a reload
python3.12 scripts/sovereign-dev.py status
python3.12 scripts/sovereign-dev.py restart
python3.12 scripts/sovereign-dev.py stop
```

`setup` installs the 22 runtime packages from `requirements-runtime.lock`, with exact versions and SHA-256 wheel hashes. The checked wheel set targets **CPython 3.12 on Apple Silicon macOS**; other platforms require independently checked wheel hashes. Setup needs package-registry connectivity. Start, status, stop and restart do not install dependencies. Setup may be rerun after stopping to repair the runtime. No provider request occurs during setup or readiness checks.

`setup` then tries to add the optional local recall model (ADR-0022), about 110 MB in all, which lets a new conversation find earlier ones about related ideas when the wording differs. It needs macOS 14 or later. If it cannot be installed, setup says so and earlier conversations are found by their words only. In an environment you manage yourself, run `python -m pip install -e '.[recall]'` and `python scripts/recall_model.py`, then restart. The model is kept in `~/.sovereign/recall-model/`, runs on this computer and is never downloaded by the application.

The default dedicated state directory is `~/Library/Application Support/Sovereign Development/`:

- `runtime/`: the isolated Python environment.
- `NON-SENSITIVE-DEVELOPMENT.sqlite3`: persistent development evidence/claims, initialized by the application. This does not add persistent conversation history.
- `models.json`: non-secret model identifiers only.
- `process.json` and `lifecycle.lock`: local process identity, this run's API secret and lifecycle coordination.
- `authorization.header`: the same secret as a header line, for `encrypted_backup.sh --header-file`. Both files are removed on stop.

Use `--state-dir /absolute/separate/directory` consistently with every command to choose another state directory. It must be outside every Git worktree, including worktrees with a `.git` file. Existing directories must be owned by the current user with mode 0700; state/configuration/database files must be owner-only. The launcher does not inspect or migrate any existing private vault, use ambient `SOVEREIGN_DB_PATH`, or delete development data during restart/stop. The database remains plaintext; file permissions do not pass the Security Gate.

To use an already prepared runtime explicitly, add `--python /absolute/path/to/python` to `start` or `restart`. The child imports the source belonging to this launcher, even if that runtime has a different editable checkout installed. For reproducible operation, prefer the runtime produced by setup. Source changes require restart; status displays the running source path and source-content digest. This digest is an identity check, not a signature or supply-chain guarantee.

## Connect a provider without saving API keys

Select model IDs currently available to your API account. These examples are placeholders, not claims of model availability:

```sh
python3.12 scripts/sovereign-dev.py configure --model openai=YOUR_OPENAI_MODEL
python3.12 scripts/sovereign-dev.py configure --model anthropic=YOUR_CLAUDE_MODEL
python3.12 scripts/sovereign-dev.py configure --model kimi=YOUR_KIMI_MODEL
python3.12 scripts/sovereign-dev.py restart --prompt-keys openai,anthropic,kimi
```

The last command requests each key privately in the terminal using `getpass`. Enter only providers you intend to configure. Keys are passed to that backend process as `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `KIMI_API_KEY`; they are not saved to disk, Git, browser storage, command arguments, conversation history or launcher artifacts. A later restart requires entering them again. **Restart without key options deliberately starts without provider credentials.** Keep keys out of shell commands and shell history. This initial process-environment approach is not a reviewed Keychain implementation: the same OS user and privileged diagnostic tools can inspect process environments. Do not give coding agents access to this credential-bearing process environment.

For an explicitly prepared environment from your own secret manager, `--allow-env-keys openai,anthropic,kimi` passes only the named API key variables. Ambient credentials are otherwise discarded. All model selections come from `models.json`; its only allowed fields are `OPENAI_MODEL`, `OPENAI_MODELS`, `ANTHROPIC_MODEL`, `ANTHROPIC_MODELS`, `KIMI_MODEL` and `KIMI_MODELS`. The plural values are comma-separated model allowlists. Configuration containing an API-key field is refused without printing its value. No provider endpoint or proxy override is inherited.

Restart now collects and validates every selected credential **before** stopping the current process. Cancelling the hidden prompts, a missing runtime, invalid selection/configuration or an unsafe database leaves the existing instance running. Successful preflight passes the prepared credentials to the new process once. A later bind/start failure can still leave the application stopped; this is not a transactional process replacement. Select all providers needed for the new process together. The launcher explicitly lists providers whose model preferences remain saved but whose keys were not selected; it cannot recover credentials from a previous process.

Create API credentials and arrange API billing directly with [OpenAI](https://platform.openai.com/api-keys), [Anthropic](https://console.anthropic.com/) and [Moonshot/Kimi](https://platform.moonshot.ai/). ChatGPT/Claude subscriptions are not by themselves authorization for API use. Provider configuration and readiness are distinct from an authorized, successful live connection test. Use a defined budget and synthetic input for any live test. See the provider integration guide for model-specific limits and the exact disclosure workflow.

To use a Grok plan instead of an API key ([ADR-0030](../adr/0030-grok-subscription-route.md)): install xAI's program (`npm install -g @xai-official/grok`), run `grok login`, type `/privacy` inside `grok` to opt out of training, then start Sovereign with `SOVEREIGN_GROK_SUBSCRIPTION=1 python -m sovereign` (the lifecycle command above does not pass this setting). Test data only while the Security Gate is not passed.

## Failure and recovery

- **Missing credentials/model:** the application shows the provider as unconfigured; local evidence retrieval remains available. Local evidence is not a generative model. No silent provider fallback occurs.
- **Port occupied:** the launcher refuses to start. It never kills the process using port 8765. Stop that application through its own lifecycle or explicitly identify and close an older preview before retrying.
- **Startup/readiness failure:** the launcher reports a content-free error. Repair setup/configuration, then retry. `/api/health`, asked with this run's token, must report database readiness and the launched source digest before success is reported; it does not contact model providers.
- **Stale PID:** stop clears a record only when its process is absent. A reused or mismatched PID is refused; no unrelated process is signalled. Inspect the stale record manually before removing it.
- **Graceful stop pending:** retry stop later. Ordinary stop does not force-kill. The exceptional case where the launcher cannot save its just-created process record terminates that same unreaped child, force-killing only if necessary to avoid an untracked process.

The listener is reserved before spawning and passed to the server, always on IPv4 loopback. No public bind, auto-start agent or service is installed. Restart reuses the address after TCP TIME_WAIT without sharing a live listener. A PID, OS start time and random instance token must match before stop signals a process. These checks avoid accidental kills; they are not containment against a malicious process with the same user's privileges. Backend stdout/stderr and HTTP access logs are suppressed in this launcher so request bodies, exceptions and credentials do not become runtime log artifacts. Status reports readiness and source identity, not conversation contents.

## Change contract and verification

This is a Tier 2 local execution/credential-handling change. Scope: standalone launcher, wheel lock, this guide and lifecycle regressions. It changes no canonical schema, disclosure compiler, provider transport, model authority or remote settings. Acceptance requires: real subprocess start/readiness/stop/restart; refusal of occupied ports, PID reuse, unsafe state and database links; secret-redacted configuration failures; explicit credential opt-in; no unintended vault path inheritance; hash-pinned fresh setup; final integrated application/browser verification. Independent review and founder acceptance remain separate gates.

The lifecycle regression reproduced an immediate restart failure caused by TCP TIME_WAIT. `SO_REUSEADDR` corrected it; the independent occupied-listener test remains required so restart convenience cannot turn into listener sharing. Rollback is stop, then revert the launcher/lock/docs/tests. Keep the separate development database for the same supported schema; this change adds no data migration or private-data authorization.

PR #29's first Linux CI run started the synthetic child successfully but failed to recognize its managed identity. Captured `ps` command output has platform-dependent width ([procps manual](https://man7.org/linux/man-pages/man1/ps.1.html)); the launcher now requests unlimited width with `-ww`, preserving the same PID, start-time, script and token comparisons. The real lifecycle regression uses a long synthetic script path with display widths 80 and 240, and rejects mismatched start time, script and token. macOS did not reproduce the original truncation; The repaired candidate `d7d77e7` passed both required Linux jobs in [run 46764508449](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/actions/runs/46764508449): 1,041 tests passed, two browser modules skipped because CI lacks Playwright, plus the separately executed adversarial job. Original `ps` output was not captured, so truncation remains the inferred mechanism; the failing lifecycle behavior is now covered and passes on Linux. This changes neither the Apple Silicon setup-wheel support nor any permission boundary.
