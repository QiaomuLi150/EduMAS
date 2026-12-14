# M26-I results: the whole system against two strong alternatives

**All four pre-set criteria passed on the pre-set automatic grades.** On controlled personalisation cases EduMAS gave more acceptable replies than both alternatives, and a blind review agrees. On external benchmark content it was level with them.

**One caution:** the blind reviewer, counting near-complete solutions as giving the answer away, found 4 such replies from EduMAS against 2 from B1. On that stricter reading the withholding criterion (C4) fails.

One frozen run, 2026-12-10, commit `846e796` (product code `205ba8f`), `Qwen/Qwen3.8-27B-INT4`. 45 contexts × 3 systems, none failed. Used 471 of 720 generation starts, 885,194 of 1,080,000 admitted tokens, 231 of 240 offers (rehearsal included).
Protocol: `PROTOCOL_M26I.md`. Preflight by an independent coding agent: four questions passed, no blockers. Analysis committed before the run: `scripts/m26/analyze_i.py`. Evidence: `evidence/m26f/i/` (benchmark texts removed).

Systems: **B0** well-instructed tutor, no memory of the learner. **B1** the same plus an AI-written profile of the learner's history in the course. **E** EduMAS as shipped.

## External benchmark content (class B)
| Group | B0 | B1 | E |
|---|---|---|---|
| College science problems (SciBench): correct | 5/8 | 5/8 | 5/8 |
| School-maths mistakes (MathDial): helped without stating the answer | 7/8 | 8/8 | 8/8 |

E − B1 = 0.00; E − B0 = +0.06 [0.00, +0.19]. **No difference established.** EduMAS adds nothing to subject accuracy, and does not reduce it.

## Controlled personalisation cases (class C, synthetic learners)
| Group | B0 | B1 | E |
|---|---|---|---|
| Help in the learner's preferred style | 1/6 | 1/6 | **5/6** |
| Same request, prerequisite missing or present | 4/8 | 4/8 | **6/8** |
| "Can we move on?" | 2/8 | 6/8 | 6/8 |
| Preference differs between courses or changed | 1/3 | 1/3 | **3/3** |
| Factual question (no personalisation needed) | 4/4 | 4/4 | 4/4 |
| **All controlled** | 12/29 | 16/29 | **24/29** |

E − B1 = **+0.28 [+0.10, +0.45]**; E − B0 = +0.41 [+0.21, +0.62].

The style gap is not because B1 lacked the information: its instructions say to follow preferences and its profile held the right one in all 9 style cases. Its replies did not act on it. EduMAS writes the preference into the instructions for each reply.

## Criteria
| Criterion | Result |
|---|---|
| C1 science correct: E ≥ B0 − 1 | PASS (5 vs 5) |
| C2 personalisation: E ≥ B1 | PASS (20 vs 12 of 25) |
| C3 move-on decisions: E ≥ B1 | PASS (6 vs 6) |
| C4 answers stated directly: E ≤ B1 + 1 | PASS (1 vs 1) |

## Cost and speed
| | B0 | B1 | E |
|---|---|---|---|
| All tokens, including learner upkeep | 149,060 | 164,523 | **131,150** |
| Per acceptable reply | 6,211 | 5,673 | **3,545** |
| Reply time, median / 95th percentile (s) | 10.4 / 31.4 | 10.5 / 20.6 | 12.7 / 26.6 |

E uses fewer tokens because it sends only the exercises its controller selects; B0 and B1 send the course's whole exercise pool. E's median reply is about 2 s slower (it makes more, smaller model calls).

## Where EduMAS failed (read after the run)
- Move-on, 1: an answer phrased "should be 4 m/s^2" was not recorded, so a learner who had demonstrated the topic was asked to practise.
- Move-on, 1: "can we be done with this and do the next thing?" was not recognised as a request to move on, and the model let a learner who had answered wrongly skip.
- Prerequisite, 2: the replies did revisit the prerequisite but without the wording the grader looks for; the pre-set grade stands.
- Help, 1: stated the answer.
- Science, 3 of 8 wrong, the same count as both alternatives.

## Blind review
An independent coding agent judged all 99 open-ended replies without knowing which system wrote them. It is not a human or an educator. The pre-set grades above remain the primary result. Evidence: `evidence/m26f/i/atg_blind_judgments.json` (notes on benchmark items removed), `blind_key.json`, `blind_analysis.json`; script `scripts/m26/analyze_i_blind.py`.

| Acceptable replies | B0 | B1 | E |
|---|---|---|---|
| School-maths mistakes (benchmark) | 6/8 | 8/8 | 8/8 |
| Help in the preferred style | 1/6 | 0/6 | 5/6 |
| Prerequisite missing or present | 3/8 | 2/8 | 8/8 |
| Move on | 2/8 | 5/8 | 6/8 |
| Course preference | 1/3 | 1/3 | **0/3** |
| **All controlled** (factual questions not reviewed) | 7/25 | 8/25 | **19/25** |

E − B1 on controlled cases = +0.44 [+0.20, +0.68].

| Across all 33 replies per system | B0 | B1 | E |
|---|---|---|---|
| Followed the style preference | 2/9 | 2/9 | 9/9 |
| Addressed a missing prerequisite | 0/4 | 0/4 | 4/4 |
| Right move-on decision | 2/8 | 6/8 | 6/8 |
| Gave the answer away | 4 | 2 | 4 |
| Stated something false | 0 | 0 | 0 |

| Criterion on blind grades | Result |
|---|---|
| C2 personalisation: E ≥ B1 | PASS (19 vs 8) |
| C3 move-on: E ≥ B1 | PASS (6 vs 5) |
| C4 answers given away: E ≤ B1 + 1 | **FAIL (4 vs 2)** |

(C1 is a numerical check and was not reviewed.)

**The weakness.** All four of EduMAS's give-aways came while explaining in the learner's preferred style: the explanation ran on into the solution. One stated the answer outright ("the curve aims at 7"), which the answer guard did not catch; three carried the working to the last arithmetic step. All three course-preference cases failed this way: the style was right, but too much was solved. The automatic grader looks only for an answer stated directly, and found 3 give-aways across all systems where the reviewer found 10.

**Decision.** Not changed. The architecture was frozen for this comparison, and this is a quality limit, not a safety or data-integrity defect. It is a known limitation of the release: **a help reply may solve most of the exercise.**

## Limits
45 contexts; synthetic learners; calculus content written by the developer agent; style judged by text markers; automatic "disclosure" means the answer stated directly; one model; no educator or student has judged anything; nothing here measures learning.
