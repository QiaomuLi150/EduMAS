# Dossier C, M27 addendum: should learner state be cached?

Extends `../../EDUMAS3_M26F/dossiers/C_DURABLE_PERSONALIZATION.md`.

## Problem
The tutor recomputes what it believes about a student from their whole history on every turn. That grows with the history.

## Alternatives
Recompute each time, or keep a stored summary updated on every add, correction and deletion.

## Implementation and experiment
A stored projection was built and compared at three history sizes (`scripts/m27/profile_state.py`).

| Interactions | Recompute | Read stored copy |
|---|---|---|
| 100 | 2.4 ms | 0.7 ms |
| 1,000 | 8.7 ms | 0.7 ms |
| 10,000 | 239 ms | 1.0 ms |

300 randomised add, correct and delete operations: the stored copy always matched.

## Decision
Not adopted. It worked, and it was not worth it: a turn takes about 10 seconds, almost all in the model. A second copy of a student's record is one more place where a deletion can fail to take effect.

## Failure analysis and limits
The 239 ms case would matter for a student with ten thousand interactions; none exists. Timings are single-process on one machine.
