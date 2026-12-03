# Offline Builder 1 compiler candidate

This is structural implementation under the focused operational milestone, based on `63340109a8697b33828d589f5e56c0c8ddfcef2b`. It implements the preserved revision-4 pipeline and emits `sovereign.devcontext.v1`. The four defects from independent review of6623163 are independently accepted fixed at706a43e; it remains an unaccepted candidate; **full AT-1–AT-23 acceptance is not yet established**. This guide does not ratify the archived specification, ADR-0009, benchmark protocol or any runtime permission.

Run from this canonical project directory with CPython 3.11–3.13 and Git >=2.24, without installing the package:

```sh
python -m devcontext --help
python -m devcontext --task 'Explain Vault.delete in src/sovereign/store.py; preserve ADR-0003.' --rev 63340109a8697b33828d589f5e56c0c8ddfcef2b
python -m devcontext --task-file /absolute/task.txt --rev COMMIT --candidate CANDIDATE --format json --out /absolute/new-output.json
```

Only intentionally non-sensitive tracked Sovereign source is authorized. The tool does not establish that arbitrary repositories, branches or forks contain safe data. Pattern checks are a backstop, not a privacy scanner. No personal vault, production Context Compiler, database, model, agent adapter, network client, persistent index or cache is used. The only subprocess helper runs bounded local Git plumbing with transports/hooks/external diff disabled. This is not OS isolation or an approved cloud disclosure.

The target and optional candidate are resolved once. Content comes from pinned blobs; working-tree/bare/version observations are outside the fingerprint. The compiler reports scoped decision rows and conflicting status verbatim. All findings remain `recorded; ownership not verified`; it cannot authenticate reviewers or turn `accepted` into technical closure. It never runs suggested tests. A fingerprint approves nothing. Live issues/PR status requires a separate dated Builder 0 handoff.

Defaults follow all thirteen archived proposed technical choices: local deterministic Git only; no personal rendering/token reuse; root-level `devcontext` CLI; exact archived fixed quotas and configurable output/items; no GitHub snapshot/development vault; defer noisy V1.1 conflict checks; dirty state observed; Tier 2 review; benchmark choices separate; findings ownership unverified; CommonMark parser test-only; Linux/macOS Python 3.11–3.13/Git >=2.24. These are implementation defaults under the new direction, not evidence that the founder historically approved every D-1–D-13 item.

Exit codes are 0 produced, 1 internal, 2 arguments/task/output destination, 3 required Git/root/instruction input missing, 4 mandatory evidence cannot fit/be read, 5 unsafe repository or Git resource limit, 6 disclosure refusal. No stdout is emitted on an error. `--out` creates only a new file outside the repository, with an existing parent, and refuses existing files/dangling links. Errors contain no Git stderr or quoted repository content.

Bounds: 49,152 output bytes by default (16,384–262,144 configurable), 40 items (1–200), 8,192 reserve/core, 2,048-byte normal windows, 262,144-byte blobs, 5,000 listed tree entries/run, 64 MiB fetched blob bytes, 30 seconds/call and 120-second Git deadline. Single overlong mandatory lines retain exact bytes; optional overlong lines are excluded. Mandatory evidence cannot be silently removed. Canonical pruning uses the independent acceptance order before adding local observations.

## Reproducible demonstrations

Generate each at the full baseline SHA above, using a new outside-repository destination (JSON or Markdown):

1. `Explain Vault.delete and Vault._forget_plan in src/sovereign/store.py. Preserve ADR-0003.`
2. `Explain provenance navigation in src/sovereign/provenance.py and tests/test_provenance.py.`
3. `Plan SB-2b from docs/second-brain/OBSIDIAN-PROJECTION.md; preserve ADR-0005 scope.`

Actual JSON/Markdown outputs and fingerprints are in the coordinating workspace's `work/milestone/compiler-demonstrations/`, source-checked by the test validators. Those are current-baseline context demonstrations, not benchmark runs or accepted engineering outcomes. Exact historical fixtures remain pinned at `99f3026`, `3740119`, `eeed753` and T2's commits; the archive and freeze tooling are unchanged.

## Verification and remaining acceptance

Independent review of `6623163f3a3bad1903b4b5d4fae9bdff26267c4b` was **FAIL**: obsolete candidate evidence, a per-tree instead of per-run entry cap, an omitted directory CODEOWNERS rule, and a brittle wrapped-help test. The exact old suite returned 50 passed / 1 failed. Original reviewer-owned findings and probes are preserved in [the evidence bundle](../docs/reviews/evidence/2026-12-02-builder-compiler/builder-findings.json).

The follow-up repairs target those four findings: changed non-governance paths select candidate evidence without falling back to deleted/unreadable target content; governance stays target-pinned; tree counts accumulate across uncached listings; directory ownership patterns cover descendants; help assertions accept whitespace wrapping while requiring every exit code. Seven additional cases include modified/deleted/type-changed source, removed symbols, target governance, aggregate limits, cache accounting and mandatory ownership bounds. The repaired local suite returned **58 passed, zero skips**, on macOS/CPython 3.12 with the full test-only validators. A separate [independent delta review](../docs/reviews/evidence/2026-12-02-builder-compiler-delta/builder-delta-findings.json) then repeated58 tests in37.57 seconds and14 additional hostile case groups, accepting all four findings fixed at `706a43e`. The original FAIL record remains intact. This scoped PASS is not full AT acceptance. [Repair response](../docs/reviews/evidence/2026-12-02-builder-compiler/REPAIR-RESPONSE.md).

`tests/devcontext/test_compiler.py` exercises real Git and synthetic repositories. Runtime code has no dependency beyond the standard library/Git. Test-only `jsonschema==4.23.0` and `markdown-it-py==3.0.0` were downloaded from official PyPI into a separate disposable test directory; dependency wheel versions/hashes and commands are recorded in the coordinating workspace's `work/milestone-builder-test-runtime/receipt.json`. No project/runtime dependency was changed. Validator-specific tests explicitly skip if these tools are absent; a default pytest pass with those skips is **not** complete AT-10/AT-14 evidence.

The targeted run uses the disposable test tools, with no skips on CPython 3.12/macOS. Coverage includes real Git and exact citations/fingerprint/schema; historical ADR conflicts, Issue #15 references and T2's candidate map; bare/dirty/repacked/Unicode clone determinism and unrelated history; preflight and actual partial-clone missing-object refusal; hostile hooks/replace refs, minimum version, deadline/output/tree/blob caps; metadata and credential disclosure; symbol windows/UTF-8/exact-line bounds; mandatory refusals/outlines; safe output creation and failed-write cleanup; full external CLI error codes; 1,000 definitions and finalization reasons; 49,152/49,158-byte real-source observation fixture with identical default pruning; malformed review fields; and candidate overflow/ambiguous merge base. Seven clearly new lexical regression statements exercise historical source without pretending to reconstruct AT-15 gold.

Clean removal compatibility: the earlier 1,055 non-browser run remains historical evidence. A fresh full run at `2922fb9` physically removed both `devcontext/` and `tests/devcontext/`: **1,163 application tests passed, including 108 browser cases, zero skips**, in 163.83 seconds (one existing warning). Both directories were restored in `finally` and the worktree was verified clean. [Removal evidence](../docs/reviews/evidence/2026-12-02-builder-removal.json). This establishes application removal compatibility, not full compiler acceptance or OS containment.

Remaining full-acceptance limits:

- The [observed six-cell CI matrix](../docs/reviews/evidence/2026-12-02-builder-matrix-ci.json) passed **58 tests in each Linux/macOS Python 3.11–3.13 cell with zero skips/failures/errors** at publication head `2922fb9` (merge test `13b8d1d`). These are the same 58 tests across environments, not 348 unique cases. Git 2.56.1 was observed in every cell; actual minimum Git 2.24 remains untested. Each Python 3.13 cell reports 140 existing `re.split` positional-argument deprecation warnings. The workflow includes test-only schema/CommonMark validators and rejects empty, skipped or failed suites. The [frozen workflow supplement](../docs/reviews/evidence/2026-12-02-builder-workflow-supplement/) preserves a self-contained hostile probe, original fixture and independent configuration review; the earlier delta evidence snapshot is retained unchanged.
- AT-15 original nine **exact** natural-language statements are not recovered in the archived summary table. Recover them if available; the seven new clearly labeled cases are structural regressions, not historical or held-out gold.
- A 1,000-reason test directly stresses actual finalization, following the archived F-15 test seam. It does not claim a 1,000-anchor task is admissible (intake caps anchors at 32).
- Byte/entry/time cap tests combine real subprocess/oversized-file fixtures with direct threshold injection for aggregate bytes and a 5,001-entry listing. They do not demonstrate physical 64-MiB memory exhaustion or OS containment.
- The three demonstration packages and all release claims need independent exact-head review. CODEOWNERS pattern coverage, candidate deletion/type changes, untrusted-object edge cases and every deterministic-selection rule remain reviewer scrutiny areas, not established by a count of passing tests.

This is a useful executable compiler candidate, not evidence of improved engineering throughput or a complete governed real-agent loop. Offline implementation is authorized by the milestone; experiments, spending, authenticated live adapters, OS containment and founder acceptance retain their separate gates. Delete `devcontext/` and `tests/devcontext/` or revert the implementation commit to remove it; production personal state, compiler policy and workflows remain intact.
