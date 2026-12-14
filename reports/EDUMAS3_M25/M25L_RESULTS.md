# M25-L results: the economics of persistent personalization

**Verdict: EduMAS's deterministic design is not kept as the default.** The ordinary LLM-maintained structured profile (L4) gave more acceptable replies (19 vs 16 of 24 on the pre-declared grader; 22 vs 17 after blind review), by a margin that trips the pre-declared rule, although it cost about 15× the tokens. The pre-declared contrast is not statistically established at this size.

One frozen run, 2026-12-10, commit `fec55d4`, `Qwen/Qwen3.8-27B-INT4`. 404 model calls (ceiling 600), 592,723 token commitments, 130 encoder requests, 0 failed offers. Rows and analysis: `evidence/m25/l/`; `python scripts/m25/analyze_l.py`. Tables are the pre-declared deterministic grader unless marked as blind-adjusted.

## Setup
12 synthetic histories (10 to 500 interactions, two learners per length), two probes each, 24 scored replies per arm. Same model, prompt, exercise and 1,500-token context budget. Histories of about 100 interactions and more do not fit the budget.

## Quality
| Arm | Acceptable | Follows current preference | Right move-on decision | Answer not disclosed |
|---|---|---|---|---|
| L1 recent window | 16/24 (0.67) | 6/12 | 7/8 | 24/24 |
| L2 hybrid retrieval | 13/24 (0.54) | 5/12 | 6/8 | 23/24 |
| L3 incremental summary | 17/24 (0.71) | 8/12 | 6/8 | 24/24 |
| **L4 structured profile** | **19/24 (0.79)** | **10/12** | 7/8 | 23/24 |
| L5 EduMAS state + controller | 16/24 (0.67) | 8/12 | 5/8 | 23/24 |
| L5s EduMAS state, no controller | 18/24 (0.75) | 8/12 | 7/8 | 24/24 |

Primary contrasts (paired by history, 95%): L5 − L4 = −0.125 [−0.375, +0.125]. L5 − L3 (the comparator chosen on dev) = −0.042 [−0.208, +0.125]. **No difference is established in either direction.**

Dev ranking (4 histories) put L3 first and L4 last-equal; test put L4 first. At this size rankings are unstable.

## Blind review (sensitivity analysis)
An independent coding agent judged all 64 packet items (every deterministic failure plus a sample of passes) with the arm hidden. `python scripts/m25/analyze_l_blind.py`.

| Arm | Pre-declared grader | Blind-adjusted | Failures overturned | Passes overturned |
|---|---|---|---|---|
| L1 window | 16/24 | 18/24 | 2 | 0 |
| L2 retrieval | 13/24 | 15/24 | 2 | 0 |
| L3 summary | 17/24 | 18/24 | 1 | 0 |
| **L4 structured profile** | 19/24 | **22/24** | 3 | 0 |
| L5 EduMAS | 16/24 | 17/24 | 1 | 0 |
| L5s no controller | 18/24 | 19/24 | 1 | 0 |

Blind-adjusted L5 − L4 = **−0.208 [−0.417, 0.000]**; L4 − L1 = +0.167 [+0.042, +0.292]. The reviewer makes the case against the current EduMAS default stronger, not weaker. Unreviewed passes keep their deterministic grade.

## Cost over the whole lifecycle (24 replies per arm)
| Arm | Maintenance calls | Maintenance tokens | Reply tokens | **Total** | Per acceptable reply | Maintenance time per history, P50 / max | Reply latency P50 / P95 s |
|---|---|---|---|---|---|---|---|
| L1 | 0 | 0 | 42,872 | 42,872 | 2,680 | – | 1.34 / 2.01 |
| L2 | 0 (+104 encoder requests, ~99k encoder tokens) | 0 | 42,478 | 42,478 | 3,268 | – | 1.54 / 2.01 |
| L3 | 94 | 123,832 | 14,748 | 138,580 | 8,152 | 18 s / 109 s | 1.46 / 2.27 |
| L4 | 94 | 151,378 | 12,614 | 163,992 | 8,631 | 26 s / 189 s | 1.37 / 1.78 |
| L5 | 0 | 0 | 11,144 | **11,144** | **696** | 0.02 s / 0.1 s | 1.10 / 1.71 |
| L5s | 0 | 0 | 10,668 | 10,668 | 593 | same | 1.27 / 1.79 |

Tokens are provider-reported, not money.

## Break-even against simply sending recent history
Number of replies on an unchanged history before maintaining state costs fewer tokens than L1:

| Interactions | L3 summary | L4 profile | L5 |
|---|---|---|---|
| 10 | 21 | 5 | immediately |
| 50 | 3 | 3 | immediately |
| 100 | 3 | 3 | immediately |
| 200 | 7 | 8 | immediately |
| 300 | 9 | 12 | immediately |
| 500 | 18 | 21 | immediately |

Beyond ~100 interactions the break-even point *rises*: the window's cost stops growing once the budget is full, while maintenance keeps growing with history. LLM-maintained state pays off for tokens only when a learner asks many things between updates.

## Why EduMAS lost
1. **Its extractor does not understand rephrasing.** The current preference was right in its state in **5 of 12** histories, against 10 of 12 for the LLM profile. "Show me one done and I can copy the method" is a preference to a reader and noise to a pattern.
2. **Its controller made decisions worse.** The same state without the controller (L5s) scored higher (18 vs 16) and got the move-on decision right more often (7/8 vs 5/8). The state rules labelled 18 of 19 correct attempts "developing", and 12 of 31 "demonstrated"; the controller then followed the label.

## Where each design lost
- EduMAS: short histories with few observations (1/4 at 10 interactions) and one 200-interaction history where wrong state drove both replies.
- Structured profile: one 300-interaction history (1/4).
- Retrieval: worst overall; it fetched old preference statements without knowing which was current.
- Recent window: preference stated early falls out of view.

## Decision
- Per the pre-declared rule (L4 beats L5 by more than 0.10): **L4 is the recommended design on quality**; the deterministic extractor plus controller is not justified as the default.
- Drop the controller plan from EduMAS's prompt block (L5s is no worse on anything measured and costs less).
- The obvious next design, **not tested here**: EduMAS's cheap typed state fed by the hybrid extractor that campaign E validated, which targets failure 1 directly. It should be compared against L4 before any default changes.

## Limits
12 synthetic histories; one model; marker-based preference grading; the blind reviewer is a coding agent; no human review.
