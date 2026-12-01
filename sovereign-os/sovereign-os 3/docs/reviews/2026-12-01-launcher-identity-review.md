# Launcher identity repair review — 2026-12-01

**Conditional pass** for `8cf749a13f978c0a8653a0db4bbbf9131a77deec` → `d7d77e7103784fc81c5ca6fd2fee2293917fc6fe`; no confirmed findings. The narrow `ps -ww` change preserves the existing process identity comparisons and signaling path. The synthetic lifecycle test exercises long command paths, two display widths, restart and mismatched identity rejection.

Independent macOS run: **21 launcher tests passed**; `git diff --check` passed. The original Linux CI failure was reported, not reproduced in this session. A successful, non-skipped Linux CI run on the relevant integrated head is still required to establish whether the repair resolves it. No live provider, actual database, occupied application server or process environment was inspected. Different-model separation from the builder was requested but cannot be independently attested. Founder acceptance and merge decisions remain separate.
