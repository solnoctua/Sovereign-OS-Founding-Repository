# Benchmark 0003 — Retrieval evaluation (Context Compiler V0)

**Purpose:** measure how well the merged Context Compiler retrieval finds what a question needs, what it costs in irrelevant context and disclosure surface, and what cheap, deterministic, local alternatives would change. The aim is not a more sophisticated retriever. The aim is trustworthy, auditable evidence for any future retrieval change.

**Scope:** evaluation only. This is the second-brain workstream's **SB-1**, the synthetic evaluation slice. It changes no production code: memory authority, retrieval, the Context Compiler, disclosure and storage are exactly as merged. Every ADR-0003 and ADR-0004 invariant holds.

## Status and founder decisions

**Production retrieval stays exactly as merged; this benchmark authorises no production change.**

- **2026-10-20:** the founder's direction for this benchmark was recorded here.
- **2026-10-21:** the founder approved [ADR-0005](../adr/0005-governed-second-brain-architecture.md) (merged with PR #3 in `c6ef14b`) as architectural direction:
  - D1–D14 approved;
  - its retrieval positions R1–R7 approved as **planning positions, not production changes**;
  - D15 deferred (ADR-0005 §15.1).

For this benchmark the positions mean:

1. **R1 — no production retrieval change.** The merged Context Compiler V0 lexical retriever stays unchanged. Porter normalisation and the exact-stem tie-break are evaluated candidates only.
2. **R2 — weighting deferred, fingerprint not weakened.**
   - IDF, BM25 and FTS5 are deferred, and no derived index is adopted.
   - The fingerprint keeps binding the complete policy-relevant retrieval state, including matching candidates below the cutoff.
   - A *policy-equivalent* fingerprint would need its own ADR-0004 amendment, formal proof obligations, adversarial tests and founder approval. Nothing here implements or assumes one.
3. **R3 — navigation, not admission.** Provenance links serve local navigation. ADR-0004 decision 3 is preserved: records or claims reached only through provenance or graph links do not become relevant model context. The provenance admission experiments below are counterfactual.
4. **R4 — precision first**, especially for cloud plans. Every recall gain here is reported with its noise, precision and cloud-plan cost.
5. **R5 — budget unchanged:** 12 items and 12,000 characters.
6. **R6 — embeddings deferred.**
7. **R7 — this evaluation infrastructure is kept**, with tests that keep its committed results current.

Also unchanged:

- **Disclosure:** no new cloud-disclosure eligibility or permission.
- **D15 (lineage sensitivity) is not evaluated here.** *Status update (2026-11-07):* its direction was approved on 2026-11-05 ([ADR-0007](../adr/0007-lineage-sensitivity.md), PROPOSED). *Update (2026-12-31):* implemented on a branch, and these results were regenerated under `sovereign.context.v1`. Only the recorded policy version changed: the corpus holds no lineage that lowers a restriction. The harness now takes each item's effective sensitivity from the production compiler instead of recomputing it.
- **Security Gate: NOT PASSED.** Synthetic data only; no real or sensitive personal data enters these experiments.

**Relationship to ADR-0005 and the validation spec:**

- This document is the **single canonical executed retrieval evaluation** (SB-1; ADR-0005 §11–§12).
- [`SECOND-BRAIN-VALIDATION.md`](../second-brain/SECOND-BRAIN-VALIDATION.md) separately specifies the future provenance-graph, Obsidian snapshot-export, temporal and relational acceptance tests. This document does not re-specify them.
- Future semantic experiments (SB-5) run inside this harness, never as a second benchmark.

## Starting point and run record

- **Base:** `main` at `4fbecbefd0c0bd0f3b159111fb48902b21cf4171`, the merge of Context Compiler V0 with policy `sovereign.context.v0`.
- **Integrated with:** `main` at `c6ef14bef7d85eafc69fb2d5287365551037d259` (the PR #3 merge). The merge changed no evaluation input, harness, test, result or production file.
- **Builder:** Claude Code in a cloud session. No human interventions during the run, and no paid API cost (no provider is ever called).
- **Environment:** SQLite 3.45.1, with identical results under Python 3.12 and 3.13.
- **Ground truth:** unchanged since it was written, before the first experiment ran, including through this revision.
- **Results artifact:** every result number in this document comes from the committed `evaluation/retrieval/results.json`. The test suite and `python -m evaluation.retrieval --check` verify that file against the code.
- **No timing claims.** This benchmark measures no latency or wall-clock time.

## External evaluation inputs and no-relevant-source cases (2026-12-01 candidate)

This evaluation-only extension starts from combined candidate `63340109a8697b33828d589f5e56c0c8ddfcef2b`. It changes no production scorer, Context Compiler, storage schema, policy version or disclosure behavior. The original 56-query corpus, result bytes and default `--check` remain unchanged. New tests are synthetic harness-mechanics tests, **not** a new independently authored benchmark or evidence of retrieval improvement. Independent review remains required before integration.

**Contract before implementation:** extend this harness with frozen external inputs and honest no-source measurements; preserve existing authority/policy checks and deterministic baseline artifacts; never write a supplied input, reuse an external destination or silently turn a missing denominator into perfect recall/precision. Only `evaluation/retrieval/`, focused tests and this document change. Rollback is a code revert; there is no runtime migration. Risks are an incorrect oracle, contaminated held-out questions, misleading denominators and content-bearing output. These remain separate from production retrieval adoption and knowledge-admission approvals.

Use explicit paths for all three frozen JSON inputs and a **new output directory outside Git**:

```sh
python -m evaluation.retrieval \
  --corpus /path/to/synthetic/corpus.json \
  --queries /path/to/frozen/queries.json \
  --aliases /path/to/frozen/aliases.json \
  --output-dir /path/outside/git/new-retrieval-run
```

All four path arguments are required together. `--check` with the same arguments compares the existing artifacts without writing. Without path arguments, existing behavior is unchanged: write the bundled results/report or verify them with `--check`. External aliases may use `{"groups": []}`; no aliases are learned from evaluation questions.

Input files must be regular, non-symlink UTF-8 JSON files, each at most 16 MiB. The same bytes are parsed and hashed once; reports use the supplied frozen queries rather than re-reading bundled questions. External fixture expansion is limited to 10,000 records, 10,000 claims and 1,000 questions. Existing corpus/query structures apply; at least one query is required. Input errors produce bounded CLI diagnostics without echoing questions or IDs. Individual file hashes and the existing combined fingerprint are recorded, without absolute input paths.

External output contains only `results.json` and `report.md`, in a newly created mode-0700 directory with mode-0600 files. It refuses existing destinations, output symlink components, Git checkouts and missing parent directories. Check mode refuses symlink artifacts. Exclusive creation prevents accidental overwrite; this is **not** containment against a hostile same-user filesystem race. Writes are not an atomic pair; an I/O failure may leave an explicitly reported partial output directory. Output protections do not detect every sync service or certify secure erasure.

Reports and JSON can contain query text and canonical IDs. Treat them according to the input data's classification; do not commit a held-out oracle or private evaluation output. The CLI is for synthetic evaluation under the current Security Gate. A non-sensitive package or any later private material requires its separate admission threshold and explicit approval; accepting a filesystem path grants neither. The harness uses only disposable evaluation databases and never opens the application's vault. Its trusted restore path constructs synthetic benchmark states; it is not an ingestion route for external knowledge into canonical memory. No provider is called.

A query whose oracle establishes **no relevant source** uses:

```json
{"id":"synthetic-no-source", "tags":["no_relevant_source"],
 "question":"An unrelated synthetic question", "expected":[], "acceptable":[],
 "no_relevant_source":true}
```

An empty `expected` list without this explicit boolean is invalid. A no-source query cannot name expected or acceptable sources. Existing non-empty expected-source cases retain their semantics. A question with relevant background but no supplied answer (such as a fictional project's absent launch date) is **not** automatically a no-relevant-source case: keep the relevant background in its oracle and measure answer abstention separately.

For no-source queries, per-query Recall@K and reciprocal rank are `null`, rendered `N/A`, and excluded from ranking averages. Summary `ranking_queries` states that denominator. For each local/cloud boundary the harness reports the number of no-source queries, false-admission items, queries with any false admissions, that query rate, empty-context rate and included raw content characters. Every included item in such a query is noise. Character counts are neither serialized request bytes nor tokens. Zero eligible items gives null governed recall; zero included items gives null precision, not 100%. All-no-source and empty-corpus runs therefore have defined and honest results.

The original fixed unrelated-write control may collide with external IDs/content or match an external question. That check becomes `null`/`N/A` where invalid; it is never reported as zero changes or evidence of stability. Repeat/rebuilt-vault stability still runs. No control is tuned to hidden questions.

**Blind protocol:** the independent evaluator freezes corpus, questions, expected/acceptable sources, aliases, metric definitions and acceptance criteria before the candidate run. The builder freezes the exact code/policy commit without seeing those questions. The evaluator runs the frozen candidate and retains hashes and original results. Once results/questions are exposed, subsequent runs are regression evidence; any further blind claim requires newly authored held-out questions. Visible onboarding acceptance questions remain smoke tests and must not become stored knowledge or a tuning corpus. Existing self-authored synthetic results below do not become independent evidence through this extension.

Acceptance checks: default artifacts byte-identical; mixed/all-no-source/zero-included metrics; invalid oracle rejection; input snapshot/hash and supplied-query report binding; empty alias map; unrelated-control collisions; no-overwrite/output-symlink/Git checks; read-only `--check`; no provider call. Focused command: `pytest -q tests/test_retrieval_evaluation.py tests/test_retrieval_external.py`, plus `python -m evaluation.retrieval --check`, compileall and `git diff --check`. Existing policy/authority tests continue to apply. No production ranking candidate is adopted, no onboarding package is ingested and no held-out evaluation result is claimed here.

## Conversation recall slice (2026-12-31, ADR-0022)

`python -m evaluation.retrieval.conversations` scores recall of saved conversations, by words and by words and meaning,
with the production rule. It lives in `evaluation/retrieval/conversations/`, needs the local model
(`scripts/recall_model.py`) and changes no result above. Sets, blind protocol and results are in
[ADR-0022](../adr/0022-recall-by-meaning.md).

## D0 evaluation slice (2026-12-05 candidate; oracle PENDING INDEPENDENT ORACLE REVIEW)

ROADMAP §H slice **D0**: corpus groups for cross-project, framework, revision, contradiction, stale fact, jargon, no-answer and archive episodes. **Evaluation only.** No production retrieval, Context Compiler, policy, `policy_version`, storage or disclosure change; nothing under `src/` changes. Motivation: the WP-4 first-use trial (draft PR #12) recalled 9/9 for the owner's own vocabulary and 1/6 for paraphrases, and PR #27/#28 asked for these groups before any candidate run.

**Placement.** D0 is a second set of frozen inputs **in the existing format, run by this harness**, not a second benchmark: `evaluation/retrieval/d0/corpus.json` and `evaluation/retrieval/d0/queries.json`, with the bundled `aliases.json` unchanged (authoring D0 aliases would be tuning). They are kept out of the bundled 56-query files so the reviewed ground truth, committed `results.json`/`report.md` and default `--check` stay byte-identical, and an unreviewed oracle is not mixed into reviewed results. Run through the external-input path, to a new directory outside Git (on macOS use `/private/tmp`, since `/tmp` is a symlink the CLI refuses):

```sh
python -m evaluation.retrieval --corpus evaluation/retrieval/d0/corpus.json \
  --queries evaluation/retrieval/d0/queries.json --aliases evaluation/retrieval/aliases.json \
  --output-dir /private/tmp/new-d0-run
```

D0 results are therefore not committed; `tests/test_retrieval_d0.py` checks the fixture instead (oracle marker, one group and one wording tag per query, `paraphrase` sharing no production term with any expected item, no contact details, no ID collision with the bundled corpus, and every expected outcome agreeing with production policy).

**Corpus.** Synthetic and non-personal: three invented projects (Kestrel, an offline field-notes app with codenames *sync spine*, *K-tide*, *Project Ember*; Marigold, a seed-library catalogue site whose staging server is *the glasshouse*; Driftwood, a home-built kayak), a non-financial *dependency rubric* framework with a correction and a counterexample, and vocabulary-sharing distractors (a bird called a kestrel, an allotment shed, marigold flowers). No health, finance or relationship data. 39 hand-written records (3 corrections), 3 generated distractor families (90 records: Kestrel stand-ups, kayak workshop logs, birding walks) and 8 claims (one superseded by a successor, one contested, one approved claim that turns `stale` because its evidence was corrected). The canonical schema has no conversation type, so **archive episodes** are ordinary dated records written as archived chat excerpts. All records are `private`, so cloud results equal local ones: D0 measures no `sensitive_cloud` behaviour.

**Groups.** Each query has exactly one group tag and, if answerable, one wording tag: `owner_vocabulary` (the records' own words and codenames), `paraphrase` (no production term shared with any expected item; test-enforced) or `synonym` (partial overlap). Owner-vocabulary and paraphrase questions are mostly paired over the same expected items (not `d0-xp1`–`d0-xp3`).

| Group | Queries | Owner vocabulary / paraphrase / synonym | What it probes |
|---|---|---|---|
| `cross_project` | 4 | 3 / 1 / 0 | An idea trail from Kestrel to Marigold; a vocabulary-sharing unrelated item (kestrel the bird) |
| `framework` | 5 | 2 / 2 / 1 | Completeness of a four-criterion rubric (records, approved claim, superseded criterion); its counterexample |
| `revision` | 4 | 2 / 2 / 0 | A corrected criterion: current rule admitted, the old record and claim excluded as `superseded` |
| `contradiction` | 4 | 2 / 2 / 0 | An approved claim contradicted by a later record; a contested claim whose evidence was corrected |
| `stale_fact` | 6 | 3 / 3 / 0 | Dated figures: a corrected measurement with a `stale` claim; newer re-measured figures |
| `jargon` | 8 | 4 / 4 / 0 | Codenames against plain-language questions |
| `archive_episode` | 7 | 3 / 3 / 1 | Decisions recorded in archived chat excerpts, among newer workshop distractors |
| `no_answer` | 7 | — | `no_relevant_source`: four with incidental word overlap, three with none |
| **Total** | **45** | 19 / 17 / 2 | 90 expected items: 68 eligible, 22 expected to be excluded by policy |

**Baseline (merged V0, `sovereign.context.v0`), inputs `1205464e2546`.** These numbers are a self-authored baseline, not evidence for or against any candidate. The other retrievers were run by the same command, but are not compared here: no candidate run counts before the oracle review.

| Slice | Queries | Governed recall, local items | R@10 | MRR |
|---|---|---|---|---|
| All answerable | 38 | 36/68 (mean 52.1%) | 51.4% | 0.482 |
| `owner_vocabulary` | 19 | 31/33 | 93.0% | 0.860 |
| `paraphrase` | 17 | **0/29** | 0.0% | 0.000 |
| `synonym` | 2 | 5/6 | 92.9% | 1.000 |
| `cross_project` | 4 | 6/10 | 62.5% | 0.750 |
| `framework` | 5 | 10/17 | 57.1% | 0.600 |
| `revision` | 4 | 4/8 | 50.0% | 0.375 |
| `contradiction` | 4 | 4/8 | 41.7% | 0.500 |
| `stale_fact` | 6 | 3/6 | 50.0% | 0.500 |
| `jargon` | 8 | 4/10 | 43.8% | 0.229 |
| `archive_episode` | 7 | 5/9 | 57.1% | 0.571 |

- **Paraphrase recall is zero by construction:** a `paraphrase` question shares no production term with any expected item (test-enforced, as the bundled "paraphrase, no shared words" category), and the baseline admits only term-sharing items, so its 0/29 is definitional, not a new finding. The first-use trial's probes were not overlap-free (1/6). What these queries measure is what lexical retrieval admits instead (noise) and what a future, independently reviewed candidate recovers. Owner-vocabulary questions recall 31/33.
- **Each group's shortfall is almost entirely its paraphrase half.** The three other misses: `d0-xp1` (`d0-x02` outranked), `d0-jg5` (Project Ember's approved claim surfaced only as a provenance link) and `d0-fw3` (synonym; the corrected criterion `d0-f05` has no shared term).
- **Outcomes (local = cloud):** 36 recalled, 12 policy-excluded as expected, 40 `no_match`, 1 `provenance_only` (Project Ember's approved claim), 1 outranked, 0 policy violations or mismatches. Noise 231 of 298 included items; precision 22.5%.
- **`no_answer`:** 4 of 7 questions admit something (false-admission rate 57.1%, empty-context rate 42.9%): 19 false-admission items, 1,468 raw content characters, local and cloud. This is the baseline any later D6 candidate must not exceed.
- **Cross-project false links:** the bird question (`d0-xp3`) recalls its two items but also admits 10 noise items, all Kestrel-project records, stand-ups and claims sharing the word.
- **Token stability:** 0/45 tokens changed by an unrelated write; 45/45 identical on an unchanged vault.

**Oracle status: PENDING INDEPENDENT ORACLE REVIEW.** One builder wrote the corpus, questions, expected/acceptable sets and wording labels, and has now seen baseline results, so these questions are no longer blind for that builder. Before any candidate run, an independent evaluator reviews the oracle (and may replace or extend it); per the blind protocol above, a later blind claim needs newly authored held-out questions. Nothing is tuned against this oracle. Self-authored threats apply in full: paraphrase and jargon are over-represented by design, the wording labels are mechanical term-overlap checks, and with 68 eligible items one item is about 1.5 points.

## Task

Build a small, deterministic synthetic corpus and a harness that evaluate Context Compiler retrieval:

- measure it before policy filtering, and as the governed context the model would actually receive;
- separate the reasons something is missing (the failure taxonomy below);
- compare the merged lexical retrieval with cheap, deterministic, local alternatives;
- report every relevance gain together with its precision, privacy and token-stability cost.

Run it with `python -m evaluation.retrieval` from the project directory, which writes `results.json` and `report.md`. `--check` verifies that the committed artifacts are current.

| File | Content |
|---|---|
| `evaluation/retrieval/corpus.json` | Synthetic vault: 99 hand-written records, 3 generated families (155 records) and 16 claims. |
| `evaluation/retrieval/queries.json` | 56 queries with explicit ground truth. |
| `evaluation/retrieval/aliases.json` | The fixed alias map used by one experiment. |
| `evaluation/retrieval/retrievers.py` | The experimental relevance functions (evaluation only; the app never imports them). |
| `evaluation/retrieval/harness.py` | Corpus loading, ground-truth validation, metrics, taxonomy, navigation, token stability and report. |
| `evaluation/retrieval/results.json` | Machine-readable results, per retriever and per query. |
| `evaluation/retrieval/report.md` | Generated tables, including per-query outcomes. |
| `tests/test_retrieval_evaluation.py` | Harness tests (see *Tests*). |
| `evaluation/retrieval/d0/` | D0 frozen inputs (corpus and queries; oracle pending independent review), run through the external-input path. Checked by `tests/test_retrieval_d0.py`. |

## Method

### Corpus

The vault holds 254 records (5 sensitive) and 16 claims. Every person, pet, project, amount and date is invented. The vault is built through the ordinary **trusted restore** path (`Vault.restore_trusted`), so storage triggers, lifecycle replay, evidence hashes and support derivation are the production ones:

- **Corrections:** records with `corrects` supersede their predecessor.
- **Claim histories:** each claim's `path` (for example proposed → approved → superseded) is replayed and validated.
- **Orphaned claim:** one claim's evidence link has no hash, so its support derives as `orphaned`.

Three generated families supply realistic, newer distractors that share vocabulary with old, correct evidence:

| Family | Items | Dates | Shared vocabulary |
|---|---|---|---|
| Weekly reviews | 60 | 2025–2026 | garden, budget |
| Stand-ups | 55 | 2025–2026 | checklist, owner, deploy |
| Run logs | 40 | 2025–2026 | morning, pace, km |

**Coverage.** A query can carry several tags.

| Category | Queries | Category | Queries |
|---|---|---|---|
| exact match | 7 | approved claims vs raw evidence | 8 |
| plural / morphology | 7 | proposed / contested / rejected / stale / orphaned / superseded claims | 7 |
| paraphrase, no shared words | 7 | sensitive evidence (local vs cloud) | 6 |
| synonym | 5 | corrections / superseded records | 3 |
| abbreviation / acronym | 5 | provenance-linked claims | 4 |
| names / entities | 11 | multi-evidence answers | 3 |
| temporal wording (as of 2026-10-19) | 5 | old correct evidence among many newer distractors | 6 |
| multiple related notes | 4 | needs more than the 12-item budget | 1 |
| distractors with overlapping vocabulary | 7 | | |

### Ground truth

**Judged by meaning, not by word overlap,** fixed before any experiment ran, and never edited after seeing results.

Each query lists:

- every **expected** item, with its intended governed outcome:
  - `evidence` or `approved_memory` for items that should reach the context;
  - otherwise the exclusion reason the compiler should give (`superseded`, `contested`, `stale`, `sensitive_cloud`, …), separately for the local and the cloud target;
- **acceptable** items, which may appear without counting as noise.

In total there are 99 expected items:

- **88 eligible locally**, of which 79 are eligible for cloud;
- **11 intentionally excluded**, each with its reason.

**Validation.** Before measuring, the harness checks every expected outcome against the production policy, treating the item as relevant (`context._reasons`). An expectation that disagrees with policy stops the run, and a test proves that typos are caught.

### What an experiment may change

A retriever here only supplies `score(text) -> (score, matched_terms)`, the seam `Vault.context_candidates` already takes. Everything else is the merged production code:

- **Candidate selection:** one read snapshot, top 50 per kind, provenance-linked claims.
- **Policy** (`build_bundle`): authority, sensitivity inheritance, disclosure, duplicates, budget, token.

The baseline is evaluated through `compile_context` itself, and a test proves that the experiment path with the production scorer is token-identical to `compile_context`. So a retriever can change what surfaces and in what order, never what may be used or disclosed. Every compile happens for the `local` and for a cloud target, but no provider is called.

The experiments' indexes are in-memory SQLite databases. They are built from a read-only snapshot and discarded after the run; nothing is written to the vault or persisted.

### Metrics

**Retrieval, before policy (candidate recall).** All matching records and claims are ranked by the retriever's score, with ties broken newest first and then by id (the production tie-break).

- **Recall@1/5/10/50:** the mean share of a query's expected items in the top K. Every expected item counts, including ineligible ones: surfacing an ineligible item is what lets the receipt explain its exclusion.
- **MRR**, overall and per category: mean reciprocal rank of the first expected item. *Temporal MRR* is MRR over the 5 temporal queries.

**Governed context, after policy.**

- **Governed recall** for local and cloud: per query, the share of eligible expected items included in their expected role; reported as the mean over queries and as item counts (`recalled / eligible`).
- **Noise:** included items that are neither expected nor acceptable. In a cloud plan these are private items that would be disclosed if the plan were approved.
- **Precision:** the share of included items that are not noise.
- **Cloud items:** the total number of items across all 56 cloud plans. This is the private disclosure surface an approval would cover.
- **Budget displacement:** expected eligible items excluded by the budget, either outranked or with a budget too small.

**Policy outcomes.** Exclusion reasons over all candidates, policy violations and policy mismatches.

**Load:** rows scanned per compile, matches, and candidates returned before policy. These are deterministic counts, not timings.

**Token stability.**

- *Unrelated write:* how many of the 56 local context tokens one unrelated write invalidates (a record matching no question).
- *Unchanged vault:* how many stay identical on a repeat compile *and* on an independently rebuilt, identical vault with freshly built retrievers. ADR-0005 §6.4 requires 100% here.

**Local navigation (discovery, not admission).** Items one stored link away (claim ↔ cited record, record ↔ its correction):

- from the **context** (included items);
- from the **preview** (included and excluded candidates, which the receipt lists).

Navigation never changes relevance, context or token. It counts how many expected items the context missed that a local view could still surface, and how many irrelevant items it would show.

### Failure taxonomy

Every expected item gets exactly one outcome per target:

| Outcome | Meaning |
|---|---|
| **Successful governed recall** (`recalled`) | Eligible, and in the context in its expected role. |
| **Authority/policy exclusion** (`policy_excluded`) | Ineligible, retrieved, and excluded for the expected reason. Correct behaviour, **not a retrieval failure**. |
| **Retrieval failure** | `no_match`: the item never matched the question. `provenance_only`: it surfaced only as a claim citing a retrieved record, which policy treats as `not_relevant` (ADR-0004 founder decision 3). |
| **Ranking failure** | `below_cutoff`: it matched, but ranked below the 50-per-kind retrieval cutoff, so it is invisible even in the receipt. `outranked`: the budget filled with items the question did not require, ranked above it. |
| **Context-budget failure** | Excluded by the budget although every included item was itself expected: the budget is too small for this question. |
| `policy_violation` / `policy_mismatch` | An ineligible item included, or an unexpected exclusion reason. Both must be 0, and are 0 for every retriever. |

### Experiments

These are cheap and deterministic only: no model, no network, no embeddings or vector store. **None is a proposal.** Each is measured to inform future, separately reviewed work.

| Retriever | What changes |
|---|---|
| `baseline` | Merged V0, unchanged: distinct question terms matched (`\w+`, English stopwords, one plural `s` trimmed). |
| `porter_count` | The same score over Porter-stemmed tokens (the SQLite FTS5 `porter` tokenizer): broad normalisation. |
| `porter_idf` | Porter tokens, each match weighted by IDF: normalisation + term weighting. |
| `fts5_bm25` | SQLite FTS5 (`unicode61`, no stemming) with `bm25()`. |
| `fts5_porter_bm25` | SQLite FTS5 with Porter stemming and `bm25()`. |
| `fts5_porter_bm25_aliases` | The previous retriever plus a fixed alias map of 28 generic groups. This is an optimistic **upper bound**, because the queries' author also wrote the map. |
| `fts5_porter_bm25_provenance` | The previous BM25 retriever plus one hop of relevance along stored links. Counterfactual. |
| `exact_stem` | **Experiment A:** exact matches first, stem matches second, and stem-only texts are admitted. |
| `exact_stem_tiebreak` | **Experiment A, without admission:** stems only order texts that already match exactly. |
| `baseline_provenance` | **Experiment B, context admission (counterfactual):** the merged baseline plus one hop of relevance along stored links. |
| `exact_stem_provenance` | **Experiment C:** A combined with B. |

**Experiment A — exact-primary / stem-secondary, defined precisely:**

- **Exact match.** A distinct question term (the production `terms_of`) that is among the text's production terms. The exact count is therefore exactly the baseline score; a test checks this for every query and document.
- **Stem match.** A question term with no exact match whose Porter stem (of any question word producing that term) is among the text's Porter stems.
- **Each term counts once.** A term that matches exactly is never counted again as a stem match, so a text matching a term in both tiers counts it as exact.
- **Score and ordering.** The pair (exact, stem) in lexicographic order, encoded as `exact + stem / (terms + 1)`.
  - One more exact match always outranks any number of stem matches.
  - Stem matches only break ties between equal exact counts.
  - In `exact_stem`, stem matches also admit texts with no exact match, ranked below every exact match.
  - In `exact_stem_tiebreak`, a text with no exact match scores 0, so the set of relevant texts is exactly the baseline's (also tested).
- **Recency and tie-breaking.** Unchanged: equal scores sort newest first, then by id.
- **Cutoff.** Unchanged: the top 50 per kind by that order. Stem-only texts therefore enter only after every exact-matching text.
- **Token binding.**
  - The score depends on the question and the text alone, never on other documents, so an unrelated write cannot change it.
  - Scores still enter the fingerprint unchanged; nothing is relaxed.
  - Adopting either variant would change relevance or ranking, so it would need a new `policy_version`.

**Experiment B — one-hop existing provenance links.** The links are only those storage already holds canonically: claim → cited record (`claim_sources`), record → citing claim, and a record's correction ↔ the record it corrects (`records.supersedes_id`). There is no graph database, no new schema and no inference. Two modes:

- **Navigation and discovery** (measured for every retriever, see *Metrics*): local exploration of stored links from what the preview shows. It adds no relevance, and context and token are unchanged.
- **Context admission** (`baseline_provenance`): **an evaluation-only counterfactual, not an authorised feature.** A document with no direct match inherits half the best direct score among its one-hop neighbours. That one scoring rule changes two things:
  - **Candidate admission.** Any positive inherited score makes the document a match in `Vault.context_candidates`, so it enters the candidate set and the fingerprinted retrieval state. The compiler then no longer marks it `not_relevant`.
    - Records and corrections reached only by a link were not candidates at all before.
    - Claims citing a candidate record were already surfaced as provenance links, but excluded as `not_relevant`.
  - **Candidate ordering and cutoff.** The inherited score places the document in the per-kind top-50 order and in the compiler's ranking, so it competes with direct matches for the cutoff and the budget.
  - **Unchanged.** The Context Compiler's authority, support, sensitivity, duplicate, budget and disclosure checks apply to admitted documents exactly as to any other candidate.
  - **Labelling side effect.** In the compiled preview (`ContextBundle.describe()`, which `/api/context/compile` returns), admitted documents appear with `relevance.via: lexical` and an empty `matched_terms` list. The content-free `ContextReceipt` records only ids, types, roles and exclusion reasons, so it shows no admission path at all.
  - **Status.** Admitting documents this way changes ADR-0004's current relevance rule (founder decision 3, preserved), so it is not authorised for production.

## Results

All tables are in [`evaluation/retrieval/report.md`](../../evaluation/retrieval/report.md), including per-query outcome letters for every retriever.

### Baseline (merged V0)

**Retrieval and governed context**

| R@1 | R@5 | R@10 | R@50 | MRR | Governed recall, local | Governed recall, cloud | Precision, local / cloud | Cloud items |
|---|---|---|---|---|---|---|---|---|
| 44.0% | 68.8% | 71.2% | 72.6% | 0.691 | 70.9% (66/88) | 70.4% (59/79) | 33.6% / 31.8% | 239 |

**Outcomes of expected items (local)**

| Outcome | Count |
|---|---|
| Recalled | 66 |
| Policy-excluded as expected | 10 |
| Retrieval failures: no match | 16 |
| Retrieval failures: provenance only | 2 |
| Ranking failures: below cutoff | 2 |
| Ranking failures: outranked | 1 |
| Budget failures | 2 |
| Policy violations | 0 |

**Load and token stability**

| Measure | Value |
|---|---|
| Rows scanned per compile | 270 |
| Mean matches | 9.7 |
| Mean candidates returned | 9.2 |
| Mean items included | 4.5 |
| Queries where the budget was binding | 8 |
| Budget-displaced expected items | 3 |
| Tokens changed by an unrelated write | 0/56 |
| Tokens identical on an unchanged vault | 56/56 |

Every expected exclusion is retrieved and explained, with one exception: the rejected claim behind a paraphrased question (q04) was never retrieved.

**The 22 eligible items the baseline misses** (local), grouped by the cheapest mechanism that could recover them:

| Mechanism needed | Items | Queries |
|---|---|---|
| Morphology: stemming | 2 | q06 *decide/decided*: old evidence tied with 60 newer reviews and **fell below the cutoff**. q07 *plant/planted*: no exact match at all. |
| Term weighting / length normalisation | 2 | q08 owner record **below the cutoff** behind 55 stand-ups (its approved claim was still recalled). q47 outranked by 40 run logs. |
| Fixed vocabulary (aliases) | 3 | q11 CI, q18 GP, q32 sofa/couch. |
| A link storage already holds (citation, correction) | 6 | q22, q38, q44, q56: evidence of a matching claim, or a correction of a matching record. q39, q46: approved claim surfaced only by provenance. |
| Meaning: paraphrase with no shared words | 7 | q04, q20, q21, q27, q30, q42 (one item), q43. |
| A larger budget, or temporal filtering | 2 | q53: 14 films this year, 12-item budget. |

### Gains versus costs, every retriever

Items recalled are out of 88 eligible locally and 79 for cloud. *Noise* and *precision* are local / cloud. *Displaced* is local budget displacement. *Unrelated* and *Unchanged* are local tokens out of 56.

**Recall and ranking**

| Retriever | Local | Cloud | R@1 | R@10 | MRR | Temporal MRR |
|---|---|---|---|---|---|---|
| `baseline` | 66 | 59 | 44.0% | 71.2% | 0.691 | 0.733 |
| `porter_count` | 68 | 61 | 43.1% | 73.9% | 0.686 | 0.733 |
| `porter_idf` | 69 | 62 | 44.9% | 74.8% | 0.693 | 0.717 |
| `fts5_bm25` | 57 | 50 | 40.6% | 71.0% | 0.664 | 0.340 |
| `fts5_porter_bm25` | 69 | 62 | 43.1% | 75.5% | 0.705 | 0.473 |
| `fts5_porter_bm25_aliases` | 72 | 64 | 54.7% | 80.9% | 0.797 | 0.473 |
| `fts5_porter_bm25_provenance` | 74 | 67 | 43.1% | 80.2% | 0.705 | 0.473 |
| `exact_stem` | 68 | 61 | 45.8% | 74.8% | 0.712 | 0.733 |
| `exact_stem_tiebreak` | 67 | 60 | 45.8% | 73.0% | 0.709 | 0.733 |
| `baseline_provenance` | 72 | 64 | 44.0% | 76.7% | 0.691 | 0.733 |
| `exact_stem_provenance` | 74 | 66 | 45.8% | 80.3% | 0.712 | 0.733 |

**Costs and stability**

| Retriever | Noise | Precision | Cloud items | Displaced | Unrelated | Unchanged |
|---|---|---|---|---|---|---|
| `baseline` | 166 / 163 | 33.6% / 31.8% | 239 | 3 | 0 | 56 |
| `porter_count` | 213 / 210 | 28.8% / 27.1% | 288 | 3 | 0 | 56 |
| `porter_idf` | 212 / 209 | 29.1% / 27.4% | 288 | 2 | 53 | 56 |
| `fts5_bm25` | 151 / 150 | 33.2% / 30.9% | 217 | 0 | 51 | 56 |
| `fts5_porter_bm25` | 212 / 209 | 29.1% / 27.4% | 288 | 3 | 53 | 56 |
| `fts5_porter_bm25_aliases` | 225 / 220 | 28.6% / 26.9% | 301 | 3 | 54 | 56 |
| `fts5_porter_bm25_provenance` | 223 / 220 | 29.2% / 27.6% | 304 | 4 | 53 | 56 |
| `exact_stem` | 213 / 210 | 28.8% / 27.1% | 288 | 3 | 0 | 56 |
| `exact_stem_tiebreak` | 165 / 162 | 34.0% / 32.2% | 239 | 3 | 0 | 56 |
| `baseline_provenance` | 173 / 170 | 34.2% / 32.3% | 251 | 3 | 0 | 56 |
| `exact_stem_provenance` | 223 / 221 | 29.2% / 27.3% | 304 | 3 | 0 | 56 |

No retriever produces a policy violation or mismatch, and no sensitive item enters a cloud plan under any of them (checked for every cloud bundle of every retriever).

**What a production version would need**

| Retriever | Derived state | Vault-wide statistics | Other dependencies |
|---|---|---|---|
| `baseline` | none (merged) | no | — |
| `porter_count`, `exact_stem`, `exact_stem_tiebreak` | none | no | A Porter stemmer: the FTS5 tokenizer, a vendored stemmer or a new dependency |
| `porter_idf` | none | yes, document frequencies per compile | A Porter stemmer |
| `fts5_bm25`, `fts5_porter_bm25` | a persistent FTS5 index, with Forget (`secure-delete`) and rebuild semantics | yes | — |
| `fts5_porter_bm25_aliases` | the FTS5 index | yes | A maintained vocabulary file |
| provenance variants | none: they read `claim_sources` and `supersedes_id` in the same snapshot | as their inner scorer | Reverses ADR-0004 decision 3 |

### Experiment A — exact-primary / stem-secondary

- **`exact_stem` recovers exactly what broad Porter recovers, and costs exactly as much noise.**
  - It recovers q06 and q07 locally and in cloud, with no regression.
  - It admits the same 213 / 210 noise items in total as `porter_count`; 8 local items differ, all in q22, q27 and q40.
  - It improves ranking over both broad Porter and the baseline: R@1 45.8% (Porter 43.1%, baseline 44.0%) and MRR 0.712 (0.686, 0.691). It keeps the baseline's temporal MRR (0.733).
  - **The hypothesis that tiering avoids Porter's noise is not supported.** The noise comes from *admission* (any stem-only match becomes relevant and fills unused budget), not from ordering.
- **`exact_stem_tiebreak` separates the two effects.** With stems only ordering exact matches:
  - it recovers q06 (old evidence that fell below the cutoff) and not q07 (which has no exact match), so 67/88 locally and 60/79 for cloud;
  - noise is 165 / 162 (baseline 166 / 163), precision 34.0% / 32.2% (baseline 33.6% / 31.8%), and cloud items 239 (baseline 239);
  - token stability is unchanged (0 and 56).
  - Recovering a morphology failure with **no exact match at all** necessarily widens the relevance gate, and that is where the noise comes from. Recovering one that is merely ranked too low does not.

### Experiment B — one-hop existing provenance links

**Navigation and discovery.** No relevance, context or token change; all counts are local.

| Start set (baseline) | Missed items discoverable | Neighbours shown | Of which irrelevant |
|---|---|---|---|
| From the context (included items) | 6 of 22: q08, q22, q39, q46, q47, q56 | 29 | 16 |
| From the whole preview (included and excluded candidates) | 10 of 22 (listed as excluded, or one hop away): the 6 above + q38, q44 and both q53 films | 13 beyond what the preview already lists | 8 |

Without changing a single compiler decision, a local view of stored links and of the existing receipt already surfaces 10 of the baseline's 22 misses.

**Context admission (`baseline_provenance`, counterfactual):**

- **Recovered:** 72/88 locally (+6: q22, q38, q39, q44, q46, q56) and 64/79 for cloud (+5). In cloud, q22's sensitive record becomes correctly `sensitive_cloud`-excluded instead of unretrieved.
- **Lost:** none.
- **Noise:** 173 / 170 (+7 / +7). Precision rises slightly, to 34.2% / 32.3%.
- **Cloud plans:** 251 items, up from 239. That is 12 more private items offered for approval: 5 expected, 7 irrelevant.
- **Policy handling:** admitted items are still subject to every unchanged authority, sensitivity, budget and disclosure check (0 violations, 0 mismatches).
- **Ranking:** R@1, MRR and temporal MRR equal the baseline's, but inherited items do enter the ranking (R@10 76.7% against 71.2%).
- **Tokens:** 0 changed by an unrelated write, and 56/56 identical on an unchanged vault.
- **Admission and navigation recover different items.** Admission gets q38 and q44, whose links start from excluded candidates. Navigation from the context gets q08 and q47, whose records are linked to included claims but lose ranking or budget under admission.

### Experiment C — combination (`exact_stem_provenance`)

- **Recovered:** 74/88 locally and 66/79 for cloud.
- **Its gains are exactly the union of A and B:** q06 and q07 from `exact_stem`, plus the 6 provenance items. No item appears in both, and none regresses.
- **Its cost is almost exactly the sum of both:** noise 223 / 221 (A alone 213 / 210, B alone 173 / 170), precision 29.2% / 27.3%, and 304 cloud items.
- **Token stability holds:** 0 changed by an unrelated write, and 56/56 identical on an unchanged vault.
- **Comparison with the BM25-based provenance diagnostic:** it matches its 74/88 locally (66 vs 67 in cloud) without its token churn (53/56) or its lost recency prior (temporal MRR 0.473), and with the same local noise (223).

### Findings

1. **Lexical upgrades are real but small.** Stemming and weighting recover 1–4 of the 22 misses. Broad stemming recovers 2, at +47 local noise items (213 against 166) and +49 cloud items (288 against 239).
2. **The cheapest noise-free gain is ordering, not admission.** Stem-as-tie-break recovers the one *invisible* failure (q06, old evidence below the cutoff) with no extra noise, cloud items or token churn. Every recovery that needs a wider relevance gate (q07, the provenance items) adds disclosure surface.
3. **Plain FTS5 regresses.** Its default tokenizer loses the baseline's plural trimming (57/88).
4. **BM25 removes an implicit temporal prior.** The baseline's ties sort newest first, which suits "latest" and "this year" questions. BM25 breaks those ties: temporal MRR falls from 0.733 to 0.473.
5. **Vault-wide statistics break token stability under unrelated writes.** IDF and BM25 scores depend on the whole vault, and scores are bound into the fingerprint, so one unrelated write invalidates 51–54 of 56 previews.
   - This is fail-closed (409, then re-preview), but almost any write would stale a pending approval.
   - Every text-local scorer (baseline, Porter, the exact-stem variants and the provenance variants over them) invalidates none.
   - All eleven retrievers keep 56/56 tokens on an unchanged vault.
   - Per the founder, the fingerprint is not relaxed to accommodate weighted scores.
6. **Paraphrase is untouched by everything lexical.** None of the 7 items that need meaning is recovered by any retriever. The corpus over-represents paraphrase by design, so its real frequency is unknown.
7. **Stored links are the largest deterministic lever, and most of it is available without admission.**
   - Admission recovers 6 items for 7 noise items.
   - Navigation, a local view of links from what the preview already shows, makes 10 misses discoverable without changing relevance, context or disclosure. This is the SB-2 direction.
8. **Governed context is precision-poor under every retriever (27–34%).** Whenever 12 or more eligible items share any question word, the budget fills with lexical noise, and in a cloud plan that noise is private data offered for disclosure. Any future recall gain must be judged against this.
9. **Scale is not measured.** Every compile scores every record and claim: rows scanned equals vault size (270 here), a deterministic count. This benchmark measures no latency and draws no conclusion about when an index would become necessary.

## Candidates for future evaluation — none authorised for production

Each candidate below would need its own Tier 2 PR, a `policy_version` bump, regenerated results here, independent review and founder approval.

- **Exact-stem tie-break** (`exact_stem_tiebreak`): the lowest-risk ranking candidate measured.
  - It recovers the one below-cutoff old-evidence miss without widening relevance.
  - It adds no noise, no cloud items, no derived state and no token churn.
  - It still changes ranking, so it is a policy change.
- **Navigation of stored links** (ADR-0005's SB-2, local navigation only): measured here as discovery only.
  - It needs no compiler change at all.
  - It belongs with the provenance-graph slice, not in context admission.
- **Stem admission** (`porter_count`, `exact_stem`) and **provenance admission**: measured, not recommended.
  - Each recovers items only by widening the relevance gate.
  - Provenance admission also reverses ADR-0004 decision 3 (ADR-0005's SB-8, deferred).
- **Deferred by founder decision:** IDF, BM25, FTS5, aliases and embeddings.

## Dependencies and sequencing

- **Workstream order** (ADR-0005 §11, approved direction):
  1. SB-1: this benchmark.
  2. SB-2: the computed, read-only provenance graph (local navigation only) and a one-way Obsidian snapshot export (a ZIP or a new folder, via a manual CLI).
  3. SB-3: human-declared projects, concepts and membership.
  4. SB-4: a lexical change, none authorised (R1); any proposal is its own Tier 2 PR.
  5. SB-5: local semantic retrieval, if evidence justifies it.
  6. SB-6 and SB-7: temporal semantics and structured typed MemoryClaims.
  7. SB-8: possible graph-assisted model context, after evaluation and a new ADR-0004 policy decision.

  Level 5 stays deferred.
- **Storage-integrity dependency.** PR #3's review found a pre-existing storage-contract defect on `main`, now documented in [SECURITY-GATE](../SECURITY-GATE.md).
  - Raw SQLite `INSERT OR REPLACE`, `REPLACE` and `UPDATE OR REPLACE` naming an existing rowid can bypass the tombstone and immutability triggers on connections with `recursive_triggers` off, which is SQLite's default.
  - That threatens permanent Forget identity and immutable history.
  - It needs its own high-priority, independently audited Tier 2 repair, required before production SB-2 (ADR-0005 §15.1). It is not fixed here.
  - It does not affect this benchmark's results: the harness writes only through `Vault.restore_trusted`, which issues plain `INSERT`s, and no evaluation code issues `REPLACE`.
- **Integration order:**
  1. *Done:* PR #3 passed its independent audit (Codex PASS at the specification level on `591c011`).
  2. *Done:* the founder approved ADR-0005's direction (2026-10-21).
  3. *Done:* PR #3 merged (`c6ef14b`).
  4. *Done:* this PR merged that `main`. The merge had no conflicts, and the regenerated results are byte-identical.
  5. This PR reruns all tests and CI on the integrated commit.
  6. This PR receives a fresh independent audit.
  7. The founder decides on merge.

## Remaining founder decisions

These remain open (ADR-0005 §12.2 lists the same four):

1. Whether any candidate above, most plausibly the exact-stem tie-break, should ever be prepared as a production proposal (R1: its own Tier 2 PR). Several sub-questions would follow:
   - the stemmer implementation (FTS5 tokenizer, vendored stemmer or new dependency);
   - its availability where SQLite lacks FTS5;
   - its `policy_version`.
2. A relevance floor, threshold or cloud-specific policy to address precision (27–34%; R4). Each needs its own evaluation, a versioned policy and separate Tier 2 review.
3. Evaluation follow-ups:
   - **No-evidence queries.** Every bundled query has at least one expected item, so these results do not measure what is offered when nothing is relevant. The December 1 extension supports explicit external no-source cases; independently authored corpus/oracle work and measured acceptance remain outstanding.
   - **A private, founder-run local evaluation on real notes**, never committed and only after the applicable Security Gate approval. Explicit external paths are supported by the December 1 evaluation extension; this does not authorize real-data use.
4. Evaluation infrastructure:
   - `evaluation/` as a non-shipped package;
   - pytest `pythonpath = ["."]`;
   - a test that requires the committed results to match the code, so any change to retrieval or policy regenerates them in the same PR.

## Tests

`tests/test_retrieval_evaluation.py` runs in the normal suite:

- **Artifacts:** the committed `results.json` and `report.md` are exactly what the code produces, and two runs are identical.
- **Ground truth:**
  - it agrees with production policy, and injected typos are caught;
  - the corpus restores completely and carries no contact details.
- **Production path:** with the production scorer, the experiment path is token-identical to `compile_context` for every query and target.
- **Policy invariants:** no retriever can put an ineligible, non-authoritative or sensitive item into a plan. Every cloud bundle of every retriever is checked.
- **Token stability:**
  - every retriever is deterministic on an unchanged vault;
  - text-local scorers are stable under an unrelated write;
  - weighted ones are not.
- **Exact-stem scorer:**
  - the exact tier equals the baseline score for every query and document;
  - the tie-break variant's relevant set equals the baseline's;
  - exact matches outrank stem matches, with no double counting.
- **Harness logic:** every branch of the outcome taxonomy, the ranking tie-break and the alias rewriting are tested.

The module is skipped where SQLite lacks FTS5.

`tests/test_retrieval_d0.py` checks the D0 fixture's structure, labels and policy consistency (see *D0 evaluation slice*); it pins no D0 result.

## NOT MEASURED

- **Answer quality:** generated-answer correctness, abstention, and the temporal interpretation of answers ("then" vs "now", correction vs change). No model is called.
- **Questions with no relevant evidence in the committed 56-query corpus.** The December 1 extension tests harness mechanics for them, not a new representative or blind benchmark.
- **Narrower settings:** pinned questions, other languages, and real usage frequencies.
- **Latency and scale behaviour.** Hardware-dependent, deliberately not measured.
- **Lineage sensitivity** (D15; [ADR-0007](../adr/0007-lineage-sensitivity.md) PROPOSED; tested in `tests/adversarial/test_lineage_sensitivity.py`): whether a private successor claim restates a sensitive predecessor.
- **Real or sensitive data:** only after the Security Gate passes.

## Threats to validity

- **Self-authored:** one author wrote the corpus, the queries, the ground truth and the alias map. Hard categories are deliberately over-represented, so counts show which mechanism fixes which failure, not how often each failure occurs.
- **Small:** with 88 eligible items, one item is about 1.1 points. Differences of one or two items are not significant.
- **Inheritance rule:** the provenance experiments use one rule (half the best neighbour's score), and it controls both admission and ranking.
  - **Admission:** every otherwise unmatched one-hop neighbour of a directly matching document gets a positive score, so it becomes a candidate and is no longer `not_relevant`.
  - **Ordering:** the factor of ½ sets where it sits against direct matches, and so whether it survives the per-kind cutoff and the budget.
  - **Not measured:** other factors or thresholds.
  - **Unchanged:** the Context Compiler's authority, sensitivity, budget and disclosure checks.
- **Platform:** `bm25()` and the exact-stem scores are rounded to 6 decimals. Noise depends on the `acceptable` lists.

## Out of scope

The following are excluded:

- production retrieval, Context Compiler, disclosure or storage changes;
- agents and external actions;
- autonomous memory promotion;
- embeddings or vector databases;
- graph databases or new schema;
- background jobs;
- cloud infrastructure;
- mobile or Pocket work;
- real personal data.

## Evaluation procedure

1. Run `pytest -q`, `pytest -q tests/adversarial`, `python -m evaluation.retrieval --check`, `git diff --check` and `python -m compileall -q src tests evaluation`.
2. Review the corpus and ground truth for bias toward any retriever, then check the claimed gains and costs against `report.md` and `results.json`.
3. Confirm that no experiment code is imported by `src/`, and that the baseline is `compile_context` unchanged.
4. The founder decides. This PR changes no production behaviour.
