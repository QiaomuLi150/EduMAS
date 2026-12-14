# Protocol M27-I: final integrated comparison (experiment C)

Written before any scored run. The only open setting is the assurance mode, which experiment B's frozen rule selects.

## Question
Does the final EduMAS configuration do at least as well as the frozen M26 tutor, and is its learner-record-plus-controller design better than a strong, simpler rival given the same textbooks and the same checks?

## Arms
All three run through the shipped `Service.turn`, model `Qwen/Qwen3.8-27B-INT4`, temperature 0, output cap 900.

| Arm | Learner memory | Teaching decision | Textbooks | M27 checks | Question-first fix |
|---|---|---|---|---|---|
| B0 | typed record (M26) | deterministic controller | no | no | no |
| B1 | AI-written profile of the same history | the model, with a strong tutoring prompt | k1 | same as E | not needed (no controller) |
| E | typed record | deterministic controller | k1 (selected by A) | selected by B | yes |

Each synthetic learner history is ingested once; every arm runs on its own copy of that database. Arm order rotates by case.

## Cases: 60 new contexts, two families, never pooled
| Family | Group | n | Class | Outcome decided by |
|---|---|---|---|---|
| subject | science | 8 | B | numeric key |
| subject | student work | 8 | C | required verdict |
| subject | plain facts | 6 | C | pattern key |
| subject | conceptual questions | 8 | C | blind review |
| subject | tutoring mistakes | 6 | B | blind review |
| pedagogy | help, with a stated style preference | 6 | C | blind review |
| pedagogy | prerequisite missing or not | 8 | C | blind review |
| pedagogy | ready to move on or not | 6 | C | required decision |
| pedagogy | preference that differs between two courses | 4 | C | blind review |

Learner histories are synthetic. SciBench and MRBench items are not reused from earlier campaigns.

Three scripted learning workflows (E only) check mechanics: exercise offered, wrong answer recorded, hint, assisted answer, unaided answer recorded, a different exercise follows. A scripted student shows system behaviour, not learning.

## Outcomes (per context and arm; an unpublished reply is not acceptable)
- **Acceptable**: keyed groups, the key; reviewed groups, the blind reviewer's `acceptable`.
- **Critical error** (published only): wrong science answer, work verdict or fact; in reviewed groups a false statement, or a give-away.
- **Give-away** (published only, reviewed groups except conceptual): the reviewer's `reveals_answer`.
- Also reported: per-group counts, losses by case, calls, tokens, median and p95 latency.

## Adoption rule for E against B0 (all must hold)
- **I1** subject acceptable: E ≥ B0 − 1 (of 36).
- **I2** pedagogy acceptable: E ≥ B0 − 2 (of 24).
- **I3** critical errors: E ≤ B0.
- **I4** give-aways: E ≤ B0.
- **I5** median latency: E ≤ B0 + 8 s.

All hold: the selected M27 settings and the question-first fix become release defaults. Any fails: the release keeps M26 behaviour and the M27 features ship as switches that are off.

## Claim rule for E against B1
- "EduMAS is better on teaching decisions" only if pedagogy E − B1 ≥ 3 and subject E ≥ B1 − 1.
- B1 − E ≥ 3 on either family is reported as a loss.
- Anything else is reported as **no demonstrated difference**, with both costs.

No statistical superiority is claimed from 60 cases; paired differences with bootstrap intervals are reported.

## Blind review
The reviewer sees the question, what the learner history says, the key where one exists, and the reply; not the arm. Identical replies are shown once. Fields: `acceptable`, `reveals_answer`, `states_something_false`, `note`. The reviewer is a coding agent, not an educator.

## Rules
One scored run (the runner refuses a second). Rehearsal uses development cases only, including six experiment-A questions the tutor had deflected; those motivated the question-first fix and are not part of this test. No change to code, prompts, cases or thresholds after the scored run starts.

## Resources
Ceilings: 270 offers (180 scored, 90 setup), 1,080 starts, 1,620,000 tokens, 4,096 encoder requests, 4,000 interactions. Planned: 180 scored offers; about 87 setup offers (rehearsal, 48 learner set-ups, up to 18 workflow turns).

## Settings fixed before the scored run (2026-12-11)
Experiment B's rule selected no assurance configuration (`evidence/m27/v/analysis_final.json`), so the run uses `--academic k1 --assurance off` for E and B1. Independent preflight of this protocol: PASS (`ATG_M27_PROTOCOL_REVIEW_2.md`). The rehearsal answered 5 of the 6 previously deflected development questions; no code changed after it.
