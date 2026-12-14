# Does EduMAS's learner model predict real students? (EdNet KT1)

**Verdict: not adequately.** It fails both parts of the rule fixed before the run. It performs about like Bayesian Knowledge Tracing, behind PFA, and behind simply tracking each student's overall share of correct answers.

Protocol: `EDNET_PROTOCOL.md` (committed before the run). Code: `scripts/m26/ednet.py`. Numbers: `evidence/m26/ednet/results.json`. No language model involved.

## Setup
EdNet KT1, real students, multiple-choice practice. 20,000 train, 3,000 dev, 5,000 test students (disjoint); their first 300 answers; 567,512 test predictions; 188 concept tags; 61% of answers correct; 9% repeat a question seen before.

## Results on test students
| Model | AUC | Log loss | Brier | Calibration error |
|---|---|---|---|---|
| Question difficulty only | 0.722 | 0.591 | 0.203 | 0.009 |
| + EduMAS learner state | 0.726 | 0.588 | 0.202 | 0.009 |
| + BKT | 0.726 | 0.589 | 0.202 | 0.012 |
| + PFA | 0.736 | 0.581 | 0.199 | 0.007 |
| + **student's running accuracy** | **0.743** | **0.576** | **0.197** | 0.012 |
| EduMAS state alone, no difficulty | 0.593 | 0.654 | 0.231 | 0.007 |

Primary comparison, EduMAS − PFA log loss: **+0.0072 [+0.0066, +0.0079]** (worse; bootstrap over students). EduMAS does add something over difficulty alone: −0.0030 [−0.0033, −0.0027].

Rule: AUC within 0.01 of the best model — **no** (0.726 vs 0.743). Log loss no more than 0.005 worse than PFA — **no** (0.007).

## Why
What EduMAS's labels actually predict (dev students, questions whose concepts are all in one state):

| State | Share answered correctly |
|---|---|
| unassessed | 54% |
| insufficient evidence | 61% |
| **struggling** | **61%** |
| developing | 63% |
| demonstrated, needs review | 66% |
| **demonstrated** | **73%** |

1. **Only "demonstrated" carries much information.** A student labelled "struggling" does about as well on the next question as one with a single answer on record. The label the tutor would act on most urgently barely means anything here.
2. **The states throw away counts.** They look at the last two or three answers per concept; 2 of 3 right and 20 of 30 right can look the same.
3. **No sense of the student overall.** Each concept is judged alone. The best predictor here is the one number EduMAS never computes: how often this student is right in general.

## Where it holds up
- Calibration is fine once states are mapped to probabilities.
- The ordering of the labels is sensible, with "demonstrated" clearly highest.
- The gap to PFA is smallest with little history (<20 answers: AUC 0.731 vs 0.738) and grows with more (≥100: 0.710 vs 0.723), consistent with the lost counts.
- On repeated questions every concept model beats difficulty alone; EduMAS gains least (AUC 0.652; PFA 0.686).

## What to do (proposals, not tested)
- Do not present these states to learners or teachers as predictions of performance.
- If the product needs a probability, use PFA with an overall-accuracy term, fitted on its own data.
- Keep the states as an explainable summary of recent evidence, and revisit the "struggling" threshold.

## Limits
Retrospective prediction on one platform's English-test quiz logs from Korea: nothing here shows that any tutoring causes learning, or transfers to physics. KT1 records no hints, so every attempt was assumed unassisted, which the product would not do. EduMAS's thresholds were never fitted to any data; PFA's and BKT's parameters were. PFA here has no overall-ability term, which is why a simpler model beats it. Intervals were computed for the primary comparison only. Licence CC BY-NC 4.0, accepted by the owner; no records are redistributed.

## Reproduce
```
# data: http://bit.ly/ednet_kt1 and http://bit.ly/ednet-content into data/raw/ednet/download/ (SHA-256 in results.json)
.venv/bin/python -I scripts/m26/ednet.py        # about 3 minutes
```
