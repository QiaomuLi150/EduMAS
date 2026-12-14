# Dossier B: When should an AI tutor trust its own answer?

## Problem
A tutor that states a wrong result does more harm than one that says nothing. The obvious fix is to check every reply before the student sees it. Is that worth what it costs?

## Alternatives
| Option | Cost | Catches |
|---|---|---|
| Publish as written | none | nothing |
| Deterministic checks: recompute arithmetic and calculus, check units, look for give-aways | 18 ms | what can be computed |
| Ask a model to check every reply | one more model call per reply | possibly conceptual errors |
| Ask a model only when something looks risky | fewer calls | the same, if the risk signals are right |

## Implementation
Every claim gets a receipt: passed, failed, unresolved or not applicable. "Unresolved" matters: a check that cannot decide must not say "passed". A failed claim gets one rewrite, a re-check, and then a safe fallback. The app lists what was checked and has no overall "verified" badge.

```python
# src/edumas/edu/assure.py
async def run(draft, case, run_mode, model_check=None, regenerate=None) -> dict:
    """model_check(messages) -> text   and   regenerate(instruction) -> text   are async; either may return None
    when the turn's budget does not allow the call."""
```

## Experiment 1: plant errors and see what is caught
310 replies, half with one planted error, half correct controls.

- Deterministic checks: 113 of 147 errors caught (77%), 1 false alarm in 163.
- All sign, unit and calculus errors caught. No conceptual error caught (0 of 20).
- A model check on 40 conceptual cases: 20 of 20 caught, no false alarms.

This looks like a strong case for checking.

## Experiment 2: check real replies
50 new questions, the same tutor with and without checking, replies judged blind.

| | No checks | Deterministic | + model always | + model on risk |
|---|---|---|---|---|
| Acceptable (of 50) | 43 | 43 | 43 | 43 |
| Serious errors that reached the student | 2 | 1 | 1 | 1 |
| Model calls | 113 | 115 | 161 | 149 |

We had written down beforehand that checking would be switched on only if it removed at least 3 errors. It removed 1. It stayed off.

## Failure analysis
- **Planted errors are not natural errors.** Half the fault set was wrong by construction; the real tutor was wrong about 4% of the time. A detector's recall says nothing about how much there is to detect.
- **The error that got through was a teaching error.** The reply did every step and left only the last sum. Nothing in it is false.
- **The checker was wrong too.** During rehearsal the arithmetic reader rejected a correct solution because it misread "8π√6", and the model check disputed the sign of a correct answer. A checker is another component that can be wrong, and its mistakes withhold good answers.
- **A label can overclaim.** In the browser test the app showed "Answer not given away" under a hint ending "what do you get when you multiply 3 by 10?". The label now says it looked for known patterns and can miss some.

## Decision
Checking stays available and off. When the base model is usually right on the questions asked, the expected gain is small and the cost and false alarms are not.

## Limits
One model, 50 cases, a coding agent as reviewer. A weaker model or a harder subject could reverse the result. Nothing here measures learning.

## Reproduce
```bash
python scripts/m27/fault_qual.py det                                  # no model needed
python scripts/m27/analyze.py V results/m27/v/live/rows.jsonl <judgments.json> <blind_key.json>
```
The second needs the recorded replies, which contain benchmark text and are not published; the aggregate is `evidence/m27/v/analysis_final.json`.
