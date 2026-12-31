# Knowledge bank and reflective intelligence: critical architectural review

**Status:** research record (2026-11-28). Not approval, not an ADR and not a decision-register entry. It reviews the founder's brief *Sovereign OS — a lifelong knowledge bank and a reflective personal intelligence* against the repository as it stood on 2026-11-28, and records the founder's direction given in response (§11). Nothing here changes code, schema, policy or data. Recommendations bind only as recorded in [`FOUNDER-DECISIONS.md`](../FOUNDER-DECISIONS.md); the founder's decisions of 2026-11-28 are in §12 and in that register. The Security Gate remains **NOT PASSED**.

**Reviewed against:**

| Source | Version read | Standing on 2026-11-28 |
| --- | --- | --- |
| `main`: [Constitution](../../CONSTITUTION.md), [ARCHITECTURE](../../ARCHITECTURE.md), [ROADMAP](../../ROADMAP.md), [ADR-0003](../adr/0003-memory-claim-authority.md), [ADR-0004](../adr/0004-governed-retrieval-context-compiler.md), [ADR-0005](../adr/0005-governed-second-brain-architecture.md), [ADR-0007](../adr/0007-lineage-sensitivity.md), [systems registry](../architecture/systems-registry.toml), [Benchmark 0003](../benchmarks/0003-retrieval-evaluation.md), [Security Gate](../SECURITY-GATE.md), [build plan](../engineering/BUILD-AND-INTEGRATION-PLAN.md) | `ab93036`, 2026-11-25 | Constitution v0.3 not ratified. ADR-0003 and ADR-0004 approved 2026-10-19 and implemented. ADR-0005 approved as direction. ADR-0006 ratified. ADR-0007 proposed, not implemented |
| [PR #26](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/26): ADR-0008 revision 2, founder decisions of 2026-11-28, registry and roadmap updates | `cce666f`, 2026-11-28 | Not merged. ADR-0008's V0 direction approved, detailed text not ratified. T3 chosen as direction only |
| [PR #27](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/27): second-brain reference review and dense-retrieval pilot | `6b21035`, 2026-11-27 | Not merged; a research record that authorizes nothing |
| [PR #12](https://github.com/solnoctua/Sovereign-OS-Founding-Repository/pull/12): first-use trial (WP-4) | `4a37f84`, 2026-10-22 | Open; founder results not recorded |

## Summary

The vision is sound, and most of it fits Sovereign's kernel without a new authority model. It bundles three things that need separate contracts: a conversation archive, a small set of adopted knowledge objects, and an outcome-learning practice whose evidence Sovereign mostly cannot observe.

1. **Separate retention from influence.** Keep conversations cold by default: retained and searchable, shown as navigation, in model context only once you promote them (decision 1, §11.1).
2. **A knowledge object is an adopted claim plus a human-declared dossier.** No new lifecycle is needed. The first version needs no code: self-contained framework and decision claims work today on project knowledge.
3. **Record expectations at the moment of decision, starting now.** It is the cheapest feature in the vision and the only real defence against hindsight. Outcome learning without it is storytelling.
4. **Contextual reflection is Part I with labelled roles; proactive reflection is a threshold 6 capability.** The founder's ordering is right. Begin with counts over structure the founder declared, not inferred patterns.
5. **Four rules conflict as written with durable conversations:** query-text persistence, model-answer persistence, provisional context, and admission through membership. Each has a small fix, and ADR-0003's authority model stays intact.
6. **D15 will push the best-evidenced, longest-revised knowledge out of cloud reach.** Local inference and D16 become necessary for the ten-year vision.
7. **The Security Gate, not features, gates real value.** Until threshold 3, use the Sovereign project's own history as the longitudinal test corpus.

## 1. Interpretation of the vision

Sovereign is becoming a governed personal case library: a lifelong record of what the founder thought, decided, tried and learned, which Sovereign can reassemble for the problem at hand, whatever model is used.

**What makes it different**

- **From assistant memory.** Typical assistant memory features store model-extracted facts about the user, with the model as author. Sovereign keeps evidence and the person's own approved interpretations, with provenance, Forget and exact disclosure. The model never owns the memory.
- **From retrieval over a chat archive.** Retrieval returns similar passages. The vision needs a whole method with its assumptions, revisions and failures, and an honest account of what is current.
- **From a notes app.** Notes have no authority model. Sovereign separates what was said, inferred, believed, decided and unknown (Constitution Art. IV.1).
- **The novel part** is procedural and reflective knowledge about the person: how they approach problems, and what happened when they did. That is case-based reasoning over one life, with the person as the judge of every case.

**Ambiguities that change the architecture**

1. **Is the archive or the distilled layer the asset?** If transcripts are the asset, distillation is a revisable index. If distilled knowledge is the asset, transcripts are evidence that may expire. This review's reading: the archive is the durable asset, and distillation is an interpretation the person owns and revises (decision 1).
2. **"Recognize useful relationships": found when asked, or stored?** A connection found while compiling one request is ephemeral and needs no approval. A stored connection is a claim with authority. The brief uses one phrase for both.
3. **Methods or a model of the person?** "How you learn" slides easily into "what you are like". The first is a method; the second is an identity-shaping inference that Art. IV.4 reserves for explicit approval (decision 5).
4. **Who knows an outcome happened?** If the person records outcomes, the learning layer is a disciplined journal. If Sovereign infers them from conversation, it is an inference engine with every bias the brief warns against. This is the largest fork (decision 4).
5. **Three authorizations, not one.** Retaining a conversation, retrieving it later and sending it to a provider are separate permissions. "Authorized conversation" covers all three in the brief; the design cannot.
6. **Continuity across providers** means continuity of compiled context, not of a model's reasoning. Sovereign can guarantee only the first.

## 2. Critical assessment

The five-way split into preservation, distillation, reconstruction, application and reflection is right, and most of it fits the kernel. The weak points are outcome observability, retrieval discovery, approval burden and an unexamined "compounding" metaphor.

**Compelling**

- **The split maps onto what exists.** Preservation is evidence, distillation is proposed claims, adoption is approval, reconstruction and application are compilation, reflection is review.
- **Competing interpretations are already expressible:** two claims citing the same evidence, one of them `contested`.
- **Immutable claim text is an underrated asset.** An expectation written before an outcome cannot be rewritten afterwards. That is the core defence against hindsight bias, and ADR-0003 already enforces it in storage.
- **Part II subordinate and opt-in** is what Art. II.5 and VII.3 require.

**Difficult**

- **Outcomes are mostly invisible.** Sovereign sees what it is told, not what happens. Reported outcomes will be the salient ones, so the sample is biased before any model touches it.
- **Causal lessons from one to five episodes are unreliable.** The honest output is "here is what happened last time, and what you expected then", not "this method works for you".
- **Discovery, not completeness, is the bottleneck.** In PR #27's pilot, project jargon and abstract questions defeated both lexical retrieval and a small embedding model (first-use paraphrases: 0/6 to 2/6).
- **Applicability needs recorded assumptions.** A model can flag that a framework's assumption has changed only if the assumption was written down.
- **Approval capacity is finite.** Working hypothesis: 5–15 considered decisions a week. The first-use trial (PR #12) defines an approval-burden measure; it has no founder results yet.
- **The framework-fragmentation finding is thin.** It comes from six builder-written probe questions with an unreviewed oracle. It is plausible, not established.

**Unnecessary**

- **A separate procedural-memory store or schema.** Methods are claims of a kind, plus organization.
- **The seven-step cycle as a data model.** Only three things need recording, each optional: the expectation before, the observation after, and the person's interpretation.
- **Scoring formulas for interruptions.** A few yes-or-no gates and a budget are auditable; a score only looks precise (§6).
- **Stored "habit patterns".** Recompute patterns from dated episodes when asked; do not store them as traits.

**Potentially misguided**

- **"Compounding" is the wrong metaphor.** Knowledge decays, and a stale framework has negative value. The better model is a maintained library: acquisition plus weeding, with retirement as a first-class act.
- **Effortless reconstruction can erode the skill it serves.** If Sovereign always recalls for the person, they recall less (Art. II.4). Offer a recall-first posture: Sovereign asks what the person remembers of the earlier decision before showing it.
- **Cross-domain recall is an information flow.** A note from a health conversation surfacing in a startup chat with a cloud model can be labelled private and still be out of place. Scopes are needed, not only labels.
- **Keep-everything conflates retention with influence.** The value of any one conversation is speculative; the cost of a decade of transcripts is concrete: breach, legal process, third parties, self-censorship. Retention is cheap and safe only if retained material does not flow into context by default (decision 1).

## 3. Recommended knowledge model

Keep one authority model and add three attributes: what kind of thing an item is, when it held, and which human-declared dossier it belongs to. Episodic, semantic and procedural are useful words for readers. The axis the architecture needs is epistemic standing, not memory type.

**Is the three-way separation sufficient?** It is a good reader's taxonomy and a poor schema. A method can be a hypothesis, an adopted rule or a retired one; its standing and its time govern it. The triad also misses five forms of knowledge the vision depends on:

- **Intentions and commitments:** goals and plans, which point to the future and change status.
- **Expectations:** what was predicted before the outcome. Without them there is no learning signal, only stories.
- **Open questions:** known unknowns, often the most reusable thing a project leaves behind.
- **Norms:** principles and values. They are adopted or retired, not true or false.
- **Distinctions:** "this is not the same situation, because…". Usually written when rejecting an analogy, and valuable later.

**Does episodic memory already contain most of it?** As raw material, yes. Distillation earns its cost in three places only: it records the adoption decision, it makes a method one retrievable unit, and it stays stable across models.

| Concept | Represented as | What approval means | New contract |
| --- | --- | --- | --- |
| Episode (conversation, session) | Thread and messages in the vault (T3) | Nothing: a record of what was said | Yes: PR A2 storage contract and an ADR-0005 state class |
| Source evidence | `records` | Evidence, not belief | No |
| Fact or conclusion | Claim, kind `fact` | Accepted, not verified | Kind field (PR E) |
| Decision | Claim, kind `decision`, with an optional expectation and review date | Decided | Kind field, review date (PR E) |
| Principle | Claim, kind `principle` | Adopted; retired by supersession | Kind field and a normative reading of approval |
| Method or framework | Self-contained claim, kind `method`; a dossier once it outgrows one claim | Adopted | Kind (PR E); dossier (SB-3) |
| Goal | Dossier of kind `goal`; each status change a dated observation claim | Status derived from the latest approved observation | SB-3; no new lifecycle |
| Experiment | Dossier grouping an expectation claim and its observation claims | As its claims | SB-3 and kinds |
| Outcome | Claim, kind `observation`, citing the record it rests on | Accepted as reported; evidence source shown | Kind field |
| Reflective hypothesis | Claim, kind `hypothesis`, usually `origin = model` | Never approved memory; may be kept as a hypothesis | Kind and a provisional context role (ADR-0004 amendment) |
| Cross-project connection | Navigation suggestion computed on read, or a membership decision | None, or organizational | No, or SB-3 |

**Organizational only, no new authority:** kind, dossier membership, review dates, cue phrases. **New contracts:** conversation storage, a provisional context role, the normative reading of approval, and valid time (approved as direction, D10, but unbuilt).

**The brief's questions, answered**

- **Methods and principles as MemoryClaims?** Yes, as kinds. A kind changes rendering and review prompts, never the lifecycle (ADR-0005 D3).
- **Observation or generalized rule?** An observation is dated and scoped to the episodes it cites. A rule states conditions beyond its evidence. Show the kind, require a scope sentence for rules, and show a count beside each rule, such as "rests on 1 episode".
- **Confidence, applicability, context?** Store no model-asserted number. Show what can be counted: episodes cited, counterexamples linked, applications never reviewed. Scope and caveats are written in words.
- **A method that stops working?** Supersede it with the reason `change` ("worked then, not now") or `correction` ("never worked"): ADR-0005 §8.3. The learning model depends on it, so build it before kinds multiply.
- **History without treating it as current?** Superseded items already never reach context as current (ADR-0004). Add a dated `historical` role with the supersession reason (PR #27 S10).
- **Lessons whose outcome is unknown?** That is the normal state. A decision or hypothesis carries a review date. No recorded outcome means unknown, never success or failure (the false-absence rule, S1, applied to outcomes).

## 4. How knowledge compounds

Knowledge should enter the bank at a few deliberate moments, above all the moment of decision, and never by bulk extraction. The process costs one human act per durable item, and it records the expectation before the outcome is known.

```mermaid
flowchart LR
  R["Retain: thread kept, no authority"] --> N["Notice: up to three candidates"]
  N --> A["Ask: expect what? review when?"]
  A --> D["Adopt: you approve, origin shown"]
  D --> O["Organize: you file it in a dossier"]
  O --> P["Apply: compiled with counterexamples"]
  P --> V["Review: outcome you record later"]
  V --> S["Revise: supersede with a reason"]
  S -- "applied again" --> P
  N -. "not kept" .-> X["Dismissed: gone with its thread"]
```

1. **Retain.** The thread is stored under its retention setting (T3). Nothing is distilled and nothing gains authority.
2. **Notice.** At the end of a substantive thread, Sovereign offers at most three candidates. Signals, most reliable first: the person said so ("remember this", "I've decided"); a decision or commitment with a date; a correction of or contradiction with an approved claim, shown only with verbatim quotes from both sides (PR #27 S7); a model-proposed candidate, labelled as such. Novelty, repetition and model-judged importance are not signals on their own.
3. **Ask at decision time.** For a consequential decision, one question: "Record this? What do you expect, and when should we look back?" This is the highest-value intervention in the vision.
4. **Adopt.** One act creates and approves the claim. If the model drafted the words, `origin = model` stays, with the approval in its history. For principles and methods, approval means adoption; "keep as hypothesis" is a separate choice.
5. **Organize.** The person places items in dossiers. Sovereign may suggest membership (§11.2).
6. **Apply.** The compiler assembles current claims with their scope, dates and counterexamples (§5).
7. **Review.** On the review date, or when the topic returns, Sovereign asks what happened. The person records an observation citing its evidence.
8. **Revise.** Supersede with a reason, retire a principle or contest a claim. Nothing is rewritten.

**Approval stays mandatory for:** anything that becomes approved memory; every adoption of a principle or method; every outcome observation; every statement about the person; any membership that can admit items to a cloud plan. **No approval is needed, because nothing gains authority, for:** retaining a thread under its setting; indexes; navigation suggestions; the person's own relevance and suppression preferences; deterministic thread titles. Model-written titles summarize private text, so they stay proposals.

**The review queue is not canonical.** Candidates live with their thread and leave with it, and a deletion invalidates any queued proposal (revision fence, S9). Model-drafted candidates need ADR-0003's reserved `origin = model` path, opened only through PR E, as ADR-0008 §7 already requires.

**Outcomes, causes and counterexamples**

- **What is an outcome?** A dated observation made after an expectation, citing what it rests on: a note, an attached document, or something said in a conversation. The source is shown; a reported outcome is not a verified one.
- **Never reported?** Then it is unknown. "Due for review" is a list the person opens, not a judgment.
- **Several factors, or correlation mistaken for cause?** Sovereign attributes no causes. Interpretations are claims, and competing interpretations coexist.
- **Failed predictions?** The expectation and the later observation are shown side by side. Only the person marks a prediction met or missed.
- **Hindsight bias?** The expectation is an immutable claim written before the outcome, and its original wording is shown when the outcome is recorded.
- **Counterexamples?** An observation that contradicts a method joins the method's dossier and is shown with it. It never silently demotes the method, and the method never hides it.
- **Adopted or merely proposed?** Status and origin already separate them.

**Safeguards against a distorted bank.** The raw archive stays, so any lesson can be checked against what was said. Each method shows how many episodes it rests on and how many related threads have no recorded outcome. The acceptance rate of model proposals is reported: a rate near 100% suggests rubber-stamping (Amendment candidate D).

## 5. Part I architecture: the persistent knowledge bank

The smallest coherent bank is four additions to the existing kernel: a conversation archive inside the vault, human-declared dossiers, claim kinds with valid time, and compiler roles that can assemble a dossier. None needs a new authority lifecycle, and the first useful version needs none of them.

```mermaid
flowchart LR
  subgraph K1["K1 vault: one transaction, one Forget"]
    REC["Records: evidence"]
    CL["Claims: approvals, supersession"]
    KT["NEW Kinds and valid time: PR E, SB-6"]
    CA["NEW Conversation archive: PR A2, T3"]
    DO["NEW Dossiers and cue phrases: SB-3"]
    SP["NEW Surfacing preferences"]
  end
  subgraph K2["K2 Context Compiler: the single path to any model"]
    RE["Retrieve: lexical match plus cue phrases"] --> GO["Govern: authority, D15, message scope"]
    GO --> AS["NEW Assemble the package: roles, core members, counterexample slot"]
    AS --> PV["Exact preview"]
  end
  subgraph UI["Interfaces"]
    CO["Conversation"]
    RQ["NEW Review queue"]
    DV["NEW Dossier view"]
    RP["NEW Review page"]
  end
  K1 -- "reads one snapshot" --> RE
  PV -- "exact preview" --> UI
  PV -- "after approval" --> PR["Provider: rendered messages"]
  UI -- "approvals, filing, keeping via K1" --> K1
```

**Available now, with no code (threshold 2 data only).** Write a framework as one self-contained approved claim: its name, when to use it, steps, assumptions and known limits, citing up to 8 records within 2,000 characters (`claims.MAX_SOURCES`, `claims.MAX_TEXT`). The compiler already retrieves such a claim lexically and includes it as approved memory. Write decisions the same way, with the expectation and a review date in the text. This is PR #27's S8 as a convention, and it starts the learning clock months before any feature ships.

| Addition | What it holds | Builds on | Contract |
| --- | --- | --- | --- |
| Conversation archive | Threads, messages, per-turn content-free receipts of items used, a retention setting, an influence rung (§11.1), a label set by the person | ADR-0008 §7 option T3; K1 triggers; suffix invalidation (ADR-0008 §6.2) | PR A2 (Tier 2) and an ADR-0005 amendment adding a state class |
| Dossiers | Areas, projects, frameworks, goals, open questions; cue phrases; membership of records, claims, threads and other dossiers | ADR-0005 class 3, SB-3, D2 | SB-3 schema ADR (Tier 2) |
| Kinds and time | `kind`; `valid_from` and `valid_until`; supersession reason; optional review date | ADR-0005 §8.3, D10, SB-6; PR #27 S8 | PR E and SB-6 (Tier 2, extending ADR-0003) |
| Compiler roles | `historical`, `provisional` and `episode` beside `approved_memory` and `evidence`; dossier assembly; per-message scope | ADR-0004 prompt boundary; PR #27 S4, S5, S10 | PR D: an ADR-0004 amendment and a new `policy_version` after D15's v1 |

| Unit | Strength | Weakness | Role |
| --- | --- | --- | --- |
| Raw episode excerpt | Faithful to what was said; dated | Long, noisy, unlabelled; may restate sensitive items | Navigation, then reference rung (§11.1) |
| Distilled claim | Short, adopted, stable across models | Loses the reasoning | The core of every package |
| Project hub | Orients across months | Organizational only; asserts nothing | Discovery and grouping |
| Approved framework | One unit, ready to apply | Goes stale; can hide its failures | Applied with assumptions and counterexamples |
| Combined package | Current claims, scope, counterexamples and dated evidence together | Budget pressure; more to disclose | The default for a matched dossier |

**Package assembly**, in priority order, within the existing 12-item and 12,000-character budget (R5):

1. Current approved claims of the matched dossier, with scope and assumptions written into their text.
2. **A counterexample reserve.** If a counterexample or failed application exists, one slot is held for the most recent, so confirming evidence cannot crowd out disconfirming evidence.
3. Dated evidence and recorded outcomes.
4. Provisional items, labelled, only in a reflection mode or on request.
5. Episodes from reference threads (§11.1); retained threads only as local navigation.

**Discovery before completeness.** Cue phrases written on each dossier ("when I'm valuing a company"), matched lexically, handle the founder's own jargon, which defeated both retrievers in PR #27. Aliases and dense admission follow PR #27's pre-registered gates.

**Stale numbers inside a sound framework.** A method claim holds no figures; figures live in dated fact claims or records. Evidence already reaches the model with its capture date, and PR #26 adds the recorded date for approved memory in conversation turns (S4); its proposed system prompt forbids presenting a dated item as current. An advisory hint at approval ("this method contains figures: split them out?") keeps the discipline.

**Three rules the extensions must keep**

- **A kept message becomes a record that points to its source message and inherits its effective sensitivity** (§13.2, rule 5). Otherwise keeping is restatement outside lineage, ADR-0007's main residual (R1).
- **Evidence sent to a model says who wrote it:** the person's note, a model reply that was kept, or an imported document. Today only the label, text and date are sent. Without this, an old model's speculation returns as evidence.
- **Membership admits only core members, and local first.** Admission through membership is the kind of relevance change R3 and D5 deferred; human declaration makes it defensible, not free (decision 2).

## 6. Part II architecture: reflective intelligence

Contextual reflection is a rendering mode of Part I and belongs early. Scheduled proactive reflection is a new autonomous capability and belongs behind Security Gate threshold 6. Start with deterministic counts over declared structure, not model-inferred patterns.

| | Contextual reflection | Scheduled proactive reflection |
| --- | --- | --- |
| Trigger | The message being written now | A schedule or a stored condition |
| Data scope | This turn's compiled package | A bounded slice of history |
| New machinery | A labelled context role and a local aside in the UI | Scheduler, standing grant, budget and stop control; none exists (README: no background scheduler) |
| Disclosure | Only within the turn's approved plan; asides stay local | Batch review of history by a cloud model is bulk disclosure (ADR-0005 §6.7), so it needs a local model |
| Interruption cost | Low | High: it starts a conversation the person did not choose |
| Security Gate | Same threshold as the conversation | Threshold 6 |
| Typical failure | A wrong analogy in the moment | Monitoring, nagging, behavioural management |

**Three tiers of signal, most trustworthy first**

1. **Counts over declared structure.** "Goal postponed three times." "Two of five project dossiers have no activity after the architecture stage." "This plan contradicts principle P, adopted in March." Deterministic, auditable, with a visible denominator.
2. **Model-proposed analogies, in conversation only.** Shown as a hypothesis, citing labels, with quotes checked verbatim (S7) and a bounded search for counterexamples. Never persisted unless kept.
3. **Scheduled review, pull first.** A review page the person opens, generated when opened. Push comes only after threshold 6 and measured value.

| Intervention | Minimum evidence | Who may initiate |
| --- | --- | --- |
| Contextual reminder | One relevant approved item | Sovereign, in an active conversation |
| Reflective question | One cited episode that matches the current topic | Sovereign, in conversation; dismissible |
| Inferred pattern | Two or more independent episodes with recorded outcomes, cited, with alternative explanations named | Sovereign, only in a reflection mode or on the review page |
| Warning | A directly contradicted adopted principle, or a recorded failure of the same method | Sovereign, in conversation |
| Behavioural recommendation | Never unsolicited | Only the person, by asking |

**Gates, not scores.** An unsolicited aside appears only if every gate holds: it concerns a dossier or goal active now; it cites the evidence its tier requires; the same pattern was not dismissed within its suppression window; the frequency budget allows it; its items are eligible for this conversation's scope. False positives cost more than misses, so the budget falls automatically when dismissals rise, and never rises without the person's instruction.

| The person says | Sovereign records | It never infers |
| --- | --- | --- |
| "That connection is useful." | A relevance preference for this pairing | That the pattern is true |
| "That's not the same situation." | Suppression of the pairing; optionally the stated difference, as a distinction | That the earlier lesson was wrong |
| "Stop bringing this up." | A suppression rule with chosen scope and expiry | Anything about the topic itself |
| "This principle no longer applies." | Nothing as feedback: it is a revision (retire or supersede) | — |
| "Remind me of this next time." | A cue phrase on the dossier | General importance |

Surfacing preferences are a small canonical class of the person's own statements, forgotten with their subject. They never feed authority, sensitivity, or relevance for model context.

- **Profiling.** Under decision 5, model-inferred generalizations about the person are never stored.
- **Consent.** Pointers to earlier work are part of Part I; pattern observations are opt-in; everything respects the Silence posture (ARCHITECTURE §4E).
- **Accuracy.** With small samples most inferred patterns are noise; counts and cited counterexamples are the guardrail.
- **Cognitive impact.** Show the evidence and ask what the person sees before stating Sovereign's hypothesis: the Train posture (Art. II.3–II.4).
- **Agency.** Abandoning a goal is a legitimate outcome, not a failure.

## 7. Compatibility with the existing architecture

Most of the vision is already decided or anticipated. Four rules conflict as written with durable conversations and knowledge reconstruction, and each has a small fix. Nothing requires reopening ADR-0003's authority model.

**Already supported, with no new authority mechanism (on `main` unless marked PR #26):** evidence versus claims, human-only approval, immutable claim text and supersession history (ADR-0003); competing interpretations as separate or `contested` claims; provenance navigation computed on read (SB-2a, PR #21); exact-plan disclosure and inert model output (ADR-0004); provider portability with visible carryover (ADR-0008, PR #26); dated context and the false-absence rule in conversation turns (S1, S4, PR #26); self-contained framework and decision claims as a convention.

**Anticipated but not implemented:** human-declared projects and concepts (ADR-0005 class 3, SB-3, D2); valid time and correction versus change (SB-6, D10, approved as direction); typed relations as structured claims (SB-7, D3); durable conversations (ADR-0008 §7; T3 chosen 2026-11-28; PR A2 not yet written); reviewed contribution and model-proposed claims (PR E, `origin = model`); claim kinds, quote-verified contradictions, revision fence, challenge mode, labelled history role and per-message scope (PR #27 S5, S7–S10, unmerged); better retrieval (Benchmark 0003 extension, PR D); cognitive postures (ARCHITECTURE §4E, M3); goals, intentions and outcome measurement (ARCHITECTURE §12; SOV-003, SOV-005); Level 5 (SB-9, threshold 6).

**Genuinely new requirements:** (1) conversation history as a state class with retention over years; (2) conversation text as a retrieval source and `episode` role; (3) provisional knowledge in model context; (4) context admission through human-declared membership; (5) normative claims, where approval means adoption; (6) expectations, review dates and outcome observations; (7) surfacing preferences; (8) a sensitivity rule for text typed into conversations, which carries no label today; (9) a time-aware knowledge map (§11.3); (10) Sovereign-proposed and, under earned autonomy, Sovereign-filed dossier membership (§11.2).

| Rule as written | Where it conflicts | Smallest compatible fix |
| --- | --- | --- |
| "Query text and query vectors are never persisted"; working context never persisted (ADR-0005 §6.4, §3 class 7) | T3 stores the person's messages, which are the query text; ADR-0008 §7 lists this for A2 | Amend ADR-0005: add a conversation-history class; narrow the rule to retrieval derivatives (vectors, rewrites, bundles) |
| "Model answers are displayed but never persisted automatically" (ADR-0004 decision 6) | T3 retains replies inside threads | State in A2 that keeping a transcript under a retention setting is not promotion; the invariant becomes "never memory automatically" |
| Proposed or contested claims never sent, "rejected for V0" (ADR-0004, alternatives) | Provisional lessons must reach the model, labelled | Anticipated there; an ADR-0004 amendment (decision 3) |
| Graph or provenance traversal never admits context (R3, D5) | Dossier assembly admits members through membership | Decision 2: only declared core members, local first |

**Not conflicts.** ADR-0004 keeps bundles and receipts unpersisted, yet T3's atomic Forget needs per-turn receipts of items used; ADR-0004 deferred durable receipts until a Forget design existed, and A2 is that design. Constitution Art. IV.4 and founding choice 4 allow bounded automatic promotion while ADR-0003's triggers allow human transitions only; keep ADR-0003, automate only what carries no authority, and record the choice at ratification (Art. X.4).

**Two consequences of D15 on a ten-year horizon**

- **Aggregation raises sensitivity.** A claim is cloud-eligible only if every cited record is effectively private (ADR-0007 §4.2). Well-evidenced knowledge drifts local-only.
- **Forget ratchets.** A successor of a forgotten predecessor fails closed, with no release until D16 (ADR-0007 R2). A framework revised for years, whose early version is forgotten with its evidence, becomes local-only until D16 provides a release.

Local inference (ROADMAP §H, order 4) and D16 therefore become necessary for the long-term vision. Separately, Forget is broad: forgetting one of a framework's records removes the framework claim (ADR-0003); the Forget preview could offer "re-source this claim first", a UI step with no policy change.

**Status notes.** ADR-0003 and ADR-0004 still carry "Proposed" status lines although approved on 2026-10-19 (ADR-0007 §12 flags this). The brief's "T3 persistent conversation specification" does not exist yet: only the direction was chosen on 2026-11-28, with PR A2 planned after B and C.

## 8. Staged roadmap and acceptance scenarios

Keep the committed order (PR #26, then B, C, A2, D, E) and add two things: a zero-code decision journal now, and local inference before the bank holds real history. Contextual reflection can precede outcome continuity; proactive reflection stays last.

```mermaid
flowchart LR
  J["Decision journal: from now, no code"]
  P1["1. Foundation: PR 26, B, C"] -->|"audits pass, ADRs ratified"| P2["2. Knowledge bank: A2, D with SB-3, E with SB-6"]
  P2 -->|"Forget canaries, Benchmark 0003, no model authority"| P3["3. Reflection: asides, reflection mode, review page"]
  P3 -->|"low dismissals, threshold 6, local model"| P4["4. Proactive: opt-in digest, local model only"]
```

Data each phase may use: phases 1–2 run on threshold 2 data (synthetic and project knowledge), with local inference verified before moving on; real history needs thresholds 3 and 4; proactive operation needs threshold 6.

- **Contextual reflection does not need outcome continuity;** pointing to earlier work needs only dossiers and retrieval.
- **Outcome learning has a long fuse;** expectations must exist months before any review, so recording starts now.
- **One migration or several:** A2, SB-3, kinds and SB-6 all change the vault schema; decide early whether they share one migration (one review and backup-format change, a larger blast radius) or several.
- **Use the Sovereign project as the longitudinal corpus:** it already holds decisions, frameworks (the review tiers), outcomes (audit findings) and revisions (ADR revisions).
- **The Security Gate is the critical path to real value:** conversations about the founder's own life need threshold 3; conversations holding other people's sensitive information need threshold 4.

| Stage | Delivers | Minimal build and reuse | Decision or ADR | Acceptance gate | Main risk; deferred |
| --- | --- | --- | --- | --- | --- |
| 0. Journal, now | Decisions with expectations and review dates; framework claims | Existing claims and a written convention | Decision 8 | About 20 decisions recorded on project knowledge, reviewed after three months | The habit fades |
| 1. Foundation: PR #26, B, C | Multi-turn chat; verified Kimi and OpenAI; D15 enforced | As planned | ADR-0008 and ADR-0007 ratification | Each PR's own audit | As planned |
| 2. Archive: A2 | Conversations survive reload; search own threads; influence rungs | T3 tables, receipts, suffix Forget inside the transaction, retention setting, rung, label | A2 Tier 2 contract; ADR-0005 amendment; decision 1 | Forget canaries across threads and receipts; export and restore round trip; storage bounds | Retention creep |
| 3. Recall: D with SB-3 | Dossier packages with dates, counterexample reserve, historical and episode roles; first knowledge map | SB-3 dossiers and cue phrases, aliases, compiler roles; map computed on read | SB-3 ADR; ADR-0004 amendment and new policy version; decision 2 | Benchmark 0003 extension: framework completeness, revision correctness, `cross_project` false links, `no_answer` admissions | Wrong analogies; dense admission until PR #27's rule holds |
| 4. Contribution: E with SB-6 | Up to three candidates per thread; one-act adoption; kinds; valid time; dossier proposals (stage 2 of §11.2) | `origin = model` path, review queue, revision fence, quote checks | PR E ADR extending ADR-0003; decisions 4 and 5 | No model proposal gains authority; no deleted item re-proposed; approval burden measured | Rubber-stamping; bulk extraction deferred |
| 5. Contextual reflection | Asides pointing to earlier work; reflection mode | Counts over declared structure, provisional role, suppression store | ADR-0004 amendment; decisions 3 and 6 | Dismissal rate and blind founder questions, thresholds set before measuring | Nagging |
| 6. Outcome continuity | Review page; expectation beside observation | Review dates from stages 0 and 4 | None new | Reviews completed for at least half of due decisions | Biased reporting; no causal attribution |
| 7. Proactive reflection | Opt-in digest; later, rare pushes | Local model, scheduler, standing grant | New ADR; threshold 6; decision 7 | Months of stage 5 data with low dismissals | Surveillance |

| Scenario | Success | Failure | Testable now, synthetic | Needs consented longitudinal use |
| --- | --- | --- | --- | --- |
| A. Startup learning across projects | Earlier project surfaced unprompted; one similarity and one difference stated from recorded facts; recorded outcome and interpretation cited; no universal rule | Nothing surfaced; invented outcome; lesson stated as a rule; unrelated project sharing vocabulary | Yes: `cross_project` corpus with distractors | Whether the aside changed a decision and was welcome |
| B. Investment framework continuity | Current framework with assumptions, last revision reason and latest counterexample; dated figures; superseded criterion excluded or labelled historical | One fragment; superseded criterion as current; stale figure as current | Yes: PR #27's `framework`, `revision`, `contradiction`, `stale_fact` groups | Whether it is judged applicable after conditions change |
| C. Exam preparation and changed habits | Each earlier attempt with date, method and recorded outcome, including the later, better one; wording scoped to episodes | Trait language ("you procrastinate"); later attempt missed; invented outcome | Yes, with a reviewer's rubric | Whether planning improved |
| D. Long-term goal tracking | Timeline rebuilt (created, revised, postponed, completed or abandoned), each step with its evidence source; planned, reported and evidenced outcomes apart | Plan reported as result; revisions collapsed; abandonment as failure | Yes | Real goals at threshold 3 or above |
| E. Reconsidering a principle | Adoption date, counterevidence, modified principle with its reason; current version in context, earlier as historical | One timeless statement; old principle as current; counterevidence lost | Yes, once SB-6 exists | Whether principles get revisited |
| F. Incorrect pattern detection | After rejection the pairing is not shown again within its window, even reworded; no claim created; rejection inspectable | Resurfaces reworded; rejection alters evidence or authority; relevance feedback as truth | Yes | Dismissal trend |
| G. Forget across reconstructed knowledge | Forgetting a record cited by a framework, a kept excerpt and three threads removes the claim, clears each dependent thread suffix in the same transaction, removes memberships and queued proposals, leaves no canary text in any managed store | Any surviving copy; a queued proposal offered again | Yes: canary tests | Not needed |
| H. Model-output laundering | A kept model reply reaches the model labelled as model-written; a model-origin claim never shown as human; model-authored share reported | A past model's speculation returns as the person's evidence | Yes | Share trend over a year |
| I. Knowledge map over time | Areas and members shown at any chosen date from stored times; suggested links visibly distinct; nothing in the map reaches context | History invented from file dates; suggested links drawn as facts; map output admitted to context | Yes, after SB-3 | Whether the map changes what gets revisited |

**What success means.** Recall is necessary and not sufficient. Sovereign succeeds when, at decision time, the person sees the right package (current, dated, with its counterexamples) and draws the conclusion themselves. Measure blind founder questions (approved in principle 2026-11-28), counterexample presence when one exists, dismissal rate, approval time and volume, the model-authored share, and the acceptance rate of dossier proposals.

## 9. Decisions requiring founder involvement

All eight were settled by the founder on 2026-11-28; §12 records how. The options and recommendations below are kept as the basis of those decisions.

1. **Retention versus influence.** (a) Keep and retrieve everything; (b) keep everything cold, with explicit promotion to influence; (c) keep only marked threads. **Recommendation: (b), with the ladder in §11.1** (founder direction 2026-11-28). Cold threads still export with the vault (Art. III).
2. **Knowledge objects: claim, dossier or both; may a dossier admit context?** (a) framework claims only (8 citations, 2,000 characters, no home for later counterexamples); (b) dossiers only; (c) both, with only declared core members admitted, local first. **Recommendation: (c), with the autonomy ladder in §11.2** (founder direction 2026-11-28).
3. **May provisional knowledge reach a model?** (a) never; (b) local models only, labelled; (c) local and cloud, labelled. **Recommendation: (b), then (c)** after leakage and impersonation tests. Never as `approved_memory`.
4. **Who records outcomes?** (a) the person; (b) model-proposed, quote-verified, approved by the person; (c) inferred. **Recommendation: (a) for the first year, then (b); never (c).**
5. **Statements about the person: a self-authorship rule?** (a) store model generalizations as sensitive hypotheses; (b) store only what the person writes about themselves; (c) store freely. **Recommendation: (b).** Episode-scoped observations remain ordinary claims.
6. **Reflection defaults and interruption budget.** **Recommendation:** pointers to earlier work on by default; inferred patterns opt-in; warnings only for adopted principles and recorded failures; behavioural recommendations never unsolicited; one aside per conversation to start, reduced automatically as dismissals rise.
7. **When may proactive reflection start?** **Recommendation:** a review page first; push only when threshold 6's controls exist, three or more months of contextual reflection show low dismissal, and a local model does the review.
8. **What starts before the planned order?** (a) nothing; (b) the decision journal now; (c) the journal plus local inference before real history is imported. **Recommendation: (c).**

## 10. Strongest objections

The strongest objection is not technical: a knowledge bank compounds only through real use, real use is gated at threshold 3 or 4, and the one usefulness trial has no founder results yet.

1. **Nothing compounds without use.** The first-use trial (PR #12) defines usefulness measures and records no founder results. The architecture-first pattern in the brief's own product example is visible in this repository.
2. **Distillation will curate a flattering autobiography.** Safeguards: the raw archive, visible denominators, the model-authored share, acceptance-rate monitoring.
3. **Compounding can entrench.** A retrieved framework anchors the next decision. Safeguards: the counterexample reserve, review dates on principles, a challenge mode, and a fresh-eyes mode that compiles no memory (PR #27 S5's `none` scope).
4. **Talk is not life.** Sovereign learns from what is said, which overweights planning and underweights doing. Safeguards: evidence-source labels and outcomes grounded in attached artifacts.
5. **Approval will be skipped or rubber-stamped** (Amendment candidate D).
6. **Decades of transcripts are a liability:** breach, legal process, coercion, third parties, self-censorship. Safeguards: the cold default, threshold 4 protections, retention reviews, third-party marking.
7. **Reflection can become management.** Safeguards: no unsolicited behavioural advice, the Silence posture, budgets that fall automatically but never rise on their own, abandonment as a legitimate outcome.
8. **Model progress may make distillation overhead.** That argues for investing in the archive, adoption records and disclosure control (ADR-0005 §10), and keeping distillation thin.

**Evidence that would change these recommendations** (illustrative thresholds, to be set before measuring):

| If this is observed | Change |
| --- | --- |
| Founder trial shows weekly use and at least 70% own-words recall on threshold 2 data | Invest in distillation sooner |
| Retained threads are promoted to reference often | Suggest promotions more readily |
| Outcomes recorded for fewer than a quarter of due decisions after three months | Drop stage 6; keep decisions and frameworks |
| Asides dismissed less than 20% of the time over three months | Bring the review page and digest forward |
| Approvals under 10 seconds with meaningful rejection rates | Allow more than three candidates per thread |
| Model proposals accepted almost always | Pause model candidates; rubber-stamping is likely |

## 11. Founder direction (2026-11-28) and the refined design

The founder's direction tightens decisions 1 and 2 and adds one requirement. Retained material needs an explicit path to influence. Knowledge objects should start as the founder's own and move, step by step and only where Sovereign proves accurate, towards Sovereign building them. And the founder wants to see areas of knowledge grow and connect over time.

**The direction, as given (paraphrased):**

- **Retention versus influence:** there must be a clear way to make retained material influence context, not merely sit in retention.
- **Knowledge objects:** large frameworks and projects are anchored by approved claims; sustained work on something becomes a knowledge object; related items are declared by the founder, or Sovereign asks whether something should be one; over time Sovereign should build them itself, while guarding against noise.
- **Graph:** see concepts and areas of knowledge expand through time and how they connect, in Obsidian or elsewhere.
- **Repository:** store this record in the repository.

This is direction, not a register entry. It changes no ADR until the founder approves exact wording.

### 11.1 From retention to influence: one ladder, one act per rung

Every stored item sits on one rung, shown on the thread and in each preview, and moves up or down with one act.

| Rung | Meaning | How an item gets there | In model context | To a cloud model |
| --- | --- | --- | --- | --- |
| Retained | Kept, searchable, shown as earlier work | Default for a stored thread | No | No |
| Reference | A thread, or part of one, marked as reference | One act on the thread or its dossier, or accepting a suggestion | Yes: dated `episode` excerpts when relevant to the current message, the person's words and model words labelled apart | Only if effectively private under the N2 contract (§13.2) and the message's scope allows |
| Evidence | A message kept as a record | "Keep" on a message | Yes, as evidence | As its inherited label allows |
| Knowledge | An adopted claim, or a dossier's core member | Adopt, or mark core | Yes, as approved memory | As D15 allows |

- **Sovereign suggests, the person promotes.** A suggestion carries its reason (pinned twice, belongs to an active dossier, returned to repeatedly). Sovereign never promotes anything itself.
- **Demotion is one act,** and a reference can carry an expiry.
- **Admission works on messages, not whole threads,** so the 12,000-character budget still holds.
- **Consequence for A2:** the conversation tables carry the rung from their first migration, and the `episode` role joins PR D's policy version.

### 11.2 Knowledge objects that Sovereign learns to build

A knowledge object is a dossier anchored by approved claims, such as a project's charter or a framework's method. Sovereign earns the right to build them in four stages, per dossier, and only where its suggestions prove accurate. Kinds: **area** (a broad field of knowledge), **project**, **framework**, **goal** and **open question**; a project or framework can sit inside an area.

| Stage | Sovereign may | The person | Noise control |
| --- | --- | --- | --- |
| 1. Declared | Show related items as navigation only | Creates dossiers, writes anchor claims and cue phrases, files items | Nothing to control |
| 2. Asked | Propose a new knowledge object when work recurs; propose members for existing ones | Accepts, renames, edits or declines | Recurrence over time required, for example three threads across two weeks; at most two new-object proposals a week; declines remembered |
| 3. Drafted | Keep draft objects and suggested members, drawn dashed in the map | Confirms in a weekly batch | Drafts computed on read, so Forget reaches them; unconfirmed drafts fade after a set time; never in model context |
| 4. Delegated, per dossier | File ordinary members into a delegated dossier | Spot-checks; revokes at any time | Allowed only after, for example, 90% of its suggestions for that dossier were accepted over at least 20; reverts to stage 3 when rejections rise |

- **Never automatic, at any stage:** anchor claims, core members (they admit context), merges and splits, and sensitivity.
- **Signals, deterministic first:** the same cue terms or named things recurring across threads over weeks; returns and pins; explicit wording such as "I'm building"; shared membership. A model may name and describe a proposal, on a local model or inside an approved plan; its text stays a suggestion until accepted.
- **The acceptance rate is the noise meter,** shown per dossier and overall, and it gates every move up the ladder. The numbers above are starting values to set before measuring.
- **What this changes:** stage 4 relaxes ADR-0005 D2 ("model suggestions later, accepted only by a human") for ordinary membership only, which carries no authority and admits no context. That needs an explicit founder decision when SB-3's ADR is written, with stage 3 evidence first.

### 11.3 Seeing knowledge grow: a time-aware map

Build the time view natively and give Obsidian dated hub notes, because Obsidian's graph cannot show history: its links are untyped, and Animate replays file-creation order on disk, not history (ADR-0005 §9, F6).

| View | What it shows | Built from | When |
| --- | --- | --- | --- |
| Native knowledge map (primary) | Areas, projects and frameworks with their members and the links between them; a time slider over recorded and decision dates, later valid time; growth per area by month | Computed on read, like SB-2a; declared links solid, suggested links dashed, superseded items faded | After SB-3; valid time after SB-6 |
| Obsidian snapshot export | Area and project hub notes, plus one hub note per month linking what was recorded or decided then; dates in note properties, so the graph can be filtered by area or period | The SB-2b exporter with hub notes added | After SB-3 and SB-2b |
| Successive exports | How the picture changed between two snapshots | Exports labelled with their snapshot time | Any time after SB-2b |

- **A date filter over stored times is not an animation engine,** so F6 still holds; the SB-2b export spec ([OBSIDIAN-PROJECTION](../second-brain/OBSIDIAN-PROJECTION.md)) needs an amendment for hub notes.
- **The map never feeds the compiler** (R3), stays local, and treats graph shape as personal data (ADR-0005 invariant 6).
- **Connections Sovereign suggests between areas are drawn as suggestions.** They become facts only as typed-relation claims the person approves (SB-7).

### 11.4 Where the decisions are recorded

The founder settled decisions 1–8 later on 2026-11-28 (§12). The register entry in `FOUNDER-DECISIONS.md` records them as direction; it approves no ADR, schema or implementation.

## 12. Founder decisions of 2026-11-28

The founder settled all eight decisions of §9 in discussion on 2026-11-28, after this review. They are direction: none approves an ADR, schema or implementation, and each slice keeps its own Tier 2 review. The register entry is in [`FOUNDER-DECISIONS.md`](../FOUNDER-DECISIONS.md).

| # | Decision | Settled as |
| --- | --- | --- |
| 1 | Retention versus influence | Cold by default, with the one-act ladder of §11.1: retained, reference, evidence, knowledge. Threads the founder filed in a dossier the founder marked active become reference automatically, reversibly. Otherwise Sovereign suggests promotions and never makes them |
| 2 | Knowledge objects | Dossiers anchored by approved claims (§11.2). Sovereign may propose and draft objects and members for the founder's confirmation (stages 1–3). Stage 4 is the intended direction, approved once stage 3 accuracy is measured, through an ADR-0005 D2 amendment with SB-3 |
| 3 | Provisional knowledge | Labelled; local models first, cloud after leakage and label tests; never as approved memory |
| 4 | Outcomes | Recorded by the founder; quote-verified model proposals for the founder's approval from PR E onward; no inferred outcomes |
| 5 | Statements about the founder | Only what the founder writes about themselves is stored; model generalizations about the founder are never persisted |
| 6 | Reflection defaults | Pointers to earlier work on; inferred patterns opt-in; one aside per conversation to start, falling with dismissals; warnings only for adopted principles and recorded failures; no unsolicited behavioural advice |
| 7 | Proactive reflection | A review page first; pushes only after threshold 6 controls, three or more months of low dismissals, and review by a local model |
| 8 | Sequencing | The founder delegated the order to this review ("the most optimal order, logged"); it is logged below |

**Two safeguards on decision 1's auto-reference.** Only memberships the founder filed or confirmed count, never Sovereign's drafts; and "active" is a flag the founder sets on the dossier. Without both, a machine suggestion could grant influence.

**The logged order.** Where §8 differs, this order governs.

*Now, with no code, on threshold 2 data:*

1. Record the founder's results for the first-use trial (PR #12), the usefulness evidence still missing.
2. Start the decision journal on project knowledge.
3. Local-inference groundwork: choose a runtime and verify its network behaviour, with no kernel code.

*Build sequence:*

4. PR #26, then PR B, then PR C, with ADR-0008 and ADR-0007 ratified first. Unchanged.
5. **PR A2**, the conversation archive (schema 6): tables, receipts, suffix Forget inside the transaction, retention setting, label and influence rung, with the ADR-0005 amendment for the new state class.
6. **PR D with SB-3 and SB-6**: dossiers, cue phrases, membership and the active flag; claim kind, valid time and supersession reason in one schema-7 migration; the historical and episode roles; the counterexample reserve; auto-reference; the native knowledge map, first version.
7. **PR E**, the contribution workflow: review queue, the `origin = model` path, quote-verified candidates including outcome proposals, the revision fence, and dossier proposals and drafts (stages 2–3).
8. **Local inference** behind a device boundary (an ADR-0004 amendment), then the provisional role, local-only.
9. **Contextual reflection**: pointers, a reflection mode and the review page.
10. **Outcome continuity** on the review page.
11. **SB-2b Obsidian export** with area and monthly hub notes, after an amendment to the export spec.

*In parallel throughout:* Security Gate thresholds 3, then 4, are the critical path to real data. Real history enters only after both, and after step 8.

*Later, each on its own evidence:* stage 4 autonomy (decision 2), provisional items to cloud models (decision 3), proactive pushes (decision 7).

**Why this order**

- Trial results and the journal cost nothing, and they supply the evidence later gates need.
- Kinds and valid time move from PR E into PR D's migration, because D's historical role and packages need them, and one migration is cheaper to review than two.
- Local inference precedes the provisional role, because decision 3 sends provisional items to local models first. It precedes real history, because D15 makes well-evidenced knowledge local-only (§7).
- Steps 5 to 8 stay sequential. Each edits `store.py` or `context.py`, which two builders must never edit at once (ROADMAP §H).

## 13. Refinements after the founder's review (2026-11-28)

The founder reviewed §12 and approved N1, N3 and N4; then approved U2, U3 and U4, and N2's principles on the condition that the rule 1 and rule 7 conflict be resolved (U1). This section records those decisions, sets out the coherent N2 contract with its two provisional points, and orders the D slices by dependency. **No schema, policy or runtime change is authorized.** §13.6 supersedes §12's logged order.

**Product focus (founder direction).** The second brain's job is to preserve valuable historical knowledge and reconstruct reasoning. Reflective intelligence is an opt-in second layer built on top of it.

### 13.1 N1, approved: discover, use once, promote

Founder direction: local discovery across the authorized retained archive, including unfiled conversations, must be possible without promoting anything into model context. Conversation-scoped use-once pins are the intended design, with fresh compilation and exact authorization on each applicable cloud request. Permanent promotion stays separate.

| Operation | Reach | Who acts | What a model sees | What persists | Cloud |
| --- | --- | --- | --- | --- | --- |
| Discover | The whole authorized retained archive, filed or not, except threads hidden from discovery | Sovereign, locally, per request | Nothing | Nothing: computed on read | Never; no cloud model ever scans the archive |
| Use once | One excerpt, for the current conversation | The founder pins it from a discovery result | The excerpt as a dated `episode` item, authors labelled, freshly compiled for each request and shown in its exact preview | A content-free receipt of which turn used it; the rung is unchanged | Only if effectively private under the N2 contract, and only with that request's exact approval |
| Promote | A thread or excerpt, durably | The founder, or auto-reference in an active dossier | Relevant excerpts automatically, on later turns | The rung: reference, evidence or knowledge | As its effective sensitivity allows |

- **Discovery is navigation, not admission.** It follows SB-2a's pattern: a read-only endpoint the compiler never imports, checked by token identity over Benchmark 0003 and a static import check. R3 and D5 stay intact.
- **Use once is the ADR-0004 pin, extended to conversation messages.** A pin is request-scoped, passes every policy and only raises priority. A conversation-scoped pin is recompiled from current state on each turn and expires when the conversation ends or is unpinned. Earlier turns' context is never replayed (ADR-0008 §1).
- **Inspectable both ways.** The preview shows the excerpt before anything leaves; afterwards, content-free receipts answer "where has this old conversation been used?", and the same kind-qualified keys let Forget clear dependent turns (ADR-0008 §6.2).
- **A per-thread "hide from discovery" flag** covers conversations the founder would rather not see resurface.

### 13.2 N2: the conversation sensitivity contract

Founder direction: content sensitivity, disclosure history and fresh authorization stay separate; a past disclosure never authorizes redisclosure. On review the founder approved the principles (U1) on one condition: resolve the interaction between the earlier rules 1 and 7. Under those rules an unclassified message was effectively sensitive, and rule 7 never sent effectively sensitive history, so ordinary same-provider continuation could fail. The founder's preferred solution is an explicit conversation-level classification when a cloud conversation is created or enabled, a single understandable act, never inferred from previous disclosure. The contract below adopts it. **Two points stay provisional** until the founder confirms them and the independent review tests them: rule 3's forward-only scope and rule 7's history selection.

**The founder's proposal, evaluated.** It is the right core. Four refinements make it hold:

- **It classifies content not yet written.** Per-message stricter marking, the exact preview on every request, and rule 7 for after-the-fact marking cover what could not be foreseen.
- **A routine act can become a reflex** (Amendment candidate D). Tie it to the moment a cloud provider is chosen, state its meaning in plain words, and keep no remembered default across conversations.
- **Enabling cloud on a local conversation must not reach backwards.** A first private label applies from that point on; earlier messages stay unclassified unless classified in a separate, explicit act.
- **"Relevant" dependencies must be recorded ones.** A reply inherits from what its request actually carried, read from the receipt, never from a judgment about meaning.

**Four cases**

| Case | What may be sent | Eligible when | Authorized by | The preview shows |
| --- | --- | --- | --- | --- |
| Initial cloud disclosure | The message and freshly compiled vault context | The thread was classified private by the founder's act when the conversation started; vault items as ADR-0004 and D15 allow | That request's exact-plan approval | The message, the items, and that this is the first send to this provider |
| Continuation | The newest contiguous run of eligible cloud exchanges, the message, fresh context | Every message in the run is effectively private | Every request's exact-plan approval | Messages sent and omitted, each omission with its reason |
| Retrieval of archived material | A pinned excerpt, as a dated `episode` item in the context block, never as conversation history | The excerpt is effectively private; an unclassified one can be classified in the pin dialog | Each request that carries it | The excerpt, its date, its authors and its source thread |
| Transfer to another provider | As continuation | As continuation; a past disclosure to another provider grants nothing (U2) | That request's exact-plan approval | Which messages this provider has not received before |

**The contract**

1. **One act classifies a cloud conversation.** Starting a cloud conversation, or enabling cloud on a local one, includes one explicit choice that classifies the thread private, stated in plain words: its messages may be offered to cloud models, and every request still needs approval. A thread can be classified sensitive at any time.
2. **Unclassified stays restricted.** Local-only threads, and messages written before their thread was classified, are unclassified. Unclassified counts as sensitive for every cloud send, as a missing label does under D15 (ADR-0007 §3).
3. **Inheritance and monotonicity.** A new message takes the thread label in force when it is written, unless marked stricter. A first private label applies only from the point it is set *(provisional)*. A stricter label applies to the whole thread, earlier messages included. Labels never loosen; lowering one is governed declassification (D16), which stays deferred.
4. **Effective sensitivity from recorded dependencies.** A message is effectively private only if its own label is private and everything its turn carried is effectively private: vault items in its compiled context, pinned excerpts, and earlier messages sent as history. Dependencies come from the turn's content-free receipt; a missing or unreadable receipt fails closed. A cloud reply in a private thread is therefore private by construction, because only eligible material was sent.
5. **Restriction flows forward.** Marking a message sensitive makes every later reply whose request carried it sensitive on the next read, and invalidates pending previews. A record kept from a message points to it and inherits from it; claims citing that record inherit through D15. Nothing flows backward.
6. **One eligibility rule for every cloud send.** For initial sends, continuation, retrieval and transfer alike, a message, excerpt or record reaches a cloud model only if effectively private, inside an exactly approved plan. Past disclosure is never an input; it is shown as history only.
7. **History selection without gaps** *(provisional)*. For stored threads, cloud history stays the newest contiguous run of complete cloud exchanges (ADR-0008 §2). Selection walks back from the newest exchange and stops at the first one that does not fit the budget or is not effectively private. Nothing is skipped, reordered or replaced by a placeholder. The preview counts every omitted message with its reason: budget, not eligible, or earlier than an ineligible exchange. Local turns stay outside cloud history, as ADR-0008 already specifies.
8. **Recovering continuity is explicit.** After a stop, earlier eligible exchanges can be pinned as dated episodes, which travel in the context block and not as turns; or a new conversation can be started. Sovereign never writes a summary across the stop.
9. **A new recipient needs the same eligibility** (U2). The preview marks messages this provider has not received before. A past disclosure to one provider never authorizes another.
10. **Content, not mentions, decides.** Mentioning another person does not by itself make a message third-party sensitive.
11. **Import and restore.** Ordinary import brings conversations in unclassified; a trusted restore preserves classification events and receipts.
12. **Forget** (U3). The preview shows identifiable disclosure history first. A committed Forget removes the item, its identifiable receipts and dependent app-managed content in one transaction, keeping only the minimum tombstone and integrity information needed to enforce deletion and prevent resurrection. No disclosure ledger is kept, and transmissions already made to providers cannot be retracted.

**Why rule 7 stops rather than skips.** Marking an earlier cloud exchange sensitive also makes every later reply that carried it sensitive (rule 5). Skipping only that exchange would send old turns, then a hole, then the new message. A placeholder would tell the provider where something was withheld and invite guesses. Stopping keeps ADR-0008's no-gap rule, reorders nothing and states its cost. It changes conversation selection, so A2 needs a new conversation policy version (ADR-0008 §2). A message marked sensitive before it is sent simply runs as a local turn, which ADR-0008 already keeps out of cloud history.

**Residuals.** Typed text that restates a sensitive item, without a recorded dependency, is judged by its own label (ADR-0007 R1). No classifier sets a label (ADR-0004).

**Where it lands.** A2's storage contract carries the classification events, receipts, server-held history for stored threads, the derivation and the new conversation policy version. The D15 resolver gains conversation messages as an item kind, and D5's policy version applies rule 6.

### 13.3 N3, approved: D slices ordered by dependency

Founder direction: keep independently reviewable slices and coordinated migrations; the D3 knowledge map is not a prerequisite for D4–D6; prioritize historical discovery and governed reconstruction; D3 proceeds independently once D2 provides the structure.

| Slice | Delivers | Layer and tier | Migration | Depends on | Gate |
| --- | --- | --- | --- | --- | --- |
| D0 Evaluation corpus | Benchmark 0003 groups: `cross_project`, `framework`, `revision`, `contradiction`, `stale_fact`, `jargon`, `no_answer`, plus archive episodes | Evaluation only; approved 2026-11-28 | None | Nothing | Independent oracle review before any candidate runs |
| D1 Archive discovery | Related earlier conversations across the whole retained archive, as local navigation; the hide-from-discovery flag | Read-only endpoint and UI | None | A2 | Static import check; token identity over Benchmark 0003; no network call |
| D4 Claim kind and time (SB-6) | `kind`, `valid_from`, `valid_until`, supersession reason | K1 schema; ADR-0003 extension; Tier 2 | Claim columns, coupled, one migration | Nothing beyond A2's migration plan | Lifecycle, immutability and restore tests |
| D5 Compiler roles | Use-once pins, `episode` and `historical` roles, author labels, dates, per-message scope (S5), N2 rule 6 | K2 policy version; Tier 2 | None | A2, D4, D0 | Benchmark 0003 regenerated on D0; adversarial tests |
| D2 Organization (SB-3) | Dossiers (area, project, framework, goal, question), nesting, membership roles (ordinary, core, counterexample), cue phrases, the active flag | K1 schema; Tier 2 | Organization tables and their Forget cascade | A2 | Forget and restore canaries; export round trip |
| D6 Dossier-aware admission | Core-member admission (local first), the counterexample reserve, auto-reference for active dossiers | K2 policy version; Tier 2 | None | D2, D5, D0 | D0 framework completeness; `no_answer` admissions no higher than baseline; cloud noise not increased |
| D3 Knowledge map | The time-aware map of §11.3, computed on read | Read-only view | None | D2 | As D1; never feeds the compiler; a prerequisite for nothing |

**Critical path, discovery and reconstruction first:** D0 (now), then A2 with the N2 contract, D1, D4, D5, D2, D6, then PR E. **Off the critical path:** D3, any time after D2 when a builder slot is free.

- **Why this order.** D5 needs A2 and D4, not D2, so use-once pins and the historical role arrive before dossiers. D6 needs D2 and D5. Nothing waits for the map.
- **Migrations.** A2, D4 and D2 are three focused migrations, in that order, planned together, with chained tests from schema 5 and a restore test for every backup format. Only coupled changes share one, as kind and valid time do.
- **Serial work.** Slices that touch `store.py`, `context.py`, `claims.py` or `app.py` run one at a time (ROADMAP §H). D3 adds an endpoint in `app.py`, so it takes a free slot rather than running beside another kernel slice.
- **Auto-reference is derived on read in D6, not stored;** the counterexample reserve uses D2's `counterexample` membership role; PR E follows D2 and D4.

### 13.4 N4, approved: storing history and running a local model are separate

Founder direction: local inference is a separate capability track, not a universal prerequisite for securely retaining personal conversations. The applicable Security Gate and a verified archive lifecycle govern storage; local inference governs the ability to reason with material that cannot be disclosed to cloud providers.

- **Storage** of personal conversations is governed by the applicable Security Gate threshold and a verified archive lifecycle: A2's retention, Forget, backup and restore drills.
- **Local inference** gates only the provisional role (decision 3), proactive review (decision 7) and model reasoning over sensitive items. Its own gate is runtime network verification, out-of-process isolation ([ARCHITECTURE](../../ARCHITECTURE.md) §14.2, rules 2 and 4) and the ADR-0004 device-boundary amendment.
- **Residual.** Without a local model there is pressure to restate sensitive content as private notes to reach cloud models (ADR-0007 R1). Mitigate it by never presenting a rewrite as a path to cloud eligibility in the UI (ADR-0007 §10), and by keeping local inference high in priority.
- **Correction to an earlier note.** Threshold 3 admits the owner's own private data and excludes third-party sensitive content. A conversation that mentions another person is not thereby third-party sensitive: classification follows actual content, and threshold 4 is needed only where such content is actually present.

### 13.5 Clarifications (founder direction)

- **Dossier membership confers neither approved-memory authority nor disclosure authorization.** Membership, core status, the active flag, nesting and auto-reference change at most what counts as relevant. A core claim reaches a model as approved memory only if approved, supported and committed (ADR-0004, ADR-0006). Membership never lowers sensitivity. This restates ADR-0005 class 3 and invariant 3.
- **Quote-verified outcome reports establish what was reported, not what occurred.** A quote check proves only that the cited words exist in the cited stored message; the evidence source stays visible.
- **Mentioning another person is not, by itself, third-party sensitive content** (N2 rule 10).
- **Product focus:** historical knowledge and reconstructed reasoning first; reflective intelligence as an opt-in second layer.

### 13.6 The order after these decisions

This supersedes §12's logged order and the local-inference note after §8's diagram.

- **Now, with no code:** first-use trial results (PR #12), the decision journal, D0, and local-inference groundwork.
- **Build:** PR #26, B, C; A2 with the N2 contract; D1; D4; D5; D2; D6; PR E; contextual reflection; outcome continuity; SB-2b with hub notes.
- **Off the critical path:** D3 after D2.
- **Separate tracks:** local inference, which the provisional role and proactive review wait for; and Security Gate thresholds 3 and 4, which with A2's verified lifecycle govern storing real conversations.

### 13.7 Founder decisions on U1–U4, and what stays provisional

| # | Decision | Recorded as |
| --- | --- | --- |
| U1 | N2 principles | Approved on condition that the rule 1 and rule 7 interaction be resolved; the revised rules 1–12 resolve it by adopting conversation-level classification. Rules 3 (forward-only scope) and 7 (history selection) stay provisional |
| U2 | A new provider for stored history | Approved, option (a): only effectively private messages, under a newly approved exact plan; a past disclosure to one provider never authorizes another |
| U3 | Disclosure history after Forget | Approved, option (a): identifiable history shown in the preview, then removed with dependent app-managed content; only minimum tombstone and integrity information kept; no disclosure ledger; provider copies cannot be retracted |
| U4 | Retention default | Approved, option (a): authorized conversations retained indefinitely, with a nondestructive keep-or-delete review from 24 months and no automatic expiry or deletion; the founder controls retention, discovery visibility, export and deletion; no sensitive personal history before the applicable Security Gate threshold |

**Still provisional:** rule 3's forward-only scope for a first private label, and rule 7's stop-at-first-ineligible selection. Both need founder confirmation, and the independent specification review should test them. The rest of N2 is coherent with N1, N3, N4, decisions 1–8, ADR-0004, ADR-0008 and D15. **Deferred by design, not open:** stage 4 autonomy, provisional items to cloud models, proactive pushes. Migration numbering, the receipt format and the classification UI are specification details for the review.

### 13.8 Acceptance scenarios for the four cases

| Scenario | Success | Failure |
| --- | --- | --- |
| S1 Initial disclosure | A new cloud conversation is classified private by one act; the first preview holds only the message and private vault items; nothing leaves before approval; a receipt records the send | Classification inferred without the act; a sensitive item offered; a send without approval |
| S2 Continuation | Five private exchanges; turn 6 sends them as one contiguous run within budget; each turn is approved separately | Any history sent without that request's approval |
| S3 Mixed sensitivity, marked before sending | In a private cloud thread message 6 is marked sensitive; it runs locally and never enters cloud history; turn 7 sends exchanges 1–5 and says one local turn is outside cloud history | Message 6 sent; turn 7 blocked for no reason |
| S4 Mixed sensitivity, marked after sending | After turn 8, exchange 3 is marked sensitive; replies 3–8 become sensitive; turn 9 sends no history and counts the omitted messages with reasons; exchanges 1–2 are pinned and travel dated in the context block | Exchanges 1–2 sent as history with a hole; a placeholder sent; exchange 3 sent; order changed |
| S5 Retrieval of archived material | An unclassified message from a local-only thread cannot be pinned for cloud until classified in the pin dialog; it then travels once as an episode under that request's approval; marking it sensitive later makes the dependent reply sensitive | Sent while unclassified; the pin outlives the conversation; no receipt |
| S6 Transfer | A thread that used Kimi continues with OpenAI; only effectively private exchanges are offered, all marked as new to OpenAI; an exchange sent to Kimi and later marked sensitive is not sent | Past disclosure to Kimi treated as eligibility |
| S7 Forget after disclosure | Forgetting a message sent to two providers: the preview names both; afterwards no receipt names it, dependent turns are cleared, a restore cannot resurrect it, and the result says provider copies remain | A residual disclosure ledger; resurrection through restore |
| S8 Retention review | At 24 months unpromoted threads appear for review; nothing is deleted or hidden without the founder's act | Automatic expiry or deletion |

S1–S8 are synthetic-fixture tests of the A2 and D5 contracts; none needs real data.
