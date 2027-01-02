# Brief for auditing Sovereign's application code

Requirements and accepted limits only. Nothing here says that a requirement is met: that is what the audit is for.

## What must hold

- `CONSTITUTION.md` and the accepted ADRs in `docs/adr/` are the requirements. A PROPOSED ADR says what its change must do.
- **Disclosure.** Personal content leaves the process only through `providers.generate`, called from one place in
  `app.py`, and only under an approval of exactly what is sent or of that conversation. Sensitive items, and anything
  that inherits sensitivity, never leave. Local routes call no outside service.
- **Forget and delete.** What is forgotten is gone from every place the program controls: records, claims, saved
  exchanges that used or repeat it, titles, indexes, vectors and open screens. What the screen says was removed is what
  was removed.
- **Memory authority.** A claim counts only when it is approved, supported and its evidence is complete. Import, restore
  and edits never raise authority or lower sensitivity.
- **Restore and export.** An ordinary import cannot delete or approve. A restore that fails leaves the vault as it was.
- **Local boundary.** Every `/api` route needs the token except the one that opens a session. Nothing listens beyond this
  computer unless the person turned on phone access.

## Accepted limits: report only if the code is worse than stated

- `docs/SECURITY-GATE.md`, "Missing security and reliability protections" and the residual risks it names. The Security
  Gate is NOT PASSED, and only made-up data is in use.
- Forget does not reach exports already made, backups, provider copies or the operating system's own copies.

Most useful: a probe that builds a small vault with made-up data, does what a person would do, and shows the broken promise.
