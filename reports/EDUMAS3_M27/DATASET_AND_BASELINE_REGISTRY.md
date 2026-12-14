# Datasets and baselines (M27)

Adds to `../EDUMAS3_M26F/DATASET_AND_BASELINE_REGISTRY.md`. Classes are never pooled: **A** real student records, **B** external benchmark, **C** controlled cases, **D** synthetic.

## Data
| Data | Class | Terms | Used for | Redistributed? |
|---|---|---|---|---|
| Crowell, *Fundamentals of Calculus*; Crowell, *Light and Matter*; Hefferon, *Linear Algebra* | reference corpus | open licences, see `THIRD_PARTY_NOTICES.md` | retrieval library | manifest only; text is built locally |
| OpenStax | | excluded: forbids ingestion into generative AI | none | |
| SciBench, unused items | B | MIT per card; textbook origin unclear, local use only | experiments B and C science | no |
| MRBench V2 (MathDial part), unused items | B | CC BY-SA 4.0 | B and C tutoring-mistake cases | no |
| Authored questions, student work, learner histories | C | project-authored | A, B, C | yes |
| Planted faults (310) | D | generated | checker qualification | yes |

A real student dataset was not used in M27. No benchmark text or answer was placed in the library (`evidence/m27/leak_check.json`).

## Baselines
| Name | What it is | Fairness |
|---|---|---|
| k0 (A) | M26, no textbooks | same model and limits |
| V0 (B) | M26 as shipped | |
| V0g (B) | textbooks, no new checks | added after independent review to remove a confound |
| B0 (C) | frozen M26 behaviour | |
| B1 (C) | AI-written profile, strong tutoring prompt, **same textbooks** | its profile is written from the same history; E alone got the question-first fix, which addresses a controller behaviour B1 does not have |

Not compared against: commercial tutors, fine-tuned tutoring models, human tutors.
