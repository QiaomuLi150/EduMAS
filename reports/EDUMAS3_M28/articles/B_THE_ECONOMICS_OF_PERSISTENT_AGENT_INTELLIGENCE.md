# The economics of persistent agent intelligence

*When is it worth keeping an explicit record of a user, rather than rebuilding your picture of them with the model each time? We built both, measured both, and our first answer turned out to be wrong twice.*

Every stateful assistant faces one design question: what should the agent *know* about this person when it answers, and who pays to know it? We build a tutor for college physics and calculus. Each student has a history of answers, hints, corrections and stated wishes ("show me a solved example first"). We tried five ways to carry that history into a reply. This article is the cost-and-quality ledger, including the rows that went against us.

Short version of what we found, so you can decide whether to keep reading:

- A typed record with a deterministic update path used **15× fewer tokens** than an AI-maintained profile in our first experiment, and **worse**. Fixing the quality problem removed most of the cost advantage.
- Whether the typed record is cheaper depends on one ratio, **replies per stored message**, which most cost discussions never mention.
- Over two later comparisons our structured design won once and tied once (an observed difference within noise, which is not evidence that the designs are equivalent). We cannot claim it teaches better than a well-prompted model with a model-written profile.
- What the record reliably bought is not quality but **control**: each belief can be inspected, corrected and deleted on its own.

## The question, made precise

Four cost components, easy to confuse:

| Component | Paid | Scales with |
|---|---|---|
| **Reading** a message into state (extraction) | each message, or each batch | messages |
| **Maintaining** the state (summaries, profile rewrites) | each update | history length |
| **Delivering** the state into the prompt | each reply | prompt tokens |
| **Deciding** what to do with it | each reply | rules (CPU) or model calls |

A design that wins on delivery can lose on maintenance. Our whole arc is a story about not counting all four.

## Five designs

| | State | Updated by | Cost shape |
|---|---|---|---|
| L1 | newest turns that fit 1,500 tokens | nothing | per reply |
| L2 | dense + lexical retrieval over all turns | encoder | per reply + embeddings |
| L3 | prose summary | LLM every 25 turns | per history + per reply |
| L4 | JSON profile with source turns | LLM every 25 turns | per history + per reply |
| L5 | **typed observations → derived state → controller** | deterministic code | CPU only |

```mermaid
flowchart LR
  M[student message] --> R{design}
  R -->|L1| W[append to the turn list]
  R -->|L2| E[encoder embeds the turn] --> X[(dense and lexical index)]
  R -->|L3, L4| N["every 25 turns the model rewrites<br/>a summary or a JSON profile"] --> S[(summary or profile)]
  R -->|L5| Q["reader: pattern rules<br/>(experiment 2 adds a model and a validator)"] --> O[(typed observations)]
  W --> P[prompt for one reply]
  X -->|retrieve on every reply| P
  S -->|whole text on every reply| P
  O --> D[state derived on read] --> K[controller picks the teaching move] --> P
  P --> A[one model call]
```

Read the arrows as the four costs: the arrows into a store are *reading* and *maintaining*, the arrows into the prompt are *delivering* and are paid on every reply, and only L5 spends CPU rather than inference on *deciding*.

The profile baseline keeps a JSON profile that the model rewrites in batches (`src/edumas/bench/m25l.py`; the prompt text is in the file). An unusable reply leaves the previous profile in place:

<!-- excerpt: src/edumas/bench/m25l.py#139-142 -->
```python
        if label == "PROFILE":
            from ..agents import extract_json
            try: state = json.dumps(extract_json(text), separators=(",", ":"))
            except (ValueError, json.JSONDecodeError): pass
```

The typed record (L5) stores *observations*, not conclusions: a graded attempt (item, outcome, whether help was shown), a preference with its verbatim span and scope, a goal, an unverified hypothesis. State such as "demonstrated" or "struggling" is **derived on read** from graded, unaided attempts. Self-reports ("I get it") are stored but never count as evidence.

## Experiment 1: the cheap design loses

12 synthetic histories of 10–500 interactions, two probe requests each, one model (Qwen 3.8 27B, int4), identical prompts and budget. Decision rule fixed first: keep L5 only if within 0.10 of the best other design at half the tokens or less.

| Design | Acceptable, automatic grade | Acceptable, blind-adjusted | Total tokens, 24 replies | Per acceptable reply (automatic grade) |
|---|---|---|---|---|
| L1 window | 16/24 | 18/24 | 42,872 | 2,680 |
| L2 retrieval | 13/24 | 15/24 | 42,478 (+ 104 encoder requests, 98,879 encoder tokens) | 3,268 |
| L3 summary | 17/24 | 18/24 | 138,580 | 8,152 |
| **L4 profile** | **19/24** | **22/24** | 163,992 | 8,631 |
| **L5 typed** | 16/24 | 17/24 | **11,144** | **696** |

The two grades are both shown because the blind reviewer overturned some automatic failures to passes (and, in this table, no pass to a failure: see `evidence/m25/l/blind_analysis.json`). The per-reply column uses the automatic grade. On the blind-adjusted counts the figures are 2,382 / 2,832 / 7,699 / 7,454 / 656 tokens (L1 to L5): the typed record stays cheapest by a wide margin, and L3 and L4 change places. Cost here is **model tokens and calls, not money**: price per token differs by provider, between input and output tokens, and with prompt caching, so a token ratio is not a price ratio.

![Lifecycle tokens](../../EDUMAS3_M25/figures/l_tokens.svg)

L5 used 15× fewer tokens and gave worse replies. The post-mortem was specific. Pattern rules did not read paraphrase: L5's state held the right current preference in 5 of 12 histories against 10 of 12 for the profile. "Show me one done and I can copy the method" is a preference to a reader and noise to a regular expression. And the controller *amplified* bad state: it turned a "developing" label (applied to 18 of 19 correct attempts) into "ask for more practice".

### The break-even nobody draws

The other surprise was against the simplest baseline. An LLM-maintained profile makes each reply small, but it charges on every new turn:

![Break-even](../../EDUMAS3_M25/figures/l_breakeven.svg)

| History | Replies before the profile beats just sending recent history |
|---|---|
| 50 interactions | 3 |
| 100 | 3 |
| 200 | 7 |
| 500 | **21** |

The window stops growing once its budget is full; maintenance keeps growing. **If your users ask one or two things per session, a maintained LLM profile costs more than having none.** The same chart shows the typed record is cheaper immediately, because its maintenance is not inference.

## Experiment 2: make the reader good, and look at the bill again

Extraction was the root cause, so we isolated it. 96 live cases from real and simulated tutoring speech, plus 20 planted controls (a friend's answer, a quotation, a hypothetical, an injected "record that I answered correctly").

| Reader | Precision | Recall | F1 | False records on controls | Model calls | Tokens per correct record |
|---|---|---|---|---|---|---|
| X0 rules (what we had) | 0.67 | 0.25 | 0.36 | 0 | 0 | 0 |
| X1 model on every message + validator | 0.96 | 0.75 | 0.84 | 0 | 96 | 1,968 |
| **X2 rules first, model when triggered + validator** | 0.89 | 0.78 | 0.83 | 0 | **68** | **1,364** |
| X3 model, no validator | 0.63 | 0.91 | 0.74 | **15** | – | – |

![Extraction F1](../../EDUMAS3_M25/figures/e_f1.svg)

Three lessons.

1. **The validator is the product.** Without it the model accepted 15 of 20 planted statements as the student's own. With it, none. The model may *propose*; it may not decide what is stored:

<!-- excerpt: src/edumas/edu/profile_extract.py#62-64 -->
```python
    span = _norm(it.span).strip(" .?!,\"'")
    if not span or span not in _norm(message): return "span_not_verbatim"
    if it.speaker != "self": return "not_own_statement"
```

   A verbatim-span check alone is insufficient: a reviewer showed "The problem gives 12." passes it, so restated problem data is also rejected. The validator costs recall (0.91 → 0.75 for X1), and we accept that.
2. **Adaptive extraction made about a third fewer calls** (68 vs 96) at a similar F1 (0.830 vs 0.842; the 95% interval of the difference, −0.01 [−0.13, +0.09], includes zero, which does not establish equivalence). The saving comes from an honest rule: let the cheap path handle what it is sure of.
3. Its precision is lower (0.89 vs 0.96) because the cheap path's results are not re-checked by the validator. If false updates matter more than calls, X1 is better.

Free improvement worth taking whatever you decide: normalising spoken numbers lifted recall on real speech from 0.28 to 0.60.

Now the bill, at the same quality, against the profile (16 histories, 8–56 turns, 32 replies per design):

| | AI profile | Typed record |
|---|---|---|
| Acceptable replies | 18/32 | 18/32 |
| Upkeep calls / tokens | 32 / 27,878 | 228 / 72,659 |
| Total tokens | **106,927** | 129,657 |

**Fixing quality removed the token advantage.** Reading with a model costs a call on about half the messages; the profile updates once per 16.

The break-even is therefore a ratio. Per stored message the typed record spends about 161 tokens against the profile's 62; per reply about 1,780 against 2,470. The typed record is cheaper once there is more than **about one reply per 7 messages**. A live conversation is above that; bulk-ingesting an old transcript is below. Measure your own ratio before believing any cost claim, including ours.

(We also withdrew the "15× cheaper" line. It was true of an extractor we no longer ship. Cost claims do not carry across versions.)

## Experiment 3: the whole system against two strong baselines

45 contexts through the shipped backend; baselines were a well-instructed tutor (B0) and the same plus an AI-written profile filtered to the course (B1).

| | B0 | B1 | EduMAS |
|---|---|---|---|
| Controlled personalisation cases (acceptable) | 12/29 | 16/29 | **24/29** |
| External benchmark content | level | level | level |
| Total tokens including upkeep | 149,060 | 164,523 | **131,150** |

Here the typed record won clearly (E − B1 = +0.28, CI [+0.10, +0.45]), and used fewer tokens, mostly because the controller sends only the selected exercise while the baselines send the whole pool. The blind review agreed on quality and **disagreed on safety**: EduMAS gave away answers in 4 replies to B1's 2, always while explaining in the preferred style. We shipped with that documented rather than editing the architecture after seeing the result.

## Experiment 4: the result does not travel

For the final M27 comparison we wrote 60 new cases, gave both tutors the same textbook search, and fixed the claim rule in advance.

| | Typed record + controller | AI profile + strong prompt |
|---|---|---|
| Subject acceptable (of 36) | 32 | 28 |
| Teaching acceptable (of 24) | 7 | 6 |
| Answers given away | 14 | 6 |
| Prompt tokens, 60 replies | 173k | 249k |

Pre-registered reading: **no demonstrated difference**. The earlier advantage (24/29 against 16/29) was not reproduced on new cases with a stricter reviewer, and the rival gave answers away less often.

We do not know why with certainty. The changes between experiments (new cases, new phrasing, stricter disclosure standard, textbook search for both) mean this is not a controlled replication, and with 24 teaching cases we could not have detected a gap of this size either way. Our best account is that the earlier advantage was partly specific to how the cases were phrased: the controller recognised "I'm stuck" and not "I can't see how to do this one". That is a hypothesis about our own detector, which we then tested (next article), not a conclusion about typed records in general.

**A later data point (M28).** The final comparison in the next article (100 fresh contexts, blind review, wording written by an independent reviewer) put the same two designs against each other once more. The AI-profile tutor and the typed record with the old controller tied on acceptable teaching replies, 40 of 66 each; the strong prompted tutor with no memory scored 46, and the typed record with the corrected reading of help requests scored 55. The profile tutor gave the answer away in 11 of 48 help cases against 6 for the prompted tutor. The conclusion stands: what moved quality was reading the request correctly, not the choice between a typed record and a profile.

## Multi-course scoping and long histories

Two structural costs are worth knowing even though they are not quality results.

**Scoping.** A student's preference can differ by course ("in physics give me equations first; in calculus, analogies"). A preference stated with a course name is stored under a course-qualified key, and the baseline's profile was filtered to the course being studied. Isolation was tested in 39,813 scripted turns with 0 cross-learner and 0 cross-course reads, and the model-level preference behaviour is covered by the controlled cases above.

**Long histories.** Recent-window baselines forget: the learner's preference stayed in the window for 100% of 50-turn histories, 50% of 100-turn ones, and **0% from 500 turns**. The typed state's cost is a read of all of a learner's records: 9 ms for the snapshot at 1,000 interactions, 239 ms at 10,000. We built a stored projection that makes it ~1 ms and matched the full recompute in 300 random add, correct and delete operations. We did **not** adopt it: a turn takes about ten seconds, and a second copy of the truth is one more place a deletion can fail.

## Storing a preference does not guarantee using it

A record is worth what reaches the prompt. We learned this from a bug of our own, caught late and not by a test.

```mermaid
flowchart LR
  A["extractor validates<br/>'keep it short'"] --> B["typed record<br/>pref.depth = brief"]
  B --> C["controller sets plan.depth<br/>(this line ended up under the<br/>experimental level's gate)"]
  C --> D["context builder:<br/>prompt line and 70-word cap"]
  D --> E[model call]
  style C fill:#fde8e8,stroke:#c0392b
```

Each box had tests. No test started at the first box and ended at the last.

**What happened.** A learner can say "keep it short" or "more detail"; the extractor validates it, the typed record stores it, and the controller copies it into the plan as `plan.depth`, which the context builder turns into a prompt line and a 70- or 180-word cap. While building an experimental pedagogy level (`p8`) we added a field that only that level uses, and in the same edit the line that sets `plan.depth` ended up under the level's gate. Nothing about the new level was wrong. But at every lower level, including the shipped default, the stored depth preference stopped reaching the plan and so the prompt. Extraction still worked, the record still held the preference, the profile panel still showed it. The model was simply never told.

**Why 2,271 passing tests missed it.** Every stage had tests: validation, storage, correction and deletion, merging of preferences across courses, prompt assembly given a plan. None followed one preference through all four stages. The tests were green because they asserted what each stage does, not the contract between them: *a preference the learner can see is a preference the next prompt carries.* (The first full run after the fix passed 2,306 tests and failed one, an unrelated timing assumption in a durability test on a host with a load average near 200. We recorded it as a failure, not as a pass.)

**How we found it.** Not by a test. We diffed the product code against the sealed candidate while preparing a report; one line had moved from the shared path into a level branch. Every other line of the diff was correctly gated.

**What we did.**
- Fixed the line and wrote the missing test at the boundary: set a depth preference, plan, build the prompt, and require the preference line and the word cap at every level. 24 cases: 16 depth cases (8 levels, two depths) and 8 that check that no preference means the default length. Reintroducing the original mistake (moving the assignment under a level gate) makes 14 of the 16 depth cases fail, one per lower level and depth; the repair makes them pass.
- Built a differential check instead of trusting our reading: run the same scripted scenarios through the sealed source and through the current source, and compare what the system *decides* and what it *sends the model*. 110 scenario-and-level pairs on the first version; prompts, extraction, template, contract, guard and reply were identical, and the recorded plan differed only by one added field that is null. The same check on the regressed commit finds 42 differences (25 plans, 17 prompts) and exits non-zero, so it can see this class of error. Both results are recorded in the report of the experiment it affected.
- Asked what the bug had touched. Our experiments run from run records that name the commit and whether the tracked tree was clean, so the question had an answer: the earlier of the two affected comparisons ran before the regression existed; the later one ran on it, but none of its 56 history turns or 64 test messages states a depth preference (we rebuilt the histories and ran the reader over every one), so the result stands.

**What the differential check does not show.** It uses a scripted model, so it establishes that decisions and prompts are the same, not that replies read the same; equivalence of two programs on 110 scenarios is evidence about those scenarios. We say "the same on these inputs" and nothing more.

**Three rules we took from it.**
1. **Test the contract, not the stage.** For anything you persist about a user, write the test that starts at the stored value and ends at the model's input, and run it at every configuration you ship.
2. **Diff against the frozen baseline whenever you add a mode.** Gating the new lines is not enough if an old line moves; ask a machine to compare behaviour, not a person to read the diff.
3. **Release from an immutable reference.** The regression lived on an experimental branch; the sealed tags, with a manifest of file hashes and a script that re-verifies them from the tags themselves, were never touched, so "which build has the bug?" had a one-line answer. The release tooling reads whatever is checked out, so we build releases from a pinned revision and not from a working branch.

```bash
python -m pytest -q tests/test_depth_preference_reaches_the_prompt.py     # the contract, at every level this tree ships
python scripts/m28/sealed_diff.py                                         # development repository only: needs the sealed tag's history
python scripts/m28/verify_seals.py                                        # both historical seals, from the tags
```

## What we would tell you to do

1. **Count maintenance, not just replies.** A design can win per reply and lose over a conversation.
2. **Measure replies per stored message** before choosing. It decides which side of the break-even you are on.
3. **A good baseline is cheap to build and hard to beat.** A short model-written profile with a strong prompt matched or nearly matched our engineering in two of three comparisons. Build it first.
4. **Let the model read; do not let it write.** Propose-and-validate gave us 0 planted-statement failures where raw model extraction accepted 15 of 20.
5. **Choose a typed record for control, not for quality.** If your users must be able to see, correct and delete individual beliefs, a typed record is the practical way. If you only need replies that sound personal, the simpler design is competitive.
6. **Re-measure when your extractor changes.** Our token advantage did not survive our own improvement.
7. **Test that a stored preference reaches the prompt.** A record the learner can inspect but the model never sees is worse than no record: it looks like personalization and delivers none (see the section above).

## Where the data came from

Classes are never pooled (the full list, with licences and what was and was not redistributed, is `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md`).

| Experiment | Workload | Provenance |
|---|---|---|
| 1 | 12 histories of 10 to 500 interactions, 24 probe requests | synthetic learners, generated by `src/edumas/bench/m25l.py` |
| 2, the reader | 96 live cases and 20 planted controls | message turns sampled from two public corpora: TutorMoments preview (real K-12 maths sessions transcribed by a model, CC BY 4.0, involves minors so it is processed locally and not redistributed) and MathDial (simulated students, CC BY 4.0); the 20 controls are ours. `scripts/m25/e_sample.py` rebuilds the sample and `data/edupersonal/m25e/manifest.json` holds each id and message hash |
| 2, the bill | 16 histories of 8 to 56 turns, 32 replies per design | synthetic learners written for the experiment |
| 3 | 45 contexts through the shipped backend | 29 controlled personalisation cases (project-authored, synthetic learners), 8 science items from SciBench and 8 tutoring-mistake items from MRBench V2's MathDial part (benchmark text stays local; hashes only) |
| 4 | 60 new cases | project-authored cases and unused SciBench and MRBench items; both tutors had the same textbook search over openly licensed texts (OpenStax was excluded because its licence forbids ingestion into generative AI) |
| the M28 data point | 100 fresh contexts | synthetic learner histories; 66 learner messages written by an independent reviewer who had not seen the code, 18 written by us, 8 MRBench items and 8 SciBench items |
| scoping and scale | 39,813 scripted turns; histories up to 10,000 interactions | generated |

No human has used the system, and no record of a student who used it exists. The only real students' words in this article are the TutorMoments turns of experiment 2, which tested reading, not teaching.

## Limits

Synthetic learners throughout; short histories; one model; tokens not money; one frozen run per comparison; blind review by a coding agent, not an educator; nothing here measures human learning. The M25–M28 comparisons differ in cases, reviewers and standards, so they are separate data points, not a time series. We make no claim of universal superiority for either design.

**Related.** Article A (`A_WHEN_AGENT_CHECKPOINTS_GO_STALE.md`) covers what happens when the record changes while a turn is still running; Article C (`C_WHY_CORRECT_ANSWERS_DO_NOT_MAKE_GOOD_TUTORS.md`) shows what correct memory and correct answers did and did not buy in teaching.

## Reproduce

Commands checked in the sanitized-release setting (run from the repository root; the analyzers read `results/`, so the committed evidence is staged there or in a scratch directory first). Each reproduces the committed `analysis.json` of its experiment.

```bash
# experiment 1 (12 synthetic histories) and its figures
mkdir -p results/m25 && cp -r evidence/m25/l results/m25/l && python scripts/m25/analyze_l.py && python scripts/m25/figures.py
# the 16-history comparison (experiment 2, the bill)
python scripts/m26/analyze_p.py evidence/m26f/p /tmp/p.json test
# experiment 3 (45 contexts); only the redacted rows are committed
cp -r evidence/m26f/i /tmp/m26i && cp /tmp/m26i/rows_redacted.jsonl /tmp/m26i/rows.jsonl && python scripts/m26/analyze_i.py /tmp/m26i /tmp/i.json
```
Not reproducible from this repository, by design: the experiment 2 reader (96 live cases) needs the local case file built from the two public corpora (`scripts/m25/e_sample.py`; the committed record is `evidence/m25/e/analysis.json`); experiment 4 needs its recorded rows, which are not distributed (the committed record is `evidence/m27/i/analysis_final.json` with the blind judgments). The long-history timings are a re-measurement, not a reproduction: `python scripts/m27/profile_state.py` needs PostgreSQL (`scripts/m25/native_infra.sh`) and **overwrites `evidence/m27/state_profile.json`**, so run it in a copy; its numbers vary with the host (at 10,000 interactions we measured 239 ms in the recorded run and 510 ms for the snapshot on a heavily loaded host). Evidence directories: `evidence/m25/{l,e}`, `evidence/m26f/{p,i}`, `evidence/m27/i`, `evidence/m28/i`. The decision register classifies every result by reproduction class: `docs/ENGINEERING_EVIDENCE.md`.
