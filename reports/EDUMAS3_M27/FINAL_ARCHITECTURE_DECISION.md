# Final architecture decision and trade-off register (M27)

**Decision: release the M26 architecture.** M27's additions ship as switches that are off.

```
browser -> Streamlit -> tutor server -> Service.turn
                                          |- extract what the learner said        (rules + model, validated)
                                          |- typed learner record, per course     (inspect / correct / delete)
                                          |- deterministic teaching controller
                                          |- [off] textbook passages              EDUMAS_ACADEMIC=k1
                                          |- one tutor model call
                                          |- answer guard
                                          |- [off] claim checks, one repair       EDUMAS_ASSURANCE=det
                                          '- publish only if the learner record has not changed
```

## Components added or considered in M27
| Component | Switch | Decision | Why |
|---|---|---|---|
| Textbook search (k1) | `EDUMAS_ACADEMIC=k1` | off, available | inspectable sources; no correctness gain (A); did not pass C |
| Graph prerequisite expansion (k2) | `k2` | rejected | one lost answer, little gain (A) |
| Deterministic claim checks | `EDUMAS_ASSURANCE=det` | off, available | removed 1 error of 2; rule required 3 (B) |
| Model check, always or on risk | `always`, `selective` | rejected | 30–40% more calls, nothing further caught (B) |
| Question-first fix | `EDUMAS_QUESTION_FIRST=1` | off | answered 5 of 6 deflected development questions, but part of the candidate that failed C; its own effect was not isolated |
| Third course (linear algebra), compiled | `EDUMAS_COURSES_REGISTRY` | experimental | prerequisite links recovered poorly (recall 0.25) |
| Stored learner-state projection | none | not adopted | saving negligible against model time |
| Multi-agent verification, new graph database, new framework | none | not built | no failure they would address |

## Trade-off register
| Choice | Gained | Given up | Would change if |
|---|---|---|---|
| Deterministic controller over model-chosen moves | predictable, traceable teaching decisions | weak on cases the rules misread, such as plain questions | a model-chosen policy passed a blind give-away comparison |
| Typed record over AI-written profile | per-item inspection, correction, deletion | more engineering; no demonstrated quality difference in C | traceability stopped mattering |
| Textbooks off | simpler, cheaper, shorter prompts | no sources to show | an evaluation where correctness is the weak point |
| Checks off | no false alarms, no withheld answers | about 1 catchable error in 50 gets through | the model or domain errs more often |
| Same model as tutor and checker | no second model to run | the check is not independent | a second model were available |
| Rule-based give-away guard | fast, cannot be argued with | misses "now just multiply 3 by 10" | a detector passed on blind-labelled data |
| Recompute learner state each turn | one source of truth | grows with history | histories reached thousands of interactions |
| SQLite/PostgreSQL, curriculum graph in files | little to operate | no graph queries at scale | many more courses |

## Known product defects, shipped and documented
1. Help replies often leave only trivial arithmetic to the student.
2. A missing prerequisite is rarely addressed (at most 1 of 8 in C).
3. A plain question with no exercise open can be answered with "which exercise do you mean?" (switch above).
4. A finished exercise can be offered again.

Items 1 and 2 are the main obstacle to calling this a good tutor.

## Highest-value next work
Teaching quality, measured by blind review of what the reply leaves for the student to do. Adding knowledge or verification did not move it.
