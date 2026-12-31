# Independent Generative UI / model registry review

Reviewer: Codex `/root/independent_review`, independent of the primary builder. Date: 2026-12-01. Baseline: `e0ee3a1`.

**CONDITIONAL PASS for the reviewed synthetic candidate.** All four confirmed findings are independently verified fixed. This does not approve merge, real personal data, live-provider reliability or production artifact execution. The Security Gate remains not passed.

The authoritative reviewer-owned record is [the findings JSON](../reviews/2026-12-01-generative-ui-findings.json). It preserves original evidence separately from remediation observations and identifies the reviewed source hashes. The builder may append `builder_response` entries only.

| Finding | Impact | Independent disposition |
| --- | --- | --- |
| F-1 · P1 | Same-origin executable worker could persist data in application IndexedDB | Fixed: opaque iframe/worker; storage and network denied in independent browser checks |
| F-2 · P2 | Research-task assignment changed picker pin identity without changing the conversation | Fixed: conversation target and task preferences separated; pin survives chat switches |
| F-3 · P2 | Lab copy claimed no vault sources while ordinary retrieval included eligible records | Fixed: interface discloses ordinary governed retrieval and exact-preview review |
| F-4 · P1 | A comparison could recreate forgotten history from its captured pre-Forget base | Fixed: mutation suspension, session disposal, captured-data clearing and asynchronous fences |

## Scope and method

Read the governing repository instructions, Constitution candidate, architecture/trust-boundary documentation, roadmap and build/review process, Security Gate, provider/context contracts and ADR-0012. Traced discovery through binding and the sole approved generation dispatch, native untrusted rendering, model selection and comparison lifetime, and the executable-artifact boundary. Findings were reproduced using synthetic data and disposable browser contexts. No sensitive vault, real credential or live provider was used.

Independent verification: **160 targeted Python tests and 6 native runtime tests passed.** Separate Chrome 158 tests reproduced the original pin, storage and Forget cases and checked the fixes. A valid opaque worker rendered a metric; IndexedDB, fetch and origin-private filesystem operations were denied. A BroadcastChannel could be constructed but could not communicate with a same-named parent-origin channel. An infinite loop hit the host deadline and was removed. The pin remained on its selected provider/model after selecting another chat. Comparisons could not open during a vault mutation, were removed on Forget, and delayed catalog completion could not revive them.

## Remaining limits, not confirmed defects

The artifact deadline is a host timer, and browser memory is not hard limited; this is an opt-in prototype, not an OS sandbox. Catalog access does not prove text generation or UI-schema reliability. Reported provider/model identities are evidence supplied by providers, not independent attestations. Loopback inference does not prove that the inference process is offline. Cross-tab/API Forget propagation is outside the inherited V0 contract. Task assignments are preferences; they do not execute agents. The routing suggestion compares listed output prices, not model quality or latency.

The final implementation commit and full-suite result must be attached before treating this as an exact-candidate merge review. Founder approval remains required for ADR-0012 and the consequential change. No canonical schema or authority lifecycle change was found in this diff.
