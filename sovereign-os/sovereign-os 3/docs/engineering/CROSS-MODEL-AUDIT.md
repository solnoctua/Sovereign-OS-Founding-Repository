# Cross-model audits: how to run one, and why it works this way

**Status:** implementation candidate for [ADR-0034](../adr/0034-cross-model-audit.md) (PROPOSED). It replaces the copying of
audit prompts and reports between assistants. It recommends; it approves and merges nothing. The Security Gate stays
**NOT PASSED**, and only code and made-up data belong in an audit.

## The first run on a computer

About ten minutes of your time, then waiting. Use a fresh copy of the code, so nothing you are working on is touched.

1. Install the two programs and sign in with your own plans: `npm install -g @openai/codex @anthropic-ai/claude-code`, then
   `codex login` and `claude auth login`.
2. Get the code:

   ```bash
   git clone https://github.com/solnoctua/sovereign-os-founding-repository ~/sovereign-audit
   cd ~/sovereign-audit && git checkout claude/project-thread-cy2kem        # `main` once PR 51 is merged
   cd "sovereign-os/sovereign-os 3" && python3.12 -m venv ~/sovereign-audit-venv && source ~/sovereign-audit-venv/bin/activate
   pip install -e '.[dev]'
   ```
3. **Check the computer.** This sends nothing. Go on only when it says Ready.

   ```bash
   python -m sovereign_builder.audit check --dir "sovereign-os/sovereign-os 3" --pythonpath src --repo ../.. \
     --allow-localhost --test "python -m pytest -q tests/builder"
   ```
4. **Measure the reviewers** on five planted faults (2 sessions). `caffeinate -i` keeps a Mac awake; a sleeping one ends the run.

   ```bash
   caffeinate -i python -m sovereign_builder.audit calibrate --repo ../.. --base fdcc9d7 --dir "sovereign-os/sovereign-os 3" --pythonpath src
   ```
5. **Audit for real**, starting with this tool (4 sessions):

   ```bash
   caffeinate -i python -m sovereign_builder.audit run --repo ../.. --base fdcc9d7 --dir "sovereign-os/sovereign-os 3" --pythonpath src \
     --allow-localhost --test "python -m pytest -q tests/builder" --brief docs/engineering/audit-briefs/pr-51.md
   ```

Then read `report.md`, and record what was real with `decide` (below). For the application, use the
[Sovereign brief](audit-briefs/sovereign.md) with `--deep --only src`.

## Run one

From the Python environment you run the tests with:

```bash
# Audit a pull request with GPT and Claude. An existing audit prompt works as the brief.
python -m sovereign_builder.audit run --pr 36 --base origin/main --dir "sovereign-os/sovereign-os 3" --pythonpath src \
  --test "python -m pytest -q --ignore=tests/browser" --brief what-to-check.md

# The same, and let Claude repair what was confirmed, for at most three rounds.
python -m sovereign_builder.audit run ... --fix claude

# Check a new commit, with the open findings of the last run checked again.
python -m sovereign_builder.audit run ... --previous ~/.local/state/sovereign-audits/<run>

# Large or high-risk work: small parts, each read completely, then two looks across all of them.
python -m sovereign_builder.audit run ... --deep --only src

# Any document or folder, not only code. Checking a plan before it is built is the cheapest audit there is.
python -m sovereign_builder.audit files plan.md --brief what-it-must-do.md

# Measure the reviewers: plant five faults in a private copy and see who finds them.
python -m sovereign_builder.audit calibrate --base origin/main --dir "sovereign-os/sovereign-os 3"
```

It names the companies that will receive the files and the most sessions it can use, then asks. Each run has a folder with `report.md`, `audit.json`, each reviewer's own findings file in the
[repository format](FINDINGS-FORMAT.md), and `repair.patch` when a repair was kept. Apply that with `git apply` on a branch.

On macOS a test that opens a local server fails in the sandbox unless you pass `--allow-localhost`. The tests can then
also reach services already running on the computer.

## When to audit: small checks always, one deep audit before merge

Neither "audit everything" nor "build fast and audit at the end". Match the check to the step, and keep building while it
runs. The tiers are those in [DEVELOPMENT.md](../DEVELOPMENT.md), which stays the rule.

| Moment | Check | Wait for it? |
| --- | --- | --- |
| Every step | the tests that cover it, then a small commit | yes, seconds to minutes |
| Every push to a pull request | the full tests, and one quick review by another company's model (Codex on GitHub does this now) | no: keep building, and fix what it finds next |
| A step that later work will stand on: storage, deletion, permissions, disclosure, sign-in, running programs (Tier 2) | `run` on that step alone | yes, before building on top of it |
| End of a milestone, before merge | `run --deep` on the whole change, once, then `--previous` on the fixes | yes |
| Wording, styling, small refactors (Tier 0) | tests only | no audit |

Two habits matter more than the schedule. **Keep a change small enough to review**, a few hundred lines when possible.
And **plan before a large step**: `files plan.md` costs a few sessions, and a wrong plan costs the whole build.

Why this, and how sure it is:

- **Review gets weaker as the change grows.** In [one test](https://arxiv.org/html/2606.15689v1) of 150 changes, a small model
  scored 0.66 to 0.80 on changes under 50 lines and under 0.10 above that. The groups were uneven and only that model was
  measured by size, so trust the direction and not the number. This is the case against only auditing at the end.
- **Mistakes pile up when an agent builds on its own work.** In [SlopCodeBench](https://arxiv.org/html/2603.24755) (15 models), the
  core tests passed fell from 65% to 36% between early and late steps, and the cost of a step grew 2.2 times. Better
  instructions helped at the start and did not stop it. The study did not test audits as a remedy.
- **Small batches are what reduce failures**, in a [2026 simulation](https://arxiv.org/pdf/2609.32414) of AI-assisted teams, together with
  automated tests. Review that could not keep up made delivery slower. It is a model, not field data.
- **A full audit of every step is not worth it.** [Anthropic](https://anthropic.com/engineering/harness-design-long-running-apps) first
  had an evaluator check every sprint. With a stronger model it moved to one check after each long build: three checks
  of 7 to 10 minutes against 3 hours 20 minutes of building, about 8% of the cost. It calls a separate evaluator worth
  its cost where the work is beyond what the model does reliably alone.
- **"Later fixes cost 100 times more" is not a reason.** A [study of 171 projects](https://arxiv.org/pdf/1609.04886) found no such general
  effect. The reason to check early is what gets built on top, which is why foundations wait and styling does not.

No study found compares these schedules directly. The log below is how this project finds out for itself.

## The log: learning which audits are worth it

Every run adds one line to `history.jsonl` beside the run folders, readable only by you: the commit, its size, the
models, how long each session took, and each finding's severity and outcome. It holds no text of the findings. It also
records a fingerprint of the instructions, so results from before and after a change to them are not mixed up unseen.

Two things only you can add, and they are worth the most:

```bash
python -m sovereign_builder.audit decide RUN real 1A1 1B2          # these were real problems
python -m sovereign_builder.audit decide RUN wrong 1A3             # this one was not
python -m sovereign_builder.audit decide RUN missed --note "…"     # found later; that audit should have caught it
python -m sovereign_builder.audit history                          # each reviewer so far
```

Look at it after about ten audits. A reviewer whose findings are mostly wrong can be replaced, a missed defect becomes a
new question in the prompt, and a kind of step whose audits never find anything can be audited less. Change one thing
at a time, and use `calibrate` with the same `--seed` before and after.

## Which models

`--reviewer` can be given up to four times. The default is `codex` and `claude`. `:MODEL` after a name picks a model.

| Reviewer | Runs on | Reads your files | Can run commands | Can repair |
| --- | --- | --- | --- | --- |
| `codex` | your ChatGPT plan | OpenAI | yes, in the sandbox | yes |
| `claude` | your Claude plan | Anthropic | no | yes |
| `grok` | your Grok plan (`grok login`); on Linux it needs `bubblewrap` | xAI | no | no |
| `openrouter:company/model` | an API key in `OPENROUTER_API_KEY`, **billed per use**, outside the plans-only policy | OpenRouter and the model's company | yes, in the sandbox | yes |
| `local:model` | [Ollama](https://ollama.com) on this computer | nobody, unless it is one of Ollama's hosted `cloud` models | yes, in the sandbox | yes |

**Start with GPT and Claude, and add Grok as the third for high-risk work.** Two vendors' tests put other models close to
the leaders. In [Kodus's](https://kodus.io/en/best-llms-for-code-review/) 250 bugs, Kimi K3.1 Pro found 51% and GPT-6.3
Astra 58%. In [Macroscope's](https://macroscope.com/content/ai-code-review-benchmark-best-models) larger set, GLM 5.3
found 76%, Grok 4.6 70% and GPT-6 Astra 68%. Both companies sell review tools, the two lists disagree on order, and
Kodus gives its own margin as 20 points. So they show which models are worth trying, not which is best: `calibrate` on
this repository answers that. The reason to add a company is that it misses different things, and
[even that is partial](https://arxiv.org/html/2506.07962v1): when two models were both wrong they gave the same wrong
answer about 60% of the time, more often when they came from one company.

## What a round does

1. **Tests**, run by the harness, never reported by a model.
2. **Blind review.** Each model gets a fresh session and its own copy of the exact commit. It is not told what another
   reviewer found or what the builder claims. It reviews openly first, then answers five named questions about deletion,
   stale data, unguarded entry points, interrupted steps and wrong promises. It lists every candidate, then tries to
   disprove each. With `--deep` this happens once for every group of about 12 changed files, then once following each
   stored thing through its whole life, and once over every way in and out.
3. **Proof.** A reviewer writes a small script that shows the defect. The harness runs it on the new commit, and on the
   old one to tell a new defect from an old one. A crash or an import error proves nothing.
4. **Cross-check.** A model of another company tries to refute each finding.
5. **Repair**, if asked for, on a private copy. It is thrown away if a proof still fails, any test fails, or it touches an
   existing test, a file that decides which tests run, a governing file or CI. The old tests must also pass without the
   repair's new ones. One retry.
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
| **List every candidate first, then disprove** | In a [study of Go reviews](https://arxiv.org/html/2606.01859), removing the "list all candidates" step cost the most (4.9 points), then surrounding code (3.0). A list of defect types gave 0.8 and a prescribed workflow 0.1 | Order of work in step 2 |
| **Name the kinds of defect that matter here** | [EMNLP 2026](https://aclanthology.org/2026.emnlp-main.2154.pdf): asked by name, the score for data left behind by deletion rose from 0.03 to 0.73, and for stale totals from 0.56 to 0.94. It also over-reports: about 4 in 10 of the deletion findings were wrong | The five questions, always followed by proof and cross-check |
| **A worked-out prompt** | [One repository, four models](https://arxiv.org/pdf/2610.28802): every model found more with an engineered prompt than a minimal one (GPT-5.5 80 to 86.5, GLM-5.1 30.5 to 71.5) | Step 2 |
| **Look again, in smaller parts** | The same study: one run finds 68–91% of what the same model finds in two. [Cloudflare's open audit skill](https://github.com/cloudflare/security-audit-skill) gives each reviewer about 12 files to read completely, then checks across parts and follows stored state through its life | `--deep` |
| **More specialists for high-risk work only** | [Kodus](https://dev.to/ed_dfreitas/best-ai-for-code-review-we-tested-14-models-on-real-bugs-3893): nine specialists added 8.7 points of found bugs, lost 9.7 of precision and cost 2.4 times as much | `--deep` is a choice, not the default |
| **Reviewer personas and pattern lists** | Little or nothing. Cloudflare measured its own and removed them; in [NASA's experiments](https://www.cs.umd.edu/~mvz/handouts/emp_pbr.pdf) perspectives gave mixed results | Removed |

## What others have built

Nothing found does this whole loop with evidence, so the loop stays native and small. These were worth learning from:

- [coding-review-agent-loop](https://github.com/wwind123/coding-review-agent-loop) (MIT, early, small): the closest to
  this. Local Claude and Codex on your own plans pass work back and forth until the reviewer approves, for up to ten
  rounds. It can have the plan approved first. It relies on the reviewer's word; this one needs proofs and stops at three.
- [Cloudflare's security-audit-skill](https://github.com/cloudflare/security-audit-skill) (MIT): the best documented
  structure for a full audit. `--deep` borrows its ideas, not its text or code.
- [Semgrep's comparison](https://semgrep.dev/blog/2026/comparing-open-source-ai-code-security-harnesses/) of open tools
  found no reference design. What most share is a separate step that attacks the findings.
- Codex's review on GitHub already runs on this repository's pull requests. It is a useful extra look by one company.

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
- Claude and Grok review without a shell: they read, and write proofs for the harness to run.
- A deep review has at most eight parts. In a very large change each part holds more files than a session reads well. The run
  says so before asking; `--only` narrows it.
- One reviewer's findings beyond 40 are kept and stay open, but only the 40 most severe are cross-checked, and the
  result is INCOMPLETE. `--deep` reads changed source and documents; test files and deleted files get no part of their own.
- The combination used here has not been measured as a whole. The studies tested its pieces, on other code.
