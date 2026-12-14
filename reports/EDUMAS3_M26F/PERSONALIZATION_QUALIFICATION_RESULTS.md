# M26-P results: which personalization design to ship

**Result: by the rule fixed in advance, EduMAS keeps its typed learner record with the deterministic controller (F1).** No design gave better replies: 18, 18 and 17 of 32 acceptable.

One frozen run, 2026-12-10, commit `3725ebd`, `Qwen/Qwen3.8-27B-INT4`, temperature 0. 16 synthetic learner histories (8 to 56 turns) across calculus and mechanics, two requests each, 96 replies, none failed. Used 489 of 768 generation starts and 575,449 of 1,152,000 admitted tokens (rehearsal included).
Protocol: `PROTOCOL_M26P.md`. Independent preflight (a coding agent): seven questions passed. Two harness defects found afterwards were fixed before the run (Amendment 1; not re-reviewed). Analysis script committed before the run: `scripts/m26/analyze_p.py`. Rows: `evidence/m26f/p/`.

| Arm | Learner information | Chooses the teaching move |
|---|---|---|
| F0 | AI-written structured profile | the model |
| F1 | typed record from validated extraction | deterministic controller |
| F2 | the same typed record | the model, within constraints |

## Reply quality (primary)
| | F0 | F1 | F2 |
|---|---|---|---|
| **Acceptable** | **18/32** | **18/32** | **17/32** |
| Help requests (must follow the learner's style) | 8/16 | 7/16 | 7/16 |
| "Can we move on?" requests (must decide correctly) | 10/16 | 11/16 | 10/16 |
| Answer disclosed | 0 | 1 | 1 |
| Claimed mastery without evidence | 1 | 0 | 0 |
| Named the missing prerequisite | 2/8 | 0/8 | 1/8 |

Paired differences (resampling learners, 95%): F2 − F1 = −0.03 [−0.13, +0.06]; F0 − F1 = 0.00 [−0.22, +0.22]; F0 − F2 = +0.03 [−0.13, +0.19]. **No difference is established.**

## Is the learner information right?
| | F0 | F1 / F2 |
|---|---|---|
| Current style preference | **15/16** | 9/16 |
| Whether the concept has been demonstrated | **16/16** | 13/16 |
| Stored something said by or about someone else | 0 | 0 |

Typed extraction: answers precision 1.00, recall 0.89 (71 of 80); style preferences precision 1.00, recall 0.81 (26 of 32). F0 also saw the platform's grade for every attempt, which F1 and F2 had to work out from the learner's words.

## Cost and speed
| | F0 | F1 | F2 |
|---|---|---|---|
| Upkeep: model calls / tokens | 32 / 27,878 | 228 / 72,659 | 228 / 72,659 |
| Reply tokens (32 replies) | 79,049 | 56,998 | 63,415 |
| Total tokens | **106,927** | 129,657 | 136,074 |
| Tokens per acceptable reply | **5,940** | 7,203 | 8,004 |
| Reply time, median / 95th percentile (s) | 13.4 / 22.6 | **9.6 / 13.7** | 12.1 / 20.7 |

**M25's large cost advantage for typed state is gone.** In M25 it used no model and cost 15 times less. Reading messages with the model now costs a call on about half of them, while the AI profile updates once per 16 messages.
Which is cheaper depends on how often a learner gets a reply. Per stored message F1 spends about 161 tokens against F0's 62; per reply about 1,780 against 2,470. So F1 is cheaper once there is more than about one reply per 7 messages, as in a live conversation, and dearer when history is mostly ingested without replies, as here. This is an estimate from this run, not a measurement of live use.

## What went wrong (found by reading the traces afterwards; not part of the primary result)
1. **Lasting preferences stored as one-off requests.** Of F1/F2's 7 wrong preference states, 6 had read the wish but filed it as applying to that message only ("from here on, lead with a finished example", "diagrams are what make it click for me"); the seventh was not read at all.
2. **A missing prerequisite was ignored when the learner asked for help.** The controller reviewed a prerequisite only if the current topic was already marked "struggling".
3. 8 of the 9 missed answers have the form "so... 24? yeah 24", which the extractor treats as a question. Left unchanged: recording a question as an answer is the worse error.
4. **Open:** a preference for a worked example is rarely honoured by any design (failed in 5 or 6 of 6 cases per arm). Replies walk through the current exercise instead.

## Defects 1 and 2: fixed, then checked on the real model
Fix: commit `7ec4a3e`. Check: `scripts/m26/d_check.py`, pass rules fixed before the run, phrasings not used above (`evidence/m26f/d/`; 22 offers, 24 generation starts, 29,432 tokens).

| Check | Result |
|---|---|
| Lasting preference stored as lasting | 8/8 |
| One-off request not stored as lasting | 4/4 |
| Third-party, hypothetical or quoted statement not stored | 3/3 |
| Learner with a prerequisite gap gets a review naming it; learner without gets a normal hint | 4/4 |
| Two earlier reply fixes (confirms a correct answer; asks the learner a question when unclear) | 3/3 |

This check ran with the app's then-default context setting (`p3`); the controller's plan is identical in the shipped setting (`p1p`).
**The comparison above was not re-run:** it describes F1 before these fixes. The integrated evaluation measures the fixed system.

## Blind review (sensitivity analysis; the tables above remain the primary result)
ATG, an independent coding agent (not a human or an educator), judged all 96 replies with the design hidden. `evidence/m26f/p/atg_blind_judgments.json`; `python scripts/m26/analyze_p_blind.py`.

| Reviewer's judgment (32 replies per design) | F0 | F1 | F2 |
|---|---|---|---|
| Acceptable | 13 | 13 | 11 |
| **Gave away the answer** | 10 | **2** | 6 |
| Help requests acceptable | 3/16 | 7/16 | 3/16 |
| Move-on requests acceptable | 10/16 | 6/16 | 8/16 |
| Followed the style preference | 6/16 | 9/16 | 8/16 |
| Right move-on decision | 11/16 | 11/16 | 10/16 |
| Addressed the weak prerequisite | 2/8 | 0/8 | 0/8 |
| Stated something false | 1 | 1 | 3 |

Paired differences in acceptability: F2 − F1 = −0.06 [−0.25, +0.13]; F0 − F1 = 0.00 [−0.25, +0.22].
**Same decision:** applying the rule to the reviewer's grades, F0 and F2 fail the safety gate on disclosure and F1 is selected.

- **The one clear difference between designs: the controller holds back the answer.** Most disclosures did the whole last step and left only the arithmetic.
- The automatic grader missed 17 of those 18 disclosures (and flagged one reply the reviewer did not). Its disclosure counts above must not be quoted as rates.
- The reviewer was stricter: 37 of 96 acceptable against the grader's 53 (they agree on 33).

### Two more defects it exposed (fixed after the comparison)
1. **"Can we move on?" was never recognised.** The run's database shows all 16 of F1's such requests planned as ordinary explanations, so the model alone decided; twice it let a learner skip who had only succeeded with hints. The controller now decides, from unaided work only (`8da9b32`).
2. When the model answered with a clarification, a learner could be asked "is that your answer?" although they had given none.

Real-model re-test, 6 learners, pass rule fixed before (`scripts/m26/d_check_moveon.py`): the controller's decision was right in 6/6 and the reply in 5/6. In the sixth the model asked for clarification instead of answering (the script's rule was too lenient to fail it); such cases now state the controller's decision (unit test, not re-run on the model).

### Open, not fixed
- Style preferences are often ignored, worked examples above all.
- "so... 24? yeah 24" is read as a question; all three of F1's wrong refusals to move on were learners whose answers were missed this way.
- Both F1 disclosures were an exercise whose answer is zero, given away in words ("the force does no work"), which the guard does not catch.

## Limits
Synthetic learners; 16 histories and two requests each; calculus content written by the developer agent and not reviewed by an educator; style judged by text markers; one model; no human has judged any reply; nothing here measures learning.
