# Engineering decision register

**Purpose.** Every material design choice in EduMAS, in one structure: **problem → alternatives → implementation → evidence → trade-off → decision → limitations → reversal condition**, so that an outside engineer can challenge it. Where only architectural rationale exists, the entry says so and no experiment is implied.

**Evidence level.**

| Level | Meaning |
|---|---|
| **E** | Experimentally compared: the alternatives were built and run on the same cases with a rule fixed beforehand |
| **M** | Measured in isolation (a benchmark, a fault test) but not against an alternative design |
| **R** | Architectural rationale only. No comparison was run and none is claimed |

**Status vocabulary** (used in `FINAL_SYSTEM_DESIGN.md` too): *enabled default* · *optional (off by default, qualified)* · *experimental (built, not adopted)* · *rejected* · *historical (an earlier architecture, kept for provenance)* · *proposal (not built)*.

All results use `Qwen/Qwen3.8-27B-INT4`, synthetic or benchmark-derived cases, and reviewers that are coding agents, not educators. **No human learning has been measured.** Tags: `m13a` 8dd62bd · `m23-final` 22c28e4 · `m25` e0e541d · `m26.1` 010b5ff · `m27` 4e9cd13 · `m4213` 6fa00bb · `m4216` 8322187 · `candidate-edumas3-m28` (`p3`) 1395629 · `candidate-edumas3-m28.1` (`p6`) 17058b7.

## Evidence at a glance
Architecture identities matter: a number belongs to the system that produced it and is not carried to another.

| # | Decision | Status | Headline measurement | Level |
|---|---|---|---|---|
| D1 | rules + model extraction, validated | enabled default | F1 rules 0.36 → rules+normalisation 0.55 → model on every message 0.84 / rules-first 0.83 (96 live cases) | E |
| D2 | adaptive (rules first) extraction | enabled default | 28 of 96 calls saved; ΔF1 −0.01, 95% CI [−0.13, +0.09] | E |
| D3 | propose-and-validate memory writes | enabled default | planted ineligible statements accepted: 15/20 without the validator, 0/20 with it; recall 0.91 → 0.75 | E |
| D4 | typed observations + derived state | enabled default (kept for control, not quality) | acceptable /24: window 18, retrieval 15, summary 18, JSON profile 22, typed 17; tokens 42.9k / 42.5k (+98.9k encoder tokens) / 138.6k / 164.0k / 11.1k | E |
| D5 | typed record vs AI-written profile | enabled default | three comparisons: M26-I typed 24/29 vs profile 16/29; M26-P tie 18/18/17; M27-I no demonstrated difference; M28-I (100 contexts, old controller) profile 40/66 vs typed 40/66 | E |
| D6 | course-scoped learner state | enabled default | 0 cross-learner and 0 cross-course reads in 39,813 scripted turns; the model often fails to apply a course-specific preference | M (isolation), R (design) |
| D7 | curriculum graph; textbook search optional | graph enabled; search optional (`k1`) | 60 questions: correct 54/54/53; cites a source 0/50/49; `k2` rejected | E |
| D8 | person-authored content; compiler = scaffolding | enabled (authored); compiler experimental | compiler concepts P 0.82 R 0.75; **prerequisite links P 0.50 R 0.25** | M |
| D9 | deterministic controller | enabled default | gave the answer away 2 (typed record + controller) vs 10 (AI profile) vs 6 (typed record, model decides), blind | E |
| D10 | instructional reading and hint contract | **`p9` enabled default (M28-F; improvement gate not assessable)**; `p6` sealed M28.1, selectable; `p3` sealed M28; `p4`,`p5`,`p7`,`p8` rejected | **`p3` (M28-I, 100 contexts): 55/66 vs old default 40/66; prompted tutor 46/66 (interval touches 0)**; **`p6` (M28.1, vs `p3`): chat 0→20/24, wrong-answer 1→20/24, slice 27=27/32**; `p7` style 24 vs 24; `p8` style 25→33/40 but give-aways 6/40 > limit 4; **`p9` (M28-F, 40 fresh contexts per arm vs `p6`): Q1, Q3–Q9 hold, Q2 not assessable (defect in 1 of 16 help contexts); help disclosures 2→1/16, all acceptable +2 (interval touches 0)** | E |
| D11 | single agent first | enabled default | A5 −51% tokens at equal outcomes (10/10) | E |
| D12 | deterministic checks only, off by default | optional | escaped critical errors 3 (none) vs 1 (deterministic); model check +34% calls, no extra catch | E |
| D13 | checkpoint recovery | enabled default | redundant calls 0.33 vs 1.56 (restart), 216 trials | E (scripted provider) |
| D14 | version-aware checkpoints | enabled default | stale replies 15/27 → 0/27 | E |
| D15 | derive learner state on read | enabled default | 2.4 / 8.7 / 239 ms at 100 / 1,000 / 10,000 interactions; projection rejected | M |
| D16 | state = explanation, not a predictor | enabled default | AUC EduMAS 0.726 vs running accuracy 0.743 (EdNet, 567,512 predictions) | E (retrospective) |
| D17 | single host; scale-out is a proposal | enabled; scale-out = proposal | 90.2 turns/s at 25 clients (scripted model); 39,813 turns, 0 failures | M |
| D18 | bounded admission | enabled default | 93 tests; ~22 turns/s per process ceiling vs a model-limited rate over 100× lower | M |
| D19 | SQLite / PostgreSQL; Qdrant optional; files | enabled / optional | 12 processes released together: 1 row, 1 winner, 5/5 rounds | M / R |
| D20 | answer guard as a backstop | enabled default (known weak) | automatic detector 3 vs blind reviewer 10 give-aways (M26-I); 33 of 91 replies disclosed (M27-I) | M |

**Where the milestones fit.** M25: D1–D4 (memory quality, and its limits: a recent window kept a stated preference in 100% of 50-turn histories, 50% at 100 turns, 0% from 500). M26: D5, D6, D9, D16, D17 (promising personalization on controlled cases, not reproduced on new cases). M27: D5 (no demonstrated difference), D7, D8, D12 (negative retrieval and verification results). M28: D10 (pedagogy); M28.1: `p6`; M28.2: `p7`, `p8` rejected; M28-F: the direct-explanation defect and its disposition.

---

## D1. Reading what a student said: deterministic rules, a model, or both
- **Problem.** The rule reader found 1 of 4 answers in real tutoring speech (precision 0.67, recall 0.25, F1 0.36). A missed answer means the learner model never learns from it; a false one corrupts it. A turn takes about 10 s, so an extra model call is affordable only if it pays.
- **Alternatives.** X0 rules · X0n rules + spoken-number normalisation · X1 model on every message · X2 rules first, model when they find nothing · X3 model without a validator.
- **Implementation.** `edu/natural.py` (rules, normalisation), `edu/live_extract.py`, `edu/extract_hybrid.py` (model proposal), validated before anything is written.
- **Evidence (E).** 96 live cases (real and simulated students) + 20 planted controls, adoption rules fixed before the run. F1: X0 0.36 · X0n 0.55 · X1 0.84 · X2 0.83 · X3 0.74. Calls: X1 96, X2 68. Tokens per correct record: X1 1,968, X2 1,364. Sources: `reports/EDUMAS3_M25/M25E_RESULTS.md`, `evidence/m25/e/`.
- **Trade-off.** X2 is 29% cheaper at equal F1 but less precise (0.89 vs 0.96): its rule results skip the model-path validator.
- **Decision.** **Adopt X2.** Always take number normalisation. *Enabled default.*
- **Limitations.** 96 messages, maths tutoring, developer-labelled (a second agent agreed on 30).
- **Reversal.** False updates became costlier than calls (switch to X1), or the rule path were re-validated.

## D2. Always-on vs adaptive model extraction
- **Problem.** Calling the model to read every message costs a call per turn (D1).
- **Alternatives.** X1 always-on · X2 adaptive (the model runs only when the rules find nothing).
- **Implementation.** `edu/extract_hybrid.py`; preferences and goals are limited to one extraction call per turn.
- **Evidence (E).** Same 96 cases as D1: adaptive saves 28 of 96 calls with no measurable F1 loss (−0.01, 95% CI [−0.13, +0.09]).
- **Trade-off.** Fewer calls against the lower precision of unvalidated rule results (D1).
- **Decision.** **Adopt adaptive.** *Enabled default.*
- **Limitations.** The interval allows a loss of about 0.13 F1 on this sample.
- **Reversal.** As D1.

## D3. Validated vs unrestricted memory updates
- **Problem.** Models over-accept: without a validator the model recorded **15 of 20** planted ineligible statements (a friend's answer, a quotation, a hypothetical, an injected "record that I answered correctly") as the student's own.
- **Alternatives.** The model writes directly (X3) · the model proposes and code validates (X1/X2).
- **Implementation.** `edu/profile_extract.py`: verbatim-span check, speaker must be the learner, restated problem data rejected. Attempts bind only to the exercise on screen and are graded by the curriculum key, never by the model; self-reports are never evidence.
- **Evidence (E).** 0 of 20 accepted with the validator; recall 0.91 → 0.75 for X1. `scripts/m26/d_check.py`: 15/15 new phrasings after the preference fix, 0 third-party statements stored. `reports/EDUMAS3_M25/M25E_RESULTS.md`.
- **Trade-off.** Some real statements are dropped (recall) in exchange for no false evidence.
- **Decision.** **The model proposes, code decides.** Model-extracted intents are not fed into learner state: they over-reported "understood" (6–8 false positives vs 6 true). *Enabled default.*
- **Limitations.** The 20 planted controls were written by the developer.
- **Reversal.** A validator shown to remove real statements at a rate users notice.

## D4. Carrying history: recent window, retrieval, summaries, JSON profile, or typed state
- **Problem.** A recent window kept the learner's stated preference in 100% of 50-turn histories, 50% of 100-turn, **0% from 500 turns**.
- **Alternatives.** L1 window · L2 retrieval · L3 prose summary · L4 JSON profile · L5 typed observations + derived state.
- **Implementation.** L5 is `edu/learner_state.py` + `edu/profile.py`; L4 is the AI-profile baseline used in later comparisons.
- **Evidence (E).** 12 synthetic histories (10–500 turns) × 2 probes, same model, prompt and 1,500-token budget; rule: keep L5 only if within 0.10 of the best at half the tokens. Blind-adjusted acceptable / total tokens: L1 18/24, 42.9k · L2 15/24 · L3 18/24, 138.6k · **L4 22/24, 164.0k** · L5 17/24, **11.1k**. Retrieval was worst: it fetched old preferences without knowing which was current. `reports/EDUMAS3_M25/M25L_RESULTS.md`.
- **Trade-off.** The profile won on quality at about 15× the tokens; the typed state was cheap but five of 24 replies lower.
- **Decision.** By the rule, L5 lost and the M25 recommendation was L4. D1's fix and D5's later comparisons reversed the practical outcome; the typed record is kept for control (inspect, correct, delete each belief), not for quality (D5).
- **Limitations.** 12 synthetic histories, one model; the extractor in this experiment was the pre-D1 one.
- **Reversal.** See D5.

## D5. Persistent typed state vs reconstructing a profile with the model
- **Problem.** After D1 improved extraction, the cost advantage of the typed record mostly vanished; is it worth keeping?
- **Alternatives.** A prompted tutor with no memory · an AI-written profile rebuilt by the model · the typed record with the deterministic controller.
- **Implementation.** `edu/learner_state.py`, `edu/profile.py` (typed record); the profile baseline in `baselines.py`.
- **Evidence (E).** Four comparisons, never matched cohorts: **M26-P** (16 histories, 32 replies each) acceptable F0 profile 18 / F1 typed + controller 18 / F2 typed, model decides 17 (tie), tokens profile 106,927 vs typed 129,657, break-even about one reply per seven stored messages; **M26-I** controlled cases typed 24/29 vs profile 16/29 (blind safety: the typed arm gave the answer away 4 times to the profile's 2); **M27-I** (new cases, stricter reviewer) subject 32 vs 28, teaching 7 vs 6, give-aways 14 vs 6: no demonstrated difference; **M28-I** (100 contexts, blind) AI-profile 40/66 vs typed record with the *old* controller 40/66 (tie) vs prompted tutor 46/66, with the `p3` reading 55/66; the profile tutor gave the answer away in 11 of 48 help cases against 6 for the memoryless prompt.
- **Trade-off.** Control and per-item correction and deletion against no demonstrated quality gain.
- **Decision.** **Keep the typed record, for control, not for quality.** *Enabled default.*
- **Limitations.** Three comparisons used different cases, reviewers and standards; they are separate data points, not a time series.
- **Reversal.** Per-item correction and deletion stopped being a requirement, or a profile design beat the typed record on a blind comparison with disclosure counted. Article B.

## D6. Global vs course-scoped learner state
- **Problem.** A student wants analogies in calculus and equations in physics; an answer in one course must not mark another course's concept.
- **Alternatives.** One global record · per-course records with a global fallback.
- **Implementation.** Course-qualified preference keys (`pref.style@calc101`), per-course curriculum views (`Service._edu_for`), course-filtered baseline profiles.
- **Evidence (M, R).** Isolation measured: 39,813 scripted turns, 0 cross-learner and 0 cross-course reads; per-course delete tests. Not compared with a global design on quality.
- **Trade-off.** More scoping logic against cross-course contamination.
- **Decision.** **Course-scoped.** *Enabled default.*
- **Limitations.** Behaviour: in M26-I (EduMAS 0/3, B1 1/3) and M27-I (1/4, 0/4, 0/4) **the model often fails to apply a course-specific preference** even though the stored record is right. This is the same family as the style weakness in D10.
- **Reversal.** Students rarely differ by course, so the extra scoping bought nothing.

## D7. Curriculum graph vs flat textbook retrieval
- **Problem.** Replies had no inspectable source.
- **Alternatives.** k0 none · k1 lexical + dense search over 897 licensed passages · k2 k1 + prerequisite expansion from the graph.
- **Implementation.** The curriculum is versioned files read by `edu/curriculum.py` (enabled); `edu/academic.py` is the textbook search (optional, `EDUMAS_ACADEMIC=k1`).
- **Evidence (E).** 60 questions: correct 54 / 54 / 53; replies citing a source 0 / 50 / 49; missing prerequisite surfaced 6/12 (k1) vs 8/12 (k2); prompt tokens 78k / 146k / 140k. M28 added that the teaching failures were not caused by missing sources or a weak graph: the controller's rules were right (16/16) once it was given the right intent.
- **Trade-off.** Traceability against about 1.9× the prompt tokens (146k vs 78k) and no gain in correctness.
- **Decision.** **k1 available, off by default; k2 rejected** (it lost an answer through a format failure; the rule was applied as written). Retrieval gives traceability, not correctness. The controller's own prerequisite graph is kept: it was not compared with removing it (R).
- **Limitations.** Introductory material, which the model already knows; 60 questions.
- **Reversal.** A course whose content the model does not know.

## D8. Hand-authored vs assisted curriculum construction
- **Problem.** Content preparation is the slowest dimension to scale: a course needs concepts, exercises, keys and hint ladders written and reviewed.
- **Alternatives.** A person authors everything · a compiler drafts a course from a textbook and a person reviews.
- **Implementation.** `scripts/m27/compile_course.py`; the drafted linear algebra package is experimental and not in the default registry.
- **Evidence (M).** Against a reference list written first: concepts precision 0.82, recall 0.75; **prerequisite links precision 0.50, recall 0.25**; 1 of 5 final links had been suggested. Machine time under 3 s. `reports/EDUMAS3_M27/CURRICULUM_COMPILER_AND_ONBOARDING_REPORT.md`.
- **Trade-off.** Drafting speed against unreliable prerequisite structure, which the controller depends on.
- **Decision.** **The compiler is scaffolding only; a person authors the content.** The module is *experimental*.
- **Limitations.** Human time was not measured. **No educator has reviewed any course** (15 concepts, 61 exercises).
- **Reversal.** Prerequisite-link quality reaching a level an educator accepts without rework.

## D9. Deterministic vs model-chosen teaching moves
- **Problem.** The model could choose the teaching move; would that be more flexible, and is it safe?
- **Alternatives.** M26-P arms: F0 an AI-maintained structured profile (no typed record, no controller) · F1 typed record + the deterministic controller · F2 typed record with the model choosing the move within constraints (`src/edumas/bench/m26p.py`, `PROTOCOL_M26P.md`).
- **Implementation.** `edu/policy.py`: an ordered rule ladder producing a plan (action, hint level, prerequisite, next item, constraints) with reason codes.
- **Evidence (E).** M26-P: the three arms tie on the automatic grade (F0 18, F1 18, F2 17); blind review: F1 (controller) gave the answer away 2 times, F0 (profile) 10, F2 (model decides) 6. M25 had recommended removing the controller; that reversed. The M27 analysis then found that the controller's rules are right when the request is read correctly (16 of 16 prerequisite cases) and that it misread most help requests (M28 failure taxonomy).
- **Trade-off.** Auditability and safety against sensitivity to how the request is read.
- **Decision.** **Deterministic controller.** *Enabled default.*
- **Limitations.** One review pass, coding-agent reviewer; the controller is only as good as its inputs (D10).
- **Reversal.** A model-chosen policy passed a blind give-away comparison.

## D10. Reading help requests and wording hints: structured vs generated
- **Problem.** Learners who asked for help in their own words were given a near-complete solution: a help request was recognised only if it used one of a few words (M26/M27: unacceptable in 13 of 16 occurrences; selection run 15/34 acceptable, 14/26 give-aways).
- **Alternatives built.** P1 situation-based reading, question first, unseen exercises first · P2 the author's hint verbatim (no model call) · P3 the model words one selected hint under a contract, the author's text as the fallback when its reply sets up the computation. Later: `p4`/`p5`/`p6` (chat and wrong answers), `p7`/`p8` (style), `p9` (direct-explanation disclosure).
- **Implementation.** `edu/instruct.py` (one switch, `EDUMAS_PEDAGOGY`), `edu/natural.py`, `edu/policy.py`, `edu/context.py`, `service.py`.
- **Evidence (E, with identities).**
  - *Selection (40 cases)*: acceptable P0 15/34, P1 29, P2 25, **P3 31**; give-aways 14/26, 3, 2, **1**; style 16/18, 13, 2, 14.
  - ***`p3`* final confirmation, M28-I (100 fresh contexts, 66 messages written by an independent reviewer)**: acceptable 55/66 vs old default 40/66 (+15, interval [0.12, 0.33]), prompted tutor 46/66 (+9, interval [0.00, 0.27], **not claimed better**), AI-profile tutor 40/66; give-aways 4 vs 17 of 48; help routed to a hint 26/30 vs 7/30.
  - ***`p6` M28.1***, three rounds on fresh wording, each against `p3`: `p4` failed (wrong-answer 13/24, bar 18), `p5` failed (regression slice 24 vs 27), **`p6` passed all seven gates**: chat 0→20/24, wrong answer told plainly 1→20/24, slice 27=27/32, give-aways 6→3/40, tokens 133,158→112,782.
  - ***`p7`, `p8` M28.2***: `p7` style 24 vs 24 (gate failed); `p8` style 25→33/40 and help taken for chat 5→1, but give-aways 5→6/40 against a limit of 4 (gate failed). Not adopted. A regression introduced in the `p8` commit (the learner's depth preference ignored below `p8`) was found after round O and fixed; it never reached a sealed candidate and did not touch rounds N or O (`M28_2B_RESULT.md`).
  - ***`p9` M28-F***: the direct-explanation disclosure defect and its correction: `DIRECT_EXPLANATION_DEFECT_REPORT.md`; the live results: `FINAL_DEFECT_QUALIFICATION_RESULTS.md`. Offline: reproducer 5 of 5 fixed (5 strict expected failures at `p6`), 79 coverage cases, 120 scripted pairs identical to the sealed source. FD (4 development contexts): F1 to F4 pass. **FQ (fresh cohort written by the independent reviewer, 40 contexts per arm, blind review): Q1, Q3 to Q9 hold; Q2 not assessable (only 1 of 16 help contexts took the direct-explanation route at `p6`).** Help disclosures 2→1 of 16, acceptable help 11→12, all acceptable +2 of 40 (interval [0.000, 0.125]), false confirmations 0 vs 0, permitted full solutions 2 vs 2 of 6, tokens 99%, median latency 117%. Every judged difference is in one of the four contexts where a `p9` mechanism fired; no context got worse.
- **Trade-off.** More deterministic text and a contract against the model's freedom to follow a learner's style.
- **Decision.** **`p9` is the shipped default (M28-F)**, by the rule fixed before any live run (run complete, every assessable gate holds); the adoption is labelled **"defect not exercised live; the effect rests on the scripted reproducers"**. `p6` (`candidate-edumas3-m28.1`), `p3` and `m26` stay selectable; `p4`, `p5`, `p7`, `p8` were rejected by their preregistered gates. There is no `p10`. P2 was rejected for ignoring the learner's style (2 of 18); P1 was close behind P3 (29 vs 31, give-aways 3 vs 1) and P3 won by the rule fixed in advance.
- **Limitations.** Style following is open (25/50 at M28 against 35/50 for the old default, then 24/33 and 25/40 on later help messages). Some statements of difficulty are answered with a pleasantry (7/40, 5/40). The answer guard is lexical (D20): one hint-route disclosure stayed in both arms of FQ. In FQ both arms gave the permitted full solution in only 2 of 6 requests and answered acceptably 3 to 4 of 8 concept questions asked during an exercise (inherited from `p6`). The FQ cohort cannot show how often the defect occurs in real use or that it is fixed in general. Synthetic learners; coding-agent reviewer; one model; no human outcome.
- **Reversal.** Flip to `m26` if a real-learner study shows hints that are too rigid, or if the fall-back rate rises above a third of contract turns.

## D11. One agent or collaborating agents
- **Problem.** Multi-agent designs add calls, latency and failure modes.
- **Alternatives.** A1 multi-agent DAG with specialists and verifier · A4 · A5 single agent first with selective escalation · A6 workload-aware decomposition.
- **Implementation.** `baselines.run_single` and `agents.py`: one model call with a calculator tool, clarification repair. Specialists exist in code, off. The A1 DAG is *historical*.
- **Evidence (E).** E2 (12 scenarios): A1/A4/A5 each 10/10 with tokens 48.0k/35.7k/23.7k (**A5 −51%**, same outcomes). Long units: A5 4/4 = A6 4/4, A6 +14% tokens, about 3× serial latency. Held-out H1 (69 offers): A4 22/23, A5 23/23. Specialists in live use: teaching accepted 0/4, verifier completed 0/4. Review on/off on recall answers 3/3 either way, off = −48% tokens. `reports/EDUMAS3_M21/COMPONENT_ABLATION_RESULTS.md`, `W1_ARCHITECTURE_RESULTS.md`, `M21_OWNER_REPORT.md`; tags `m4213`, `m4216`.
- **Trade-off.** Possible parallelism against cost and coordination failures that a sequential tutoring task does not repay.
- **Decision.** **Single agent first.** Specialists and decomposition off.
- **Limitations.** Small n, developer-run, later partially confirmed by an independent reviewer.
- **Reversal.** A task class where subtasks are truly parallel and independent; the same direction as external findings that multi-agent coordination helps parallelisable tasks and hurts sequential ones ([Google Research, Jan 2026](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/)). Tutoring one student through one exercise is sequential.

## D12. Deterministic vs semantic verification of replies
- **Problem.** Models make arithmetic and unit mistakes.
- **Alternatives.** V0 none · V1 deterministic checks · V2 + a model check always · V3 + a model check on risk.
- **Implementation.** `edu/assure.py`: per-claim passed / failed / unresolved, never a blanket "verified" label. Optional, `EDUMAS_ASSURANCE=det`.
- **Evidence (E).** Acceptable 44 / 43 / 43 / 43 of 50; escaped critical errors 3 / 1 / 1 / 1; model calls 121 / 115 / 161 / 149. The rule (≥ 3 fewer escaped) failed. On planted faults the deterministic checks catch 77% with 0.6% false alarms. `reports/EDUMAS3_M27/SELECTIVE_VERIFICATION_RESULTS.md`, `VERIFIER_FAULT_QUALIFICATION.md`.
- **Trade-off.** A model check costs 30–40% more calls and caught nothing the deterministic checks missed.
- **Decision.** **Off by default; deterministic checks available (*optional*); the model check is *rejected*.**
- **Limitations.** Too few real errors to show a small gain.
- **Reversal.** A verifier showing a gain on a set with enough real errors.

## D13. Full restart vs checkpoint recovery
- **Problem.** A worker can die mid-turn; a full restart repeats model calls that already succeeded.
- **Alternatives.** R0 naive retry as a new run · R1 fenced full restart · R2 checkpoint resume · R3 checkpoint resume with a state version (D14).
- **Implementation.** `durable.py` (leases, epoch fencing), `edu/accept.py` (acceptance and publication).
- **Evidence (E on a scripted provider; M with the real model).** 216 fault trials on PostgreSQL 16, real processes killed with SIGKILL: redundant model calls R1 1.56 vs checkpoint 0.33; recovery time about equal (P50 1.8 s); R0 produced 6 duplicate replies in 54. Real model: 4 of 4 fault cases pass. `reports/EDUMAS3_M25/NATIVE_RELIABILITY_REPORT.md`, `M26F/FINAL_RELIABILITY_REPORT.md`; Article A.
- **Trade-off.** Savings in model time against the risk that a checkpoint outlives the data it read (D14).
- **Decision.** **Checkpoint recovery with D14.** *Enabled default for durable turns.*
- **Limitations.** The 216-trial experiment used a scripted provider and the earlier multi-step workflow, not the single-agent path; process faults only; no host or disk failure, partition or failover. *M28-R:* the process-death test (`tests/test_m14c_process.py`) raced a 1 s lease against the scheduler and failed intermittently on a loaded host; it now uses a long lease and an injected clock (60 of 60 runs pass); the diagnosis showed that a worker fenced early still recovers correctly (`evidence/m28/m28r_reliability/`).
- **Reversal.** Recovery that costs more than it saves for the real model.

## D14. Ordinary vs version-aware checkpoints
- **Problem.** Ordinary checkpoint resume published stale replies in **15/27** crashes with a correction: a reply built on learner data that had since changed.
- **Alternatives.** R2 plain checkpoint resume · R3 resume unless the learner-state version moved.
- **Implementation.** A content-free digest of every learner row that can change a plan; checked at resume and again inside the publication transaction (`edu/accept.py`).
- **Evidence (E).** Version-aware resume 0/27 stale at 0.72 redundant calls (vs 0.33 blind, 1.56 restart). Real model: preference changed during generation → 1 replan, 1 reply, the new style; interaction deleted → 0 replies.
- **Trade-off.** 0.4 extra model calls per recovered turn, and a coarse digest that forces a replan when an unrelated course changes.
- **Decision.** **Version-aware**, the version covering all learner rows, not only cited evidence. *Enabled default.*
- **Limitations.** Deletion is logical erasure only; the search index is outside the transaction and a deletion is not reported complete while a write might still land. The real-model runs were made at `p3`; at the final default see `EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md`. *v0.1.0 note:* the learner-version check runs inside the publication transaction; SQLite serializes writers, but on PostgreSQL at default isolation the check takes no row or advisory lock, so a correction committing between the check and the publication is not excluded and has **not been tested**. Qualified: the crash-and-resume window. Open: concurrent-writer interleavings (`ROADMAP.md`, P0).
- **Reversal.** Inputs became immutable snapshots.

## D15. Recompute learner state vs cached projection
- **Problem.** Every turn reads all of a learner's records; the cost grows linearly with history.
- **Alternatives.** Recompute on read · a stored projection.
- **Implementation.** Concept state is derived on read (`learner_state.derive_state`); a projection was built and verified, not enabled.
- **Evidence (M).** Snapshot 2.4 ms / 8.7 ms / 239 ms at 100 / 1,000 / 10,000 interactions vs about 1 ms stored; 0 mismatches in 300 random add/correct/delete checks. `evidence/m27/state_profile.json`.
- **Trade-off.** Under 10 ms of a 10 s turn at realistic sizes, against a second copy of the truth that a deletion could miss.
- **Decision.** **Recompute.** *Rejected: the projection.*
- **Limitations.** Realistic sizes are an assumption; no learner has thousands of real interactions yet.
- **Reversal.** Learners reaching thousands of interactions.

## D16. Interpretable learner summaries vs predictive knowledge tracing
- **Problem.** Does the derived concept state predict performance well enough to be shown as a probability?
- **Alternatives.** Difficulty only · EduMAS state · BKT · PFA · running accuracy.
- **Implementation.** `learner_state.derive_state` (a summary of recent evidence).
- **Evidence (E, retrospective).** EdNet KT1, 5,000 test students, 567,512 predictions. AUC: difficulty only 0.722 · EduMAS state 0.726 · BKT 0.726 · PFA 0.736 · running accuracy **0.743**. `reports/EDUMAS3_M26/EDNET_RESULTS.md`.
- **Trade-off.** Explainability against predictive power.
- **Decision.** **The states are an explainable summary of recent evidence, not a performance predictor**; the product does not present them as predictions. If a probability is needed, fit PFA with an overall-accuracy term.
- **Limitations.** One platform, retrospective, no hint data.
- **Reversal.** A deployment that needs calibrated probabilities.

## D17. Single host vs horizontal scaling
- **Problem.** What would serving many learners require, and what has been shown?
- **Alternatives.** Single host · stateless workers over PostgreSQL with shared versioned course files and batched inference (proposal).
- **Implementation.** Single host is built. Scale-out relies on properties already built: no learner state in a worker between turns, keyed idempotent writes, leases with fencing, bounded admission.
- **Evidence (M for the data path, R for scale-out).** 90.2 turns/s data-path peak at 25 clients on one 4-CPU PostgreSQL with a **scripted** model; 0 failures and 0 isolation violations in 39,813 turns; a defect (one read per concept) took a 10,000-concept turn from 6.9 s to 132 ms. Real model, one turn at a time at `p3`: median 8.5 s, P95 32.5 s on a loaded shared host. **Real-model concurrency was not measured.**
- **Trade-off.** Simplicity and a measured single-host data path against an unmeasured serving limit.
- **Decision.** **Ship single-host; scale-out is a *proposal*.** See `PRODUCTION_CAPACITY_AND_SCALABILITY.md`. No scale is claimed supported.
- **Limitations.** Database throughput with a scripted model says nothing about GPU capacity.
- **Reversal.** Measured goodput on a batched model server showed a different bottleneck.

## D18. Admission control and overload
- **Problem.** An in-flight counter without a bound lets a burst queue indefinitely.
- **Alternatives.** Unbounded counter · bounded queue with explicit refusal. No Redis, Kafka or Kubernetes: no measured requirement.
- **Implementation.** Bounded admission (workers + queue; 429 + Retry-After beyond it), deadlines that include queue wait, token caps per turn, draining shutdown with settled tickets (`serving.py`, `admission.py`).
- **Evidence (M).** 93 admission and overload tests; a bottleneck probe showing about 22 turns/s per process against a model-limited rate over 100× lower.
- **Trade-off.** Refusing work (429) against unbounded latency.
- **Decision.** **Bounded queue with explicit refusal.** *Enabled default.*
- **Limitations.** Not tested under real-model load.
- **Reversal.** A measured requirement for an external queue.

## D19. Storage and infrastructure
Four choices decided together; every field below covers all four, numbered the same way: (1) the transactional store, (2) a vector store, (3) where the curriculum lives, (4) how the model is hosted.
- **Problem.** (1) Leases, fencing and keyed writes need transactional row locks. (2) Is a vector store needed for learner state or curriculum? (3) How should 15 concepts and 61 exercises be stored and versioned? (4) The development host is shared with other work, so the model server cannot be assumed to be dedicated.
- **Alternatives.** (1) SQLite only · PostgreSQL only · SQLite locally and PostgreSQL for concurrency. (2) Qdrant for everything · Qdrant only where search is needed · none. (3) A graph database · versioned files. (4) A dedicated model server · a shared one used serially.
- **Implementation.** (1) `storage.Repo("sqlite" | "postgres")`; `scripts/m25/native_infra.sh` starts a disposable PostgreSQL 16 and Qdrant for native qualification. (2) Qdrant behind the optional textbook search (`edu/academic.py`) and episodic memory (`memory/`). (3) Course packages as versioned JSON files with a content hash (`data/courses.json`, `data/edu_*_v1.json`). (4) An OpenAI-compatible endpoint (`EDUMAS_LLM_BASE_URL`); the shared slot lock serialises provider execution during evaluation.
- **Evidence.** (1) **M**: 12 processes released together gave 1 row and 1 winner in 5/5 rounds (M25 concurrency). (2) **R**: retrieval gave no correctness gain (D7). (3) **R**. (4) Operational.
- **Trade-off.** (1) Two backends to maintain against local simplicity. (2) An extra service against no benefit for learner state. (3) No query capability a graph database would add, against no operational dependency. (4) Lower throughput against not disturbing other work.
- **Decision.** (1) **SQLite locally, PostgreSQL for concurrency and durability.** (2) **Qdrant optional, off by default.** (3) **Versioned files.** (4) **Shared, used serially.** *Enabled defaults, with Qdrant optional.*
- **Limitations.** (1) Single host. (2) The vector index sits outside the database transaction, which is why a deletion is not reported complete while a write might still land (D14). (3) No educator-reviewed content. (4) Goodput under concurrency is unmeasured.
- **Reversal.** (1) A requirement neither backend meets. (2) A course that needs retrieval. (3) A curriculum large enough that loading or authoring files becomes the bottleneck. (4) An isolated serving environment.

## D20. The answer guard
- **Problem.** The model may state the protected value.
- **Alternatives.** No guard · a deterministic guard on the stated value · a model-based check (D12).
- **Implementation.** `edu/respond.py` `guard_text` with `edu/leak.py`: a reply that states the protected value (or an equal expression) loses that sentence or is replaced by the author's text. The definition of "states the value" is shared with the evaluation scorer so the guard is never weaker or stricter than what is measured. An indirect-cue guard (`EDUMAS_CUE_GUARD=1`) is optional and off.
- **Evidence (M).** The automatic detector found 3 give-aways where the blind reviewer found 10 (M26-I); in M27-I 33 of 91 replies disclosed the answer or left only trivial arithmetic; in round O of M28.2 the guard acted on 2 of 10 direct-explanation replies and ATG still judged both disclosing.
- **Trade-off.** Precision (few false removals) against recall (it stops a **stated** value, not a worked solution that stops one step short, and a protected zero only when asserted for a named quantity).
- **Decision.** **Keep as a backstop; never use it as the evaluation oracle.** Its label in the app says what it checks.
- **Limitations.** Lexical; no claim that it prevents indirect disclosure. M28-F added the hint contract's computation check to the direct-explanation route (D10) with the same caveat.
- **Reversal.** A detector that passes a blind-labelled test set.

---

## Not evaluated here (stated so nobody assumes otherwise)
Human learning effect; educator review of any course; real-model concurrency; host or network failure; authentication; physical erasure and backups.
