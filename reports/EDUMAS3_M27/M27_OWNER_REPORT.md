# M27 owner report

## Bottom line
**The tutor to release is the M26 tutor.** M27 built textbook search, reply checking and a bug fix, tested each against rules fixed in advance, and none earned a place in the defaults.

The tutor is usually **right** (34 of 36 subject cases) and often **teaches poorly** (10 of 24 teaching cases): asked for help, it tends to leave the student only the last easy step. That is the most useful thing M27 learned.

It is a research prototype for one machine. It is not ready for real students.

## Results
| Area | Status | In one line |
|---|---|---|
| Textbook search | PARTIAL | shows sources; answers not more correct (54 vs 54 of 60) |
| Search using the concept graph | FAIL | 53 of 60 |
| Checking replies before sending | FAIL | removed 1 error of 2; the rule required 3 |
| Final comparison, new vs M26 | FAIL | new version failed 4 of 5 rules |
| EduMAS vs a simpler tutor | no demonstrated difference | subject +4, teaching +1 |
| Adding a third course | PARTIAL | runs; most content had to be written by hand; experimental |
| Browser with the real model | PASS (mechanics only) | 23 of 23 steps |
| Tests | PASS | 1,920 passed, 12 skipped, with PostgreSQL |
| Speed and scale | PARTIAL | model is the bottleneck (about 10 s a reply); no concurrent real-model test |
| Security | PARTIAL | fine on one machine; must not be exposed |
| Human learning | BLOCKED | no human study; nothing may be claimed |

## What changed in the product
- The app says who wrote the course content and that no educator reviewed it.
- Optional, off: textbook sources, per-reply check results, answering plain questions first.
- Nothing else about how the tutor behaves.

## Decisions for you
1. **Licence.** None is chosen; nothing can be published without one.
2. **Publishing.** Use the exported copy only. The repository history contains benchmark text and a virtual environment and must not be pushed.
3. **Next work, if any.** Teaching quality, especially not giving the answer away.

## Reading order
`FINAL_ARCHITECTURE_DECISION.md`, `FINAL_INTEGRATED_EDUCATIONAL_EVALUATION.md`, `CLAIM_EVIDENCE_MATRIX.md`, then `FINAL_RELEASE_HANDOFF.md`.

## Limits of all of it
One model; small samples; synthetic students; cases largely written by the developer; independent review by a coding agent, not a teacher.
