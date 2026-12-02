# Offline Builder 1 compiler candidate

This is structural implementation under the focused operational milestone, based on `63340109a8697b33828d589f5e56c0c8ddfcef2b`. It implements the preserved revision-4 pipeline and emits `sovereign.devcontext.v1`. It is a candidate awaiting independent exact-head review; **full AT-1–AT-23 acceptance is not yet established**. This guide does not ratify the archived specification, ADR-0009, benchmark protocol or any runtime permission.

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

Bounds: 49,152 output bytes by default (16,384–262,144 configurable), 40 items (1–200), 8,192 reserve/core, 2,048-byte normal windows, 262,144-byte blobs, 5,000 entries/tree listing, 64 MiB fetched blob bytes, 30 seconds/call and 120-second Git deadline. Single overlong mandatory lines retain exact bytes; optional overlong lines are excluded. Mandatory evidence cannot be silently removed. Canonical pruning uses the independent acceptance order before adding local observations.

## Reproducible demonstrations

Generate each at the full baseline SHA above, using a new outside-repository destination (JSON or Markdown):

1. `Explain Vault.delete and Vault._forget_plan in src/sovereign/store.py. Preserve ADR-0003.`
2. `Explain provenance navigation in src/sovereign/provenance.py and tests/test_provenance.py.`
3. `Plan SB-2b from docs/second-brain/OBSIDIAN-PROJECTION.md; preserve ADR-0005 scope.`

Actual JSON/Markdown outputs and fingerprints are in the coordinating workspace's `work/milestone/compiler-demonstrations/`, source-checked by the test validators. Those are current-baseline context demonstrations, not benchmark runs or accepted engineering outcomes. Exact historical fixtures remain pinned at `99f3026`, `3740119`, `eeed753` and T2's commits; the archive and freeze tooling are unchanged.

## Verification and remaining acceptance

`tests/devcontext/test_compiler.py` exercises real Git and synthetic repositories. Runtime code has no dependency beyond the standard library/Git. Test-only `jsonschema==4.23.0` and `markdown-it-py==3.0.0` were downloaded from official PyPI into a separate disposable test directory; dependency wheel versions/hashes and commands are recorded in the coordinating workspace's `work/milestone-builder-test-runtime/receipt.json`. No project/runtime dependency was changed. Validator-specific tests explicitly skip if these tools are absent; a default pytest pass with those skips is **not** complete AT-10/AT-14 evidence.

The actual targeted run with those tools passed 26 tests with no skips on CPython 3.12/macOS. Coverage includes exact citations/fingerprint/schema, bare/dirty/repacked determinism, unrelated history and pinning; six unsafe Git preflight modes, inert hooks/replace refs, time/output refusal; planted credential formats/metadata; split symbols and mandatory bounds; paths/symlinks/output refusal; all seven historical ADR conflict scope, exact Issue #15 references and T2's 11-path candidate map; finding identity/cardinality; canonical observation-independent pruning; CommonMark rendering and CLI errors.

Still required before claiming full acceptance:

- AT-1 complete supported CPython/platform/version matrix, Unicode clone paths and every specified metadata variation; no unsupported cell may be invented.
- AT-3 exhaustive tree/blob/total/time boundaries, and AT-7 real partial-clone missing-object and minimum-Git-version behavior. Existing fixtures cover preflight states and real output/deadline caps.
- AT-15 original nine **exact** natural-language statements are not recovered in the archived summary table. Do not invent them as historical proof; add fresh clearly labeled ranking cases and recover original statements if available.
- AT-16/17/21/23 all exact-byte/large-cardinality fixtures, including the specified final-size boundary and 1,000-match/link cases; current tests cover representative split/overbudget, 17-match and observation-length cases.
- AT-22 every failure code through the external CLI, not only representative main-function checks.
- Independent exact-head review, scope/containment claims and review of CODEOWNERS pattern coverage, candidate deletion/type-change handling and all deterministic selection edge cases.

This is a useful executable compiler candidate, not evidence of improved engineering throughput or a complete governed real-agent loop. Offline implementation is authorized by the milestone; experiments, spending, authenticated live adapters, OS containment and founder acceptance retain their separate gates. Delete `devcontext/` and `tests/devcontext/` or revert the implementation commit to remove it; production personal state, compiler policy and workflows remain intact.
