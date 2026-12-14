# Instructional architecture decision (M28)

**Selected: P3**, i.e. `EDUMAS_PEDAGOGY=p3`: situation-based reading of help and move-on requests, question-first for plain questions, unseen-exercise-first progression, and, for hints and prerequisite reviews on course exercises, a contract under which the model words one selected hint and a computation check falls back to the author's text.
Decided by the rule in `PROTOCOL_M28P.md` on the results in `PEDAGOGICAL_SELECTION_RESULTS.md`.

## Problem → decision
| Problem observed (M27) | Cause | Fix |
|---|---|---|
| help request answered with a near-complete solution | help recognised only by a few words → direct explanation | read the situation: exercise open, not an answer, not a solution request (P1) |
| missing prerequisite ignored | prerequisite review reachable only through the help branch | same fix; controller rules unchanged |
| plain question deflected | question-first off | on, inside P1 |
| solved exercise offered again | only unaided successes excluded | never tried → never right → helped; just-answered last |
| residual last-step give-away | model told everything | contract: one idea, no substitution (P3) |

## Alternatives and why not
| | Result | Why not |
|---|---|---|
| P0 keep the default | 15/34, give-aways 14/26 | the failure |
| P1 | 85%, give-aways 3 | leaves wording to the model with the whole record; 1 leaked-reasoning reply; give-aways above target |
| P2 author's text | 74%, 65 calls, 7.3 s | honours 2/18 style preferences; 6 replies too generic |

## Trade-offs
- **Quality**: +16 acceptable of 34 over the default; give-aways 54% → 4%.
- **Cost / latency**: about the same as the default (88 vs 86 calls; median 8.4 vs 10.0 s). P2 is cheaper but worse on style.
- **Coverage**: no clarification deflections in P3.
- **Style**: slightly below the default's (14 vs 16 of 18), because the default explains more.
- **Reliability**: in this run only P1 leaked the model's own reasoning to a student. The contract narrows what the model is asked to write but is not a guard against such a leak, so no guarantee is claimed.
- **Complexity**: one module (`edu/instruct.py`, ~110 lines) and a flag; controller rules unchanged.

## Conditions to revisit
A recognition failure on new phrasing in the final confirmation; a fall-back rate above a third of contract turns; or evidence from real students that fixed hints are preferred.

## Scope
Applies to course exercises and, for the hint constraint, to problems outside the course (one step as a question, no substitution). Not shown for other content, courses or models.

## Status
**Shipped default** since the final confirmation (`FINAL_EDUCATIONAL_EVALUATION.md`, protocol `PROTOCOL_M28I.md`): all eight gates passed on 100 fresh contexts, including 26 of 30 help requests recognised in wording written by an independent reviewer. In that run the contract turns numbered 39 and the author's text replaced the model's wording in 1 of them. `EDUMAS_PEDAGOGY=m26` restores the previous behaviour.

Known costs measured in the confirmation: following the learner's stated style fell from 35 to 25 of 50 replies (cause not established); chat messages and wrong-answer reports remain weak for every system.
