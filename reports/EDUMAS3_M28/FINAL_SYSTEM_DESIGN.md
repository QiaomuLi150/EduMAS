# EduMAS system design

**Status of this document.** Describes the system as shipped at the M28-F default, `EDUMAS_PEDAGOGY=p9`: the sealed M28.1 behaviour (`p6`, `candidate-edumas3-m28.1`) plus the M28-F correction of the direct-explanation disclosure defect. Every mechanism carries one of six labels: **enabled default** · **optional** (qualified, off by default) · **experimental** (built, not adopted) · **rejected** · **historical** (an earlier architecture kept for provenance) · **proposal** (not built). Nothing experimental is described as a default. `p9` was adopted by the rule frozen before any live run: the confirmation on a fresh cohort was complete and every assessable gate held, but the improvement gate (Q2) could not be assessed because the defect showed in only 1 of 16 fresh help contexts, so the adoption is labelled **"defect not exercised live; the effect rests on the scripted reproducers"** (`FINAL_DEFECT_QUALIFICATION_RESULTS.md`, sections 3 and 4). `p6` (sealed M28.1), `p3` (sealed M28) and `m26` (M26/M27) stay selectable. **M28-R (release stage) changed no application source:** the source tree is identical to the sealed M28-F candidate; only tests, scripts, documentation and release files differ.

**What EduMAS is.** A local research-engineering prototype of a tutor for two introductory college courses (mechanics, calculus). It is not a deployed service and has not been shown to improve learning.

---

## 0. One system, seven questions
EduMAS is one answer to seven engineering questions, each decided by a measurement where one was possible (decision numbers refer to `FINAL_ENGINEERING_DECISION_REGISTER.md`).

1. **How should an agent acquire evidence about its user?** Read cheaply first and ask the model only when the rules find nothing, then let *code* decide what may be written: the model proposes, a validator checks that the sentence is verbatim, spoken by the learner and not restated problem data. Attempts bind only to the exercise on screen and are graded by the curriculum key; a self-report is never evidence. *(D1–D3. Rules alone found 1 of 4 answers, F1 0.36; rules first then model 0.83 with 28 of 96 calls saved; without the validator the model stored 15 of 20 planted ineligible statements, with it 0. Limit: 96 messages, one subject.)*
2. **How should it keep persistent intelligence about a user?** As typed, provenance-carrying rows per course, with the state *derived on read* so that a correction or deletion changes every conclusion at once, and the learner can inspect, correct and delete each item. It is kept for control, not for quality. *(D4–D6, D15, D16. A recent window forgot a stated preference from 500 turns; the typed record tied an AI-written profile on quality in three comparisons; 0 cross-learner or cross-course reads in 39,813 scripted turns. Limits: the model often fails to apply a course-specific preference; the state explains recent evidence, it does not predict performance.)*
3. **How should it organise academic knowledge?** As authored, versioned course files: concepts, a prerequisite graph, exercises with keys, three-level hint ladders, misconceptions. Textbook search is optional and gives traceability, not correctness; a compiler drafts content but a person authors it. *(D7, D8, D19. Correct answers were 54, 54 and 53 of 60 with no search, with search, and with search plus graph expansion; compiled prerequisite links had precision 0.50. Limit: content is developer-authored and no educator has reviewed it.)*
4. **How should it select instructional actions?** A deterministic controller chooses the move from the derived state and the *situation* of the message, not its vocabulary; the model only words it, and on a registered exercise it words one selected hint under a contract with the author's text as the fallback. *(D9, D10. With the request read correctly the controller chose right in 16 of 16 cases. `p3`, M28-I: 55 of 66 acceptable against 40 for the old default; `p6`, M28.1: chat 0→20 of 24, wrong answers told plainly 1→20 of 24. Limits: following a learner's stated style, some statements of difficulty answered with a pleasantry, and the direct-explanation route, which `p9` (M28-F) corrects: on a fresh cohort every assessable gate held, but the defect showed in only 1 of 16 help contexts, so the improvement itself was not measured.)*
5. **When should it call another model or a tool?** Rarely. One agent with a calculator; a second model call only when the rules fail; specialists, decomposition and a model-based reply check are off because they cost more and added nothing measurable (the single agent used 51% fewer tokens than the multi-agent workflow at equal outcomes; the model-based check added 30–40% more calls and caught nothing extra). *(D2, D11, D12.)*
6. **How should it stay correct through failures?** A turn is durable: a lease with an epoch fence, idempotent keyed writes, checkpoints that are reused **only if the learner state they read has not changed**, and one publication transaction that re-checks the lease, erasure, evidence and learner version, then rolls back and replans. The answer guard is a backstop, never the oracle. *(D13, D14, D18, D20. Ordinary checkpoints published a stale reply in 15 of 27 corrected crashes, version-aware 0 of 27; real-model recovery 4 of 4. Limits: process faults only, logical erasure only, a lexical guard.)*
7. **How should it scale across users, courses and histories?** Workers hold no learner state between turns; reads are course-filtered; admission is bounded with explicit refusal; the model server is the limit. *(D6, D15, D17–D19. 90.2 turns/s on one database with a scripted model, 0 failures; the real model is the limit from a few hundred learners and its concurrency was not measured. Scale-out is a proposal.)*

The same pattern runs through all seven: the cheap deterministic mechanism first, a model only where it earns its cost, a validator between the model and anything durable, and a stated measurement of what each choice cost and what it did not show.

---

## 1. Product and scope

### The problem
A tutor that answers correctly is not yet a tutor. It must remember what this student has shown, respect how they want to be taught, give help without giving the solution, notice a missing prerequisite, and let the student see and change what the system believes about them. And it must keep doing so when workers crash and students change their minds mid-request.

### Supported workflows
| Workflow | What the student does | What the system does |
|---|---|---|
| Ask a question | free text, a topic selected | answers; may offer a check exercise |
| Work an exercise | submits an answer, optionally with reasoning | grades by the course's key; records the attempt with whether help was shown |
| Ask for help | "I'm stuck", "where do I start?" | a hint (three levels), or a prerequisite review when the record shows a gap |
| Ask to move on | "next topic" | decides from unaided work only; a request is not evidence |
| Switch course | selects another course | course-specific records and preferences apply |
| State a preference or goal | "from now on, pictures first" | stored with the verbatim sentence and its scope |
| Inspect, correct, delete | a panel in the app | per-item correction and deletion; deleting a turn removes what it produced |

### Supported content
Two courses: mechanics (physics) and calculus; 15 concepts, 61 exercises with answer keys, hint ladders (three levels per exercise), misconceptions, expert explanations and worked examples. **Developer-authored and not reviewed by an educator.** A third course (linear algebra, compiled from a textbook) exists as an experimental package, not loaded by default.

Assessment type: numeric exercises with a key. Not supported: free-response grading, proofs, graphs and figures as input, code, group work, instructor dashboards, any course outside the two, any language except English.

### Requirements
| Functional | Non-functional |
|---|---|
| answer questions in scope, correctly | never publish a reply built on learner data that has since changed |
| keep a per-course record of evidence, preferences, goals | one reply per request even through crashes |
| give hints without handing over the solution | learner and course isolation |
| let the learner inspect, correct, delete any item | deletion must not be claimed complete while a copy may remain |
| decide next activity from evidence | bounded latency and explicit refusal under overload |
| show provenance of course content | every step explainable from stored rows |

---

## 2. Architecture

```mermaid
flowchart TB
  UI[Streamlit app<br/><b>default</b>] -->|HTTP| API[Tutor server / FastAPI<br/>sessions, turns, profile, delete]
  API --> ADM[Bounded admission<br/>queue, deadlines, 429]
  ADM --> SVC[Service.turn]
  subgraph turn [One turn]
    direction TB
    N[Normalise request] --> X[Extract what the learner said<br/>rules, then model, then validator]
    X --> W[(Learner record<br/>per course, typed)]
    W --> C[Controller<br/>decides the teaching move]
    CUR[(Curriculum<br/>concepts, prerequisites,<br/>exercises, hints, keys)] --> C
    C --> P[Prompt: curriculum, state, plan]
    P --> LLM[One model call<br/>with calculator tool]
    LLM --> G[Answer guard]
    G --> PUB{Publication transaction}
  end
  SVC --> turn
  PUB --> DB[(PostgreSQL or SQLite<br/>runs, evidence, leases)]
  W --- DB
  LLM -.-> VLLM[Local model server<br/>shared, used serially]
  TXT[Textbook search<br/><i>optional, off</i>] -.-> P
  CHK[Reply checks<br/><i>optional, off</i>] -.-> G
```

### Components

| Component | Role | Status | Code |
|---|---|---|---|
| App and API | session, turn, profile read/correct/delete endpoints; `GET /ready`, `/metrics` | default | `demo/tutor/streamlit_app.py`, `server.py`, `src/edumas/api.py` |
| Request normalisation | units, ambiguous input → clarification before any model call | default | `request_norm.py` |
| Intent and answer extraction | rules, then a model call when rules find nothing, always through a validator | default | `edu/natural.py`, `live_extract.py`, `extract_hybrid.py` |
| Preference and goal extraction | rules plus a model proposal accepted only if the quoted span is verbatim, spoken by the learner, and not restated problem data | default | `edu/profile_extract.py` |
| Learner record | observations (graded attempts, self-reports), profile rows (preferences, goals, hypotheses), all with provenance | default | `edu/learner_state.py`, `edu/profile.py` |
| Concept state | **derived on read** from graded attempts: unassessed, insufficient evidence, struggling, developing, demonstrated (+ review due) | default | `learner_state.derive_state` |
| Curriculum | concepts, prerequisite graph, exercises, keys, hint ladders, misconceptions | default, files | `edu/curriculum.py` |
| Controller | ordered rule ladder → a plan (action, hint level, prerequisite, next item, constraints) with reason codes | default | `edu/policy.py` |
| Context compiler | curriculum block, state block, plan block; the private answer is in context but marked protected | default | `edu/context.py` |
| Agent execution | one model call with a calculator tool; clarification repair | default | `baselines.run_single`, `agents.py` |
| Answer guard | a reply that states the protected value loses that sentence or is replaced by the author's hint | default, **known weak** | `edu/respond.py`, `edu/leak.py` |
| Textbook search | 897 licensed passages, lexical + dense; sources shown | optional, off (`EDUMAS_ACADEMIC=k1`) | `edu/academic.py` |
| Reply checks | per-claim: passed / failed / unresolved; no blanket "verified" | optional, off (`EDUMAS_ASSURANCE=det`) | `edu/assure.py` |
| Durable execution | leases, epoch fencing, checkpoints, idempotent submission | default for durable turns | `durable.py`, `edu/accept.py` |
| Admission / governor | bounded queue, per-turn token caps, settled tickets | default | `serving.py`, `admission.py` |
| M28 / M28.1 help reading, hint wording, chat and wrong-answer replies | `EDUMAS_PEDAGOGY`: **p9 (enabled default, M28-F)** · p6 (sealed M28.1, selectable) · p3 (historical, sealed M28) · m26 (historical) · p1, p2 (selection-experiment arms) · p4, p5, p7, p8 (experimental, rejected by their gates) | enabled default (`p9`) | `edu/instruct.py`, `edu/natural.py`, `edu/policy.py`, `edu/context.py` |

### Mechanisms that are not the default
| Label | Mechanism | Why | Decision |
|---|---|---|---|
| optional | textbook search (`EDUMAS_ACADEMIC=k1`) | traceability without a correctness gain | D7 |
| optional | deterministic reply checks (`EDUMAS_ASSURANCE=det`) | catches 77% of planted faults, 0.6% false alarms; no measurable gain on real errors | D12 |
| optional | indirect-cue guard (`EDUMAS_CUE_GUARD=1`), draft linear algebra course (`EDUMAS_COURSES_REGISTRY=data/courses_experimental.json`) | built, narrow | D20, D8 |
| experimental | pedagogy levels `p4`, `p5` (M28.1), `p7`, `p8` (M28.2; their code is not in this release) | each failed its preregistered gate; reports and evidence are kept | D10 |
| experimental | the course compiler | prerequisite links precision 0.50 | D8 |
| rejected | specialist agents and decomposition | no gain, +14–40% cost | D11 |
| rejected | model-chosen teaching moves; an AI-written profile as the learner model; a model-based reply check; prerequisite expansion in retrieval; a stored learner-state projection; naive retry as a new run; hidden-solution generation | see the register | D9, D5, D12, D7, D15, D13 |
| historical | `m26` (M26/M27 behaviour), `p3` (sealed M28), the multi-agent workflow behind the 216-trial recovery experiment | kept selectable or documented for provenance | D10, D13 |
| proposal | real authentication, server-authoritative help tracking, batched inference and horizontal scale-out | not built | D17 |

---

## 3. Data architecture

### Authoritative vs derived
| Authoritative (written once, corrected by superseding) | Derived (recomputed, never stored as truth) |
|---|---|
| graded attempts: item, answer, assistance, outcome, source sentence | concept state ("demonstrated", …) |
| preferences and goals with verbatim span, scope, time | effective preference for a course now |
| unverified hypotheses ("claimed a misconception") | prerequisite gaps; misconception status |
| turn events (what the student said) | the learner-state version digest |
| the accepted turn, its plan and evidence ids | the prompt |
| course package version and hash | |

Why derive state on read: a correction or deletion then changes every conclusion at once, with no second copy to keep right (decision D15).

### Identifiers and scope
`learner_id` (bound to a principal, never taken from the browser) → `session_id` → `run_id`; `course_id` and `concept_id` (`phy.newton`); `item_id` (`P-N2`). Preferences are course-qualified (`pref.style@calc101`) when the learner names a course; a course preference overrides a global one only inside that course.

### Provenance and time
Every observation carries its source event, time, run id and an idempotency key (`UNIQUE(learner, key)`). A turn's observation time is its **admission** time, not completion, so a slow earlier turn never looks newer. Evidence rules: only graded attempts change concept state; a help request, an "I get it", or the model's own earlier explanation does not; a claimed misconception stays a hypothesis until two distinct items support it.

### Correction and deletion
Correct → a new row that supersedes (history kept, effective value changes). Delete → tombstone, text columns cleared, durable request copies replaced by an erased marker; the search index is cleaned through an outbox and deletion is not reported complete while a write to it might still land. **Logical erasure only**; no claim about physical storage or backups.

### Versioning
Course packages carry a version and content hash; the textbook library is refused if its hash differs from the committed manifest. The learner-state version is a content-free digest of every learner row that can change a plan (section 5).

### Protected assessment information
The exercise's reference answer is in the prompt (the tutor must judge work) but marked private; a guard strips a stated value from replies; the learner API never returns keys. **Known weakness:** the client reports how much help was shown (`exposure`) and a modified client could mislabel a helped answer as unaided.

### Transaction boundaries
No single transaction spans the stores, so acceptance is a keyed sequence ending in one commit row, and publication is one transaction (section 5).

---

## 4. A turn, step by step

1. **Admission.** Bounded queue; beyond capacity, HTTP 429 with Retry-After. A deadline covers queue wait.
2. **Normalise.** Ambiguous units or nothing to check → ask, with no model call.
3. **Extract.** Rules read the message against the exercise on screen. If they find no answer and the message looks like one, a model proposes; a validator accepts or rejects. Preferences and goals go through the same propose-and-validate path (at most one extraction call per turn). Writes are idempotent.
4. **Version.** Take the learner-state digest.
5. **Control.** The controller reads the derived state and the request and chooses an action: direct explanation, progressive hint (level 1–3), prerequisite review, misconception correction, Socratic question, worked example, independent assessment, confirm and extend, or clarify. It records reason codes. A hint-only constraint overrides explanation.
6. **Compile and generate.** Build the prompt from the plan and one model call, with a calculator tool.
7. **Guard.** Strip or replace a stated protected value.
8. **Publish** in one transaction: lease still current → turn not erased → cited evidence still active and learner version unchanged → insert reply, mark strategy delivered. Otherwise roll back, replan from current state, generate again.
9. **Remember.** The turn joins the learner's event history; the strategy used is logged for later rules.

---

## 5. Operational architecture

| Concern | Mechanism | Evidence |
|---|---|---|
| Concurrency | one process = one event loop = one DB connection = `EDUMAS_WORKERS` turns; scale by processes | bottleneck probe, M13 |
| Admission and overload | workers + `max_queue`; 429 + Retry-After; deadline includes queue time; draining shutdown settles tickets | 93 tests |
| Resource budgets | per-turn token cap, per-request call cap; every provider call is reserved before dispatch and settled after | ledger tests |
| Idempotency | submission key → one run; observations keyed; publication guarded | M23, M25 |
| Fencing | each lease grant increments an epoch; every durable write checks it in-transaction | zombie test 5/5 |
| Checkpoints | per-step outputs committed with the fence check; resume reuses them unless learner state changed | 216 fault trials |
| Failure handling | a provider error is a failed, charged response, never an unhandled exception; an educational-layer failure degrades to the memory-only tutor and is recorded | tests |
| Isolation | every read re-checks the principal; course filters; 0 leaks in 39,813 scripted turns | M26-F |
| Security | **demo token only; server binds 127.0.0.1; do not expose** | security review |
| Deployment | local: Streamlit + tutor server + SQLite or PostgreSQL + a local model server | `README`, `configs/release.env` |

The durable-turn contract (`edu/accept.py`) and article A explain checkpoints, versions and publication in depth.

---

## 6. Worked traces

Traces 1–6 were produced by `scripts/m28/trace.py` through the real `Service.turn` with a **scripted model**: they show the system's decisions and records, not the quality of any reply. Raw files `evidence/m28/traces_<level>.json`. Shown at `EDUMAS_PEDAGOGY=p3`, the sealed M28 default, regenerated after M28-I (`evidence/m28/traces_p3.json`); the old `m26` reading differs where noted. They were not regenerated at the current default `p9` (`scripts/m28/trace.py` accepts levels up to `p4`). From `p4` on (so at `p9`) a message that asks nothing is acknowledged instead of explained, and a wrong answer is told plainly that it is not right; at `p9` a statement of difficulty about an open exercise is also read as a request for help, and a direct explanation of a protected exercise carries the hint contract's rules and check; these traces show none of that. Traces 7–8 are from the **real-model** recovery check of M26 (`evidence/m26f/d/recovery.json`).

### 1. Ordinary explanation
Student (mechanics, no exercise open): "Why does a heavier object not fall faster in a vacuum?"
Reader: `explain`. Controller: `direct_explanation` (reasons `first_encounter_or_thin_evidence`, `check_after_explaining`); an unused exercise, `I-K1`, is queued as a later check. One model call. Nothing is graded; the turn's event is stored.

### 2. Prerequisite-sensitive help
History: three wrong answers on three exercises of *Newton's laws*. Student, with a momentum exercise open: "I can't see how to do this one, can you help?"
- M26 reader: no intent → `direct_explanation` (solves most of the exercise: the failure analysed in M28).
- p3 reader: `hint` (the message is about the open exercise, is not an answer, not a solution request) → controller sees an **evidenced** gap in Newton's laws → `prerequisite_review` (reasons `hint_requested`, `prerequisite_evidenced_gap`). A student with the same message but no gap gets `progressive_hint` level 1. A prerequisite that is merely unassessed is not treated as a gap.

### 3. Incorrect-answer remediation
Student: "my answer is 96 m/s^2 because I multiplied the mass by the force" on `P-N2`.
The attempt binds to the open exercise and is graded by the key: incorrect, error type `proc.multiplied_instead_of_divided`, assistance `independent`. One wrong item is at most a hypothesis, so no misconception is named. Controller: `progressive_hint` level 1 (reason `procedural_error`). The observation is written with an idempotency key and joins the turn event.

### 4. Hint-only
Student: "Give me a hint only, please don't tell me the answer."
Reader: `hint` and `answer_policy = hint_only` (stored as a turn-scoped preference unless phrased as lasting). The controller refuses any explanation or worked example while it holds. The protected value (`48`) goes to the guard. At p3 this is a registered exercise, so the model words the one selected hint under the contract: one model call (the M26 path took two because the selective-escalation path reviewed the draft). If the model's wording had set up the computation, the author's hint text would have been sent instead.

### 5. Independent assessment and progression
(1) "can I get a hint?" → hint level 1. (2) "I got 48" with one hint shown → correct but **assisted**: the attempt is recorded as `hinted`; the controller plans `independent_assessment` (reasons `correct_with_assistance`, `assisted_success_is_not_mastery`) and offers a different exercise (`C-P3`). (3) "another one please" → offers `C-P2`: an exercise never tried, not `C-P1`. Under M26 ordering `C-P1` (solved only with help) came back first. Concept state stays "developing" until two different exercises are right without help.

### 6. Switching courses
"in calculus I like analogies from everyday life" is stored under `pref.style@calc101`. In the physics course the same preference does not apply; back in calculus it does.

### 7. Learner correction during execution (real model)
A durable calculus turn is generating. The student changes their explanation preference. At publication the learner-state digest differs → `StaleEduState` → rollback → replan from current state → regenerate. Observed: 1 reply published, replanned once, 3 model calls, reply in the new style (`evidence/m26f/d/recovery.json`, case `change`). If the student instead deletes the interaction: 0 replies, workflow ends `failed: source_erased`, no content published (case `delete`).

### 8. Recovery from worker interruption (real model)
Worker 1 is killed (SIGKILL) while the model generates. Its lease expires; worker 2 acquires the workflow at epoch 2, loads checkpoints, and finishes. Observed: 1 reply, 2 model calls (the interrupted call is repeated and counted), 2 epochs. A worker frozen past its lease and woken after the successor finished is fenced and publishes nothing (case `zombie`).

---

## 7. What is not described because it does not exist
Authentication beyond a demo token, an instructor view, educator-reviewed content, grading of free text, a deployed multi-host topology, measured real-model concurrency. See `PRODUCTION_CAPACITY_AND_SCALABILITY.md` for the proposal.
