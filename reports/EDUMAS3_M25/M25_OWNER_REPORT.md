# EduMAS M25 owner report — engineering evidence closure (2026-12-10)

## In one paragraph
M25 settled the open questions, and not all in our favour. A new way of picking up students' answers works far better than the old one. Our signature rule-based personalization lost to an ordinary AI-written learner profile on reply quality, though it is far cheaper. Hiding the solution from the tutor did not stop it giving answers away. And native testing found a real reliability bug in crash recovery, with a working fix. All reviews were by coding agents; no educator or learner has evaluated anything.

## Answers by investigation
| | What failed | What we compared | What the evidence showed | Decision |
|---|---|---|---|---|
| A. Personalization economics | Re-reading history costs more and eventually forgets | Window, retrieval, AI summary, AI profile, our rules ± controller | AI profile 22/24 acceptable vs ours 17/24; ours used 15× fewer tokens | Don't keep ours as default; remove the controller; test ours with the new extractor |
| B. Evidence extraction | Rules found 1 in 4 student answers | Rules, rules+numbers, model, hybrid, model without safety check | Hybrid F1 0.83 vs 0.36; without the safety check 15 of 20 planted fakes were accepted, with it none | **Adopt** the hybrid |
| C. Not giving answers away | Guards miss indirect disclosure | Full vs hidden solution, with and without guard | No benefit; blind review 10 vs 6 leaks with hidden solution | Don't adopt |
| D. Durable personalization | Recovery could reuse outdated learner data | Retry, restart, checkpoint, versioned checkpoint | Stale replies 15/27 → 0/27 | **Adopt** the versioned fix |
| E. Agent collaboration | — | Not run: C gave no reason for it | — | Specialists stay experimental |

Details: `M25L_RESULTS.md`, `M25E_RESULTS.md`, `M25G_RESULTS.md`, `NATIVE_RELIABILITY_REPORT.md`; decisions in `COMPONENT_DECISION_REGISTER.md`; what may be claimed in `CLAIM_EVIDENCE_MATRIX.md`.

## What changed in the product
**Nothing the user would see.** Both adopted improvements are built and tested but not connected to the application. The browser smoke test passes (10/10). Connecting them is the first M26 work.

## Resource use (ceilings were hard; no transfers; each principal campaign ran once)
| Campaign | Offers used / ceiling | Token commitments / ceiling | Failed |
|---|---|---|---|
| D qualification | 29 / 32 | ~30k / 192k | 0 |
| E | 164 / 208 | 178k / 624k | 0 |
| G | 96 / 208 | 90k / 1,248k | 0 |
| L | 404 / 600 | 593k / 2,700k | 0 |
| **Total** | **693 / 1,048** | **~891k / 4,764k** | 0 |

Encoder requests 131 of 20,448. No external grading calls.

## Independent review
ATG (a coding agent): preflight before launch (G and L passed; E sent back with two blockers, both fixed first), blind labelling of 30 messages, blind judging of 84 G replies and 64 L replies. It found a validator hole, and on both G and L its blind judgments were less favourable to our designs than my graders had been.

## Final audit
ATG audited tag `candidate-edumas3-m25` (`e0e541d`): all six questions PASS (numbers match evidence; E, L, G/reliability conclusions follow; dossiers do not overclaim; no restricted data or secrets committed). One bookkeeping note, the D follow-up missing from the seal manifest, was fixed after the tag. `evidence/m25/reviews/ATG_M25_FINAL_AUDIT.md`.

## Not done
- **Longitudinal learner modelling on real data** (EdNet): not done within M25. *Completed afterwards* (2026-12-10): EduMAS's states predict real students less well than PFA or running accuracy; see `reports/EDUMAS3_M26/EDNET_RESULTS.md`.
- Actual-model crash recovery in M25: all recovery results use a scripted model (M24-D covered a narrower live case).
- Clean-room install, containers, CI: M26.
- Measures asked for but not taken: cognitive load of hints; downstream learner-state effect of extraction errors.
- Hybrid extraction feeding our personalization state: the obvious next experiment, untested.
- No human evaluation of any kind.

## Defects found
| Defect | Status |
|---|---|
| Checkpoint recovery publishes stale learner data | Fixed, opt-in, not wired |
| Validator accepted restated problem data | Fixed before the run (found by ATG) |
| Extraction prompt confused story tense with past statement | Fixed in qualification, re-checked live |
| Disclosure grader misses described-in-words disclosures | Open; documented |
| Controller makes personalization decisions worse | Open; removal recommended |
| MathDial case ids collided (M24-X) | Fixed |
| Two M10-era tests fail | Pre-existing, also at the M24 tag |

## Decisions for you
1. Should M26 wire the two adopted fixes before building the Streamlit app? I recommend yes.
2. For personalization: accept the AI-profile design's cost for its quality, or fund one more experiment (our state + new extractor) first? I recommend the experiment.
3. EdNet is non-commercial only. Is that acceptable for this project?
