# Threshold 2 admission packet — deliberately non-sensitive project use

Prepared 2026-12-05 on branch `vela/readiness-prep`. **This packet authorizes nothing by itself.** Threshold 2 opens
only when the founder signs §3 and §4. The Security Gate stays **NOT PASSED**; Threshold 2 is a usage label for
non-sensitive project knowledge, not private-data permission.

## 1. Where things stand

| Item | State | Evidence |
| --- | --- | --- |
| Separate empty project vault (schema 5, file 0600, directory 0700, outside Git and known sync folders) | Independent technical preflight **PASS** (2026-12-02) | `docs/reviews/evidence/2026-12-02-threshold2/final-findings.json` |
| Ten package documents (public project summaries + one clearly fictional exercise) | 10/10 source hashes re-verified 2026-12-05 against `~/Downloads/sovereign-onboarding-v1.zip` | `frozen-admission-plan-sanitized.json` |
| Exact stored bodies (header + exact source text + deterministic footer, F-1 fix) | 10/10 reproduced 2026-12-05 | `scripts/threshold2_admit.py` dry run |
| Owner no-private-data discipline | **Pending founder signature** (§3) | — |
| Exact admission approval | **Pending founder signature** (§4) | — |
| Documents ingested | **0** — no admission receipt exists on this machine (searched 2026-12-05) | — |

### Discrepancy found in the 2026-12-03 importer

`~/Sovereign/import_onboarding_v1.py` states "Founder approval of 2026-12-03", but that approval is not recorded in
`docs/FOUNDER-DECISIONS.md`, and the importer is **not the reviewed plan**:

1. It strips the source text and uses another wrapper, so **0/10** of its stored bodies match the reviewed
   `stored_body_sha256` values. All ten files end in whitespace, so this reintroduces the F-1 fidelity defect the
   independent review closed.
2. It defaults to `--port 8765`, the founder's main instance (older `d59c1c8`, its own state), not the separate
   project vault the review checked. It does not check that the target vault is empty.

The founder approval packet of 2026-12-02 (private `PROJECT-ADMISSION.md` with `PROJECT-ADMISSION-PLAN.json`, hash
`dc766ba…`, kept outside Git) was found on 2026-12-05 and **agrees with the frozen plan, not with this importer**: it
uses the trailing-newline footer fix, targets the review instance on 8767 at `3d9a27d`, and states "Any later move to
port 8765 or different source is separately reviewed and authorized." No later packet was found.

Recommendation: do not run it. Use `scripts/threshold2_admit.py`, which implements the frozen plan exactly. If the
founder prefers the 2026-12-03 importer's format, that is a change to the reviewed plan and needs a short re-review.

## 2. What `scripts/threshold2_admit.py` enforces

- Builds every body from the frozen plan's header and footer and refuses unless all ten source **and** stored-body
  hashes, byte counts and code-point counts match the plan, and the inner text recovers the source bytes.
- No default port; **refuses 8765**. Refuses a vault holding any record outside the plan, or any claim.
- Dry run by default. `--apply` requires `--founder-approval YYYY-MM-DD`.
- Only `POST /api/memories` with `sensitivity=private`; no claims, approvals, restore, discovery or model calls;
  loopback only, proxies disabled.
- Never retries an ambiguous write. Re-running is idempotent (present exact bodies are skipped).
- Receipt (record ids and hashes only) is created mode 0600, never overwritten, and refused inside any Git tree.

Tested 2026-12-05 against a throwaway server and temp vault on port 8792: 8765 refused; apply without approval
refused; dry run 10 to import; receipt inside the repository refused; apply 10/10 verified; re-run 0 imported, 10/10
verified; vault with a foreign record refused. The temp vault was discarded.

## 3. Owner discipline (founder to sign)

Text is the frozen plan's `owner_discipline`, unchanged:

> This vault contains only reviewed public project knowledge and clearly labeled synthetic exercises. I will not add
> personal profiles, private projects or correspondence, real academic/financial/health records, raw conversations,
> credentials or other private material. If content is uncertain, I will stop admission for review.

Additionally acknowledged (from the plan's threat model): no API authentication; same-user processes are not
contained; the vault is plaintext; host sync and backups were not audited; exports and provider-received text cannot
be recalled by Forget; every cloud request still needs its own exact disclosure approval.

Signed: ____________________  Date: __________

## 4. Admission approval (founder to sign)

I approve admitting exactly the ten documents K01–K10 of `frozen-admission-plan-sanitized.json` (private original plan
hash `dc766ba623bc6f95ba82ff10a95a5ab6d2b0c785660a6afe388b80a933d0469d`) into the designated separate project vault,
using `scripts/threshold2_admit.py` at commit ________ and runtime ________ (see §5 step 1).

Signed: ____________________  Date: __________

After signing, record the decision in `docs/FOUNDER-DECISIONS.md` and in the Threshold 2 row of
`SECURITY-COMPLETION-REGISTER.md`.

## 5. Runbook (after §3 and §4 are signed)

1. **Runtime.** Admission runs on the reviewed review instance at `3d9a27d`. Do **not** point the VELA branch at the
   project vault until its independent audit passes: VELA's schema 6 would migrate the vault, and that migration is
   unaudited.
2. **Use the existing review instance on 127.0.0.1:8767.** On 2026-12-05 it was still listening. It was started by
   the reviewed bootstrap `serve.py` (sha256 `c5a6794e…`, `bound-runtime-plan-verification.json`), which records the
   actual vault path. Before applying, confirm the listener's process command still matches that bootstrap. If the
   instance has stopped, restart it only with that same bootstrap, not with an ambient `SOVEREIGN_DB_PATH`.
   Never stop or reuse the 8765 instance.
3. **Dry run** (use the private original plan, which binds the exact vault):
   `python3 -I scripts/threshold2_admit.py --header-file <instance state folder>/authorization.header --plan <PROJECT-ADMISSION-PLAN.json> --zip ~/Downloads/sovereign-onboarding-v1.zip --port 8767`
   (verified offline on 2026-12-05: the private plan yields 10/10 exact bodies)
   Expect: 10/10 verified, Present 0, To import 10.
4. **Apply:** the same command plus `--apply --founder-approval <date from §4>`. Expect "Stored-body verification:
   10/10 exact". The receipt lands in `~/Sovereign/receipts/` (outside Git).
5. **Smoke test** with the plan's visible evaluation questions (`evaluation/acceptance-cases.md` in the package),
   asked in the app, never stored in memory. Local evidence mode first; any cloud call needs its own exact preview
   approval.
6. **Record** the receipt hash (not ids) and the outcome in the completion register. On any mismatch, stop and keep the
   partial receipt for an explicit repair decision.
