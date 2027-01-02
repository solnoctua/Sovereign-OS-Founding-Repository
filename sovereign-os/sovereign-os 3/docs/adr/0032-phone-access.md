# ADR-0032 — Sovereign from a paired iPhone, and replies that finish without the page

- Status: **PROPOSED.** An authentication boundary and remote exposure (Tier 2). Needs an independent review and the
  founder's approval before merge. It does not pass the Security Gate: synthetic or non-sensitive data only, on the
  phone too.
- Date: 2026-12-31.
- Decision owner: founder. On 2026-12-31 the founder asked for access from an iPhone and said yes to building this
  first stage with Tailscale.
- Builds on [ADR-0019](0019-local-session-token.md) and changes three of its rules: the one address it answers on
  (decision 1), the only exempt route (decision 1), and that a closed page ends its reply. The one-number read of ADR-0019 decision 9 is the same on the phone.

## Decision

1. **The vault stays on the computer.** The iPhone shows the same page. Nothing is hosted elsewhere or copied to it.
2. **The way in is Tailscale Serve**, run on the same computer. The listener stays `127.0.0.1`. Tailscale encrypts
   between the two devices, holds the HTTPS certificate and forwards to the listener. Funnel, its public variant, is
   refused by the setup command and again on every request.
3. **One exact extra address.** It is off until `python -m sovereign phone on` writes the address and the Tailscale
   account to `phones.json` (0600, in the private folder). A request there needs the exact `Host`, HTTPS, the account
   header that Serve writes after removing any the caller sent, and a matching `Origin` when there is one. On the
   computer's own address, a request with proxy headers is refused, so another forwarder does not bypass these rules.
4. **Two locks.** Being in the Tailscale network is not enough. A phone is paired with a QR code (one use, five
   minutes, signed with the server's secret), which makes a passkey. Each unlock is a new signature that requires Face
   ID, Touch ID or the passcode. The computer stores only the public key.
5. **Phone sessions are their own kind.** They work only on the phone address and end after 30 idle minutes, after 12
   hours, or at the next request once the phone is removed. The launcher's secret and one-time links do not work there.
6. **Only the computer pairs, lists and removes phones,** in a terminal. No route does it.
7. **Export, import and restore are refused on the phone,** because each moves the whole vault at once.
   In local-only mode every phone request is refused (ADR-0028).
8. **A reply that will be saved belongs to the server, not to the page.** Closing, reloading or locking no longer
   cancels it. It is saved under the same conditions as before. A page can follow it again from its first word
   (`GET /api/replies/{turn}`), unless something it rests on was forgotten meanwhile. What was only considered for it
   and forgotten since is left out of what a joining page gets. Stop, Forget and deletion in the page now tell the
   server to stop it (`DELETE`). A reply written from an exchange that a Forget has kept since is not saved or shown
   either: it could repeat what was removed, and that text is gone, so nothing can compare them. The cost: such a reply is lost even when it repeats nothing. And deleting a conversation stops every reply being written for it. At most 8 run at
   once. Its text is in memory only while it runs. Stopping Sovereign
   ends every reply, and one that was not complete is not saved.
9. **Starting by itself.** `python -m sovereign service install` writes one launch agent for this account. It holds
   switches and paths, never a key. `--keep-awake` stops a plugged-in Mac from idling to sleep while Sovereign runs.
10. **Not tied to this Mac.** Pairings are not part of the vault or its backup. On another computer: restore the backup,
    sign in, `phone on`, and pair again.

## Why this shape

- **No passkey library.** Only ES256 without attestation is accepted, whose encoding is fixed, so the check is short.
  The signature check itself is `cryptography`'s. `segno` draws the QR code. Both are in the optional `phone` extra;
  without it the phone address stays off.
- **Rejected: a public address or a rented server** (exposes the login page, or puts the vault on someone else's
  machine); **a password** (can be guessed, phished or reused); **a long-lived cookie** (ADR-0008 §6, and it would open
  Sovereign to anyone holding the unlocked phone).

## On the Home Screen

Added from Safari, the page opens as an app: its own icon and window, without Safari's bars (`static/app.webmanifest`).
It is the same page at the same address, so it uses the same passkey and needs no second pairing. A pairing QR code
opens in Safari; afterwards the icon works too. There is no service worker and no offline copy: with the computer asleep
it cannot open. The page, which loaded no pictures before, may now load them from its own icon folder and nowhere else.

## Limits

- **Phone and computer sessions have separate places,** so many unlocks on a phone never end the computer's session.
- **A request made through the API without streaming,** or without a turn id, is not saved by decision 8 and cannot be joined. Since
  2027-01-02 a Forget, a deletion or a new restriction ends it like any other. Stop does not reach one without streaming, and it does not
  count towards the limit of 8. The page always streams.
- **An unlocked phone with an open page is open** for up to 30 idle minutes.
- **A passkey syncs** through iCloud Keychain to the owner's other Apple devices. Removing a pairing removes it for all of
  them. It is not proof of one physical phone; the Tailscale network limits which devices can connect.
- **Tailscale is trusted** to say which account a request comes from and to decide who joins the network. If it were
  wrong, the passkey still stands. Its control service sees device names and connection metadata, not content.
- **The computer's Tailscale name becomes public** in certificate transparency logs.
- **Another account or program on this computer** can forge the headers. It gains nothing: it already reached the
  listener, and it has no passkey.
- **A page reloaded while another program holds the port** can be imitated, as ADR-0019 says for the computer. Pairing is
  checked with the link's key; an unlock is not, because the phone keeps nothing to check with. A stolen answer opens
  nothing: it signs one challenge, once.
- **The Mac must be awake and online,** and the server running. Closing the lid puts it to sleep.
- A Forget on the computer reaches a page open on the phone within about four seconds, if the phone is awake and connected.
  Otherwise the old text stays on its screen until it can ask again.
- If Stop cannot reach the server, the reply can still finish and be saved. The page says so, and Retry and Remove check
  first: a saved reply is shown instead of asked for again, and Remove deletes it (a saved
  regeneration is shown first, because it replaced the reply before it). A reply saved just before Stop arrived is
  shown as saved. Only the page that is still open can do this; after a reload the vault is what it shows.
- A reply is lost if the server stops while it is being written.

## Validation

- `tests/test_phone_access.py`: every header, address, session, code and signature substitution above; damaged and
  exposed files; removal from another process.
- `tests/test_replies.py`: a real server; the page gone, joined twice, stopped, stopped first, forgotten, bounded.
- `tests/test_phone_setup.py`: the commands with stand-ins for Tailscale and launchd.
- `tests/browser/test_phone_ui.py`: Chromium at iPhone size, with a virtual passkey and an HTTPS forwarder that behaves
  as Tailscale 1.106.8's source describes.
- **Not verified:** a real iPhone or Safari, real Tailscale, launchd, `caffeinate`, or anything else on macOS.

## Reversal

`python -m sovereign phone off` and `service remove`, then revert. The vault format is unchanged.
