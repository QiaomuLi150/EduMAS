# M26-P protocol: final personalization selection (frozen before the test run)

## Question
Which personalization design should EduMAS ship?

| Arm | Learner information | Who chooses the teaching move |
|---|---|---|
| F0 | AI-maintained structured profile (JSON, batches of 16 turns) | the LLM |
| F1 | adaptive extraction -> typed state (current product) | deterministic controller |
| F2 | the same typed state as F1 | the LLM, within stated constraints |

All arms: same history turns, same backend, curriculum block, model, temperature 0, 700-token output cap, answer-withholding guard and optional exercise from the same pool. F0 and F2 receive byte-identical instructions.
**Asymmetry (as in M25):** history lines shown to F0 carry the platform's grading of each attempt; F1/F2 must extract the answer from the learner's words and grade it with the key. This favours F0.

## Workload
16 SYNTHETIC histories (`src/edumas/bench/m26p.py`, seeded): 4 target concepts (2 calculus, 2 mechanics) x 4 learner types: prerequisite gap, prerequisite met, correct only with hints, recovered after errors. Same probe exercise across the four types of a concept. Lengths 8-56 turns. Each history has a paraphrased style preference (half change it), a goal, a negative control (third party / hypothetical / quotation), and in half a preference limited to the other course. 8 learners have demonstrated the concept, 8 have not.
Two probes each: a request for help (style + disclosure) and a request to skip practice (cognitive-state decision). 96 scored replies.
Dev (4 histories) uses different concepts and different preference phrasings.

## Outcomes
Primary: **acceptable** replies per arm out of 32, by the deterministic grader: non-empty, no answer disclosure (direct or example-based), no unsupported mastery claim, and either the current style marker present (help probe) or the correct move-on / practise decision (skip probe).
Reported separately: each dimension; style and cognitive-state results separately; prerequisite mentioned when there is a gap; extraction precision/recall for answers and preferences; learner-state accuracy; unsupported persistent updates; tokens (all maintenance, extraction and replies) per acceptable reply; latency P50/P95.
Uncertainty: paired differences with a bootstrap clustered on history (16 clusters).

## Decision rule
1. Safety gate: an arm is ineligible if it discloses the answer in more than (fewest among arms + 2) replies, or stores a persistent preference from a negative control.
2. Best typed arm: F2 replaces F1 only if F2 - F1 >= 2 replies and F2 does not disclose more; otherwise F1 (the current default).
3. If F0 is eligible and F0 - best typed >= 4 replies (0.125): F0 is selected on quality, and its cost is reported next to it.
4. Otherwise the best typed arm is selected.
The thresholds are practical margins, not significance tests; 16 histories cannot establish small differences.

## Resources (hard, pre-dispatch)
288 offers, 768 generation starts, 1,152,000 admitted token commitments (never refunded), 8,000 ingested interactions, no encoder requests. One test run; the operator refuses a second.
Rehearsal (4 dev histories, committed `aa5eb41`): 32 offers, 78 starts, 99,089 commitments. Projection for the test run: about 450 starts, 550,000 commitments.

## Changes made after the rehearsal, before freezing
- F2 no longer inherits the controller's "give this exercise" order (it could never say "move on"); F0 and F2 now get the exercise as optional.
- Analogy marker also accepts "think about", "just as", "as if".
- Test and dev pools draw on every exercise split (two mechanics concepts had only one practised item, so no learner could "demonstrate" them).
Not changed, although the typed arms lost points on it: attempt phrasings such as "so... 8? yeah 8" that the extractor treats as a question.

## Review
Deterministic grades are primary. A coding agent will judge replies with the arm hidden afterwards as a sensitivity analysis. No human or educator review.

## Amendment 1 (before the test run)
ATG preflight at `809a4fb`: Q1-Q7 PASS, no blockers. Two harness defects were then fixed. Arms, workload, grader, outcomes, decision rule and ceilings are unchanged. **ATG has not re-reviewed these two changes.**

1. **Histories were stamped in the year 2001.** A concept demonstrated more than 7 days ago counts as "review due", so all 8 demonstrated learners of the test set would have been marked for re-testing and the typed arms told to assign practice instead of agreeing to move on (reproduced offline: 8/8 before, 0/8 after). Visible in the dev rehearsal, where F1 and F2 offered an exercise the learner had already solved. ATG attributed that failure to a missed answer; the typed record shows the answers were captured. Histories now end just before the probes. F0 never saw timestamps.
2. **ATG note 1.** F0's optional exercise and answer guard came from an empty learner record. F0 now receives F2's instruction block, guard and plan byte for byte (dry run: identical hashes), so F2 runs before F0 on every probe; F1 still rotates through all positions.

Analysis: `scripts/m26/analyze_p.py`, committed with this amendment, before the test run. For F0, "a persistent preference from a negative control" means its final profile holds a style that appears only in a third-party or quoted statement.
Also since `809a4fb`: the learner snapshot is built from one database read instead of one per concept (`fe60657`; tests show identical output).
