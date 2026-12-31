# Threshold 3 readiness

Prepared 2026-12-05 on branch `vela/readiness-prep`. **This document passes nothing.** The [Security Gate](../SECURITY-GATE.md) stays **NOT PASSED**. Threshold 3 needs independent verification and explicit founder approval after every item below is done. Running a check here is not acceptance. Writing a risk down here is not acceptance either.

Threshold 3 is "intermediate private use under disclosed limitations". The gate row requires all of these, each independently reviewed:

> Issue #6 repair and zero-source rule merged; D15 resolved; bearer token on every `/api` route; vault file mode 0600; FileVault verified on; provider keys in Keychain; encrypted backups with a restore drill on a fresh account; no sync; residual risks written down (journal pages, Spotlight, Time Machine, provider retention)

Data permitted after approval: the owner's own private data. No third-party sensitive content and no account secrets.

**Update 2026-12-31.** The code items are implemented and independently reviewed by a separate session of the same model family; the decision records are PROPOSED. Nothing has been verified on the owner's Mac yet. Sections 1, 2, 5, 7 and 8 are updated; section 3 is the original design, and ADR-0019 describes what was built. `python -m sovereign.gate` now reports most of section 1 (ADR-0021). Keep its output private.

Names used below:

- `VELA_STATE` = `~/Library/Application Support/VELA Candidate`. This is the VELA candidate's state folder, set in `~/Sovereign/vela-start.sh`.
- `OLD_STATE` = the earlier operational instance's state folder. `~/Sovereign/vela-start.sh` names it as `OLD=` (the import source). It is under `~/Documents`. This document does not repeat the full path.

## 1. Machine audit (read-only, 2026-12-05)

**Method.** Only non-mutating commands were run; no setting, permission, exclusion or file was changed and no database
was opened. **The observed values are kept in a private file outside Git** (owner-only, under the founder's
`~/Sovereign/private/`), because host security posture does not belong in a public repository. This table keeps only
the requirement, the check, the result and the remediation. Re-run the checks after any change.

| # | Requirement | Check | Result 2026-12-05 | Remediation (founder approves) |
|---|---|---|---|---|
| A1 | Issue #6 repair and zero-source rule merged | `git log main` | **Pass** (PR #20, `99f3026`) | None |
| A2 | D15 resolved | ADR-0007 | **Implemented**, reviewed; not ratified | Founder ratifies ADR-0007 with section 20 |
| A3 | Bearer token on every `/api` route | `sovereign.gate`, ADR-0019 | **Implemented**, reviewed; not yet run on the Mac | Founder accepts ADR-0019; first start on the Mac |
| A4 | FileVault on | `fdesetup status` | **Pass**; recovery-key custody not checked | Founder confirms recovery-key custody |
| A5 | Vault file 0600, folder 0700 | `sovereign.gate` | **Pass** for the live vaults of 2026-12-05. `python -m sovereign` now creates and enforces this in `~/Library/Application Support/Sovereign.noindex/`, and refuses a vault inside a Git worktree | Copy an old `data/sovereign.db` with `--copy-existing`, check the copy, then delete the old file |
| A6 | No other readable copies | `find` names and modes only | **Unknown**: many old test databases are world-readable inside protected folders; one vault-sized copy of unknown provenance needs inspection | Founder inspects it without an agent; delete or `chmod 600`; `chmod 700 ~/Sovereign` |
| A7 | Builder ledger | `stat` | **Pass** (protected by parent); tidy-up advised | `chmod 700` the Builder folder |
| A8 | Journal mode, leftover journals | SQLite header bytes 18–19 | **Pass**; journal pages remain residual risk R1 | Re-run after each migration |
| A9 | Spotlight | `sovereign.gate` | **Fail** for the old folders. The new default folder ends in `.noindex` | Use the default folder; exclude or remove the old ones |
| A10 | Time Machine | `tmutil destinationinfo`, `tmutil isexcluded` | **Pass now** (no destination); vault folders are not excluded | `tmutil addexclusion` on the state folders, or an encrypted destination and accept R4 |
| A11 | No sync | Finder flags, `~/Library/CloudStorage`, processes | **Pass** (indirect evidence) | Founder confirms "Desktop & Documents Folders" sync is off; never export into a synced Obsidian vault |
| A12 | Swap | `sysctl vm.swapusage` | **Pass** (encrypted) | None |
| A13 | Provider keys in Keychain | `sovereign.gate`, PR #33 | **Open.** The daily routes are the owner's subscriptions, so no API key is needed. Claude's own program keeps its sign-in; the ChatGPT sign-in is a 0600 file outside Git | Either accept R15 and keep API keys out, or finish section 4 |
| A14 | Encrypted backup and fresh-account drill | ADR-0020, section 2 | **Fail** (tool ready; same-Mac rehearsal in `scripts/backup_drill.py`; neither run on a Mac since the format changed) | Section 2 |
| A15 | Residual risks accepted | this file | **Pending** founder signature | §7 |
| A16 | Local model runtimes | `which`, app folders | None installed | §6 before any local runtime is used |
| A17 | Process arguments visible to other users | `ps -axo user,command` | Fact used in §3 | Never put a token or key in argv |
## 2. Encrypted backup and restore drill

### What is backed up

The canonical backup is the format 4 export (`sovereign.v0.records.4`, ADR-0020), from `GET /api/export` on the running instance. There is no separate command-line exporter. The export is one snapshot of records, tombstones, claims, claim tombstones and saved conversations. Sovereign refuses to produce an export that a restore would reject (ADR-0006).

- **Saved conversations are in the backup**, and a trusted restore keeps those already in the target. This replaces the 2026-11-29 decision and needs the founder's approval (ADR-0020).
- Once files, pictures or other new data are stored in the vault, the backup must include them. `test_every_vault_table_is_backed_up_or_named_as_derived` fails until it does.
- **Do not add a raw copy of the SQLite file** to "fix" this. A stale file brings back items forgotten since the copy and breaks the tombstone rule in AGENTS.md.
- Model choices (`models.json`) and the theme preference are not secret and can be set again. API keys are never backed up.

### Method: encrypted sparse disk image (hdiutil, AES-256)

`hdiutil` ships with macOS. It needs no install, and any Mac account can open the image with only the passphrase, which is what the fresh-account drill needs. `age` and `gpg` are not installed. Adding them would be a new dependency and needs its own review. The sparse image grows with content (8.5 MB for the synthetic test), and its unused space is not stored.

Known limits:

- The image is passphrase-based. Its strength is the passphrase's strength.
- While it is mounted, the plaintext export is readable by the same user. The volume root mounts as 0755, but the files inside are 0600.
- `.metadata_never_index` is written to the volume as a best effort. Spotlight's handling of it is not verified (`mdutil -s` on the mounted test volume said "unknown indexing state"). Keep the image mounted only while the script runs.

### Tool: `scripts/encrypted_backup.sh`

| Command | What it does |
|---|---|
| `backup --image /abs/NAME.sparseimage --url http://127.0.0.1:8765 [--header-file F]` | Creates a new AES-256 image and mounts it at a private 0700 mount point (`-nobrowse`). Streams `/api/export` **directly into the encrypted volume** (no plaintext copy outside it). Checks it is a format 4 export, or format 3 with `--without-conversations`. Writes `manifest.json` (sha256, schema, export time and counts, never content). Detaches, then writes `NAME.sparseimage.sha256` beside the image |
| `verify --image …` | Checks the sidecar checksum, mounts the image read-only and re-checks the export against the manifest |
| `restore --image … --url http://127.0.0.1:PORT --confirm-trusted-restore` | Mounts read-only, checks the target's `/api/health`, and streams `{"confirm_trusted_restore": true, "backup": …}` to `/api/restore` through a pipe. Prints only the result counts |

Safeguards:

- Refuses an existing image (no overwrite).
- Refuses a destination inside a Git work tree or a synchronised folder.
- Refuses non-loopback URLs and passphrases shorter than 12 characters.
- Restore runs only with the explicit flag.
- The passphrase goes to `hdiutil -stdinpass` through the shell built-in `printf`, so it is never in argv, a file or the environment.
- Detach happens in a `trap`.
- `--header-file` (mode 0600 required) feeds extra headers to `curl -H @file`. It carries the bearer token, which every `/api` route now requires, without putting it in argv.

**Tested 2026-12-05, synthetic data only, before the script and format changed on 2026-12-31. Repeat on a Mac before relying on it.** Two uvicorn instances ran from this branch on ports 8790 and 8791, with throwaway vaults in the job temp folder. The data was three synthetic records, one claim and one Forget. Nothing was sent to port 8765.

| Test | Result |
|---|---|
| backup from `--url` | exit 0. Counts: 2 records, 1 tombstone, 1 claim, 0 claim tombstones. Image and sidecar 0600 |
| image encrypted | `hdiutil isencrypted` → `encrypted: YES`. The canary strings were not found in the image bytes (`grep -a -c` = 0) |
| verify | exit 0, manifest matches |
| wrong passphrase | exit 1, "could not open the image" |
| tampered image (one byte appended) | exit 1, checksum differs |
| existing image, Git work tree destination, non-loopback URL, short passphrase, header file not 0600, restore without flag | each refused, exit 1 |
| `--header-file` with a synthetic header | exit 0 |
| restore into a second instance | exit 0. `imported 2, claims_restored 1`, tombstone carried. The target also kept one record of its own: restore merges, so **the drill target must be empty** |
| export unreachable, or not format 3 or 4, after the image was created | exit 1, and the incomplete image is removed (a retry is not blocked) |
| `--from-file` with a synthetic empty export, then verify | exit 0 |
| mounts left behind | none (`hdiutil info`) |

All test images, vaults and servers were removed afterwards.

### Key custody and rotation

- **Passphrase.** At least 6 random words or 20 random characters, generated by the founder's password manager.
- Store it in that password manager, plus one sealed offline copy (paper in a safe place).
- **Not in this Mac's login Keychain.** If macOS offers "Remember password in my keychain", do not accept. The fresh-account drill exists to prove recovery does not depend on this account.
- Never store it in the repository, a note, chat, browser or shell history.
- **Where images live.** On an external disk kept offline, and optionally a second disk off-site. Never in iCloud, Dropbox, OneDrive, Google Drive, a Git work tree, the Obsidian vault or `~/Sovereign/backups` (that folder is 0755 and holds code bundles).
- **Schedule.** One backup before every migration or upgrade, plus one per month while in use. Keep the last 3 monthly and the last pre-migration image.
- **Destroying images.** Delete superseded images on the external disk. That is not secure erasure (R9).
- **Rotation.** Make new images with a new passphrase every 12 months, or at once if exposure is suspected, then destroy the old images. `hdiutil chpass` changes the passphrase of one image file, but copies made earlier still open with the old passphrase. So rotation means new images and old copies destroyed.
- **Verify.** Run `verify` straight after every `backup`, and again on the copy on the external disk.

### Backup now (founder, when approved)

```sh
cd "<canonical project folder>"
bash scripts/encrypted_backup.sh backup --image "/Volumes/<OfflineDisk>/vela-$(date +%Y%m%d).sparseimage" --url http://127.0.0.1:8765
bash scripts/encrypted_backup.sh verify --image "/Volumes/<OfflineDisk>/vela-$(date +%Y%m%d).sparseimage"
```

Add `--header-file` with the running instance's `authorization.header` (0600, in Sovereign's state folder, removed when Sovereign stops; that is the vault's folder unless `SOVEREIGN_DB_PATH` or `SOVEREIGN_STATE_DIR` separates them). Rehearse on the same Mac first with `python3 scripts/backup_drill.py --header-file <that file>`.

### Fresh-account restore drill (checklist)

The goal is to prove that only the image and the passphrase from the password manager are enough. Record counts and times only, never content.

1. **Before.** Note the manifest counts printed by `verify`. Make sure the reviewed source, **including `scripts/encrypted_backup.sh`** (not yet committed), is available to another account: a Git bundle or a clone in a readable location.
2. **Port.** Port 8765 is system-wide. The launcher only serves 8765, and an instance running in the founder's session (even with fast user switching) blocks it. Stop it with its own lifecycle command first, or log the founder's account out.
3. **Account.** System Settings → Users & Groups → add a **Standard** user (admin approval). Allow it to unlock FileVault only if asked. Log in to it.
4. **Inside the new account:**
   - Do not sign in to iCloud.
   - Copy the image from the offline disk.
   - Get the passphrase from the password manager (phone or printed copy, not this Mac's Keychain).
5. **Runtime.** From the reviewed source, run `python3.12 scripts/sovereign-dev.py setup --state-dir "<new empty 0700 folder>"`. Setup needs network for hash-pinned wheels; no model calls happen. Then `start` with the same `--state-dir` and **no keys**. Restore needs no provider.
6. **Restore.** Run `bash scripts/encrypted_backup.sh restore --image <copy> --url http://127.0.0.1:8765 --confirm-trusted-restore`. The target vault is new and empty.
7. **Check.**
   - Restore counts equal the manifest counts.
   - `curl -s http://127.0.0.1:8765/api/export` counts match. Add `-H @<authorization.header>`. Pipe the output to a counting one-liner and never save it.
   - A record forgotten before the backup is still absent.
   - Approved claims show as approved.
   - Saved conversations are back, with the manifest's counts.
8. **Clean up.**
   - `stop`, then delete the drill state folder and the image copy.
   - Log out and delete the drill account, choosing "Delete the home folder".
   - Restart the founder's instance.
9. **Evidence.** Date, macOS version, source commit, image sha256, manifest counts, restore counts and pass/fail go in a review file. No content, paths under the drill account or passphrase.

## 3. Bearer token: threat review (design only, no `src/` change)

### What exists today

- `TrustedHostMiddleware`: Host must be `127.0.0.1` or `localhost`. This blocks DNS rebinding.
- Origin, when present, must be the same origin.
- `/api` writes must be JSON (DELETE excepted).
- `/api` responses are `no-store`.
- *(Before ADR-0019; since 2026-12-31 every route needs a token.)* No authentication. Any local process, **including processes of other macOS users**, can call every route, including `GET /api/export`, the ADR-0014 conversation routes and `POST /api/restore`.

### What a token adds

It refuses callers that cannot read the token:

- other macOS accounts on this Mac, which can reach loopback;
- sandboxed apps that have network access but no access to the state folder;
- browser pages on other `127.0.0.1:*` ports;
- tag or navigation requests (`<img>`, links). These send no Origin header and pass today's middleware. Cross-origin reads are blocked by the browser, but the request still executes.

### What it does NOT protect against

- **Processes of the same macOS user.** They can read the SQLite file directly, read `process.json` and the launcher's state, read the backend's environment (API keys) and memory, drive or inspect the browser, or replace the launcher code.
- Root or an administrator, malware with the user's privileges, a compromised browser, and an unlocked unattended session.

The gate already says it: "Authentication alone does not pass any threshold. Localhost is not isolation."

### Constraints from existing decisions

- **No browser storage.** ADR-0008 §6 bans `localStorage`, `sessionStorage`, IndexedDB, **cookies** and caches. `tests/test_policy_invariants.py` scans the UI scripts for these APIs and `document.cookie`.
- **Cookies ignore ports.** Every `127.0.0.1:*` origin is same-site, so `SameSite=Strict` does not separate this app from a Builder or dev server on another port.
- **Argv is visible.** Command lines are visible to other local users (A17), so the token must never appear in argv, including an `open` URL that carries a long-lived secret.

### Option A: header token in page memory, single-use bootstrap code (recommended)

1. The launcher generates a 256-bit server secret (`secrets.token_urlsafe(32)`). It passes it to the child through an inherited pipe or file descriptor, not argv. It keeps it only in its 0600 state folder, for `status`, `stop` and health.
2. To open the UI, the launcher asks the server for a **single-use bootstrap code** valid for 60 seconds, through `POST /api/session/code`, which requires the launcher secret as its bearer token. It opens `http://127.0.0.1:8765/#code=<code>`. Fragments are never sent to the server or written to access logs.
3. `app.js` reads `location.hash`, immediately removes it with `history.replaceState`, and posts the code to `POST /api/session`. It receives a session token in the JSON body and keeps it **only in a JavaScript variable**. It sends `Authorization: Bearer <token>` on every `fetch`.
4. The server checks every `/api/*` route (including `/api/health`) with `secrets.compare_digest` against its in-memory session set or the launcher secret. Exactly one route is exempt: `POST /api/session`, and it accepts only an unused, unexpired code. A missing or wrong token returns 401 with no detail.
5. Static assets (`/`, `/ui.js`, `/assets`) stay public. They hold no personal data.
6. Add `Referrer-Policy: no-referrer`.

| Property | Behaviour |
|---|---|
| Expiry and rotation | Sessions live in server memory. They end on server restart (which rotates everything), after an idle limit (proposal: 12 h), or on an explicit "lock" action. A code expires after 60 s or one use |
| Reload | The token is lost on reload. The page shows "Locked: run `vela-start.sh open`", which issues a new code. This is the cost of no browser storage. Saved conversations stay on the server, so nothing else is lost |
| Code exposure | The code is visible in `open`'s argv for about a second, to other users. It is single-use and expires in 60 s, and the legitimate page consumes it at once. A stolen and raced code is an accepted residual risk. A variant without argv: the page asks the user to type a short code printed in the terminal |
| Origin/Host | Keep both checks. The token does not replace them: Host still blocks DNS rebinding, and Origin still blocks cross-site writes by a page that somehow obtained a token |
| CSRF | None. The browser never attaches the header automatically |
| Policy test | Passes. No storage API is used. Add a test that every `/api` route except `POST /api/session` returns 401 without the header |

### Option B: HttpOnly session cookie

The launcher opens `/bootstrap?code=…`. The server sets `HttpOnly; SameSite=Strict; Path=/` with no `Max-Age`, then redirects to `/`. Reload keeps working.

It is not recommended:

- It contradicts ADR-0008 §6 ("no cookies"), so it needs an ADR amendment.
- Session cookies are written to disk by browsers that restore sessions.
- Because cookies ignore ports, every `127.0.0.1:*` page counts as same-site. A tag request from another local port carries the cookie, so CSRF depends on the Origin and JSON checks alone.
- `__Host-` prefixed and `Secure` cookies on plain-HTTP loopback depend on browser behaviour. This is unverified.

**Recommendation: Option A.** It meets "bearer token on every `/api` route" literally and keeps the no-storage rule. It is immune to CSRF and does not depend on cookie port semantics. The cost is a re-open after reload. It is a Tier 2 change, with these acceptance tests:

- adversarial: no token, wrong token, replayed code, expired code, token in a query string refused;
- another local user account (or a simulated one) refused;
- an `<img>` GET refused;
- browser flow with reload;
- launcher `status` and `stop` still work.

## 4. Keychain custody: draft PR #33

| Item | State |
|---|---|
| PR | #33 "Propose inactive native macOS credential custody with bounded pipe protocol". **Draft, open**, head `dac8f35`, branch `codex/milestone-keychain`. **Base `codex/reconciled-ui-candidate-20261201`, not `main`** |
| Contents | Three commits on top of `6334010`. ADR "0014-macos-keychain-custody" (Proposed, unactivated). `scripts/sovereign-keychain.c` (native helper, Security.framework). Superseded Swift version. `scripts/sovereign_custody.py` (pipe client, not imported by any launcher). 47 Python fake-process tests plus 30 native fake and compile tests. Review evidence in `docs/reviews/evidence/2026-12-02-keychain-c/` |
| Contract | Fixed service `org.sovereign-os.development.api-credentials.v1`. Accounts `openai`, `anthropic` and `kimi` only. Create-only STORE with an empty trusted-application ACL. LOAD rechecks the ACL before and after reading. One bounded `SOVEREIGN-KEYCHAIN/1` frame over anonymous pipes. Helper hash pinned by the client. Never the `security` CLI, Python or shell as trusted apps |
| Review | Independent PASS for source, compilation and fake transport only (`2faf5bf`). **INCOMPLETE for real custody** |
| Never done | No real Keychain call: persisted ACL, prompt on every read, cancel and deny, locked Keychain, "Always Allow" mutation, duplicate STORE and interrupted create are all untested. No signing. No launcher integration |
| Conflict | ADR number **0014** collides with ADR-0014 saved conversations on the VELA branch. One must be renumbered before either merges |
| Remaining for Threshold 3 | 1) Founder approves a bounded synthetic device test with a cleanup plan (never existing API items). 2) Run it and record evidence. 3) Independent review of the exact C source and built binary hash. 4) Launcher integration (load all selected keys before stopping a healthy instance), reviewed. 5) Founder approves real enrollment. 6) Decide the production direction (signed app with data-protection Keychain). Note: the backend still receives keys as environment variables, so same-user exposure remains (R11) |

## 5. Provider retention (accessed 2026-12-05)

The adapters in `src/sovereign/providers.py` send to:

- OpenAI: `https://api.openai.com/v1/responses`, with **`"store": false`**;
- Anthropic: `https://api.anthropic.com/v1/messages`, **with no `inference_geo`**, so the default `global` applies;
- Kimi: `https://api.moonshot.ai/v1/chat/completions`.

The VELA branch also lists OpenRouter and a local Ollama endpoint. OpenRouter is not covered here and must not be used for private data until it is reviewed.

| Provider | Retention | Training | Zero data retention | Region |
|---|---|---|---|---|
| OpenAI API | Abuse-monitoring logs "for up to 30 days" unless the law requires longer. Responses API application state 30 days when stored. Sovereign sends `store: false` | "Data sent to the OpenAI API is not used to train or improve OpenAI models" unless you opt in | ZDR and Modified Abuse Monitoring "subject to prior approval by OpenAI"; contact sales | Data residency is in a separate guide. Regions, eligibility and this account's setting: **unverified** |
| Anthropic API | Two statements. The privacy article says inputs and outputs are deleted "within 30 days". The API docs say conversation content "is not retained by default", except for Covered Models (Fable and Mythos 5.x), which require 30 days. **Plan with 30 days.** Flagged content up to 2 years. Feedback 5 years | "Retained data is never used for model training without your express permission". The commercial terms bar training on customer content | Legacy ZDR on request through sales, per organization. Not for Covered Models without express authorization | `inference_geo` defaults to `global` (any geography). `us` costs 1.1×. Workspace (at-rest) geo: `us` only |
| Moonshot/Kimi API | **Unverified.** The API help page says data is "used only to fulfill the current API request" and "will not be persistently stored for training purposes". It gives no retention period | API help page: not used to train. The general privacy policy (updated 2026-11-25, operator named as NOVASCENT PRIVATE LIMITED) says user content may train models, but carves out Open Platform enterprise processing. **Conflicting; unverified for this account** | Enterprise customers on request. Excludes Batch, file uploads and operational logs | **Unverified.** None of the pages read (including the `en` and `en-cn` API data pages) names a storage or processing region. Search-result snippets claimed both mainland China and Singapore; these were not confirmed from any page and must not be relied on |

Sources:

- https://developers.openai.com/api/docs/guides/your-data
- https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data
- https://platform.claude.com/docs/en/manage-claude/api-and-data-retention
- https://platform.claude.com/docs/en/manage-claude/data-residency
- https://privacy.claude.com/en/articles/8956058-i-have-a-zero-data-retention-agreement-with-anthropic-what-products-does-it-apply-to
- https://platform.kimi.ai/docs/agreement/userprivacy
- https://platform.kimi.ai/docs/guide/zero-data-retention
- https://www.kimi.com/en/help/kimi-api/api-data-security
- https://www.kimi.com/en-cn/help/kimi-api/api-data-security

### Consumer subscriptions (accessed 2026-12-31)

These are the routes used daily (ADR-0017, ADR-0018), and their terms are weaker than the API's.

| Route | Retention | Training | What the owner must set |
|---|---|---|---|
| Claude Pro or Max | 30 days with model improvement off; **5 years with it on** | Used for training **when the setting is on**, including through Claude Code | Turn model improvement off at claude.ai/settings/data-privacy-controls |
| ChatGPT Plus through Sign in with ChatGPT | **Not stated** for this flow in the four OpenAI pages read. Requests set `store: false` | **Not stated** for this flow. Assume the account's consumer setting applies | Turn off "Improve the model for everyone" in ChatGPT's data controls. Do not treat that as confirmed to cover this route |

Sources: https://code.claude.com/docs/en/data-usage.md, https://developers.openai.com/siwc/token-sharing-open-source, https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference, https://openai.com/policies/sign-in-with-chatgpt-terms/, https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites

**Founder decisions needed:**

0. Whether private data may use the ChatGPT Plus route while OpenAI's terms for it are unstated. Recommendation: Claude first, with model improvement off; ChatGPT for non-sensitive questions until OpenAI says. **Answered 2026-12-31:** the owner turned the training setting off and will avoid ChatGPT here, so private data stays off that route. Importing the owner's history from ChatGPT or Claude waits until the gate has passed.

1. Whether Kimi may receive any private data before Moonshot confirms retention and region in writing. Recommendation: no.
2. Whether to request ZDR from OpenAI or Anthropic, and whether to pin Anthropic to `inference_geo: "us"`. That needs a reviewed adapter change, because it alters the request profile.
3. Re-read these pages before approval. They change.

## 6. Local inference network canary

No local runtime is installed today (A16). Before any local model receives private data, a reviewed run of this procedure is required for each runtime and version:

1. **Install and download while online, then stop.**
   - Record the runtime version and the model file's sha256.
   - llama.cpp: use a local GGUF path, never `-hf` downloads at run time.
   - Ollama: bind `OLLAMA_HOST=127.0.0.1:11434`.
   - Turn off update checks and analytics in each runtime's settings. Ollama's auto-update and LM Studio's analytics options are **unverified**; read their current documentation and record the settings used.
2. **Baseline.** Start the runtime with no prompt. Then run `lsof -nP -a -p <PID> -i` and `nettop -P -L 1 -p <PID>` every 10 s for 5 minutes. Any socket other than the loopback listener is a failure to investigate.
3. **Canary prompts.** Generate a unique marker (`uuidgen`) and send only synthetic prompts containing it, for example `SYNTHETIC CANARY <uuid>: reply OK`. Include one prompt that asks the model to visit `http://<uuid>.invalid`, which tests tool or plugin paths. During and for 5 minutes after, repeat the `lsof` and `nettop` sampling.
4. **Optional stronger checks (each needs founder approval).**
   - A packet capture: `sudo tcpdump -i any -n 'not host 127.0.0.1'` during the run.
   - An outbound firewall such as LuLu (third-party).
   - Wi-Fi off during the run. That shows the runtime works offline, not that it never tries.
5. **Leftovers.** Search the runtime's folders (`~/.ollama`, `~/.lmstudio`, `~/Library/Logs`, `~/Library/Caches`, `~/Library/Application Support/<runtime>`) for the marker with `grep -rl <uuid>`. A hit means prompts are logged to disk. Record where, then delete it.
6. **Pass rule.** No non-loopback socket and no packet to a non-loopback host from the runtime's processes during baseline and canary, plus a known list of files that hold prompts. A loopback endpoint alone is not proof (gate). Repeat after every runtime update.

## 7. Residual-risk register (founder must accept in writing)

| # | Risk | Why it remains | Mitigation now | Acceptance needed |
|---|---|---|---|---|
| R1 | Rollback-journal pages and freed SQLite pages | Deleted rows and old pages can stay in free blocks of the file or the volume. `secure_delete` covers vault pages, not the journal file once deleted or APFS copies | FileVault (A4). `secure_delete=ON` | Forget is not forensic erasure |
| R2 | WAL (Builder ledger) | The ledger uses WAL, which holds recent pages until checkpoint | 0600 files, FileVault | Same as R1 for the ledger |
| R3 | Spotlight | The vault paths are indexed (A9). Content extraction is not verified | Exclude the folders (A9 remediation) | Index metadata may hold file names and times |
| R4 | Time Machine | No destination now. Any future unexcluded destination copies plaintext vaults, outside Forget | Exclusion, or encrypted destination only (A10) | Old snapshots keep forgotten data |
| R5 | Swap, sleep image and memory | Plaintext in process memory can reach swap (encrypted) or the hibernation image (FileVault) | macOS encrypts both under FileVault | Keys and text exist in memory while running |
| R6 | Crash and diagnostic logs | A Python or browser crash report can contain memory fragments. The launcher suppresses access logs | Do not share diagnostics automatically: System Settings → Privacy & Security → Analytics | Review before sending any report |
| R7 | Provider retention | §5: up to 30 days (OpenAI, Anthropic), up to 2 years if flagged, Kimi unknown. Forget never reaches providers | Exact disclosure preview, `store:false` | Anything sent is outside Sovereign's control |
| R8 | Unencrypted exports | `GET /api/export` and browser downloads write plaintext JSON wherever saved (for example `~/Downloads`) | Use only `encrypted_backup.sh`. Delete stray exports | A plaintext export is outside Forget |
| R9 | Backups and Forget | Backups are not reached by Forget. **Restoring a backup older than a Forget brings the item back** in a new vault. Deleting an image is not secure erasure | Keep few images. Destroy superseded ones. Back up again after a significant Forget | Threshold 4 needs a deletion lifecycle across backups |
| R10 | Conversation deletions and backups | A conversation deleted after a backup returns if that backup is restored (ADR-0020). Backups and exports hold full transcripts | Back up again after a significant deletion; destroy older images | Old images keep deleted conversations |
| R11 | Same-user processes | Any process of this macOS user can read the vault, the state folder, the backend's environment (API keys), memory and the browser. The bearer token does not change this | Avoid untrusted software. Agents must not get the credential-bearing environment | No containment against the same user |
| R12 | Obsidian snapshots | One-way exports are user-held copies, outside Forget. An Obsidian iCloud container exists | Export only to a non-synced local folder | Exports already made are never recalled |
| R13 | Stray copies | An old `data/sovereign.db` and many old test databases (A6). `--copy-existing` leaves the original in place | Founder inspects and deletes | Pre-existing copies may hold old data |
| R14 | Plaintext vault at rest | No application-level encryption. Only FileVault protects it while the Mac is off or locked at boot | Threshold 4 decision | An unlocked logged-in session exposes everything |
| R15 | Sign-in files | The ChatGPT sign-in is a 0600 file, not in the Keychain. Same-user programs can read it (R11) | FileVault; owner-only folder outside Git; sign out when unused | A sign-in can be copied by a program running as the owner |
| R16 | Consumer plan terms | Section 5: retention depends on account settings, and OpenAI does not state terms for the ChatGPT route | Both training settings off; exact preview before sending | What is sent may be kept, and for ChatGPT it is unclear how |
| R17 | Port take-over and stalls | After Sovereign stops, another local program could take its port and show a reloaded tab its own page. Many half-open connections can stall the server (ADR-0019) | The page checks that it still talks to the original server before sending text | A stray local program can interrupt, and could imitate the page after a reload |
| R18 | Claude's managed settings | Settings installed by a device profile or an organisation could redirect Claude's own program, and Sovereign does not detect all of them (ADR-0017) | Use only on a personally managed Mac | Not detectable from Sovereign |
| R19 | Hostile backup files | Reading a hostile file of the maximum size could use about 9 GiB of memory (estimate) | Restore and import only files Sovereign made | Availability only |
| R20 | What Forget keeps | Exchanges that rest on a forgotten item but do not repeat it stay (ADR-0015 decision 6). A rewording, translation or hint can remain | The dialog counts them and offers to delete them too | A trace in other words can stay and be sent later |

Acceptance wording for the founder to sign (date, commit):

> "I accept R1–R20 for Threshold 3 use as described in THRESHOLD3-READINESS.md at commit ___."

## 8. Founder checklist

Rule: **nothing in this list passes the gate.** Threshold 3 is passed only when every item is done, independently verified, and the founder approves the threshold explicitly.

**Code (implemented and reviewed 2026-12-31; each needs founder acceptance):**

1. ADR-0007 with section 20: inherited sensitivity.
2. ADR-0019: session token and private vault folder.
3. ADR-0020: backups with conversations. ADR-0014, saved conversations, is reviewed only where these changes touch it.
4. ADR-0021: the readiness check. Keychain (section 4): accept R15 instead, or finish PR #33.

**Repeat when other work lands:**

5. Web search and files: the new routes that send data out, the new tables in backup, restore and Forget, and the token on new `/api` routes.
6. Recall by meaning: Forget, conversation deletion and restore must clear stored vectors, and restricted exchanges must stay out.
7. Local models: section 6 after every runtime update. Run `python -m sovereign.gate` after each change.

**Needs founder approval or action:**

8. Spotlight exclusion of `VELA_STATE` and `OLD_STATE` (A9), then re-check.
9. Time Machine policy: exclusion now, or an encrypted destination only (A10).
10. Confirm "Desktop & Documents Folders" is off and that the FileVault recovery key is stored safely (A4, A11).
11. Inspect and remove `data/sovereign.db`. Decide on old test databases. Run `chmod 700 ~/Sovereign` and `chmod 700 "$VELA_STATE/builder"` (A6, A7).
12. Create the backup passphrase in the password manager, plus an offline copy. Choose the offline disk.
13. First encrypted backup and verify (§2), then the fresh-account drill. Record the evidence.
14. Provider decisions (§5): Kimi for private data, ZDR requests, Anthropic `us` pinning.
15. Local runtime canary (§6), only if a local model will be used.
16. Sign the residual-risk acceptance (§7).
17. Commission the independent Threshold 3 verification and give the final explicit approval.
