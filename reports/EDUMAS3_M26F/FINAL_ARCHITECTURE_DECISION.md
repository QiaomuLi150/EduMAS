# EduMAS final architecture (M26-F)

**Ship:** validated extraction of what the learner says → a typed learner record with sources → a deterministic teaching controller → the language model writes the reply, behind an answer guard.

Basis: the decision rule of `PROTOCOL_M26P.md`, applied by the pre-committed script. Full numbers: `PERSONALIZATION_QUALIFICATION_RESULTS.md`.

| Component | Decision | Default | Switch |
|---|---|---|---|
| Answer extraction (rules first, model when they find nothing, validator) | Ship | on | `EDUMAS_HYBRID_EXTRACT=0` |
| Preference and goal extraction (model proposes, grounding checks decide) | Ship | on | `EDUMAS_HYBRID_PROFILE=0` |
| Typed learner record: provenance, inspection, correction, deletion; per course | Keep | always | — |
| Deterministic teaching controller | Keep | on | `EDUMAS_CONTROLLER_PLAN=0` (experimental) |
| Full learner record in the prompt (`p1p`) | Ship | default | app "Context" selector |
| Version-checked crash recovery | Keep | on durable turns | — |
| Selected-evidence context (`p3`) | Experimental | off | app "Context" selector |
| AI-written learner profile (F0) | Not shipped (benchmark code only) | — | — |
| Model-chosen teaching moves (F2) | Not shipped | off | — |
| Specialist agents, background consolidation, hidden-solution generation, answer-cue guard | Stay off | off | — |

## Why not the AI-written profile, when it tied and was cheaper in the test
1. It was not better: 18/32 against 18/32 (difference 0.00, interval −0.22 to +0.22).
2. It costs more per reply (about 2,470 tokens against 1,780), so in conversational use the typed record should be cheaper. In the test, where most history got no reply, the profile was 18% cheaper.
3. In the blind review it gave away the answer in 10 of 32 replies, against 2 for the controller design.
4. The product requires every belief about a learner to be traceable to their own words or a graded attempt, and correctable and deletable one at a time. A model-written profile offers none of that per item.

What speaks for it, plainly: it knew the learner's current preference far more often (15/16 against 9/16) and handled paraphrases without special rules. The main cause on our side is fixed, but that has been checked only on 15 new phrasings, not by repeating the comparison.

## Fixes made after the comparison
The design is frozen; only defect fixes are allowed, each listed with its re-test.

| Fix | Re-test |
|---|---|
| Lasting preferences were stored as one-off requests (`7ec4a3e`) | real model 15/15; unit tests |
| A missing prerequisite was ignored on a help request (`7ec4a3e`) | real model 4/4; unit tests |
| The app defaulted to the experimental context setting instead of the tested one | unit test |
| A request to move on was not recognised, so the model decided it (blind review) (`8da9b32`) | real model: decision 6/6, reply 5/6; unit tests |
| A clarification could ask "is that your answer?" when none was given, or replace the controller's decision (blind review) | unit tests |

## Not claimed
That this design teaches better than an AI-written profile; that its mastery estimate predicts students well (on EdNet it predicted less well than standard methods); that anyone learns more with it.
