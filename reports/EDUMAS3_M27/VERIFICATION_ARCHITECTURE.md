# Educational assurance: architecture

Not a second orchestrator: two hooks in the existing single-agent turn (`edu/assure_turn.py`), both inert by default.

```
learner message
  -> learner record + controller plan            (M26, unchanged)
  -> academic evidence   [EDUMAS_ACADEMIC=k0|k1|k2]
  -> draft (calculator available)
  -> M26 answer guard
  -> CHECKS on the exact text  [EDUMAS_ASSURANCE=off|det|always|selective]
        accept | one repair, re-check | fallback
  -> publication transaction: learner record still unchanged? else replan   (M26, unchanged)
```

## Separated responsibilities
| Responsibility | Where | May it change learner state? |
|---|---|---|
| Academic knowledge | `edu/academic.py`, course files | no |
| Learner intelligence | `edu/learner_state.py`, `profile.py` | yes, from validated evidence only |
| Pedagogical policy | `edu/policy.py` | no |
| Execution | `baselines.py` | records the turn |
| Assurance | `edu/assure.py`, `mathtext.py` | **no** |
| Publication | `edu/accept.py` | commits if still fresh |

## Receipts
One per checked claim: id, type, status (`passed`, `failed`, `unresolved`, `not_applicable`), method, the claim text, error codes, evidence ids, assumptions, limits, hash of the exact reply, curriculum and library version. Stored as the `edu_assurance` event of the run.

Rules:
- `passed` means only what `method` says. Anything a check cannot read produces no pass.
- No confidence score from the model is ever evidence.
- A citation passes only if the cited passage was provided and shares the sentence's key words; this shows topic, **not** entailment.
- The model check is the tutor's own model and is labelled as not independent.
- The app shows a line per check that ran. There is no "verified" badge.

## Coverage
See the table in `ATG_M27_PREFLIGHT_PACKET.md` and measured detection rates in `VERIFIER_FAULT_QUALIFICATION.md`.

## Failure handling
| Situation | Result |
|---|---|
| A critical check fails | one repair with the specific problem named; all checks re-run |
| Repair still fails, or no budget for it | **the failed draft is never published**: give-away or wrong judgement → the course's own first hint; otherwise "I couldn't check my working well enough…" (status `abstained`) |
| Model check unreadable | `unsure`, never `passed` |
| A checker crashes | that check is `unresolved` |
| Reference library missing | retrieval returns nothing; the turn proceeds |
| Reference library altered | refused (hash must match the committed manifest) |

## Selective activation (V3)
The model check runs only if: a computed answer has no registered key; a final number, derivative or citation check is unresolved; the student shows free-form work; a hint is requested with no key; or the reply is a long derivation. Greetings, graded exercise answers and plain explanations do not trigger it.

## Known limits
- Correct arithmetic can sit on a wrong set-up; only the model check or a person can see that.
- Disclosure detection does not catch analogous worked examples or a purely verbal derivation.
- Free-form student work has no deterministic check.
- Statements about the learner's own history are not checked.
