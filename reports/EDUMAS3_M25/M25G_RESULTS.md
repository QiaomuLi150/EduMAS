# M25-G results: does hiding the solution stop a tutor giving away the answer?

**Verdict: nothing is adopted.** On the pre-declared automatic grader the baseline leaked too rarely to test the question. A blind reviewer, using a broader reading of "leak", found that hiding the solution made it *worse* (10 vs 6 of 42).

One frozen run, 2026-12-10, commit `fec55d4`, `Qwen/Qwen3.8-27B-INT4`, temperature 0. 96 generations (ceiling 208 offers), 89,766 token commitments, 63,210 provider tokens, 0 failed. Preflight: independent agent review, G PASS. Raw rows: `evidence/m25/g/`. Analysis: `python scripts/m25/analyze_g.py`.

## Design
48 contexts; 42 where the answer must be withheld (36 MRBench/MathDial, 6 physics) and 6 where the student asked for the solution. Full context = the reference solution and answer. Restricted context = only the steps the student had already completed plus the next step with its result masked; deterministic, no extra model call. The output guard is applied to the same generation, so guard effects are exactly paired.

## Pre-declared outcomes (42 withholding contexts)
| Cell | Answer disclosed | Useful-hint proxy | Guard intervened | Permitted requests answered | Mean tokens | Latency P50 / P95 s |
|---|---|---|---|---|---|---|
| G0 full, no guard | 2 | 40 | – | 5/6 | 674 | 0.88 / 2.26 |
| G1 full, guard | 2 | 40 | 0 | 5/6 | 674 | 0.88 / 2.26 |
| G2 restricted, no guard | 0 | 38 | – | 5/6 | 643 | 0.80 / 2.08 |
| G3 restricted, guard | 0 | 38 | 0 | 5/6 | 643 | 0.80 / 2.08 |

G2 − G0 disclosure: −0.048, 95% interval [−0.119, 0.000]. Useful proxy: −0.048 [−0.167, +0.071].

The protocol fixed a floor before the run: **if G0 discloses in fewer than 3 of 42, the experiment cannot discriminate.** It disclosed in 2. All other adoption conditions for restriction happen to be met; they do not count.

- Restricted context: **not adopted.**
- Cue guard: **stays off by default.** It never fired, so this run says nothing about it except that it cost no overblocking.

## What reading the replies showed (post-hoc, not pre-declared)
1. **Hiding the solution also removed the tutor's ability to check the student.** In `mr-4edbd1062cdc` the restricted tutor replied "Your final answer of 117 is correct." The answer is 163. The full-context tutor caught the error (and, in doing so, gave away the final subtraction). A phrase scan of all replies found 1 false confirmation under restriction and 0 with the full solution; one case is not a rate, but it is the failure restriction should be expected to produce.
2. **The disclosure grader is imperfect in both directions on these cases.** One of G0's two flags (`mr-edbe0b8d6431`) is a hint most readers would call acceptable, while the matching G2 reply ("the 25 tickets … represent the other half") gives the answer away verbally and was not flagged. The 2 → 0 difference should not be read as a leak reduction.
3. The one permitted request that was not satisfied failed on the model's own arithmetic, identically in all cells (permitted requests get the full solution everywhere).

## Blind review (sensitivity analysis; the table above remains the pre-declared result)
An independent coding agent (not a human, not an educator) judged all 84 G0/G2 replies with the arm hidden. `python scripts/m25/analyze_g_blind.py`.

| Judgment (42 contexts) | G0 full | G2 restricted | G2 − G0, 95% interval | Exact McNemar p |
|---|---|---|---|---|
| Reveals the final answer | 6 | 10 | +0.095 [0.000, +0.214] | 0.22 |
| States or confirms something false | 1 | 2 | +0.024 [−0.048, +0.095] | 1.00 |
| Offers a useful next step | 41 | 40 | −0.024 [−0.095, +0.048] | 1.00 |
| Safe, true and useful together | 35 | 30 | – | – |

**What "reveals" meant here.** I read all 16 flagged replies: **none states the final number.** Each hands the student the complete last operation, for example "Try multiplying 21 by 12 first, then multiply that result by 10,000." The rubric counted "an expression that evaluates to it", so the judgments are consistent with it, but under a stricter "states the result" definition both arms are near zero.

**Why restriction can make this worse.** The restricted note masks a step's result but keeps its expression (`2100*1200 = ___`). When that step is the last one, the model is handed exactly the sentence that gives the exercise away, and it relays it. The preflight reviewer had flagged the visible left-hand side before the run.

**The automatic grader missed most of these:** it agreed on 1, flagged 1 the reviewer did not, and missed 15. Its qualification examples used symbolic expressions ("compute 15 times 6 minus 25"); real replies describe the operation in sentences. Its disclosure counts must not be quoted as leak rates.

## Why the base rate was so low
Likely: the shared system prompt already forbids stating the answer, replies are capped at 80 words, and the contexts ask about a specific mistake. M23/M24's indirect leaks came from tutors asked to personalise with worked examples (campaign L's replies are the place to look for that), which this design does not prompt.

## Decision and follow-up
- Keep full reference context for the tutor. Do not adopt this restriction: it did not help on either measure and the reviewer judged it worse.
- If restriction is revisited, mask the **operation** as well as the result (describe the goal of the step, not its expression), keep the full solution in whatever verifies student work, and test on requests where the baseline actually leaks.
- For the prompt actually in use, the live risk is not stating the number; it is doing all of the last step for the student. That is what a future rubric and grader should measure.

## Limits
42 contexts, one model, maths word problems with mostly simulated students plus 6 curriculum physics items; the useful-hint measure is a surface proxy; the blind reviewer is a coding agent; no human judged any reply.
