# Independent Tier 2 audit request — VELA branch `vela/wp01-identity-usability`

Prepared 2026-12-05 by the builder side. **This is a request, not a findings file.** Under
`docs/engineering/FINDINGS-FORMAT.md` the reviewer authors the findings at
`docs/reviews/<date>-vela-wp01-findings.json`; the builder never edits it. Tests written by the builder are not
independent proof (`docs/DEVELOPMENT.md` step 6).

## 1. Binding

| Field | Value |
| --- | --- |
| Base | `d41826e` (PR #32 head) |
| Head at preparation | `5ce3d6d` — 20 commits, 30 files, +2,264 / −114 |
| **Head to audit** | **The final head after the in-flight work is committed.** On 2026-12-05 the VELA worktree held uncommitted edits to 10 files (`store.py`, `app.py`, `identity.py`, `static/app.js`, ADR-0014, the systems registry, and four test files). Fill in the exact SHA here before dispatch: `________` |
| Backup | `~/Sovereign/backups/vela-wp01-identity-usability-5ce3d6d-2026-12-05.bundle` (sha256 `60f8092947344c69be9fa06ba4833867f6337ad79354b3c2f0ad1a932c35e8fd`) |
| Reviewer | A session independent of the builder; for Tier 2, a different model where available |

## 2. Why this is Tier 2

`DEVELOPMENT.md` Tier 2 triggers present in the diff: personal-state **schema migration** (schema 5 → 6, new
`conversations`, `conversation_turns`, `conversation_turn_refs` tables and tombstone triggers), **deletion** (Forget
and claim deletion must purge dependent conversation content; per-conversation Delete; per-message Remove),
**recovery** (trusted restore deletes every saved conversation; backups exclude conversations), **disclosure/relevance**
(ADR-0004 A1: 16,000-character messages, retrieval on the first and last 1,000 characters), and a **model contract**
(identity v2, ADR-0013).

## 3. Governing documents

`AGENTS.md` (Code Review Rules), `ARCHITECTURE.md` §14, `docs/SECURITY-GATE.md`, ADR-0003, ADR-0004 (Amendment A1),
ADR-0006, ADR-0008, ADR-0013, **ADR-0014 (PROPOSED)**, `docs/design/VELA-DESIGN-SYSTEM.md` §6–§7 (founder decisions of
2026-12-04/05 and the same-model second review, which is **not** independent), `SECURITY-COMPLETION-REGISTER.md`
("Coordinated D15 then A2 contract").

## 4. Focus questions (candidates to hunt and try to disprove; not findings)

1. **Migration 5 → 6.** Chained migration from every supported schema; invalid-input rollback; old software refuses
   schema 6 (builder check 2026-12-05: `d59c1c8`, the founder's 8765 build, has `SCHEMA_VERSION = 5` and raises
   "newer than this software supports"; reproduce it). A migrated vault can therefore never go back to the 8765
   build, which is why `vela-start.sh` works on a copy. A documented reversal path:
   `AGENTS.md` requires one and Git revert is insufficient. Is a protected pre-migration backup produced or required?
2. **Forget reaches conversations.** Do the tombstone triggers purge every turn, ref, title and pending reply that
   derives from a forgotten record or deleted claim, in the same transaction, including when bypassing the HTTP layer
   (raw connection DML)? Can a stale tab or an in-flight streamed completion re-insert a purged turn after Forget
   (stale-completion fencing)?
3. **Manual titles.** Clearing any message clears the manual title. Check every path (Forget, Remove, claim delete,
   restore) and whether an automatic title can still quote forgotten text.
4. **Backups and restore.** Format 3 unchanged and conversations excluded: confirm that export is still coherent and
   restorable, and that trusted restore deletes all conversations atomically. Untrusted import leaves them alone and
   adds no tombstones.
5. **Authority.** Conversation text and model replies must never become approved MemoryClaims or raise authority
   (`AGENTS.md` Memory authority). Check every new route.
6. **ADR-0004 A1 within `v0`.** `AGENTS.md` says a relevance change is a new `policy_version` and a disclosure change.
   A1 keeps `sovereign.context.v0` on the argument that only messages over 2,000 code points change. Verify the
   truncation fingerprint and context token still bind the exact bundle, and that a long message cannot admit records
   the preview did not show. Rule on whether `v0` is acceptable.
7. **Ordering vs the register.** The completion register says D15 precedes A2. The founder chose saved conversations
   on 2026-12-05 before D15. State any concrete risk this ordering creates (sensitive-lineage text persisted in
   transcripts), without relitigating the decision.
8. **Bounds.** Finite pages and turns; no unbounded list or history hydration (compare Issue #14).
9. **UI.** No browser storage (policy test); no `innerHTML` of stored text; Builder view is read-only; the theme file
   beside the vault holds no content.
10. **Identity v2.** The system prompt names VELA and Sovereign; confirm it adds no new disclosure of vault content.

## 5. Evidence to run (disposable environment, synthetic data only)

From `sovereign-os/sovereign-os 3/` with the test environment `~/Sovereign/vela-test-env`:

```sh
PYTHONPATH=src ~/Sovereign/vela-test-env/bin/python -m pytest -q
PYTHONPATH=src SOVEREIGN_TEST_PORT=8790 ~/Sovereign/vela-test-env/bin/python -m pytest -q tests/browser
git diff --check d41826e..<head>
```

Never start, stop or connect to the instance on 127.0.0.1:8765, and never open a non-synthetic vault.

## 6. Reviewer prompt (copy into the independent session)

> You are the independent Tier 2 reviewer for Sovereign. Audit `vela/wp01-identity-usability` at exact head `<SHA>`
> against base `d41826e`, in the repository at `~/Sovereign/candidate-d41826e` (canonical project
> `sovereign-os/sovereign-os 3/`). Read `AGENTS.md`, `docs/engineering/FINDINGS-FORMAT.md` and
> `docs/reviews/2026-12-05-vela-audit-request.md`. Follow the five Tier 2 phases. Hunt the whole surrounding
> implementation, not just the diff. Validate only with synthetic data in a temp directory; never touch port 8765.
> Write `docs/reviews/2026-12-05-vela-wp01-findings.json` in the shape of `findings.schema.json`, with a verdict of
> PASS, CONDITIONAL or FAIL. Mark any claim without a source trace `needs_validation`.

## 7. After the audit

Builder appends `builder_response` entries only. Re-audit the exact remediation head. Founder approval of ADR-0014
and the branch follows; only then point any non-disposable vault (including the Threshold 2 project vault) at schema 6.
