# ADR-0019 — A token on every API route, and a private vault folder

- Status: **PROPOSED.** A security boundary (Tier 2): needs an independent adversarial review before merge. It does not
  pass the Security Gate, and authentication alone passes no threshold.
- Date: 2026-12-31.
- Decision owner: founder.
- Follows Option A of [the threat review](../engineering/THRESHOLD3-READINESS.md) (section 3). Keeps ADR-0008 §6: no
  browser storage and no cookies.

## Decision

1. **One check for every request.** Anything at or under `/api`, registered or not, needs
   `Authorization: Bearer <token>`, compared in constant time; otherwise 401. The token is a page's session token, or the
   run secret of decision 2, which the backup script uses. The only exemption is
   `POST /api/session`, which opens a session and needs a one-time code instead. The check reads the same path as the router, whatever `root_path` is and also when the app is
   mounted in another, never one rebuilt from the `Host` header, which a caller controls. WebSocket connections pass
   the same check (there are none today). `Host` must be `127.0.0.1` or `localhost` with the
   port the server is on. An `Origin`, when sent, must be exactly `http://` plus that `Host`: another port, scheme or
   spelling of this computer is another origin.
2. **The secret.** The launcher makes a new 256-bit secret at every start. An app created without one makes its own, so
   it is never open. No setting or environment variable turns the check off. The secret is never in argv, an address or
   a log. It is written only to 0600 files in the private folder: `server.json` for the `open` command, and
   `authorization.header` for `encrypted_backup.sh --header-file`. Both are removed when the server stops.
3. **Opening the page.** A one-time code is signed with the secret (HMAC-SHA-256), lasts 60 seconds and works once. It
   travels in the link's fragment, which browsers do not send. The page removes it from the address at once and trades
   it for a session token kept in a JavaScript closure. Failed codes are not counted: a code carries a 256-bit
   signature, so guessing is hopeless, and a limit would let any page or program keep the owner out. Sessions live in server memory, end after 12 idle hours or when the server stops, and number at most 32.
4. **Difference from the review.** The review had the launcher request a code from the server. Here the holder of the
   secret signs one itself. That needs no second endpoint and no network client in the application package.
5. **The vault.** The default is `~/Library/Application Support/Sovereign.noindex/sovereign.db` on macOS and
   `~/.local/share/sovereign/sovereign.db` (or `$XDG_DATA_HOME`) on Linux: folder 0700, file 0600, outside every Git
   worktree. `SOVEREIGN_DB_PATH` still overrides it, but not to a place inside a Git worktree. Start is refused, before the vault is opened, if the folder, the
   vault or a side file is a link, belongs to someone else, or is open to group or others.
6. **An earlier `./data/sovereign.db`** stops the first start until the person chooses `--copy-existing` (one SQLite
   snapshot, checked, original untouched) or `--start-fresh`. What a killed copy leaves is removed at the next start.
7. Every API write states its size and is bounded: 8 MiB, or the backup limit for import and restore. Chunked bodies
   are refused. `Referrer-Policy: no-referrer` and `Cross-Origin-Opener-Policy: same-origin` are sent. The launchers bind only `127.0.0.1`, and the app refuses a
   request that arrived on any other interface.
8. `sovereign.app:app` no longer exists: importing the module opened a vault. Use `create_app()`.
9. **The page checks who answers.** The link carries, beside its code, a key made from the secret for that code. The
   page never sends it, and accepts a session only when the answer is signed with it, so a program that took the port
   cannot unlock the page, not even with an old link. When Sovereign stops, any program on the computer, even another account's, can take
   its port, and an open tab would hand it the next message. So before each request the tab sends a random challenge to
   `/api/session/proof`, and only the server that opened the session can answer it, with a key given to the tab once.
   A wrong answer locks the page and nothing is sent. This costs one small local request per request.
   A tab closed while a change waits for that answer asks before it closes, because the change is not sent yet.
   One read is exempt from the challenge, not from the session token: `GET /api/changes`, which pages ask for every few
   seconds (ADR-0014, repairs of 2027-01-02). Its answer is one number and the request carries no content. It does not count as
   use, so an open page that nobody touches still locks after its idle time. A program that took the port could answer it
   with a false number; the page then reads again, and that read is challenged.
10. **One server per vault folder and state folder,** held by file locks taken before anything is copied or cleaned up, so `open` always means that one. Closing the terminal stops
    the server like Ctrl-C and removes its run files; under `nohup` it keeps running.

## What a reload costs

A reload, a new tab or a server restart locks the page. The locked screen says what to do: press Enter in the terminal
where Sovereign runs, or run `python -m sovereign open`. Pasting a link into the locked tab also works.

- **Lost on reload:** the unsent draft, a reply still arriving, conversation approvals (ADR-0016) and model choices.
- **Kept:** saved conversations and memory, which are on the server.
- **When a session ends without a reload,** the tab locks in place and keeps its draft and conversation. A refused read
  is repeated after unlocking. A refused change is reported, never repeated by itself.

A "leave this page?" prompt for drafts was considered and left out, because it would also appear on every ordinary
close. The one in decision 9 appears only in the moment a change is on its way.

## Limits

- **No protection from the owner's own processes,** an administrator or a compromised browser. They can read the
  secret, the vault and this process's memory.
- The browser's launch command can show a code to other accounts for a moment, and the first navigation may be in
  browser history. The code works once, for 60 seconds. Someone who wins that race gets a session, and the owner sees
  "already used". Someone who only sees the link's key could, after a stop, imitate Sovereign to a page that is given
  that same old link again. Tabs already open are not affected: their own key is never in a link.
- **Another program on the port after a stop.** Realistic attacker: another account on the same computer, or a program
  of the owner's own, waiting for Sovereign to stop. Two gaps remain. If the server stops in the milliseconds between
  the answer and the request, that one request can go to the program. And a tab *reloaded* or opened while the other
  program holds the port shows that program's page, which can imitate Sovereign and ask for text. The terminal is the
  reliable sign: type into a page only when its link came from a running Sovereign.
- A local program without a token can hold about as many half-open connections as the process may have files open, and
  the server then stops answering until they close (seen with a limit of 256). uvicorn has no header timeout, and its
  `limit_concurrency` would refuse the owner as well. Nothing is disclosed or lost.
- After a forced kill (`kill -9`) or power loss the run files stay. Their secret opens nothing: each start makes a new one.
- The page has its own HMAC-SHA-256 (about 40 lines), because browsers may offer `crypto.subtle` only on HTTPS pages.
  It is not constant-time; the values it compares are one-time and stay in the page. An answer that another program
  refuses with 401 still reads "This session ended".
- `sovereign-dev.py` keeps its own process record and does not take these locks.
- Permission bits are checked, not macOS access control lists. The vault is not encrypted by Sovereign.
- An earlier vault left in `./data` keeps its old permissions and is outside Forget until the person deletes it. Its
  saved theme is not copied.
- There is no "lock now" button. Stopping the server ends every session.

## Validation

- `tests/adversarial/test_access.py`: every registered route, unknown and later-added paths; missing, wrong, query and
  cookie tokens; replayed, expired and forged codes; many wrong codes; root path and mounting; WebSockets; server proof; idle end; crafted Host; other interface; body sizes.
- `tests/test_private_start.py`: folder and file refusals, the earlier-vault choice, consistent and killed copies, simultaneous
  starts, a closed terminal, and the real `python -m sovereign` and `sovereign-dev.py` processes.
- `tests/browser/test_access_ui.py`: locked screen, one-time link, reload and reopen, ended session, export, another
  local origin, a hostile page that floods codes, another program answering on the port
  or to an old link, unlocking without `crypto.subtle`, and the HMAC against Python's.
- Not verified: macOS itself (tests ran on Linux), a second real user account, and Safari or Firefox.

## Reversal

Revert the change. The vault format is unchanged; point `SOVEREIGN_DB_PATH` at the vault in the private folder.
