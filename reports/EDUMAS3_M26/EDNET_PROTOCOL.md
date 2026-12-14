# Longitudinal learner modelling on EdNet — protocol (closes M25 section 10)

Written 2026-12-10, before any EdNet record was opened. Owner accepted the CC BY-NC 4.0 (research, non-commercial) licence the same day. Local processing only; no record is redistributed.

## Question
On real, chronological student interaction logs, how well does EduMAS's evidence-based learner state predict whether a student answers their next question correctly, compared with established learner models?

## Data
EdNet KT1 (multiple-choice practice, Korea). Correct = chosen option equals the key. Concepts = the question's tags. KT1 records no hints or assistance, so every attempt is treated as unassisted — an assumption, not a fact. Questions seen before are not independent evidence; results are also reported separately for first and repeat exposure.

## Splits and replay
Students are assigned to train / dev / test by a hash of their id (disjoint). Sample: students with at least 20 interactions; 20,000 train, 3,000 dev, 5,000 test; first 300 interactions each. Replay is in time order. Questions answered in the same sitting (`solving_id`) are all predicted before any of them updates the history.

## Models
All models get the same item-difficulty feature (log-odds of the question's correct rate in train) in a final logistic layer whose weights are fitted on **dev only**. Structural parameters come from train.
| Model | Learner information |
|---|---|
| item only | none |
| running accuracy | student's share correct so far |
| PFA | per-concept prior successes and failures, weights per concept fitted on train |
| BKT | per-concept mastery probability; parameters per concept fitted on train |
| EduMAS | the state labels (`derive_state`: unassessed … demonstrated) of the question's concepts, exactly as the product computes them |
EduMAS also reported without item difficulty (state → probability table from dev), since that is what its states alone carry.

## Outcomes
Primary: test log loss, EduMAS+item − PFA+item, 95% interval from a bootstrap over students. Secondary: AUC, Brier, expected calibration error (10 bins); by amount of history (<20, 20–99, ≥100 prior answers), first vs repeat exposure, and TOEIC part.

## Decision rule
EduMAS's state is "adequate as a predictor" only if its AUC is within 0.01 of the best model's and its log loss is not worse than PFA's by more than 0.005. Otherwise report that it is not, and by how much.

## What this cannot show
Any learning caused by tutoring; anything about physics; anything about the tutoring dialogue. It is retrospective prediction on one platform's quiz logs.
