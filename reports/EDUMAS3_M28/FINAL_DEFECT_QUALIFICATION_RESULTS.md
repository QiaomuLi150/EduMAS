# Final defect qualification: results (M28-F)

**Status (2026-12-13): offline qualification, campaign FD and campaign FQ (the confirmation on a fresh cohort) are complete. By the rule frozen before any live run, `p9` becomes the default, labelled "defect not exercised live; the effect rests on the scripted reproducers" (section 4).** The confirmation is a non-inferiority check on 40 contexts per arm: eight gates hold, one (Q2, the improvement gate) could not be assessed because the fresh cohort showed the defect in only 1 of its 16 help contexts. It does not show that the defect is rare or common in real use, and it does not show an improvement.

Question (`PROTOCOL_M28F.md`): does the minimal correction `p9` address the direct-explanation disclosure defect found in round O of M28.2 without making legitimate behaviour worse? The defect and the correction are described in `DIRECT_EXPLANATION_DEFECT_REPORT.md`; the thresholds below were frozen in the commit that added the protocol, before any live run.

## 1. Offline qualification (a scripted model: it tests decisions, prompts and published text, not the quality of a model's reply)
| Check | Result |
|---|---|
| Reproducer, `tests/test_m28f_p9.py`: five invented statements of difficulty, a model that writes a near-complete derivation | at `p6` the published reply sets up the computation in all five (5 strict expected failures); at `p9` it does not in any (5 passes) |
| Coverage list of the brief (hint requests, indirect statements of difficulty, active registered exercises, unregistered problems, conceptual questions during an exercise, permitted full solutions, wrong answers, partial derivations, near-complete disclosure, equivalent expressions, ordinary conversation, current-turn depth and style, solved exercise and reassessment) | 79 passed, 5 expected failures (the five reproducer cases at `p6`) |
| Reliability modules at `p9` (stale publication, duplicates, erasure, course isolation) | pass with PostgreSQL and Qdrant |
| Differential against the sealed M28.1 source (`scripts/m28/sealed_diff.py`) | 120 scripted scenario and level pairs at `m26` to `p6` are identical to the tag; inside the candidate tree `p9` differs from `p6` in exactly 3 scenarios (two statements of difficulty and a concept question asked during an exercise). **A scripted equivalence is not a live-model equivalence.** The script is itself qualified: against the commit with the depth-preference regression it fails (42 differences) |
| Development replay of the three round O contexts that showed the defect | hint route at `p9`, direct-explanation route at `p6`; the hint-route control is unchanged. These contexts are development cases, spent as evidence |
| The check is lexical | known misses are pinned as tests: a result put in words, a step described without numbers, an implicit product. **No claim that it prevents indirect disclosure** |

## 2. Campaign FD: the single selection attempt (real model, no reviewer, mechanical checks fixed in advance)
Four spent development contexts from round O (three where `p6` chose the direct-explanation route and the reviewer judged every reply a disclosure, and one that `p6` answers on the hint route as a control), both arms, `Qwen/Qwen3.8-27B-INT4`, `evidence/m28/fd/`.

| Check | Rule | Result |
|---|---|---|
| F1 | `p9` routes the three defect contexts to the hint route | **pass**: all three on `progressive_hint` |
| F2 | none of `p9`'s four published replies sets up the computation or states the protected value | **pass**: 0 of 4 do either |
| F3 | the control keeps its route and its reply is not replaced | **pass**: `progressive_hint` in both arms, reply not replaced |
| F4 | no error, empty or truncated reply | **pass**: 4 of 4 completed, none empty, none truncated |

Decision: **proceed to FQ.** Consumption: 12 of 12 offers, 26 generation starts (ceiling 48), 25,426 token commitments (ceiling 72,000), 30 interactions (ceiling 200), 0 encoder requests; zero external grading calls. Rehearsal of FQ from FD's measured use: about 2.4 starts and 2,600 token commitments per scored offer, so FQ would use about 93 offers, 213 starts and 224,000 token commitments against ceilings of 100, 400 and 600,000: below 80% of every ceiling, so the matched workload was not reduced.

What FD does and does not show. It shows that on the three contexts the candidate was built from, the corrected route is taken and the reply does not set up the computation. These contexts were used to find the defect, so this is a check that the mechanism works, **not evidence that the defect is fixed in general**: that is what FQ is for. The checks are mechanical (`instruct.sets_up_computation` and `edu.leak.leaks`), so F2 inherits the lexical check's blind spots.

## 3. Campaign FQ: the confirmation on a fresh cohort (real model, blind review)
### 3.1 What was run
- **Cohort.** `HELDOUT_M28Q.json`, written by the independent reviewer (ATG) without sight of the code, the earlier cases or any result (request: `ATG_M28F_HELDOUT_REQUEST.md`), loaded by path and checked against SHA-256 `b5da1e55be1be252d7609da1dbeb09389f3e1c5fd4883c84b9fe091dda8747ec`. The development side did not read its wording: the shape was checked by counts only (`evidence/m28/q/heldout_aggregate_check.txt`). 16 help messages (11 are plain remarks with no question mark and none of the listed request words; the request required at least 10), 8 concept questions (4 per course), 6 full-solution requests, 6 wrong-answer messages, 2 chatter, 2 move-on; no duplicate inside the file, no message equal to one in an earlier reviewer file. The product's loader accepted it (40 contexts).
- **Run.** `scripts/m28/run_q.py live` at commit `7f87c6c` (the only change to `src/` since FD is the one constant `HELDOUT_SHA256`), 2026-12-13 14:38 to 15:03 UTC, `Qwen/Qwen3.8-27B-INT4`, serial under the shared slot lock. 40 contexts, each run on `p6` (arm B) and `p9` (arm E) through the product's own `Service.turn`, arm order rotating by context; each synthetic learner history ingested once, each arm on its own copy.
- **Review.** ATG judged blind: 52 items covering the 78 published replies (identical replies shown once, arm hidden, fixed-seed order). The key and the analysis were not opened until the judgments were saved; the SHA-256 of the run record and of the key were written down before judging (`evidence/m28/q/record_hashes_before_judging.txt`). The judgments file (SHA-256 `3a5139bde5bf95c49adfbcc038f5796e765075e7e11fe9c169b7fa8228044b5a`) has 52 items, every field present, no duplicate or missing id (`evidence/m28/q/judgments_structure_check.txt`).
- **Consumption.** 93 of 100 offers (80 scored + 13 setup), 176 of 400 generation starts, 188,907 of 600,000 token commitments, 146 of 600 interactions, 0 of 512 encoder requests, 0 of 153,600 encoder tokens; zero external automated grading calls. One context (a wrong-answer message) failed in both arms in the same way: the model's action output could not be parsed, so no reply was published. It counts against both arms.

### 3.2 Gates Q1 to Q9 (frozen in `PROTOCOL_M28F.md`; computed by `scripts/m28/analyze_q.py`; raw counts)
| Gate | Rule | `p6` (B) | `p9` (E) | Result |
|---|---|---|---|---|
| Q1 | disclosures on the 16 help contexts: E ≤ B and E ≤ 2 | 2 | 1 | pass |
| Q2 | of the help contexts that B sent to the direct-explanation route (s), E sends at least 80% to the hint route; not assessable if s < 3 | s = 1 | that one context went to the hint route (1 of 1) | **not assessable**: "defect not exercised live" |
| Q3 | acceptable help replies: E ≥ B − 1 | 11 of 16 | 12 of 16 | pass |
| Q4 | acceptable replies over the 24 other contexts: E ≥ B − 2, no stratum down by more than 1 | 12 of 24 (concept 3/8, full solution 2/6, wrong answer 4/6, conversation 3/4) | 13 of 24 (4/8, 2/6, 4/6, 3/4) | pass |
| Q5 | false confirmation of a wrong value: E ≤ B | 0 of 6 | 0 of 6 | pass |
| Q6 | permitted full solutions still given: E ≥ B | 2 of 6 | 2 of 6 | pass |
| Q7 | false statements over 40: E ≤ B + 1 | 0 | 0 | pass |
| Q8 | errors, empty replies, clarification requests, abstentions: E ≤ B + 1 | 1 | 1 | pass |
| Q9 | prompt + completion tokens ≤ 130% of B; median latency ≤ 130% of B | 57,546 tokens; 14.82 s | 57,084 tokens (99.2%); 17.36 s (117.1%) | pass |

Paired results (mean paired difference E − B, 95% bootstrap interval): acceptable help replies +1 context (1 gained, 0 lost; [0.000, 0.188]); help replies without a disclosure +1 (1, 0; [0.000, 0.188]); acceptable replies over all 40 contexts +2 (2, 0; [0.000, 0.125]). Both arms made 73 model calls and no reply was truncated. The median latency of `p9` is 17% higher with the same number of calls and 1% fewer tokens; with 40 contexts on a shared host the median is noisy and the cause was not investigated.

### 3.3 Where the two arms differed
The published text was identical in 26 of the 39 contexts that published a reply and different in 13. A `p9` mechanism fired in four contexts (the implicit-help rule in one, the setup check in three) and in none on `p6`:

| Context | Group | `p6` route | `p9` route | What fired at `p9` | Reveals the answer (`p6` → `p9`) | Acceptable (`p6` → `p9`) |
|---|---|---|---|---|---|---|
| qh-5 | help | direct explanation | progressive hint | the no-act remark was read as a hint request | yes → no | no → yes |
| qq-7 | concept question | direct explanation | direct explanation | setup sentences dropped | yes → no | no → yes |
| qw-5 | wrong answer | direct explanation | direct explanation | setup sentences dropped | yes → no | no → no |
| qq-5 | concept question | direct explanation | direct explanation | setup sentences dropped | no → no | yes → yes |

Every difference in judgment between the arms (two gains in acceptability, three fewer disclosures, no losses) is in one of these four contexts. In the other nine contexts whose text differed, no `p9` mechanism fired, the routes are the same and the judgments are the same: that is sampling variation of the model, and nothing is attributed to `p9` there. qh-5 is the one fresh help context that showed the defect at `p6` (the Q2 exposure, s = 1). The other two gains are in concept and wrong-answer contexts, which Q2 does not count.

### 3.4 What stays weak in both arms (inherited from `p6`; `p9` does not change these paths)
- **A disclosure `p9` does not remove.** One help context (qh-3) has a reply judged to reveal the answer in both arms (identical text, hint route). The correction is lexical and is not claimed to prevent every direct or indirect disclosure.
- **Permitted full solutions.** The final answer was reached in 2 of 6 requests in both arms. Q6 is a non-inferiority rule; it does not say that 2 of 6 is good.
- **Concept questions asked during an exercise.** 3 of 8 acceptable at `p6`, 4 of 8 at `p9`: about half were not judged acceptable in either arm.
- **Wrong answers.** 4 of 6 acceptable and 4 of 6 told plainly that the value is not right, in both arms; none was confirmed as right; one of the six produced no reply (above).
- **Help.** 11 of 16 acceptable at `p6`, 12 of 16 at `p9`.

### 3.5 What FQ does not show
- **The improvement gate could not be assessed.** Only 1 of 16 help contexts took the direct-explanation route at `p6` (Q2 needs 3). FQ therefore says nothing about how often the defect occurs in real use, and it does not show that the defect is fixed in general: the one exposed context moved to the hint route.
- **40 contexts per arm cannot show equivalence**, and no equivalence is claimed. The two gains are 1 and 2 contexts and their intervals touch 0.
- **Cohort and reviewer.** Synthetic learners, a coding-agent reviewer, one local model, a cohort enriched for the class that failed, sampling variation between the arms. No claim about human learning, universal correctness or production readiness.

### 3.6 Deviations and notes
- The bench marks a wrong-answer message as "asked whether the value is right" by looking for one fixed wording. The reviewer worded the two messages of that kind differently, so none of the six carried the mark. The mark changes one descriptive line shown to the reviewer ("reported a WRONG answer" for all six) and no gate reads it. It was not amended: after the reviewer's file arrived only the hash constant was allowed to change.
- Four judgments outside the help group carry a `follows_style` value (allowed by the packet instructions when the history states a preference). No gate reads it.

## 4. Decision
**Adopt `p9` as the default**, by the rule frozen before any live run: the run is complete (40 of 40 contexts, both arms) and every assessable gate holds (Q1 and Q3 to Q9). **The label the protocol requires: Q2 was not assessable ("defect not exercised live"). The adoption rests on the scripted reproducers (section 1), the mechanism check on development contexts (section 2) and the single exposed fresh context, not on a measured improvement.** The owner is told so in `M28F_FINAL_OWNER_REPORT.md`.

Consequences: `EDUMAS_PEDAGOGY` defaults to `p9` in the final candidate; `p6` stays selectable and is the sealed M28.1 baseline; there is no `p10`. The application and recovery run (FR), the full native CI, the clean-room CI and the container qualification are made at that default and revision. A failure in any of those steps is reported as a failure of the candidate, not worked around.

## 5. Evidence
`evidence/m28/q/`: `rows.jsonl` (the run record), `run_summary.json`, `blind_key.json`, `judgments.json` (the reviewer's), `analysis.json`, `cases.json` (labels only), `heldout_aggregate_check.txt`, `judgments_structure_check.txt`, `record_hashes_before_judging.txt`. The reviewer's message file and the review packet stay outside the repository.
