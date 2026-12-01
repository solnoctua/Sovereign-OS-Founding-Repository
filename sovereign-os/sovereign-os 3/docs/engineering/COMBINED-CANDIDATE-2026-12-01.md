# Combined UI and reconciled core candidate — 2026-12-01

Branch: `codex/reconciled-ui-candidate-20261201`. Intended as a separate draft stacked on [PR #29](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/29), with final head/CI/URL in its publication handoff. No final merge, running-instance replacement or architectural ratification is authorized.

## Exact source and preserved ownership

The owner completed `codex/generative-ui-model-registry` at `b8d3ddcdc5e945d7852ba71a9fe674570e918571`. Its independently reviewed executable source is `8752181`; final-head attestation checks 20 source hashes. That checkout remains unchanged.

Parent-owned source `e55d378307ac4988b623e31f2b415bad78c43ed0` joins it with reconciliation `575eadb`. The merge had no conflicts; all 20 reviewed UI source hashes and native Builder implementation/test files are unchanged. The only executable delta from the owner is reviewed launcher repair `d7d77e7` and its stronger lifecycle regression. Documentation successor `06d9033` then includes final core `229fce5`, including independently accepted stale-metadata correction `eb915ea`. Subsequent status/evidence edits are documentation only.

## Verification and independent scope

Builder executed the complete suite on source `e55d378`: **1,163 passed**, including **108 Chromium browser tests** and **1,055 backend tests**, one inherited TestClient deprecation warning, 157.13 seconds. Synthetic server used port 8894; neither operational 8765 nor owner preview 8766 was touched. Six native visualization tests, compileall, whitespace and repository hygiene passed. Pattern screening of 311 new reachable blobs at that source found no key patterns or runtime/credential paths. This is not an exhaustive historical secret certification.

Independent combined review ran **40 launcher/registry/policy tests**, verified original UI hashes and Builder byte preservation, and found no additional executable integration defect. Its original conditional disposition noted stale metadata inherited from `575eadb`; core correction `eb915ea` was independently accepted and is now included. The original findings remain immutable; final successor disposition is separate. Owner's broader UI review and source/attestation evidence retain their exact scopes; they are not relabeled as full-suite independent runs.

[Machine-readable combined evidence](../reviews/evidence/2026-12-01-operational/combined-validation.json), [original combined review](../reviews/2026-12-01-combined-review-findings.json), [accepted metadata correction](../reviews/2026-12-01-ui-handoff-docs-resolution.json), [owner evidence index](../reviews/evidence/2026-12-01-operational/ui-handoff.json).

## Behavior and outstanding decisions

Native visuals now render in ordinary conversations with one provider/model chooser, composer, disclosure review, source inspection and theme. Five labeled synthetic fixtures are excluded from outbound history. Controls remain local to transient turns; layout expansion retains their state. Explicit discovery, known reasoning controls, preferences and comparisons reuse the shared registry, providers and Context Compiler. These features do not run agents, grant tool authority or create durable memory.

No additional paid API call occurred. Operational Anthropic/Kimi single-request success and user-confirmed OpenAI success remain distinct from mock protocol tests of the changed UI/providers. Kimi continuation, live visual reliability, durable conversations/artifacts, portable import/export round trips, protected execution/credential/budget boundaries and hard sandbox memory quotas remain unresolved. ADR-0012 and other proposed contracts need founder decisions. Strategic Slack remains proposed; Constitution NOT RATIFIED; Security Gate NOT PASSED.

## Inventory and publication delta

The canonical inventory covers 35 earlier checkouts in 15 Git stores. This isolated candidate adds one checkout/branch in the existing active store: 36 total observed checkouts, still 15 stores. Owner UI `b8d3ddc` and operational `d59c1c8` remain clean and unchanged. The reconciliation branch is published as draft PR #29 at `229fce5`; this combined branch is published separately after its review, with no force push or final merge. Earlier staged deletions and untracked review scratch remain untouched; old Builder/research/proposal branches are not silently merged or deleted.

Temporary `solnoctua` publication is explicitly founder-authorized for this workstream only. Required checks/review still apply; author approval and persistent ruleset bypass reconciliation remain founder issues before any future merge. Rollback selects the prior candidate; no schema migration or primary deployment occurred.
