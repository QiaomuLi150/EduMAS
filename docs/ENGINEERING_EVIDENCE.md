# Engineering evidence index

One page to find what was decided, why, against what, and how to check it. It is organised by the seven engineering questions the project set out to answer, not by milestone. Each entry points to the detailed record, `reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md` (D1 to D20), which holds the full problem, alternatives, trade-off, limitations and reversal condition of every decision.

**Scope.** A local research-engineering prototype of a tutor for two introductory courses (mechanics, calculus), evaluated with `Qwen/Qwen3.8-27B-INT4` on synthetic, controlled or benchmark-derived cases and judged by coding-agent reviewers. **No human learning has been measured**, no educator has reviewed the course content, and nothing here is a claim of production readiness.

## How to read the evidence
| Mark | Meaning |
|---|---|
| **E** | the alternatives were built and run on the same cases, with the adoption rule fixed beforehand |
| **M** | measured in isolation (a benchmark, a fault test), not against an alternative design |
| **R** | architectural rationale only; no comparison was run and none is claimed |

**Attribution rule.** A number belongs to the system that produced it and is never carried to another: `p3` results (M28-I) are not `p9` results; `p6` results (M28.1) are not `p9` results. Workloads of different kinds are never pooled into one headline accuracy.

**Data classes.** A real student records (none are in this project) · B external benchmark tasks (MRBench V2, SciBench, EdNet; text stays local) · C controlled or developer-authored learner scenarios · D synthetic infrastructure workloads.

**Reproduction classes** used in every entry:
| Class | Meaning |
|---|---|
| **P1** | reproduces from this repository alone: committed evidence, deterministic or scripted tests |
| **P2** | reproduces after an authorized dataset acquisition (named in the entry) |
| **P3** | needs PostgreSQL and Qdrant (`scripts/m25/native_infra.sh`) but no model |
| **P4** | needs a model server; the committed evidence is the record, a re-run will not give identical text |
| **P5** | historical: the evidence is committed but its restricted inputs are not distributed |

Commands that work in a sanitized copy are in `docs/REPRODUCING.md`. `python scripts/m28/reproduce_analyses.py` prints REPRODUCED, DIFFERENT or SKIPPED (with the reason) for nine analyses; `python scripts/m28/verify_excerpts.py` and `python scripts/m28/figures.py --check` verify the code excerpts and figures of the articles.

Release tags (development repository only; a sanitized copy has no history): `m25` e0e541d · `m26.1` 010b5ff · `m27` 4e9cd13 · `candidate-edumas3-m28` 1395629 (`p3`) · `candidate-edumas3-m28.1` 17058b7 (`p6`) · `candidate-edumas3-m28f` 5e84f22 (`p9`, the shipped default).

---

## Q1. How should an agent acquire reliable evidence about its user?
**D1, D2, D3.** Reading a student's message with rules alone found 1 of 4 answers (F1 0.36). A model reads far better but costs a call per turn and can write things that are not true of the learner.

| | Rules only | Rules + normalisation | Model on every message | Rules first, model if they find nothing (**adopted**) | Model, no validator |
|---|---|---|---|---|---|
| F1 | 0.36 | 0.55 | 0.84 | 0.83 | 0.74 |
| Model calls (96 cases) | 0 | 0 | 96 | **68** | 96 |

- **Adaptive vs always-on.** F1 0.83 vs 0.84 with 28 of 96 calls saved: the difference, −0.01 (95% interval [−0.13, +0.09]), is not distinguishable from zero. **No formal non-inferiority is claimed.** Adaptive is less precise (0.89 vs 0.96) because the rule path skips the model-path validator.
- **Validation.** Planted ineligible statements accepted: 15 of 20 without the validator, 0 of 20 with it; recall fell from 0.91 to 0.75.
- **Mechanism.** The model proposes; code decides what may be written: the sentence must be verbatim, spoken by the learner and not restated problem data. Attempts bind only to the exercise on screen and are graded by the curriculum key; a self-report is never evidence.
- **Code.** `src/edumas/edu/natural.py`, `edu/live_extract.py`, `edu/extract_hybrid.py`. **Revision:** `m25`. **Workload:** 96 live cases (class B/C mix of real tutoring speech and simulated students) plus 20 planted controls, developer-labelled (a second agent agreed on 30).
- **Reproduce.** P4/P1: `reports/EDUMAS3_M25/M25E_RESULTS.md`, `evidence/m25/e/`, `scripts/m25/analyze_e.py`; `scripts/m26/d_check.py` for the post-fix phrasing check. **Limits:** 96 messages, mathematics tutoring, one model.

## Q2. How should an agent maintain persistent knowledge of its user?
**D4, D5, D6, D15, D16.**

- **Carrying history (D4, E).** 12 synthetic histories (10 to 500 turns) × 2 probes, same model, prompt and 1,500-token budget. Acceptable replies out of 24: recent window 18 · retrieval 15 · LLM summary 18 · AI-written JSON profile 22 · typed record 17; tokens 42.9k · 42.5k (+98.9k encoder tokens) · 138.6k · 164.0k · **11.1k**. Retrieval was worst (it fetched old preferences without knowing which was current). A recent window kept a stated preference in 100% of 50-turn histories, 50% at 100 turns, 0% from 500 turns. *The typed record was kept for control and cost, not for quality.* `reports/EDUMAS3_M25/`, `evidence/m25/`.
- **Typed record vs an AI-written profile (D5, E).** Four comparisons on different cohorts, never pooled: M26-P tie 18/18/17 (profile cost 106,927 tokens vs typed 129,657; break-even about one reply per seven stored messages); M26-I controlled cases typed 24/29 vs profile 16/29 (blind safety: the typed arm gave the answer away 4 times, the profile's 2); M27-I (new cases, stricter reviewer) no demonstrated difference (subject 32 vs 28, give-aways 14 vs 6); **M28-I (100 contexts, blind): AI-profile tutor 40/66 vs typed record with the old controller 40/66, a tie** (the profile tutor gave the answer away in 11 of 48 help cases against 6 for the memoryless prompt). M26's gain was not reproduced on new cases. **The universal "15× cheaper" claim was withdrawn.**
- **Course scope (D6, M and R).** 0 cross-learner and 0 cross-course reads in 39,813 scripted turns (class D); per-course delete tests. Not compared with a global design on quality; the model often fails to apply a course-specific preference it was given.
- **Derive state on read (D15, M).** Snapshot 2.4 / 8.7 / 239 ms at 100 / 1,000 / 10,000 interactions against about 1 ms for a stored projection; 0 mismatches in 300 random add/correct/delete checks; the projection was rejected. `evidence/m27/state_profile.json`, `scripts/m27/profile_state.py` (P1).
- **State is an explanation, not a predictor (D16, E retrospective).** EdNet KT1, 5,000 test students, 567,512 predictions: AUC difficulty only 0.722 · EduMAS state 0.726 · BKT 0.726 · PFA 0.736 · running accuracy **0.743**. The state is not a better predictor. `reports/EDUMAS3_M26/EDNET_RESULTS.md`, `scripts/m26/ednet.py` (**P2**: EdNet must be acquired).
- **Memory is not the cause of the instructional gains.** Correct storage and effective use of what is stored are different questions; the M28 improvements came from reading the request and constraining the wording, not from the memory design (`D10`).

## Q3. How should an agent construct task-relevant context?
**D4 (budgeted history), D7 (academic context), D8 (curriculum).**
- **Academic context (D7, E).** 60 questions: correct 54 / 54 / 53 for no retrieval / flat textbook search (`k1`) / graph-expanded (`k2`); replies citing a source 0 / 50 / 49; missing prerequisite surfaced 6/12 (`k1`) vs 8/12 (`k2`); prompt tokens 78k / 146k / 140k. **No claim that retrieval or graph expansion improved final accuracy.** `k1` is optional (traceability), `k2` rejected. `reports/EDUMAS3_M27/`, `evidence/m27/retrieval_latency.json`, `scripts/m27/analyze.py`. Corpus text is not redistributed (P5).
- **Curriculum (D8, M).** Hand-authored content (15 concepts, 61 exercises, not educator-reviewed) is the default; an assisted compiler is scaffolding: concepts P 0.82 / R 0.75 but **prerequisite links P 0.50 / R 0.25**. `scripts/m27/compile_course.py`.
- **M28's finding on context.** The teaching failures were not caused by missing sources or a weak graph: the controller's rules were right in 16 of 16 prerequisite cases once the request was read correctly.

## Q4. When should an agent invoke additional models or tools?
**D11, D12, D2, D7.**
- **One agent first (D11, E).** E2 (12 scenarios): single-agent, fixed multi-agent and selective variants each 10/10; tokens 48.0k / 35.7k / **23.7k (−51%)**. Long units: selective specialists 4/4 = full 4/4 at +14% tokens and about 3× serial latency. Held-out H1 (69 offers): 22/23 vs 23/23. Specialists in live use: teaching accepted 0/4, verifier completed 0/4. Hence the final default is the simplest design that matched the outcomes. `reports/EDUMAS3_M21/`.
- **Verification (D12, E).** Acceptable 44 / 43 / 43 / 43 of 50; escaped critical errors 3 / 1 / 1 / 1; model calls 121 / 115 / 161 / 149: the rule (at least 3 fewer escaped errors) **failed**. Deterministic checks catch 77% of planted faults with 0.6% false alarms and are optional (`EDUMAS_ASSURANCE=det`, off). A model-based check adds about 34% calls for no extra catch.
- **Adaptive extraction (D2)** and **textbook search (D7)** are the other "call only when it pays" decisions (Q1, Q3).
- **Reproduce.** P4 (committed evidence is the record): `reports/EDUMAS3_M27/SELECTIVE_VERIFICATION_RESULTS.md`, `VERIFIER_FAULT_QUALIFICATION.md`, `scripts/m27/fault_qual.py`.

## Q5. How should an educational agent choose its instructional actions?
**D9, D10, D20.** *Evidence belongs to the named level only.*

| Stage | Level | Evidence (class, n) | Outcome |
|---|---|---|---|
| M27 failure | old default `m26` | 13 of 16 help occurrences unacceptable | root cause: help recognised only by a few words |
| M28 selection (40 cases) | P0 to P3 | acceptable P0 15/34, P1 29, P2 25, **P3 31**; give-aways 14/26, 3, 2, **1** | `p3` chosen by the rule fixed in advance |
| **M28-I** (100 fresh contexts, 66 reviewer messages) | `p3` | **55/66 vs 40/66** old default (+15, interval [0.12, 0.33]); prompted tutor 46/66 (interval touches 0, not claimed better); AI-profile tutor 40/66; give-aways **4 vs 17 of 48**; help routed to a hint 26/30 vs 7/30 | adopted. **These numbers belong to `p3`.** |
| M28.1 | `p4`, `p5`, `p6` | `p4` failed (wrong-answer 13/24, bar 18); `p5` failed (regression slice 24 vs 27); **`p6` passed all seven gates**: chat 0→20/24, wrong answer told plainly 1→20/24, slice 27=27/32, give-aways 6→3/40 | `p6` sealed. **The 20/24 results belong to `p6`.** |
| M28.2 | `p7`, `p8` | `p7` style 24 vs 24; `p8` style 25→33/40 but give-aways 6/40 > limit 4 | both rejected, not shipped |
| **M28-F** | `p9` | FQ: 40 contexts per arm vs `p6`; Q1, Q3 to Q9 hold; **Q2 not assessable** (defect in 1 of 16 help contexts); help disclosures 2→1/16, acceptable +2/40 (intervals touch 0) | adopted with the label **"defect not exercised live; the effect rests on the scripted reproducers"** |

- **Deterministic controller (D9, E).** Blind give-aways 2 (typed record + controller) vs 10 (AI profile) vs 6 (typed record, model decides); the three arms tie on the automatic grade.
- **Remaining weaknesses, visible in FQ in both arms:** permitted full solutions given 2 of 6, concept questions during an open exercise acceptable 3 to 4 of 8, one hint-route reply that discloses the answer. **The guard is lexical (D20)** and is not claimed to prevent indirect disclosure: the automatic detector found 3 give-aways where the blind reviewer found 10 (M26-I).
- **Code.** `src/edumas/edu/instruct.py` (one switch, `EDUMAS_PEDAGOGY`, default `p9`), `edu/natural.py`, `edu/policy.py`, `edu/context.py`. **Reproduce.** P1: `python -m pytest -q tests/test_m28f_p9.py tests/test_depth_preference_reaches_the_prompt.py`; `python scripts/m28/reproduce_analyses.py` (rounds K, L, M, N, O, FD, Q; I and P need MRBench V2, **P2**); `python scripts/m28/sealed_diff.py` (development repository: needs the sealed tag). P4 for any re-run of a live round. Article C and `reports/EDUMAS3_M28/FINAL_DEFECT_QUALIFICATION_RESULTS.md`.

## Q6. How should stateful agents recover from failures and changing user information?
**D13, D14 (and the durable path of `src/edumas/runtime.py`, `durable.py`, `admission.py`).**

| Policy | One reply | Duplicates | Stale after a correction | Redundant calls (mean) | Recovery P50 / P95 |
|---|---|---|---|---|---|
| R0 naive retry | 48/54 | **6** | 0/27 | 1.89 | 0.62 / 0.66 s |
| R1 fenced full restart | 54/54 | 0 | 0/27 | 1.56 | 1.82 / 1.85 s |
| R2 checkpoint resume | 54/54 | 0 | **15/27** | 0.33 | 1.77 / 1.85 s |
| **R3 checkpoint + state version (adopted)** | 54/54 | 0 | 0/27 | 0.72 | 1.79 / 1.84 s |

- **Workload.** 216 trials: 9 kill points × 4 policies × a correction during the outage or not × 3 repetitions; PostgreSQL 16, real processes killed with `SIGKILL`, a **scripted provider and a three-step workflow from the earlier multi-agent design**, not the single-agent path the product ships now. Class D. The numbers measure the recovery protocol, not a model.
- **Real model, shipped path.** Four fault cases (kill, preference change, deletion, frozen worker past its lease) pass at `m26`, `p3` and, in M28-F, at the final default `p9` (`evidence/m28/fr/recovery.json`: 1 reply, replanned once, 0 replies, 1 reply with the stale worker fenced). Four runs are a demonstration, not a rate.
- **Reproduce.** P3: `scripts/m25/native_faults.py` with `scripts/m25/native_infra.sh` (`reports/EDUMAS3_M25/NATIVE_RELIABILITY_REPORT.md`); the committed evidence is `evidence/m25/reliability/`. P1: `python -m pytest -q tests/test_m14c_process.py tests/test_m23_durable.py tests/test_m26_stale_learner_state.py`. The process-death test now uses a long lease and an injected clock (`RELIABILITY_CLOSURE_REPORT.md`).
- **Publication-time concurrency (closed for durable turns).** Every learner-state write and erasure takes the learner's row lock, and the publication takes it before re-checking the version, so on PostgreSQL a concurrent write is either seen by the check or ordered after the reply. Forced interleavings: `tests/test_publication_freshness_pg.py` (P3), with controls that show the stale reply without the lock. Open: the non-durable path has no publication check; no load or multi-host test.
- **Limits.** Process faults only: no host or disk failure, network partition, database failover or multi-host test. Deletion is logical erasure; a deletion is not reported complete while a vector write for that learner might still be in flight.

## Q7. How should a personalised system scale across users, courses and histories?
**D17, D18, D19, D15, D6.** Five questions kept apart:
| Question | Measured | Not measured |
|---|---|---|
| Application and database throughput | 90.2 turns/s peak at 25 clients on one 4-CPU PostgreSQL with a **scripted** model; 39,813 turns, 0 failures, 0 isolation violations; a per-concept read defect took a 10,000-concept turn from 6.9 s to 132 ms | |
| Model serving | one-at-a-time real-model turns at `p3`: median 8.5 s, P95 32.5 s on a loaded shared host | **real-model concurrency** |
| Long histories | state derived on read: 239 ms at 10,000 interactions (D15) | beyond that |
| Curriculum preparation | compiler scaffolding only (D8) | educator review |
| Public multi-user security | demo identity is a server-side token, not authentication | real authentication and authorization |

Admission control: 93 tests; about 22 turns/s per process ceiling against a model-limited rate more than 100× lower (D18). **Scripted-provider throughput is never converted into a supported number of students.** `reports/EDUMAS3_M28/PRODUCTION_CAPACITY_AND_SCALABILITY.md`; scale-out is a **proposal**, not built.

---

## Where each result stands
| Result | Class | Reproduction class |
|---|---|---|
| Extraction F1 and calls (D1, D2) | E | P4 (record committed) |
| Memory representations (D4), typed vs profile (D5) | E | P4 / P5 |
| Isolation, state-on-read, throughput (D6, D15, D17) | M | P1 / P3 |
| Academic retrieval (D7) | E | P5 (corpus not distributed) |
| Teaching evolution (D10) | E | P1 for M28-F analyses and tests; P2 for rounds I and P; P4 for re-runs |
| Recovery trials (D13, D14) | E (scripted) | P3 |
| Real-model recovery and browser at `p9` | demonstration | P4 (`evidence/m28/fr/`) |
| Predictive comparison (D16) | E retrospective | P2 (EdNet) |

**Decisions with no comparison (R):** the choice of SQLite/PostgreSQL/Qdrant/files (D19, partly M), the single-host design (D17 scale-out), the role of the answer guard (D20, M). No experiment is implied for them.
