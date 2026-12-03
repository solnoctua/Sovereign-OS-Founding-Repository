# Builder compiler repair response

Date: 2026-12-02. Original independently reviewed candidate: `6623163f3a3bad1903b4b5d4fae9bdff26267c4b`; baseline `63340109a8697b33828d589f5e56c0c8ddfcef2b`. This document is the builder response, not a reviewer disposition. The original FAIL findings are unchanged.

| Finding | Repair | Evidence and outstanding review |
| --- | --- | --- |
| F-1 | Select an effective candidate source for changed non-governance paths. Do not resurrect target content for deleted, symlinked or binary candidate paths. Resolve symbols against the same view; missing symbols remain ordinary missing anchors. Keep governance target-pinned. | Added real-Git modified/deleted/symlink/binary/removed-symbol and target-governance cases. Independent delta review pending. |
| F-2 | Accumulate all uncached tree listings against the 5,000-entry per-run bound. Cached listings are not recounted. | Added two-listing aggregate and cache reuse case. Independent real-repository probe rerun pending. |
| F-3 | Directory ownership patterns without a trailing slash include descendants. | Added mandatory `/src` rule and tight item-limit refusal cases. Independent pattern probe rerun pending. |
| F-4 | Normalize help whitespace and require each exit-code digit followed by its description. | Full repaired suite passes; original 50-pass/1-failure result preserved. |

Local validation: 58 passed in 42.11 seconds, zero skips, macOS CPython 3.12.14 with test-only jsonschema/CommonMark validators. Runtime dependencies and preserved revision-4 schema/acceptance documents are unchanged. Initial repair iteration attempted an unsupported selection version and omitted the correct validator directory; those mistakes were corrected before this passing run. No changes were made to the frozen schema to accommodate implementation errors.

No production application, vault, provider, network execution adapter, authority or permission change. Full Linux/Python matrix, historical AT-15 exact tasks and governed real-agent execution remain unestablished. Revert this repair commit to recover the previous candidate; do not adopt that previous candidate while its independent findings remain open.
