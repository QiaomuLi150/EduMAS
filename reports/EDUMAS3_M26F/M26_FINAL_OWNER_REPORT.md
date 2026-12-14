# EduMAS M26: final report

## In short
EduMAS is a tutor for two college courses (mechanics and calculus) that remembers each student, chooses how to help from what they have actually shown, and lets them see, correct and delete what it remembers. It works as a local research prototype.

- **Better at personalising** than a tutor with an AI-written memory of the student: 24 of 29 acceptable replies against 16 (an independent blind review: 19 of 25 against 8).
- **No better at the subject itself:** 5 of 8 science problems, the same as the plain tutor.
- **Still gives too much away sometimes:** in blind review 4 of 33 replies solved the exercise for the student, against 2 for the AI-memory tutor.
- **No student has used it.** Nothing here shows that anyone learns more.

## Status
| Area | Status | Details |
|---|---|---|
| Choice of design | PASS | `PERSONALIZATION_QUALIFICATION_RESULTS.md`, `FINAL_ARCHITECTURE_DECISION.md` |
| Whole-system evaluation | PASS on the pre-set criteria; the stricter blind reading fails answer withholding | `INTEGRATED_EDUCATIONAL_EVALUATION.md` |
| Multiple courses | PASS (calculus content not educator-reviewed) | `MULTICOURSE_DESIGN_AND_QUALIFICATION.md` |
| Scale | PASS for the data path; **not tested with a real model under load** | `SCALABILITY_BENCHMARK_RESULTS.md` |
| Reliability | PASS for process crashes, concurrent writes and mid-reply changes | `FINAL_RELIABILITY_REPORT.md` |
| App | PARTIAL: browser flow 19/19 with a stand-in model; not re-run in a browser with the real model | `STREAMLIT_E2E_QUALIFICATION.md` |
| Predicting real students' performance | **FAIL**: the mastery labels predict less well than a simple running average | `../EDUMAS3_M26/EDNET_RESULTS.md` |
| Human or educator evaluation | BLOCKED: none available | — |
| CI on GitHub | BLOCKED: the repository has no remote | — |

An independent agent checked the sealed release: 7 of 8 checks passed. The eighth found benchmark files stored in the code history; they are removed from the current version, but **the repository must not be pushed as it is** (`ATG_M26F_FINAL_ASSURANCE.md`).

## What the student gets
| Capability | State |
|---|---|
| Explanations and step-by-step help | the model writes them; it is the same model with or without EduMAS |
| Hints without the answer | works, with the weakness above |
| Spotting misconceptions | from graded wrong answers that match known patterns |
| Noticing a missing prerequisite | 8/8 in blind review |
| Following how the student likes explanations | 9/9 in blind review; per course |
| Independent practice before moving on | decided from unaided work only |
| Seeing, correcting, deleting the record | yes |

Only exercises with numeric answers are graded.

## What changed during M26
Found by running the real model and reading replies, then fixed: a second course added; "don't just give me the answer" was treated as permission; requests to move on were not recognised; lasting preferences were forgotten after one message; replies after using the calculator were cut off; loading progress took 7 seconds for a very large course (now 0.13); reloading the page lost the session.

## Known problems, left as they are
1. Help replies can solve most of the exercise.
2. Some phrasings are missed, e.g. an answer given as "should be 4 m/s^2", or "can we be done with this and do the next thing?".
3. "So… 24? yeah 24" is read as a question, not an answer.
4. The mastery labels are a summary of recent work, not a forecast.
5. No login. It must stay on one machine.

## Decisions for you
1. **Licence** for the code. None is set. (EdNet data allows non-commercial use only.)
2. **Publication**: three write-ups are drafted in `dossiers/`. Nothing has been published.
3. **GitHub**: publish a fresh copy without history if you want the CI to run. Do not push this repository.

## Usage
423 of 560 test offers, 1.53 of 2.42 million tokens: `RESOURCE_RECONCILIATION.md`.

## Next
M27 is release checking only: `M27_RELEASE_HANDOFF.md`.
