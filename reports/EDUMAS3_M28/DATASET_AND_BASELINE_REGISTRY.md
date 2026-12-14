# Datasets, baselines and fault inputs (M28 through M28-F)

Adds to `../EDUMAS3_M27/DATASET_AND_BASELINE_REGISTRY.md` (which adds to `../EDUMAS3_M26F/` and `../EDUMAS3_M25/DATASET_QUALIFICATION_REGISTRY.md`). Classes are never pooled: **A** real student records, **B** external benchmark, **C** controlled cases, **D** synthetic (data, or planted and injected faults). **No class-A record of an EduMAS user exists: no human has used the system.** The only class-A data is EdNet KT1 (other platform, retrospective, D16).

## Data
| Data | Class | Terms | Used for | Redistributed? |
|---|---|---|---|---|
| MRBench V2 (MathDial part), items 77–84 | B | CC BY-SA 4.0 | M28-P outside-course help | no |
| MRBench V2, items 85–92 | B | CC BY-SA 4.0 | M28-I outside-course help | no |
| SciBench, calculus 18–21 and physics 22–25 | B | MIT per card; textbook origin unclear, local use only | M28-I science | no |
| ATG-written message files (table below) | C | project-authored by the independent reviewer, who had not seen the code, earlier cases or results | help, move-on, concept, chatter, wrong-answer and full-solution messages in every M28 round | **no**: the files are not in this repository; their SHA-256 are recorded and checked at run time |
| Learner histories for those rounds | C | project-authored, **synthetic learners**, rebuilt deterministically by `src/edumas/bench/m28*.py` | M28-P, M28-I, K, L, M, N, O, Q | yes (the builders) |
| Exercises, hint ladders, keys, misconceptions | developer-authored | 15 concepts, 61 exercises, **not educator-reviewed** | every round | yes (`data/`) |
| 216 native fault trials (9 kill points × 4 recovery policies × correction yes/no × 3), a scripted provider, real PostgreSQL 16, real SIGKILL | D (injected faults) | generated | Article A, D13, D14 | yes (`scripts/m25/native_faults.py`) |
| 4 real-model fault cases (worker kill, learner correction, learner deletion, frozen worker) | D (injected faults) | generated | recovery qualification: once at `p3` (M28), once at the final default (M28-F) | yes (`scripts/m28/recovery_real.py`) |
| 39,813 scripted data-path turns | D | generated, scripted model | throughput and isolation, `PRODUCTION_CAPACITY_AND_SCALABILITY.md` | yes |
| Planted faults (310) | D | generated | checker qualification (D12) | yes |
| EdNet KT1 | A | CC BY-NC 4.0, non-commercial research; accepted by the owner | D16 only | no |
| Real student records of EduMAS | A | none exist | | |

No benchmark answer was placed in any retrieval corpus (textbook search is off in every M28 arm). Raw rows with benchmark text stay in `results/` (untracked, never exported); `evidence/m28/` holds redacted rows, judgments and analyses. Where a rows file still contains benchmark text, the release exporter drops it.

## ATG's message files
| Round | File | SHA-256 | Contents |
|---|---|---|---|
| M28-I (`p3` final) | `HELDOUT_MESSAGES.json` | `1a9c910993b94ad3f03114c34e793012b19691ff1085b598e7e28d3e42894e84` | 66 messages: help, move-on, concept, chatter |
| K (`p4`) | `HELDOUT_M281.json` | `1e199144625dcb810e951f32c209e76e6517568dbcddf2e9039ed488b8c027f6` | 24 chat, 24 wrong-answer, 16 help, 8 concept, 8 move-on; the developer had seen 3 chat and 3 wrong-answer messages before the run (disclosed in the protocol) |
| L (`p5`) | `HELDOUT_M281B.json` | `f4fa5caa6107aad3f559500700677db5823569a002ed4b31a8702f2aa544f660` | same strata, new wording |
| M (`p6`) | `HELDOUT_M281C.json` | `cfd45adf73e86ff9854deca5ae02c5b735e0121638b1d6f85fd8ecef3ea6fbb3` | same strata, new wording; not read before the run |
| N (`p7`) | `HELDOUT_M282.json` | `92ab83cb658eeba67d2ec4f0611509a0555361d3771d768b0c1ef23c5849ec95` | 40 help |
| O (`p8`) | `HELDOUT_M282B.json` | `ce6b534268eab3ef863fa92716034ef9e33efc87841e825e34abb73470ad7f9e` | 40 help, 24 chat |
| FQ (`p9`) | `HELDOUT_M28Q.json` | `b5da1e55be1be252d7609da1dbeb09389f3e1c5fd4883c84b9fe091dda8747ec` | 16 help (11 plain remarks without a question mark or request word), 8 concept (4 per course), 6 full-solution, 6 wrong-answer, 2 chat, 2 move-on. **The developer has not read it**: its shape was checked by counts only, and it was run once (single use) |
After a round the developer read its messages to find defects, so each later round used a new file. A spent file is a development set, never evidence of confirmation. **The FQ file is the exception so far: the developer has not read its wording, before, during or after the run (programs checked its shape and its overlap with other files and printed counts and phrases from other files only). It is now spent and must not be reused as confirmation.** The three round O contexts that showed the direct-explanation defect are such development cases and are replayed in campaign FD for diagnosis only.

## Baselines and arms
| Name | What it is | Fairness |
|---|---|---|
| P0 (selection) | frozen M26/M27 default | same model, limits, curriculum |
| B0 (M28-I) | strong prompted tutor: full exercise pool, independence rules, exercise on screen; **no learner memory** | equal access to exercise pool, hint ladders, calculator, answer guard |
| B1 (M28-I) | the same prompt + an AI-written learner profile of the learner's history in this course, with platform grades | favours B1 over E: it is shown the grades |
| B2 (M28-I) | frozen M27 default (`EDUMAS_PEDAGOGY=m26`) | |
| E (M28-I) | **`p3`** | |
| K, L, M | B = `p3`; E = `p4`, `p5`, `p6` | one file each, same model, limits, controls |
| N, O | B = `p6`; E = `p7`, `p8` | |
| FQ | B = sealed `p6` (the candidate tree at `EDUMAS_PEDAGOGY=p6`, shown identical to the sealed source on 120 scripted scenarios, which is not a live equivalence); E = `p9` | |
Replies were scored by a **coding agent**, blind, not by a teacher; learners are synthetic. Not compared against: commercial tutors, fine-tuned tutoring models, human tutors.

## What each headline number rests on
| Result | Architecture | Data classes | Not comparable with |
|---|---|---|---|
| 55/66 acceptable teaching replies; 4/48 give-aways; 26/30 help routed | **`p3`** (M28-I, 100 contexts) | C (66 ATG messages, synthetic histories) + B (16 outside-course and science items, kept out of the teaching count) | any `p6` result |
| chat 0→20/24; wrong answer 1→20/24; slice 27=27/32 | **`p6` against `p3`** (round M) | C | M28-I (different cohort and reviewer session) |
| style 24 vs 24 (N); 25→33/40 and give-aways 6/40 (O) | `p7`, `p8` against `p6` | C | each other: different message sets |
| 216 trials; stale 15/27 → 0/27 | earlier multi-step workflow, scripted provider | D | the real-model runs |
| 4/4 real-model recovery | `p3` (M28); the final default (M28-F) | D | the 216 trials |
| 90.2 turns/s; 39,813 turns | scripted model | D | any real-model rate |
| AUC 0.726 vs 0.743 | EduMAS state vs running accuracy | A (EdNet) | any tutoring quality result |
