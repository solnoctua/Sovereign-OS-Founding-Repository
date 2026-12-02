# Content-free refusal of unreadable vault text — Issue #15

Status: implementation candidate; independent Tier 2 review and founder acceptance pending. Baseline: `63340109a8697b33828d589f5e56c0c8ddfcef2b`. The Security Gate remains NOT PASSED.

## Requirement and boundary

SQLite accepts TEXT values that are not valid UTF-8 through an ordinary SQL connection. Python's default SQLite decoder then raises an exception quoting the stored value. A synthetic baseline reproduction confirmed this for memory listing, Forget preview and Forget; their HTTP requests returned 500. Export already returned a content-free 409 through the existing validity scan. [Issue #15](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/issues/15) tracks both disclosure and recovery problems.

The narrow repair installs one strict, content-free text decoder on both kinds of Sovereign vault connection: migration and normal operations. Invalid text raises `VaultTextUnreadable`, a SQLite database error with a fixed message and no attached decoder exception. The app returns a fixed 409. Existing export/migration validity checking still reports `unreadable_rows`, with counts only. No malformed bytes are replaced, ignored or converted into accepted text.

Affected files: `store.py`, the dedicated `app.py` handler, adversarial tests and this record. No schema, trigger, backup format, sensitivity policy, provider call site or memory-authority rule changes. Existing transactions continue to roll back failed writes. A read failure does not authorize recovery or a different Forget operation.

## Acceptance and residual risks

Tests must cover malformed source content and metadata, claims/history and tombstones, direct exceptions, HTTP responses, a real server's stderr, unchanged valid Unicode, write rollback and migration/export refusals. All fixtures are synthetic temporary files. Provider calls must remain absent on a failing context request. Required storage/compiler/conversation regressions and independent hostile cases remain part of the review gate.

This addresses the content-leaking decoder failure and replaces its unhandled HTTP error. It does **not** recover a damaged vault or make an affected record forgettable. Reads that touch malformed text still fail; unrelated operations retain their existing behavior. Offline recovery, Issue #14 history bounds, Issue #16 restore fan-in, Issue #17 oversized metadata, device authentication, encryption and backup safety remain separate work. No claim is made about malicious schema changes, custom logging that captures local variables, or external programs reading/logging the database.

Rollback: revert the source change. No migration is needed; reverting restores the prior unsafe error behavior and is unsuitable as a security acceptance step. No issue is closed by writing this document.

## Builder verification — 2026-12-01

On Python 3.12.14 / SQLite 3.53.1, with `PYTHONPATH=src` selecting this candidate: **29 focused tests**, **718 adversarial tests** and **1,192 full-suite tests including 108 real Chromium scenarios** passed. The full suite used the isolated test port 28915. Compileall and `git diff --check` passed. One existing Starlette TestClient/httpx deprecation warning was emitted per pytest run. The source-bound [evidence index](../reviews/evidence/2026-12-01-unreadable-text/validation.json), [baseline reproduction](../reviews/evidence/2026-12-01-unreadable-text/baseline.json) and [source hashes](../reviews/evidence/2026-12-01-unreadable-text/source-hashes.json) distinguish builder evidence from pending independent review. Linux CI, private vaults, device security, backup recovery and live provider calls were not tested. The native visualization checks were not repeated because no renderer code changed.
