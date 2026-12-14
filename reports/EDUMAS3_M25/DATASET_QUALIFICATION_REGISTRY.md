# M25 dataset qualification registry

Classes are never pooled into one score. A = authentic learner records; B = external benchmark; C = controlled, derived from a benchmark or curriculum; D = synthetic engineering workload. Licences were read from the publisher's page on 2026-12-10 unless noted.

| Dataset | Class | Licence as published | Real students? | Used in M25 | Decision and limits |
|---|---|---|---|---|---|
| TutorMoments preview (Ai2) `allenai/tutormoments-preview` | A | CC BY 4.0; "intended for research and educational use" under Ai2 Responsible Use Guidelines | Yes, 462 K–12 maths sessions; transcribed by a model; **involves minors** | E: 160 test + 40 dev student turns | Adopt, local processing only. Records are not redistributed (ids and hashes only in git). Its human labels cover scaffolding/rapport, **not** answer extraction: our labels are new. |
| MathDial | B | CC BY 4.0 (dataset card) | No, simulated students; human teachers | E: 60 test + 20 dev turns; M24-X (regression only) | Adopt. M24-X cases are not fresh test data. |
| MRBench V2 | B | CC BY-SA 4.0 (README) | Derived from MathDial and Bridge; student realism not stated for Bridge | G: 42 contexts from the MathDial part | Adopt. ShareAlike applies to any redistributed derivative; we redistribute none. Bridge part has no reference solutions and is excluded. |
| MathTutorBench | B | **Conflicting**: badge CC BY 4.0, text and footer CC BY-SA 4.0; Hugging Face card returned 401 | Not stated | Not used | Defer: licence conflict, and MRBench covers the need. |
| EdNet | A | CC BY-NC 4.0, "for research purposes" | Yes, multiple-choice logs (Korea) | Not yet | Eligible for local non-commercial research only (longitudinal modelling). No text, no hint exposure in KT1, so it cannot test extraction or tutoring. |
| LongMemEval | B | Repo code MIT; **data licence unverified** (filler from ShareGPT/UltraChat) | No | Not used | Not adopted: chat-assistant memory, not tutoring, and unverified data terms. |
| TalkMoves | A | CC BY-NC-SA 4.0 | Classroom transcripts | Not used | Not adopted: discourse-move labels, not answer correctness. |
| SPHERE (spheredata 0.1.3) | A | as audited in M24 | Yes, cross-sectional multiple choice | Regression only | No longitudinal claim possible. |
| SciBench | B | as audited earlier | No students | Not used in M25 | — |
| EduMAS curriculum + generators | C / D | project-authored | No | G: 6 physics contexts; L: all histories; E: 80 control frames | Synthetic. Not evidence about real learners. |
| FoundationalASSIST | — | gated | — | Skipped by owner decision | Not reopened. |
| SMCR-LAPER | — | blocked | — | Not used | Access not bypassed. |

## Frozen identities
| File | SHA-256 |
|---|---|
| `tutormoments/transcripts.jsonl` | `34b5d4483302593043f3d9be3bf37f1cde6cba5b031fd2d20d75a15d5498f276` |
| `mrbench/MRBench_V2.json` | `a8792225075533d15c23e1c903d0c649f19708ee93f5c3d8267eaa6ab623aac1` |
| `mathdial/test.jsonl` | `3ec54ee8ab921dc6191bf5e2ee766d4e7916b4264394eb17a6be9b3fe486e50b` |
| `mathdial/train.jsonl` | `d6135869c02dccf8d14756fa2f0367c5352922bb263ec22dc0eeace4da815d43` |

Obtain: TutorMoments `https://huggingface.co/datasets/allenai/tutormoments-preview`; MRBench `https://github.com/kaushal0494/UnifyingAITutorEvaluation`. Rebuild the extraction corpus with `scripts/m25/e_sample.py`; `data/edupersonal/m25e/manifest.json` holds each sampled id and message hash.

## Separation
Dev and test are student-disjoint (TutorMoments, by hashed student id) and problem-disjoint (MathDial train → dev, test → test). G's rehearsal contexts do not overlap its 48 test contexts. All M22–M24 cases are regression data.

## What no dataset here can show
Physics tutoring quality on real students; learning gains; anything about hint exposure in external data (not recorded, never inferred).
