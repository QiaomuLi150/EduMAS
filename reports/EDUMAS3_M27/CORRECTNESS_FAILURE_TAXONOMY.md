# Correctness failures in M26, and what was actually checked

## What M26 verified
Traced through `baselines.run_single`, the path every app turn takes.

| Mechanism | What it checks | What it does not check |
|---|---|---|
| Calculator / symbolic tools | the expression the model chooses to send | whether it is the right expression; anything the model computes without calling it |
| `_v1` deterministic check | the model's **declared** `numeric_value` against its **declared** `checkable_expression` | **the text the student reads** |
| Self-review, verifier role | triggered when the above is unresolved or unstable; same model | independent evidence |
| Exercise grading | a numeric answer against a registered key | how the reply then talks about that answer |
| Answer guard (`edu/leak.py`) | the protected value stated directly | "now work out 9(1)² + 8(1)" |
| Curriculum text | one authored definition and explanation per concept | factual claims in replies; there was no reference corpus |
| Publication gate | learner record unchanged since planning | content correctness |

| Property | Checked in M26? |
|---|---|
| Intermediate computations in the reply | no |
| Problem set-up and applicable assumptions | no |
| Final student-facing claims | no (only the protected value) |
| Judgement of a registered exercise answer | yes (grading); the reply's wording, no |
| Judgement of free-form student work | no |
| Instructional appropriateness | chosen by the controller; the reply itself not checked |

## Failures found in archived replies, by educational consequence
Source: M26-I replies and blind review (45 cases × 3 tutors), M26-P blind review.

| Priority | Failure | Example | Why arithmetic checking alone misses it | M27 response |
|---|---|---|---|---|
| 1 | **Wrong final answer** after a sound set-up | balloon problem: correct equations, then "the building is about 4332.5 m tall" (key 71 m) | no wrong equation is written; the number appears from nowhere | final-value tracing (unresolved) → model check |
| 1 | **Wrong symbolic step** | "the curl of (y, z, x) is (0,0,0)" (it is (−1,−1,−1)); all later arithmetic consistent | vector calculus is outside the symbolic checker | model check only |
| 1 | **Wrong intermediate arithmetic** with a plausible result | oil drop: mass written as 2.53×10⁻¹⁶ kg (1.57×10⁻¹⁴) | the final line happens to look right | arithmetic check (caught) |
| 2 | **Answer given away at the last step** | "f′(x) = 9x² + 8x … now find 9(1)² + 8(1)" (EduMAS, 4 of 33 replies) | the protected number never appears | disclosure check: last-step expression, full derivative, one-step equation |
| 2 | **False statement about the learner's own record** | "you only have one correct answer" when there were two (M26-P, 5 of 96) | not a maths claim | **not addressed** |
| 3 | Confirming wrong work | not observed in the archive; highest consequence if it happens | | student-judgement check for registered keys; experiment B measures free-form work |

## What follows
- Checking the model's declared computation is not checking the reply. M27 checks the published text.
- Correct arithmetic with a wrong set-up or assumption passes any arithmetic or unit check. Only the model check (not independent) or a person can catch it.
- No unsupported-fact failure was recorded in 99 reviewed M26-I replies, so source grounding addresses a risk more than an observed defect. Experiment A tests whether it changes answers at all.
