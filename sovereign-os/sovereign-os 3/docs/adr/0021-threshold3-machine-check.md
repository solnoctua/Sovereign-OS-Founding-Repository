# ADR-0021 — A read-only Threshold 3 check for the owner's machine

- Status: **PROPOSED.** It reads security posture and changes nothing; its results still need independent review.
- Date: 2026-12-31.
- Decision owner: founder.

## Decision

`python -m sovereign.gate` reports each Threshold 3 machine requirement as PASS, FAIL, UNKNOWN or MANUAL, with one
sentence and a fix where there is one. It exits non-zero on any FAIL or UNKNOWN. It uses the standard library and stock
macOS tools, never opens the vault, writes nothing, and prints no key value or content. A probe that errors, times out
or answers in an unrecognised form is UNKNOWN. **It does not open the gate**; only the owner's explicit approval after
independent review does.

Its token probe is one GET to `127.0.0.1` with no token, reading only the status code and one header. PASS needs a 401
**and** proof that Sovereign sent it: the answer to a random challenge, computed with the secret in the owner-only run
file, which is never sent. Any other program that answers gives UNKNOWN. This adds a third stated
exception to the network-import tripwire in `tests/test_policy_invariants.py`, limited there to that one request.

## Why

The 2026-12-05 audit was done by hand and goes stale. A repeatable check lets the owner see the current state without
giving anyone access to the machine or publishing its results.

## Limits

- It shows the state at one moment, as seen by one user. It cannot detect every sync tool, macOS access lists (ACLs),
  keys in other processes or files, or copies of a vault elsewhere. It tests the token on one route only.
- Provider keys are looked for in the usual zsh, bash, csh and fish startup files (with `ZDOTDIR` and
  `XDG_CONFIG_HOME`) and the project's `.env` files, as plain assignments. Files those load, and keys built from
  pieces, are not found.
- A backup counts only if its name holds its date (`vela-YYYYMMDD.sparseimage`) and it matches the `.sha256` file that
  the backup script writes last. The age comes from the name, which a person can change. The image is not opened, so
  its content and the passphrase are not checked; `encrypted_backup.sh verify` does that.
- A Spotlight privacy entry cannot be read without administrator rights, so that choice stays UNKNOWN; a `.noindex`
  folder can be confirmed.
- With no Time Machine disk the check passes, although a future disk would copy an unexcluded folder.
- `tmutil` must name the vault folder itself in its answer. An answer about another folder is UNKNOWN.
- Apple does not promise its tools' output wording. A change gives UNKNOWN, not PASS.
- Its default vault path must match the application's.

## Validation

`tests/test_gate.py` covers pass, fail and unrecognised answers with simulated tool output. It has **not been run on
macOS**; the first run on a Mac decides whether the expected wording is right. To undo this decision,
delete the module and its tests.
