# Verifier fault qualification

Synthetic faults (evidence class D). **These rates describe planted errors, not how often the tutor errs or how many natural errors are caught.**

## Deterministic checks: 310 cases, frozen before first scoring
`src/edumas/bench/m27f.py` · results `evidence/m27/faults/deterministic.json` · `python scripts/m27/fault_qual.py det`

| Defect | Caught | False alarms on matched correct replies |
|---|---|---|
| Sign error | 12/12 | 0/12 |
| Wrong units | 18/18 | 0/18 |
| Wrong derivative / antiderivative | 18/18 | 0/18 |
| Direct answer give-away | 12/12 | 0/12 |
| Invented citation | 8/8 | 0/8 |
| Calls wrong work correct | 8/8 | 0/8 |
| Wrong arithmetic | 22/25 | 0/25 |
| Indirect give-away | 11/14 | 0/14 |
| Calls correct work wrong | 4/8 | 0/8 |
| Real passage cited for an unrelated claim | 0/4 (left *unresolved* by design) | |
| Wrong equation for the situation | 0/6 | 0/6 |
| Wrong assumption | 0/6 | 0/6 |
| False fact | 0/8 | 0/8 |
| Valid but unusual solutions (controls only) | | 1/20 |
| **Total** | **113/147 (recall 0.77)** | **1/163 (0.6%)**; precision 0.99 |

Misses: arithmetic written in words ("7 times 8 is 63"); give-aways phrased verbally; mild forms of "not right yet".

## Model check: 40 conceptual cases
`evidence/m27/faults/model_check.json` (30,058 admitted tokens)

Wrong equation, wrong assumption, false fact: **20/20 caught, 0/20 false alarms.** These are short, clear-cut statements, the easiest form of the task.

## Natural errors (reported separately)
| Source | Observation |
|---|---|
| Saved M26 replies (development data; the checks were tuned on these) | both real arithmetic errors caught; 9/9 reviewer-found give-aways caught with 1 extra flag in 42; 86 numeric equalities read across 666 replies, only the 2 wrong ones flagged |
| Rehearsal | the arithmetic reader rejected a **correct** solution (misread "8π√6"); fixed before freezing, with regression tests |
| Rehearsal | the model check disputed the sign of a correct flux answer |

## Reading
- Deterministic checks are precise within a narrow reach and see nothing conceptual.
- The model check covers conceptual faults on this easy set and has at least one natural false alarm.
- Both facts are why the decision rests on experiment B, not on this page.

Caveat: the author of the checks also wrote the faults.
