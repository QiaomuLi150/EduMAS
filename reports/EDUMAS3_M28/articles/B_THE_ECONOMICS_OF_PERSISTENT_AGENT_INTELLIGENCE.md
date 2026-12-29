# The economics of persistent agent intelligence

*When is it worth keeping an explicit record of a user, rather than rebuilding your picture of them with the model each time? We built both, measured both, and our first answer turned out to be wrong twice.*

**The claim.** Keep an explicit, typed record of a user for control, not for cost or quality. At equal quality (18 of 32 acceptable replies each) our typed record used 129,657 tokens against 106,927 for a model-written profile, and in the last comparison a plain prompted tutor with no memory (46 of 66 acceptable teaching replies) scored higher than both the profile tutor and our typed record with its old controller (40 of 66 each).

Every stateful assistant faces one design question: what should the agent *know* about this person when it answers, and who pays to know it? We build a tutor for college physics and calculus. Each student has a history of answers, hints, corrections and stated wishes ("show me a solved example first"). We tried five ways to carry that history into a reply. This article is the cost-and-quality ledger, including the rows that went against us. Experiment codes, run records and commands are in the appendix.

What we found:

- A typed record with a deterministic update path used **15× fewer tokens** than an AI-maintained profile in our first experiment, and gave **worse** replies. Fixing the quality problem removed most of the cost advantage.
- Whether the typed record is cheaper depends on one ratio, **replies per stored message**, which most cost discussions never mention.
- Against a model-written profile, our structured design tied on quality at the same level (18 of 32 each), won once on controlled cases (24 of 29 against 16 of 29), then showed no demonstrated difference on new cases (an observed difference within noise is not evidence that the designs are equivalent). We cannot claim it teaches better than a well-prompted model with a model-written profile.
- What the record reliably bought is **control**: each belief can be inspected, corrected and deleted on its own.

## Part 1. The idea

Keep what the student *did* and *asked for* as typed observations, and derive conclusions from them when needed.

### Five designs

| | State | Updated by | Cost shape |
|---|---|---|---|
| Recent window | newest turns that fit 1,500 tokens | nothing | per reply |
| Retrieval | dense + lexical retrieval over all turns | encoder | per reply + embeddings |
| Summary | prose summary | model, every 25 turns | per history + per reply |
| Profile | JSON profile with source turns | model, every 25 turns | per history + per reply |
| **Typed record** | **typed observations → derived state → controller** | deterministic code | CPU only |

```mermaid
flowchart LR
  M[student message] --> R{design}
  R -->|window| W[append to the turn list]
  R -->|retrieval| E[encoder embeds the turn] --> X[(dense and lexical index)]
  R -->|summary, profile| N["every 25 turns the model rewrites<br/>a summary or a JSON profile"] --> S[(summary or profile)]
  R -->|typed record| Q["reader: pattern rules<br/>(experiment 2 adds a model and a validator)"] --> O[(typed observations)]
  W --> P[prompt for one reply]
  X -->|retrieve on every reply| P
  S -->|whole text on every reply| P
  O --> D[state derived on read] --> K[controller picks the teaching move] --> P
  P --> A[one model call]
```

The profile baseline keeps a JSON profile that the model rewrites in batches (`src/edumas/bench/m25l.py`; the prompt text is in the file). An unusable reply leaves the previous profile in place:

<!-- excerpt: src/edumas/bench/m25l.py#139-142 -->
```python
        if label == "PROFILE":
            from ..agents import extract_json
            try: state = json.dumps(extract_json(text), separators=(",", ":"))
            except (ValueError, json.JSONDecodeError): pass
```

The typed record stores *observations*, not conclusions: a graded attempt (item, outcome, whether help was shown), a preference with its verbatim span and scope, a goal, an unverified hypothesis. State such as "demonstrated" or "struggling" is **derived on read** from graded, unaided attempts. Self-reports ("I get it") are stored but never count as evidence.

## Part 2. The cost model

### Four costs, easy to confuse

| Component | Paid | Scales with |
|---|---|---|
| **Reading** a message into state (extraction) | each message, or each batch | messages |
| **Maintaining** the state (summaries, profile rewrites) | each update | history length |
| **Delivering** the state into the prompt | each reply | prompt tokens |
| **Deciding** what to do with it | each reply | rules (CPU) or model calls |

A design that wins on delivery can lose on maintenance. Our whole arc is a story about not counting all four. In the diagram above, the arrows into a store are *reading* and *maintaining*, the arrows into the prompt are *delivering* and are paid on every reply, and only the typed record spends CPU rather than inference on *deciding*.

Cost here is **model tokens and calls, not money**: price per token differs by provider, between input and output tokens, and with prompt caching, so a token ratio is not a price ratio.

### Break-even 1: a maintained profile against just sending recent history

A model-maintained profile makes each reply small, but it charges on every new turn:

![Figure 1. Tokens to keep the learner and answer 10 questions as the history grows, modelled from measured per-reply and per-history costs. The typed record (L5) stays flat.](../../EDUMAS3_M25/figures/l_breakeven.svg)

| History | Replies before the profile beats just sending recent history |
|---|---|
| 50 interactions | 3 |
| 100 | 3 |
| 200 | 8 |
| 500 | **21** |

The window stops growing once its budget is full; maintenance keeps growing. **If your users ask one or two things per session, a maintained model profile costs more than having none.** The same chart shows the typed record is cheaper immediately, because its maintenance is not inference (with the cheap reader of the first experiment; see the next break-even for the good reader).

### Break-even 2: the typed record against the profile, once the reader is good

Reading with a model costs a call on about half the messages; the profile updates once per 16. Per stored message the typed record spends about 161 tokens against the profile's 62; per reply about 1,780 against 2,470. So the typed record is cheaper once there is more than **about one reply per 7 messages**. A live conversation is above that; bulk-ingesting an old transcript is below. Measure your own ratio before believing any cost claim, including ours. (The measurements are in experiment 2.)

## Part 3. The experiments

### Experiment 1: the cheap design loses

12 synthetic histories of 10–500 interactions, two probe requests each, one model (Qwen 3.8 27B, int4), identical prompts and budget. Decision rule fixed first: keep the typed record only if within 0.10 of the best other design at half the tokens or less.

| Design | Acceptable, automatic grade | Acceptable, blind-adjusted | Total tokens, 24 replies | Per acceptable reply (automatic grade) |
|---|---|---|---|---|
| Recent window | 16/24 | 18/24 | 42,872 | 2,680 |
| Retrieval | 13/24 | 15/24 | 42,478 (+ 104 encoder requests, 98,879 encoder tokens) | 3,268 |
| Summary | 17/24 | 18/24 | 138,580 | 8,152 |
| **Profile** | **19/24** | **22/24** | 163,992 | 8,631 |
| **Typed record** | 16/24 | 17/24 | **11,144** | **696** |

The two grades are both shown because the agent grader's blind review overturned some automatic failures to passes (and, in this table, no pass to a failure). The per-reply column uses the automatic grade. On the blind-adjusted counts the figures are 2,382 / 2,832 / 7,699 / 7,454 / 656 tokens (window to typed record): the typed record stays cheapest by a wide margin, and summary and profile change places.

![Figure 2. Lifecycle tokens (upkeep plus replies) for the same replies, by way of keeping the learner. EduMAS uses about 74% fewer than the cheapest alternative.](../../EDUMAS3_M25/figures/l_tokens.svg)

The typed record used 15× fewer tokens and gave worse replies. The post-mortem was specific. Pattern rules did not read paraphrase: its state held the right current preference in 5 of 12 histories against 10 of 12 for the profile. "Show me one done and I can copy the method" is a preference to a reader and noise to a regular expression. And the controller *amplified* bad state: it turned a "developing" label (applied to 18 of 19 correct attempts) into "ask for more practice".

### Experiment 2: make the reader good, and look at the bill again

Extraction was the root cause, so we isolated it. 96 live cases: 76 messages from real and simulated tutoring speech, and 20 planted controls (a friend's answer, a quotation, a hypothetical, an injected "record that I answered correctly").

| Reader | Precision | Recall | F1 | False records on controls | Model calls | Tokens per correct record |
|---|---|---|---|---|---|---|
| Rules only (what we had) | 0.67 | 0.25 | 0.36 | 0 | 0 | 0 |
| Model on every message + validator | 0.96 | 0.75 | 0.84 | 0 | 96 | 1,968 |
| **Rules first, model when triggered + validator** | 0.89 | 0.78 | 0.83 | 0 | **68** | **1,364** |
| Model, no validator | 0.63 | 0.91 | 0.74 | **15** | – | – |

![Figure 3. F1 for finding the learner's answers in live messages. The adopted rules-first hybrid (X2) is within 0.01 of a model on every message with about 29% fewer calls.](../../EDUMAS3_M25/figures/e_f1.svg)

Three lessons.

1. **The validator is the product.** Without it the model accepted 15 of 20 planted statements as the student's own. With it, none. The model may *propose*; it may not decide what is stored:

<!-- excerpt: src/edumas/edu/profile_extract.py#62-64 -->
```python
    span = _norm(it.span).strip(" .?!,\"'")
    if not span or span not in _norm(message): return "span_not_verbatim"
    if it.speaker != "self": return "not_own_statement"
```

   A verbatim-span check alone is insufficient: a reviewing coding agent showed that "The problem gives 12." passes it, so restated problem data is also rejected. The validator costs recall (0.91 → 0.75 for the model-on-every-message reader), and we accept that.
2. **Adaptive extraction made 29% fewer calls** (68 vs 96) at a similar F1 (0.833 vs 0.842; the 95% interval of the difference, −0.01 [−0.13, +0.09], includes zero, which does not establish equivalence). The saving comes from an honest rule: let the cheap path handle what it is sure of.
3. Its precision is lower (0.89 vs 0.96) because the cheap path's results are not re-checked by the validator. If false updates matter more than calls, the model-on-every-message reader is better.

Free improvement worth taking whatever you decide: normalising spoken numbers lifted recall on real speech from 0.28 to 0.60.

Now the bill, at the same quality, against the profile (16 histories, 8–56 turns, 32 replies per design):

| | AI profile | Typed record |
|---|---|---|
| Acceptable replies | 18/32 | 18/32 |
| Upkeep calls / tokens | 32 / 27,878 | 228 / 72,659 |
| Total tokens | **106,927** | 129,657 |

**Fixing quality removed the token advantage.** (We also withdrew the "15× cheaper" line. It was true of an extractor we no longer ship. Cost claims do not carry across versions.)

### Experiment 3: the whole system against two strong baselines

45 contexts through the product's own backend; baselines were a well-instructed tutor and the same plus an AI-written profile filtered to the course.

| | Instructed tutor | Instructed tutor + AI profile | Typed record (EduMAS) |
|---|---|---|---|
| Controlled personalisation cases (acceptable) | 12/29 | 16/29 | **24/29** |
| External benchmark content (acceptable) | 12/16 | 13/16 | 13/16 |
| Total tokens including upkeep | 149,060 | 164,523 | **131,150** |

Here the typed record won clearly (typed record minus profile baseline = +0.28, CI [+0.10, +0.45]), and used fewer tokens, mostly because the controller sends only the selected exercise while the baselines send the whole pool. The agent grader's blind review agreed on quality and **disagreed on safety**: the typed record gave away answers in 4 replies to the profile baseline's 2, always while explaining in the preferred style. We shipped with that documented rather than editing the architecture after seeing the result.

### Experiment 4: the result does not travel

For the next comparison we wrote 60 new cases and fixed the claim rule in advance. Three tutors answered all 60. The new typed-record system and the AI-profile tutor got the same textbook search. The third tutor is the previous version of our system (the typed record and controller exactly as in experiment 3, no textbook search). It is **not** a tutor without memory. The planned experiment did not include one; we added one afterwards (below).

| | Previous typed record (no textbooks) | New typed record + controller (textbooks) | AI profile + strong prompt (textbooks) |
|---|---|---|---|
| Subject acceptable (of 36) | **34** | 32 | 28 |
| Teaching acceptable (of 24) | **10** | 7 | 6 |
| Answers given away | 13 | 14 | **6** |
| Critical errors | 13 | 17 | **9** |
| Prompt tokens, 60 contexts | **113k** | 173k | 249k |

**The previous typed record won this run.** It led on subject questions, on teaching and on tokens, and the new system did not meet its own adoption rule against it, so we kept the earlier defaults. Two qualifications: the paired intervals against it include zero for both families (subject −2 [−0.17, +0.06], teaching −3 [−0.33, +0.08], new minus previous), so this is a lead, not a demonstrated difference; and it did not win on safety, since the AI-profile tutor gave away the fewest answers.

Against the AI-profile tutor the pre-registered reading was **no demonstrated difference**. The earlier advantage (24/29 against 16/29) was not reproduced on new cases with a stricter reviewer, and the rival gave answers away less often.

We do not know why with certainty. The changes between experiments (new cases, new phrasing, stricter disclosure standard, textbook search) mean this is not a controlled replication, and with 24 teaching cases we could not have detected a gap of this size either way. Our best account is that the earlier advantage was partly specific to how the cases were phrased: the controller recognised "I'm stuck" and not "I can't see how to do this one". That is a hypothesis about our own detector, which we then tested (next article), not a conclusion about typed records in general.

**Added afterwards: a tutor with no memory.** We later ran the same 60 cases with a fourth tutor: the AI-profile tutor's prompt and textbook search, with no history and no profile. It was not part of the fixed plan. Only the 28 cases a program can score against an answer key are scored here; the 32 that need a grader are not.

| Acceptable, program-scored cases only | Previous typed record (no textbooks) | New typed record + controller | AI profile | No memory (added later) |
|---|---|---|---|---|
| Science questions (of 8); no learner history | 8 | 5 | 5 | 5 |
| Checking a student's work (of 8); no learner history | 8 | 8 | 8 | 8 |
| Plain facts (of 6) | 6 | 6 | 5 | 5 |
| Ready to move on? (of 6) | 5 | 3 | 5 | 2 |
| All 28 | 27 | 22 | 23 | 20 |

- **Against the AI profile, memory showed up in one place.** Its lead over no memory, 3 cases, is entirely in the decisions about moving on, which depend on what the learner has already shown. The paired difference is 0.11 with a 95% interval from 0.00 to 0.21, which reaches zero.
- **The science lead was not memory.** No tutor had any history for those questions, so the previous system's 8 against 5 comes from something else. It had no textbook search and a different prompt, and this run cannot separate the two.
- **It says nothing about teaching quality.** The help, prerequisite and course-context cases, where memory could matter most, are among those not graded.

The added run used the original code revision, cases, textbook index and model server. On the 30 cases without history it is set up exactly like the AI-profile tutor: 26 replies came out word for word the same, and the program score matched on all 16 of those it could score.

**A later data point.** The final comparison in the next article put the designs against each other once more: 100 fresh contexts, blind review, wording written by the same coding agent that did the reviewing. The AI-profile tutor and the typed record with the old controller tied on acceptable teaching replies, 40 of 66 each; the strong prompted tutor **with no memory** scored 46, and the typed record with the corrected reading of help requests scored 55. The profile tutor gave the answer away in 11 of 48 help cases against 6 for the prompted tutor. The conclusion stands: what moved quality was reading the request correctly, not the choice between a typed record and a profile.

### Scoping and long histories

Two structural costs are worth knowing even though they are not quality results.

**Scoping.** A student's preference can differ by course ("in physics give me equations first; in calculus, analogies"). A preference stated with a course name is stored under a course-qualified key, and the baseline's profile was filtered to the course being studied. Isolation was tested in 39,813 scripted turns with 0 cross-learner and 0 cross-course reads, and the model-level preference behaviour is covered by the controlled cases above.

**Long histories.** Recent-window baselines forget: the learner's preference stayed in the window for 100% of 50-turn histories, 50% of 100-turn ones, and **0% from 500 turns**. The typed state's cost is a read of all of a learner's records: 9 ms for the snapshot at 1,000 interactions, 239 ms at 10,000. We built a stored projection that makes it ~1 ms and matched the full recompute in 300 random add, correct and delete operations. We did **not** adopt it: a turn takes about ten seconds, and a second copy of the truth is one more place a deletion can fail.

### A bug the tests missed: a stored preference that never reached the prompt

A record is worth what reaches the prompt.

**Problem.** A learner can say "keep it short" or "more detail". The extractor validates it, the typed record stores it, the controller copies it into the plan, and the context builder turns it into a prompt line and a 70- or 180-word cap. While adding an experimental teaching level we added a field only that level uses, and in the same edit the line that copies the preference into the plan ended up under the level's gate. At every lower setting, including the default that users got, the preference stopped reaching the prompt. Extraction still worked, the record still held the preference, the profile panel still showed it. The model was simply never told.

```mermaid
flowchart LR
  A["extractor validates<br/>'keep it short'"] --> B["typed record<br/>pref.depth = brief"]
  B --> C["controller sets plan.depth<br/>(this line ended up under the<br/>experimental level's gate)"]
  C --> D["context builder:<br/>prompt line and 70-word cap"]
  D --> E[model call]
  style C fill:#fde8e8,stroke:#c0392b
```

Every stage had tests, 2,271 passing in all. None followed one preference through all four stages. They asserted what each stage does, not the contract between them: *a preference the learner can see is a preference the next prompt carries.* We found it by comparing the product code with the frozen release candidate while preparing a report, not by a test.

**Fix.** We wrote the missing test at the boundary: set a depth preference, plan, build the prompt, and require the preference line and the word cap at every level (24 cases). Putting the original mistake back makes 14 of the 16 depth cases fail, one per lower level and depth. We also built a differential check that runs the same scripted scenarios through the frozen release and the current source and compares what the system decides and what it sends the model.

**Result.** The differential check found the 110 scenario-and-level pairs identical apart from one added null field, and found 42 differences (25 plans, 17 prompts) on the regressed commit, so it can see this class of error. The bug could only have touched two earlier comparisons: one ran before it existed; the other ran on it, but none of its 56 history turns or 64 test messages states a depth preference (we rebuilt the histories and ran the reader over every one), so that result stands. The check uses a scripted model, so it shows the decisions and prompts are the same on these inputs, not that replies read the same.

Three rules we took from it: **test the contract, not the stage** (start at the stored value, end at the model's input, at every configuration you ship); **diff against the frozen baseline whenever you add a mode**, with a machine and not a person reading the diff; **release from an immutable reference**, not a working branch.

### What the experiments say to do

1. **Count maintenance, not just replies.** A design can win per reply and lose over a conversation.
2. **Measure replies per stored message** before choosing. It decides which side of the break-even you are on.
3. **A good baseline is cheap to build and hard to beat.** A short model-written profile with a strong prompt matched or nearly matched our engineering in two of the three comparisons against it, and a plain prompted tutor with no memory scored higher than the profile in the last. Build the simple one first.
4. **Let the model read; do not let it write.** Propose-and-validate gave us 0 planted-statement failures where raw model extraction accepted 15 of 20.
5. **Choose a typed record for control, not for quality.** If your users must be able to see, correct and delete individual beliefs, a typed record is the practical way. If you only need replies that sound personal, the simpler design is competitive.
6. **Re-measure when your extractor changes.** Our token advantage did not survive our own improvement.
7. **Test that a stored preference reaches the prompt.** A record the learner can inspect but the model never sees looks like personalization and delivers none.

## Part 4. Limits

Synthetic learners throughout; short histories; one model; costs in tokens, not money; one frozen run per comparison; blind review by a coding agent, which also wrote the wording in the last comparison, not by an educator; nothing here measures human learning. The comparisons differ in cases, reviewers and standards, so they are separate data points, not a time series. We make no claim of universal superiority for either design. No human has used the system, and no record of a student who used it exists; the only real students' words in this article are the tutoring-speech turns of experiment 2, which tested reading, not teaching. No human has graded any reply yet; a blind-grading packet for experiment 1 (40 replies, sealed answer key) is in `reports/EDUMAS3_M28/blind_packets/`.

### Agreement with human graders (pending)

<!-- human-agreement:start -->
*Pending: no human grades have come in. When a filled grading sheet does, `scripts/m28/human_agreement.py` fills this section with raw agreement, Cohen's kappa and confusion tables, comparing the human with the agent grader.*
<!-- human-agreement:end -->

**Related.** *When agent checkpoints go stale* covers what happens when the record changes while a turn is still running; *Why correct answers don't make good AI tutors* shows what correct memory and correct answers did and did not buy in teaching.

## Appendix: codes, data, run records and reproduction

**Design and arm codes.** The tables use plain names; the evidence files use these.

| In this article | Code in scripts and evidence |
|---|---|
| recent window / retrieval / summary / profile / typed record | L1 / L2 / L3 / L4 / L5 |
| rules only / model on every message + validator / rules first + validator / model, no validator | X0 / X1 / X2 / X3 |
| experiment 3: instructed tutor / + AI profile / typed record | B0 / B1 / EduMAS |
| experiment 4: previous typed record / new typed record / AI profile | B0 / E / B1 (campaign M27-I) |
| experiment 4: the no-memory tutor added afterwards | N0 |
| the later data point: prompted tutor with no memory / AI profile / old controller / corrected reading | B0 / B1 / B2 / E (`p3`) (campaign M28-I) |

`M25`–`M28` are the project's build rounds; `p3` and `p8` are teaching levels of the product (`p8` is the experimental one of the preference bug). The arm codes are reused between campaigns: **B0 in experiment 4 is the previous typed record; B0 in the later data point is the prompted tutor with no memory.** That is why the article uses plain names.

**Where the data came from.** Classes are never pooled (the full list, with licences and what was and was not redistributed, is `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md`).

| Experiment | Workload | Provenance |
|---|---|---|
| 1 | 12 histories of 10 to 500 interactions, 24 probe requests | synthetic learners, generated by `src/edumas/bench/m25l.py` |
| 2, the reader | 96 live cases, 20 of them planted controls | message turns sampled from two public corpora: TutorMoments preview (real K-12 maths sessions transcribed by a model, CC BY 4.0, involves minors so it is processed locally and not redistributed) and MathDial (simulated students, CC BY 4.0); the 20 controls are ours. `scripts/m25/e_sample.py` rebuilds the sample and `data/edupersonal/m25e/manifest.json` holds each id and message hash |
| 2, the bill | 16 histories of 8 to 56 turns, 32 replies per design | synthetic learners written for the experiment |
| 3 | 45 contexts through the shipped backend | 29 controlled personalisation cases (project-authored, synthetic learners), 8 science items from SciBench and 8 tutoring-mistake items from MRBench V2's MathDial part (benchmark text stays local; hashes only) |
| 4 | 60 new cases | project-authored cases and unused SciBench and MRBench items; the new typed record and the AI-profile tutor had the same textbook search over openly licensed texts (OpenStax was excluded because its licence forbids ingestion into generative AI) |
| the later data point | 100 fresh contexts | synthetic learner histories; 66 learner messages written by the reviewing coding agent, 18 written by us, 8 MRBench items and 8 SciBench items |
| scoping and scale | 39,813 scripted turns; histories up to 10,000 interactions | generated |

**Experiment 4 record.** `evidence/m27/i/analysis_final.json` (arms B0, B1, E: published 57 / 55 / 56 of 60; calls 140 / 101 / 134; prompt tokens 113,144 / 248,617 / 173,306; critical errors 13 / 9 / 17) and `evidence/m27/i/judgments.json`; the written result is `reports/EDUMAS3_M27/FINAL_INTEGRATED_EDUCATIONAL_EVALUATION.md`, decision "keep the earlier defaults". The arm definitions are in `reports/EDUMAS3_M27/PROTOCOL_M27I.md`: B0 is the frozen M26 behaviour, a typed record with the deterministic controller and no textbooks. The no-memory tutor added afterwards is recorded in `evidence/m27/i/no_memory_arm.json` (counts only; published 55 of 60; 97 calls; 232,499 prompt and 16,886 completion tokens).

**Experiment 1 and the preference bug.** `evidence/m25/l/`; the contract test is `tests/test_depth_preference_reaches_the_prompt.py` and the report is `reports/EDUMAS3_M28/M28_2B_RESULT.md`; the differential check is `scripts/m28/sealed_diff.py`; the regressed-commit run is `evidence/m28/f/ci_189dc31.txt`. The first full run after the fix passed 2,306 tests and failed one, an unrelated timing assumption in a durability test on a host with a load average near 200; we recorded it as a failure, not as a pass.

```bash
python -m pytest -q tests/test_depth_preference_reaches_the_prompt.py     # the contract, at every level this tree ships
python scripts/m28/sealed_diff.py                                         # development repository only: needs the sealed tag's history
python scripts/m28/verify_seals.py                                        # both historical seals, from the tags
```

**Reproduce.** Commands checked in the sanitized-release setting (run from the repository root; the analyzers read `results/`, so the committed evidence is staged there or in a scratch directory first). Each reproduces the committed `analysis.json` of its experiment.

```bash
# experiment 1 (12 synthetic histories) and its figures
mkdir -p results/m25 && cp -r evidence/m25/l results/m25/l && python scripts/m25/analyze_l.py && python scripts/m25/figures.py
# the 16-history comparison (experiment 2, the bill)
python scripts/m26/analyze_p.py evidence/m26f/p /tmp/p.json test
# experiment 3 (45 contexts); only the redacted rows are committed
cp -r evidence/m26f/i /tmp/m26i && cp /tmp/m26i/rows_redacted.jsonl /tmp/m26i/rows.jsonl && python scripts/m26/analyze_i.py /tmp/m26i /tmp/i.json
```

Not reproducible from this repository, by design: the experiment 2 reader (96 live cases) needs the local case file built from the two public corpora (`scripts/m25/e_sample.py`; the committed record is `evidence/m25/e/analysis.json`); experiment 4 needs its recorded rows, which are not distributed (the committed record is `evidence/m27/i/analysis_final.json` with the blind judgments, and `no_memory_arm.json` for the added tutor). The long-history timings are a re-measurement, not a reproduction: `python scripts/m27/profile_state.py` needs PostgreSQL (`scripts/m25/native_infra.sh`) and **overwrites `evidence/m27/state_profile.json`**, so run it in a copy; its numbers vary with the host's load (the recorded run measured 239 ms for the snapshot at 10,000 interactions). Evidence directories: `evidence/m25/{l,e}`, `evidence/m26f/{p,i}`, `evidence/m27/i`, `evidence/m28/i`. The decision register classifies every result by reproduction class: `docs/ENGINEERING_EVIDENCE.md`.
