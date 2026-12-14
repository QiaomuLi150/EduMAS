# Protocol M27-K: academic grounding (experiment A)

Frozen before the live run. Exploratory engineering evaluation, separate from any protected formal protocol.

## Question
Does reference text from qualified textbooks improve the tutor's answers, and does adding a prerequisite passage chosen with the curriculum graph improve it further?

## Arms
All three run the shipped `Service.turn` (A5, pedagogy p1p, model `Qwen/Qwen3.8-27B-INT4`, temperature 0, output cap 900), fresh learner, assurance **off**.

| Arm | Academic context |
|---|---|
| k0 | M26 behaviour: the curriculum's own definition and explanation |
| k1 | k0 + 3 textbook passages (BM25 + embedding similarity, reciprocal-rank fusion), at most 130 words each |
| k2 | k1, with one of the 3 slots given to a direct prerequisite (from the curriculum graph) when the message signals difficulty |

k1 and k2 have the same corpus, passage count, word budget, model, learner state and policy.

## Cases
60 project-authored questions (`src/edumas/bench/m27k.py`): 14 definitions, 14 conceptual, 12 numeric problems, 12 prerequisite-sensitive requests, 8 plain questions needing no extra material. 4 separate development cases were used for the rehearsal. Arm order rotates per case.

## Labels and grading (written before any retrieval was run)
- Evidence: a section-title pattern per question. Prerequisite cases carry a second pattern for the earlier idea the student is missing, judged from the question, **not read from the graph**.
- Correctness: all required fact patterns present, or the numeric key within 2%. A clarifying question is not a correct answer.
- Grader limits: pattern grading can accept a reply that mentions the right words wrongly. A sample of 30 replies is offered for blind calibration; any change it implies is reported as a sensitivity analysis, not a replacement for the primary result.

## Decision rules (implemented in `scripts/m27/analyze.py`)
- **A1.** k1 becomes the default only if: correct(k1) ≥ correct(k0), evidence recall(k1) ≥ 0.60, and median latency rises by ≤ 3 s.
- **A2.** k2 replaces k1 only if: it finds the missing prerequisite in ≥ 2 more of the 12 cases, loses **no** correct answer, and loses at most 0.03 recall.
- Otherwise k0 stays and retrieval remains an option. The selected arm is what experiment B uses.

A tie is reported as a tie. No superiority or non-inferiority claim is made from 60 cases unless the paired bootstrap interval supports it.

## Resources
Ceilings: 210 offers (180 scored, 30 setup), 630 generation starts, 945,000 admitted tokens, 4,096 encoder requests, 1,228,800 encoder tokens.
Used before freezing (library indexing + rehearsal): 12 setup offers, 21 starts, 38,225 tokens, about 330,000 encoder tokens.
Projection for the live run: 180 offers, about 320 starts, about 575,000 tokens.

## Stop rules
Single-use output file; serial under the shared slot lock; the runner stops before a case it cannot finish for all three arms.

## Amendment 1 (2026-12-11, after the independent preflight, before any live run)
Review: `ATG_M27_PREFLIGHT_REVIEW.md` (verdict MODIFY).
- **A2 tightened:** no loss of correct answers (was: at most 1).
- **Fact patterns relaxed** where a correct short answer could fail: `def-01`, `con-02` (named by the reviewer); `def-08`, `def-09`, `def-10`, `con-04`, `con-10`, `con-11`, `con-12` (same problem, found on re-reading). Applies to all arms equally.
- **Stated plainly:** rule A1 can adopt k1 with equal correctness. The benefit would then be inspectable sources only, and no correctness gain will be claimed unless the paired interval supports it.
