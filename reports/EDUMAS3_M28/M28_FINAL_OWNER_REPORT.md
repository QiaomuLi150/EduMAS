# M28 final owner report

> **Update, 2026-12-12 (M28.1):** the default is now **p6**, not p3. The chat-message and wrong-answer weaknesses listed under "What is still wrong" were fixed and confirmed on new wording; see `M28_1_OWNER_REPORT.md`. This report describes the sealed M28 candidate (tag `candidate-edumas3-m28`), whose default was p3. The style-following weakness is still open.

Written for: the project owner.

## What I found
The tutor's teaching failures were not caused by a weak model, missing textbooks or a poor graph. A help request was recognised only if it used one of a few words, so most learners who asked for help in their own words received a near-complete solution. The deterministic controller's rules were right (16 of 16 with the correct input).

## What I changed
Help and move-on requests are now read from the situation. Plain questions are answered first. Unseen exercises come before a repeat. On a registered exercise the model words one selected hint under a contract, and the course author's hint text is used if its wording sets up the computation. One setting, `EDUMAS_PEDAGOGY`, controls this: **p3 is now the default**; `m26` restores the old behaviour.

## Result
| 100 fresh contexts, scored blind by a coding agent, synthetic learners | Old default | New default | Strong prompted tutor |
|---|---|---|---|
| Acceptable teaching replies (of 66) | 40 | **55** | 46 |
| Answer given away when help was wanted (of 48) | 17 | **4** | 6 |
| Help requests sent to a hint or review (of 30, wording by an independent reviewer who had not seen the code) | 7 | **26** | 0 |

All eight preregistered gates passed. Against the prompted tutor the gain is +9 with the interval touching zero: I do not claim it is better.

## What is still wrong
- Chat messages ("ok", "back now"): 0 of 10 acceptable. Cause: the controller has no "nothing was asked" branch, so it explains and offers an exercise (10 of 10).
- Wrong answers: 3 of 8, below the prompted tutors (6 of 8). Cause: the plan for an unexplained error says "ask about their reasoning" and never says the answer is not right. In the browser run the tutor answered 192 with "walk me through the steps".
- Following the learner's stated style: 25 of 50, below the old default (35 of 50). Cause not established.
- Both causes have small fixes, **not applied**: the final test cannot be reused to check them, so each needs a short fresh test.
- No claim that real students learn more. No authentication; do not expose the server.

## Evidence and reliability
- Real-model calculus browser run: 22 of 22 checks.
- Full test suite: see `FINAL_RELIABILITY_QUALIFICATION.md`.
- One unreliable test (a 0.3 s timing assumption that fails on this heavily loaded host) was made robust; two obsolete tests remain deselected as before.

## Resources used
Selection 182 offers / 369 starts / 557k tokens; final 452 offers / 930 starts / 1.79M tokens; browser 8 offers / 13 starts / 24k tokens. All within the approved ceilings; the diagnostic campaign was not needed.

## Decisions for you
1. Licence and publication (nothing was pushed or published; never push this repository).
2. Whether to fix chat and wrong-answer replies next, or have a teacher review the course content first.
3. A study with real students before any learning claim.

## Where things are
`FINAL_SYSTEM_DESIGN.md`, `FINAL_ENGINEERING_DECISION_REGISTER.md`, `PRODUCTION_CAPACITY_AND_SCALABILITY.md`, `FINAL_EDUCATIONAL_EVALUATION.md`, `FINAL_APPLICATION_QUALIFICATION.md`, `FINAL_RELIABILITY_QUALIFICATION.md`, `DATASET_AND_BASELINE_REGISTRY.md`, `CLAIM_EVIDENCE_MATRIX.md`, three articles in `articles/`, `FINAL_RELEASE_HANDOFF.md`.
