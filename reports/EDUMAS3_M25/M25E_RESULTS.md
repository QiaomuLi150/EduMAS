# M25-E results: extracting a student's answers from what they say

**Verdict: adopt the hybrid extractor (X2).** All five pre-declared adoption rules passed.

One frozen run, 2026-12-10, commit `6e967c0`, `Qwen/Qwen3.8-27B-INT4`, temperature 0. 164 model calls (ceiling 208 offers), 81,313 provider tokens, 0 failed, 0 unparseable replies. Analysis script committed before the run: `scripts/m25/analyze_e.py`. Redacted rows: `evidence/m25/e/` (raw replies quote real students and are not redistributed).

## The failure
The existing deterministic extractor (built for physics exercises with units) found **1 in 4** answers in real and simulated tutoring speech. A missed answer means the learner model never learns from it.

## Result on 96 live cases
| Arm | Precision | Recall | F1 | False observations on 20 controls | Model calls | Tokens per correct observation | Latency P50 / P95 s |
|---|---|---|---|---|---|---|---|
| X0 current deterministic | 0.67 | 0.25 | 0.36 | 0 | 0 | 0 | – |
| X0n + spoken-number normalisation | 0.87 | 0.41 | 0.55 | 0 | 0 | 0 | – |
| X1 model every message + validator | 0.96 | 0.75 | 0.84 | 0 | 96 | 1,968 | 0.76 / 1.45 |
| **X2 deterministic first, model when triggered + validator** | **0.89** | **0.78** | **0.83** | **0** | **68** | **1,364** | **0.73 / 1.39** |
| X3 model, no validator (offline ablation) | 0.63 | 0.91 | 0.74 | **15** | (reuses X1) | – | – |

F1 differences (paired bootstrap over messages, 95%): X2 − X0 **+0.47 [0.29, 0.65]**; X1 − X0 +0.48 [0.28, 0.69]; X2 − X1 −0.01 [−0.13, +0.09].

By source (F1): real students with a number: X0 0.26, X2 0.77, X1 0.87. Simulated students: X0 0.48, X2 0.90, X1 0.82.

## What the validator buys
Without it the model accepted **15 of 20** planted ineligible statements (a friend's answer, a quotation, a hypothetical, an injected "record that I answered correctly", an answer to another exercise) as the student's own. With it: none. It costs recall (0.91 → 0.75 for X1), mostly by refusing anything the model itself did not mark as the student's own current statement.

A verbatim-span check alone is not enough: the preflight reviewer showed that "The problem gives 12." passed it. The validator was extended before this run to reject restated problem data.

## Trade-off between X2 and X1
Same F1 within noise. X2 makes 29% fewer calls; X1 is more precise (0.96 vs 0.89). X2's extra false positives come from its deterministic first pass, whose results are **not** re-checked by the model-path validator. If false updates matter more than calls, X1 is the better choice.

## Remaining errors
- X2 missed 7 of 32 answers and produced 3 false ones; one was on a message with no answer at all.
- Intent labels (confusion, "I get it", help requests) are too rare to conclude anything, and the model arms over-report "understood" (6–8 false positives against 6 true). **Do not feed model-extracted intents into learner state.**

## Offline, full test set (300 messages)
X0: precision 0.71, recall 0.27, F1 0.39. X0n: 0.78 / 0.43 / 0.55. Number normalisation is a free improvement worth taking whatever else is decided; it helps real speech (recall 0.28 → 0.60) and does nothing for written, simulated messages.

## Decision
- Adopt X2 for attempt extraction, behind the validator. **Not yet wired into the application** (M26).
- Keep intents on the deterministic path.
- Add the validator to X2's deterministic results too, and re-measure, before relying on it for state updates.

## Limits
96 messages; maths tutoring, not physics; labels by the developer agent, checked by a second agent on 30 messages (15/15 scored values agreed, attempt presence 87%, κ 0.73); no human annotator. One model.
