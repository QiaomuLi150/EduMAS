# Datasets and baselines used in M26-F

Licences, identities and datasets rejected or blocked earlier are in `../EDUMAS3_M25/DATASET_QUALIFICATION_REGISTRY.md`; this lists only what M26 used. Classes are never pooled. **A** real student records, **B** external benchmark, **C** controlled cases, **D** synthetic load.

## Datasets
| Dataset | Class | Terms | Used for | Redistributed? |
|---|---|---|---|---|
| EdNet KT1 | A | CC BY-NC 4.0, non-commercial research; accepted by the owner | does the learner model predict real students? (**no**) | no |
| SciBench (calculus, mechanics, physics) | B | MIT per its card; textbook origin unclear, so local use only | M26-I science, 8 items | no (hashes only) |
| MRBench V2, MathDial part | B | CC BY-SA 4.0 | M26-I remediation, 8 items not used before | no (hashes only) |
| EduMAS curriculum (mechanics, calculus) | C | project-authored | M26-P, M26-I, M26-D | yes |
| Synthetic learner histories | C | generated | M26-P (16 histories), M26-I (personalisation cases) | yes |
| Synthetic load (up to 10,000 learners, 10,000 concepts) | D | generated | scalability | generator only |

**Correction (2026-12-11):** SciBench and MathDial files had been tracked in git since 2026-11-26. They are untracked from `candidate-edumas3-m26.1`, but earlier history still contains them (`ATG_M26F_FINAL_ASSURANCE.md`).

File hashes for the M26-I run are in `evidence/m26f/i/summary.json`.
Not used: FoundationalASSIST (skipped by owner decision) and SMCR-LAPER (access blocked, not bypassed). TutorMoments involves minors and stays local; M26 did not use it.

## Baselines
| Name | What it is | Code | Fairness notes |
|---|---|---|---|
| B0 | strong prompted tutor with the course's exercises, no memory | `src/edumas/bench/m26i.py` | same model, output limit, calculator, answer guard |
| B1 | B0 plus an AI-maintained profile of the course history | same | its history lines carry the platform's grades, which favours it; its profiles held the right style preference in all 9 style cases |
| F0 / F1 / F2 | AI profile / typed record + controller / typed record, model decides | `src/edumas/bench/m26p.py` | F0 given F2's instructions word for word |
| PFA, BKT, running accuracy, difficulty only | standard learner models | `scripts/m26/ednet.py` | fitted on separate training students; EduMAS's thresholds were never fitted |
| Retry / restart / checkpoint / version-checked recovery | recovery policies | `scripts/m25/native_faults.py` | same kill points |

Not compared against: any commercial tutoring product, any fine-tuned tutoring model, any human tutor.
