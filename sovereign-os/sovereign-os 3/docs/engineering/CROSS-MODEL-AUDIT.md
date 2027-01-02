# Cross-model audits: how to run one, and why it works this way

**Status:** implementation candidate for [ADR-0034](../adr/0034-cross-model-audit.md) (PROPOSED). It replaces the copying of
audit prompts and reports between assistants. It recommends; it approves and merges nothing. The Security Gate stays
**NOT PASSED**, and only code and made-up data belong in an audit.

## Run one

Once: install the two programs and sign in with your own plans (`codex login`, and `claude` then `/login`). From the
Python environment you run the tests with:

```bash
# Audit a pull request with GPT and Claude. An existing audit prompt works as the brief.
python -m sovereign_builder.audit run --pr 36 --base origin/main --dir "sovereign-os/sovereign-os 3" --pythonpath src \
  --test "python -m pytest -q --ignore=tests/browser" --brief what-to-check.md

# The same, and let Claude repair what was confirmed, for at most three rounds.
python -m sovereign_builder.audit run ... --fix claude

# Check a new commit, with the open findings of the last run checked again.
python -m sovereign_builder.audit run ... --previous ~/.local/state/sovereign-audits/<run>

# Any document or folder, not only code.
python -m sovereign_builder.audit files plan.md --brief what-it-must-do.md

# Measure the reviewers: plant five faults in a private copy and see who finds them.
python -m sovereign_builder.audit calibrate --base origin/main --dir "sovereign-os/sovereign-os 3"
```

It names the companies that will receive the files and the most sessions it can use, then asks. `--reviewer codex:MODEL`
chooses a model. Each run has a folder with `report.md`, `audit.json`, each reviewer's own findings file in the
[repository format](FINDINGS-FORMAT.md), and `repair.patch` when a repair was kept. Apply that with `git apply` on a branch.

On macOS a test that opens a local server fails in the sandbox unless you pass `--allow-localhost`. The tests can then
also reach services already running on the computer.

## What a round does

1. **Tests**, run by the harness, never reported by a model.
2. **Blind review.** Each model gets a fresh session, its own copy of the exact commit and a different starting point.
   It is not told what another reviewer found or what the builder claims.
3. **Proof.** A reviewer writes a small script that shows the defect. The harness runs it on the new commit, and on the
   old one to tell a new defect from an old one. A crash or an import error proves nothing.
4. **Cross-check.** A model of another company tries to refute each finding.
5. **Repair**, if asked for, on a private copy. It is thrown away if a proof still fails, any test fails, or it touches an
   existing test, a governing file or CI. One retry.
6. **Next round** on the repaired commit. A finding closes only when its proof now passes and no reviewer says it remains.

| Standing | Meaning |
| --- | --- |
| confirmed | a running proof, and another model agreed |
| demonstrated | a running proof, no second opinion yet |
| disputed | a running proof, but another model says it is not a defect: your decision |
| agreed by reading | two models agree, nothing was run |
| unchecked | one model's word |
| refuted | disproved, nothing was run; kept in the report |

## What the evidence says

Read on 2 January 2027. Most are preprints, several are small, and none tested Sovereign.

| Practice | Evidence | Used here |
| --- | --- | --- |
| **Make findings prove themselves by running** | The strongest pattern found. [Antiproof](https://arxiv.org/pdf/2607.12316) cut 17,574 candidates to 1,212 and then 510 by requiring running proofs, and found 97% of 66 known flaws with its best model, against 58–59% for coding agents used alone | Step 3 |
| **A second company's model, as well as a fresh one of the first** | [900 review sessions](https://arxiv.org/html/2610.01471): one review by each found 56.7% of planted errors, two by the same model 42.7%. As a single reviewer, another company's model was not significantly better, and on code the same model scored slightly higher. So use both | Steps 2 and 4 |
| **Do not just add up opinions** | In one [re-scored detector](https://arxiv.org/html/2602.17875), four agents combined flagged 85% of already fixed code and did worse than one. [Hardware reviewers](https://arxiv.org/pdf/2611.21678) rejected correct work about 5.5 times as often as they passed faulty work, and voting barely helped | Steps 3 and 4; no voting |
| **No debates** | [36 settings](https://arxiv.org/html/2502.08788v3): agents debating did not reliably beat one model thinking. Mixing different models did help | Independent sessions, no discussion |
| **Show the reviewer the work, not the author's summary** | A "this was audited" comment changed verdicts in the same re-scored test; [VeriLoop](https://arxiv.org/pdf/2611.38363), with files only, caught 7 of 7 defects in a small set of 16 | Step 2 |
| **Reason before the verdict** | Putting reasons first raised one model from 70% to 86% in the hardware study | Order of the answer's fields |
| **Few unattended repair rounds, and never accept a worse one** | [GPT-4o, 400 samples](https://arxiv.org/html/2506.11022v2): critical flaws rose 37.6% after five rounds; the authors advise at most three before a person looks. Refusing worse versions cut regressions from 40% to 0% in VeriLoop's 20 runs | Limit of three; step 5 |
| **Different reading perspectives** | Mixed. In [NASA's experiments](https://www.cs.umd.edu/~mvz/handouts/emp_pbr.pdf) it helped teams in the second run and not clearly in the first | A cheap extra in step 2 |

## Newer ideas

- **Audit the auditor (built: `calibrate`).** Plant small faults and count who finds them. This gives a measured reason
  to choose a reviewer. The idea comes from mutation testing: [Meta](https://arxiv.org/html/2501.12862v1) found that about half
  of the useful tests it produced this way added no line coverage, so coverage alone would have missed them. Planted
  faults are simpler than real ones, so read the score as a comparison, not as the share of real defects found.
- **Estimate what is left (built: one line in the report).** Two reviewers who find mostly the same defects have probably
  found most of them; little overlap means many remain. Borrowed from counting wildlife and
  [tested on software inspections](https://portal.research.lu.se/en/publications/an-experimental-evaluation-of-capture-recapture-in-software-inspe/),
  where it tended to read low.
- **Let models state rules and a machine attack them (not built).** [An agent writing property-based tests](https://arxiv.org/html/2510.09907v1)
  reported bugs in 100 Python packages; 56% of a reviewed sample were valid. A good next step for Forget, restore and sensitivity.

## Limits

- No audit proves that no defects remain. Models share blind spots, and the estimate inherits them.
- Every committed file in the audited commit can be read by the companies you choose. Uncommitted and ignored files,
  other branches and history are not copied.
- Two programs written by other companies do the reviewing, and their options can change. A run refuses to start if the
  sandbox check fails on your computer, and a model that does not finish makes the result INCOMPLETE, never a pass.
- Claude reviews without a shell: it reads, and writes proofs for the harness to run. GPT can also run commands inside the sandbox.
