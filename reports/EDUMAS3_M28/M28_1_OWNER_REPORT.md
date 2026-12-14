# M28.1 owner report — chat messages and wrong answers (p6 is now the default)

Written for: the project owner.

## What was wrong
After M28 two weaknesses were left: a message that asks nothing ("thanks!", "ok cool") was answered with a lecture, and a wrong answer was not clearly called wrong (and several ways of stating an answer, or asking "is 9 N right?", were not read at all).

## What I changed (setting `EDUMAS_PEDAGOGY`, default now **p6**; `p3` = the sealed M28 behaviour, `m26` = older)
- A message that asks and offers nothing is answered with one or two warm sentences and an open invitation (no lecture, no new problem).
- A wrong answer, whether stated or asked about ("is 9 N right?"), is told plainly it is not right, without the correct value, and the learner is asked for their steps. A checked value is never counted as evidence.
- Many more ways of stating or asking about an answer are read ("looks like…", "I jotted down…", "I'm landing on…", "Wait, is… right?").
- A message that asks for what happens next (a request to move on, to get something different, or a statement of not knowing where to start) is never mistaken for chat.

## How it was tested (three rounds, each on new wording written by ATG who had not seen the code; blind review; synthetic learners)
| Round | System | Chat acceptable (of 24) | Wrong answer said plainly "not right" (of 24) | Regression slice (of 32) | Result |
|---|---|---|---|---|---|
| 1 (K) | p4 | 1 → 19 | 0 → 13 (bar was 18) | 28 → 27 | failed the wrong-answer gate; not adopted |
| 2 (L) | p5 | 0 → 22 | 2 → 22 | 27 → **24** (bar was ≥ 25) | failed the regression gate (the chat rule took 4 requests for chatter); not adopted |
| 3 (M) | **p6** | 0 → **20** | 1 → **20** | 27 → **27** | **all seven gates passed; adopted** |

Round 3 also: answers given away when help was wanted 6 → 3 (of 40); no false statements; tokens 133,158 → 112,782. Each failed round was reported as failed; the defects it exposed were fixed before the next round, on a new message file.

## Limits (do not overstate)
- Synthetic learners, a coding-agent reviewer, one local model: this shows the tutor's replies on these cases, not that real students learn more.
- In round 3, 4 of 24 chat messages and 4 of 24 wrong-answer messages are still not handled as intended; one help message was still taken for chat; one reply failed because the model's output was cut off at the 450-token test cap (two were truncated). The previously-seen style weakness (following the learner's stated style) was not worked on.
- Between rounds I read the previous round's messages to find the defect, so each round used a new file; the final file (round 3) was not read before the run. The test exercises are partly reused across rounds (only 5 were never used), always with new student wording and a new wrong value.
- The 450-token output cap used in the tests is a test setting; the product's own limits are unchanged.

## Resources used (owner-approved ceilings of 200 offers / 400 starts / 600,000 tokens per round)
Round 1: 172 / 354 / 404,290. Round 2: 172 / 336 / 377,527. Round 3: 172 / 333 / 380,320. All within the ceilings.

## Decisions for you
Licence and publication (nothing pushed or published; never push this repository); educator review of the course content; a real-student study before any learning claim; real authentication before any multi-user use.
