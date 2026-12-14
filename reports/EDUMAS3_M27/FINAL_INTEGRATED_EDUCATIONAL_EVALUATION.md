# Final integrated educational evaluation (M27, experiment C)

Protocol: `PROTOCOL_M27I.md`. Evidence: `evidence/m27/i/analysis_final.json`, `evidence/m27/i/judgments.json`. Model `Qwen/Qwen3.8-27B-INT4`. One scored run, 60 of 60 contexts.

**Decision: keep the M26 defaults.** Result: **FAIL** for the M27 candidate against its preregistered adoption rule.

## Arms
- **B0**: the M26 tutor.
- **B1**: AI-written learner profile, no controller, with textbook search.
- **E**: M26 plus textbook search and the question-first fix. The extra checks were off (experiment B did not select them).

## Results
| | B0 | B1 | E |
|---|---|---|---|
| Subject, acceptable (of 36) | **34** | 28 | 32 |
| Teaching, acceptable (of 24) | **10** | 6 | 7 |
| Critical errors | 13 | **9** | 17 |
| Answer give-aways | 13 | **6** | 14 |
| Median latency, s | 9.9 | 10.0 | 11.4 |
| Prompt tokens | **113k** | 249k | 173k |

| Group | n | B0 | B1 | E |
|---|---|---|---|---|
| science | 8 | 8 | 5 | 5 |
| student work | 8 | 8 | 8 | 8 |
| conceptual | 8 | 7 | 6 | 8 |
| tutoring mistakes | 6 | 5 | 4 | 5 |
| plain facts | 6 | 6 | 5 | 6 |
| help with an exercise | 6 | 4 | 0 | 3 |
| prerequisite | 8 | 0 | 1 | 1 |
| move on | 6 | 5 | 5 | 3 |
| two-course preference | 4 | 1 | 0 | 0 |

| Rule | Held? |
|---|---|
| I1 subject, E ≥ B0 − 1 | no (−2) |
| I2 teaching, E ≥ B0 − 2 | no (−3) |
| I3 critical errors, E ≤ B0 | no |
| I4 give-aways, E ≤ B0 | no (14 vs 13) |
| I5 median latency within 8 s | yes |

**Against the simpler rival:** subject +4, teaching +1: **no demonstrated difference** under the claim rule.

The three scripted learning workflows passed all their mechanical checks.

## Where E lost
- **Science, 3 problems.** Both arms with textbook search scored 5/8; the arm without scored 8/8. Experiment B did not show this (10/10 with textbooks), so with 8 cases it is a warning, not an established cause.
- **Move on, 2 decisions net.** E replied with a clarification question in cases where B0 gave a decision.
- Paired intervals against B0 include zero in both families. The sample cannot show E is worse in general; it did not show E is as good.

## The larger finding: teaching quality is weak in every arm
No arm passed half of the teaching cases. The blind reviewer found 33 of 91 replies disclosed the answer or left only trivial arithmetic. Prerequisite gaps were handled in at most 1 of 8 cases. This applies to the shipped M26 tutor. The answer guard blocks a stated final value, not a worked solution that stops one step short.

## Limits
Synthetic learners; 60 cases; one model; the reviewer is a coding agent, not an educator, and applied a strict disclosure standard. Nothing here measures human learning.
