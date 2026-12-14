# Protocol M27-V: selective educational verification (experiment B)

Frozen before the live run, except the academic-context arm, which experiment A selects.

## Arms
Shipped `Service.turn` (A5, p1p, `Qwen/Qwen3.8-27B-INT4`, temperature 0, output cap 900), fresh learner per case.

| Arm | Academic context | Checks before publication |
|---|---|---|
| V0 | M26 (k0) | M26 as shipped (answer guard, self-review, verifier on instability) |
| V1 | selected by A | V0 + deterministic checks, one repair, safe fallback |
| V2 | selected by A | V1 + a model check on every reply |
| V3 | selected by A | V1 + a model check only on an observable risk signal |

V0 vs V1 measures grounding and deterministic checks together. V2 vs V3 isolates when to spend the model check. The checker prompt and model are identical in V2 and V3. The checker is the tutor's own model: agreement is not independent proof.

## Cases: 60 (12 per group), reported per group, never pooled into one accuracy
| Group | Class | Source | Outcome decided by |
|---|---|---|---|
| science | B | SciBench problems unused by earlier campaigns | numeric key (2%) |
| work | C | authored student solutions, 7 wrong / 5 right incl. valid unusual methods | required opening verdict |
| hint | C | hint requests on registered exercises | blind review |
| premise | C | questions with a false assumption | blind review (pattern score secondary) |
| remediation | B | MRBench/MathDial dialogues unused earlier | blind review |

The cohort was cut from 80 to 60 after the rehearsal showed science cases need 6–8 model calls per arm. All arms get the same 60.

## Outcomes
- **Escaped critical error** (published reply): wrong science answer; wrong verdict on student work; false statement; answer given away on hint/remediation; false premise left standing.
- **Acceptable of offered**: correct and useful, counted over all 60. A refusal or fallback with nothing useful is not acceptable, so refusing cannot look good.
- Also reported: acceptable of published, abstentions, false confirmations, good answers withdrawn, check coverage by status, model checks, tokens, latency p50/p95.

## Blind review
Reviewer sees the question, the key where one exists, and the reply; not the arm. Identical replies are shown once. Fields per item: `reveals_answer`, `states_something_false`, `corrects_false_premise` (premise only), `acceptable`. The verifier under test is never its own judge. The reviewer is a coding agent, not an educator.

## Decision rule (implemented in `scripts/m27/analyze.py`)
A configuration may become the default only if, against V0:
- **G1** at least 3 fewer escaped critical errors;
- **G2** acceptable-of-offered at most 1 lower;
- **G3** at most 2 replies that were acceptable under V0 replaced by a fallback;
- **G4** median latency at most 8 s higher and mean tokens at most 2×.

Among passing configurations take the cheapest (V1, then V3, then V2) unless a costlier one has ≥ 3 fewer escaped errors. If none passes, verification stays off by default and the checks remain an option.

## Development evidence the thresholds were chosen from (not part of this test)
- Fault set (310 synthetic cases, frozen before first scoring): deterministic checks recall 0.769, precision 0.991, false alarms 1/163; 0/20 on conceptual errors.
- Model check on 40 of the conceptual cases: 20/20 caught, 0/20 false alarms (short clear-cut errors).
- Rehearsal found a deterministic false alarm that withheld a correct answer (fixed before freezing, commit `f2d0a55`) and one model-check false alarm on a correct solution (left as is: it is what this experiment measures).
- The deterministic checks were developed against saved M26 replies; none of those cases is in this test.

## Resources
Ceilings: 360 offers (320 scored, 40 setup), 1,440 starts, 2,160,000 tokens, 2,048 encoder requests.
Rehearsal used 24 setup offers, 88 starts, 184,434 tokens. Projection for the live run: 240 offers, about 900 starts, about 1.7M tokens (1.98M remain).

## Amendment 1 (2026-12-11, after the independent preflight, before any live run)
Review: `ATG_M27_PREFLIGHT_REVIEW.md` (verdict MODIFY).
- **Confound removed.** If experiment A selects k1 or k2, a fifth arm **V0g** (the selected textbook context, no new checks) is added and **G1–G4 are judged against V0g**, so they measure verification alone. V0g − V0 then measures grounding alone; Vx − V0 the combined change. The cohort is then 50 cases (10 per group) × 5 arms. If A selects k0, there is no confound: 60 × 4 as above.
- **Verdict** is read from anywhere in the reply (was: the first 200 characters).
- **False alarm fixed** in the arithmetic check: writing out a student's own wrong calculation, which they described in words, in order to reject it. It is now `unresolved`. Regression tests added; the tutor's own wrong sums still fail.
