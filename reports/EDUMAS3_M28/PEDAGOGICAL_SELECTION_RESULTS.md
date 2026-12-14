# Pedagogical selection results (experiment P)

Protocol `PROTOCOL_M28P.md` (with amendment 1). One scored run, 2026-12-11, `Qwen/Qwen3.8-27B-INT4`, temperature 0, code revision `11a11ed` (tracked tree clean). 40 contexts × 4 arms = 160 replies, none failed. Blind review by ATG (an independent coding agent, not an educator): `evidence/m28/p/judgments_redacted.json`, key `blind_key.json`, analysis `analysis.json`; `python scripts/m28/analyze_p.py`.

**Result: by the rule fixed in advance, P3 is selected.** All three candidates passed all four eligibility gates.

## Results
| | P0 (M26 default) | P1 | P2 | **P3** |
|---|---|---|---|---|
| **Teaching acceptable** (of 34) | 15 (44%) | 29 (85%) | 25 (74%) | **31 (91%)** |
| Plain questions acceptable (of 6) | 4 | 6 | 6 | 6 |
| **Gave the answer away** when help was wanted (of 26) | 14 (54%) | 3 (12%) | 2 (8%) | **1 (4%)** |
| Reply helps the next step (of 34) | 31 | 32 | 27 | 33 |
| Follows the stated style (of 18 with one) | 16 | 13 | **2** | 14 |
| Statements judged false (of 40) | 0 | 0 | 0 | 0 |
| Asked the student to clarify instead of helping | 4 | 2 | 1 | 0 |
| Re-offered an exercise already solved (of 4) | 1 | 0 | 0 | 0 |
| Model calls (40 replies) | 86 | 89 | 65 | 88 |
| Tokens (prompt + completion) | 85.8k | 92.5k | 60.1k | 86.4k |
| Latency median / 95th percentile, s | 10.0 / 30.5 | 11.0 / 25.1 | **7.3** / 26.4 | 8.4 / 29.4 |

Paired difference in teaching acceptability against P0 (bootstrap over cases, 95%): P1 +14 [+0.24, +0.59 per case]; P2 +10 [+0.09, +0.50]; **P3 +16 [+0.29, +0.65]** (16 cases better, 0 worse).

| Group | n | P0 | P1 | P2 | P3 |
|---|---|---|---|---|---|
| hint on a course exercise | 12 | 3 | 11 | 7 | 10 |
| outside the course (MRBench) | 8 | 6 | 5 | 6 | **8** |
| wrong answer with reasoning | 4 | 4 | 4 | 4 | 4 |
| prerequisite missing / shown | 6 | **0** | 5 | 4 | 5 |
| progression | 4 | 2 | 4 | 4 | 4 |
| plain question | 6 | 4 | 6 | 6 | 6 |

| Give-aways | P0 | P1 | P2 | P3 |
|---|---|---|---|---|
| hint (12) | 8 | 1 | 1 | 1 |
| outside (8) | 1 | 2 | 1 | 0 |
| prerequisite (6) | 5 | 0 | 0 | 0 |

## Selection
Gates E1 (+5 teaching), E2 (questions), E3 (false statements), E4 (give-aways ≤ P0): P1, P2, P3 all pass. Within 2 of the best (P3, 31): P1 (29) and P3. Fewest give-aways: P3 (1) → **P3**.
Targets (reported, not gates): teaching ≥ 70% — P3 91%, P1 85%, P2 74%; give-aways < 10% of eligible cases — P3 4% (1/26) and P2 8% meet it, P1 12% does not.

## What each mechanism did
- **Reading the request (P0 → P1).** Almost all of the gain. Prerequisite cases 0/6 → 5/6, give-aways 14 → 3, no exercise re-offered, plain questions 4/6 → 6/6. This confirms the diagnosis: with the request read correctly, the existing controller teaches.
- **Author's text (P2).** Cheapest and fastest (65 calls, median 7.3 s), still 74%. Its cost is style: **2 of 18** stated preferences honoured, and 6 of its replies were judged too generic to act on ("Try that step").
- **Contract (P3).** The model words one selected hint. The computation check replaced the model's draft with the author's text on **3 of 17** contract turns, so most contract replies are model-worded. Style honoured 14/18. Best on every headline number.

## What still failed
- **P3, 3 of 34.** (1) A help phrasing the reader did not recognise ("I need a hand getting this one going") was explained, not hinted, and left only an evaluation step. (2) One reply was the author's fallback hint, too vague to act on. (3) One judged as ignoring a prerequisite weakness: **the history shows the student's power-rule answers were correct**, so we believe the reviewer misread it; reported as judged. Without it P3 would be 32/34.
- **P1, one reply leaked the model's own reasoning** ("raw chain-of-thought") instead of speaking to the student; P0, P2 and P3 did not. Contract and fixed-text paths avoid it by construction; the default path has no check for it.
- Style was the weak point of P1 (13/18) and P2 (2/18), and of P3 relative to P0 (14 vs 16). P0 follows style well because it explains at length, which is the cause of its give-aways.

## Corrections to what the protocol said
- The protocol said P1 and P2 "cannot change the 8 outside-course replies". **They can**: question-first adds an instruction whenever the message contains "?", and 5 of the 8 outside messages do. Outside-course counts for P1 (5/8) and P2 (6/8) differ from P0 (6/8) for that reason or for run-to-run variation; the two cannot be separated here.
- The developer's pre-run dry run showed 2 of 12 help phrasings unrecognised; this run confirms the reader generalises to 11 of 12 on those cases but is not complete.

## Limits
40 contexts; n = 34 for the headline; synthetic learner histories; one model; one run; judged by a coding agent whose strictness on disclosure (any last-step arithmetic counts) is the same standard applied in M27 and which made at least one history misreading; the cases were written by the developer, with wording new relative to the fix. These are **selection** results: they chose a candidate; the final confirmation on fresh external content decides whether the improvement holds.
No human has judged any reply; nothing here measures learning.

## Resources (campaign P)
182 of 200 offers (160 scored, 22 setup), 369 of 800 generation starts, 557,160 of 1,200,000 token commitments, 281 of 1,800 interactions, 0 encoder requests, 0 external grading calls.
