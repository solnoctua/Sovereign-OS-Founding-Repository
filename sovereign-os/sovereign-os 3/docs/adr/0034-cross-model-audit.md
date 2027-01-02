# ADR-0034 — One model's work is audited by other models, automatically

- Status: **PROPOSED.** It starts outside programs on source code and lets one change a private copy (Tier 2). Needs an
  independent review and the founder's approval. It does not pass the Security Gate.
- Date: 2027-01-02.
- Decision owner: founder. On 2027-01-02 the founder asked for the audits passed by hand between Claude and ChatGPT to
  be built into Sovereign, as a general audit system, using the methods with the best evidence.
- Builds on [ADR-0009](0009-bounded-builder-execution.md). That ADR requires containment, limits and the founder's decision
  before live execution. This proposes them for audits only. The Builder ledger's own model adapters stay blocked.

## Decision

1. **The harness judges, models propose.** Tests and proofs are run by the harness. A model's claim is never recorded as
   confirmed. The method and its evidence are in [CROSS-MODEL-AUDIT.md](../engineering/CROSS-MODEL-AUDIT.md).
2. **Independence.** Fresh sessions, separate copies, no sight of each other. A finding is checked by another company's
   model when one is present; when not, the report says so.
3. **The person's own plans.** The unmodified `codex`, `claude` and `grok` programs use their own sign-ins. API keys, other
   addresses and GitHub tokens are not passed on, and Sovereign never opens a sign-in file. Two options are chosen by name
   only: a model on this computer through Ollama, and any company's model through OpenRouter. OpenRouter needs an API
   key, which is outside the founder's plans-only policy. It is read from the environment for that session and never stored.
4. **Disclosure is explicit.** Before anything is sent, the run names the commit, the companies and the largest number of
   sessions, and asks. Only the two commits' committed files are copied, without other history.
5. **Containment.** Tests, proofs and GPT's commands run in Codex's operating-system sandbox. It can read only system
   files, the running Python, Git, Node and the copy, and write only in the copy. No host is allowed on the network.
   Claude gets no shell and only file tools confined to the copy. Grok gets three reading tools inside its own strictest
   sandbox. Its program must be able to reach its sign-in folder, so rules keep the model's tools out of it. A check proves the sandbox on the computer before each
   run, and a failure stops it.
6. **Repair is optional and can only improve.** At most three rounds. Gates are mechanical, and a repair that fails them is
   thrown away. Commits are made through a store the model cannot write, so Git settings it plants do nothing.
7. **No authority.** There is no push, merge or comment. The best result is "ready for the founder's decision".
   `DEVELOPMENT.md` still decides which changes need a review, and the reviewer-owned files follow `FINDINGS-FORMAT.md`.

8. **Runs are logged on this computer.** One line per run with sizes, times, counts and outcomes, without the text of findings.
   The person can record which findings were real and what was missed. Nothing changes the prompts by itself.

## Consequences

- It uses plan allowance: a full run with repair is up to 16 sessions, and `--deep` more; the limit is shown first. There is no record of cost.
- A run on a schedule or on every new commit is left out until the results of runs started by hand are known.
- The vendors' programs themselves run as the person, outside the sandbox, as they do when used directly.
- Nothing in the personal application changes: no route, schema or vault access. Removing `audit.py` removes the feature.

## Alternatives

- **API keys in GitHub Actions:** keys to hold, a separate bill, and code from a pull request running near a secret.
- **A debate between models, or a majority vote:** the evidence is against both.
- **An existing agent framework:** more code to trust than the loop itself.

## Evidence and what is still open

Tested on Linux with scripted models. The real programs (Codex 0.180.0, Claude Code 2.1.358) were exercised against a
stand-in server, including one GPT command inside the sandbox. So were Grok (1.0.122) and Codex carrying an OpenRouter and
an Ollama model. Grok could not read its sign-in in eleven attempts, after a first version let a folder search through.
**Not tested:** any signed-in or real model, and macOS. The
first real run on the founder's Mac is the acceptance test.
