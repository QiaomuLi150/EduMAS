# EduMAS v0.1.0: persistent, personalised AI agents for educational support

**A production-oriented research-engineering prototype** that investigates four things in one working system: adaptive evidence acquisition, persistent user intelligence, context-aware instructional control, and version-aware durable agent execution. Education (a tutor for introductory mechanics and calculus) is the application domain; the mechanisms are transferable to other personalised, stateful AI agents.

> **Status: research preview for local research, engineering evaluation and educational experimentation.** Learners are synthetic; replies were judged by coding agents, not teachers; one 27B model (`Qwen/Qwen3.8-27B-INT4`). **No human has used it, no learning gain is claimed, and it is not a qualified public multi-user service.** There is no real authentication. Release identity and checksums: `RELEASE_MANIFEST.json`.

## Origin: the original EduMAS paper
EduMAS started as the multi-agent framework in **Q. Li, D. Lee, Y. Xie and S. Chakravarty, "EduMAS: A Novel LLM-Powered Multi-Agent Framework for Educational Support," 2024 IEEE International Conference on Big Data (Big Data), pp. 8281-8288: <https://ieeexplore.ieee.org/abstract/document/10826103>.**

*Motivation.* LLM-based educational support struggles with organising knowledge, keeping expertise consistent across different parts of learning, and adapting to the learner's context. The paper proposed a **Graph Navigator** (knowledge-path extraction and selection over a concept graph), a **Learning Coordinator** (task decomposition, quality control, and adaptation to emotional state and background) and **Specialized Agents** (concept clarifier, application analyst, experiment mentor, connection builder). On 60 college-physics questions on Newton's laws, six LLM evaluators preferred it to raw GPT-4o-mini (win rates 59%, 59% and 63% against 31%, 29% and 27% across three question types), and ablations indicated that each component contributed.

*How this repository relates to it.* This is the later engineering continuation. It re-examined those design choices under controlled comparisons with fixed adoption rules, and moved the emphasis to what the paper listed as future work: persistent learner state, instructional control and reliable execution. **Some of the paper's choices did not hold up as defaults:** in later matched comparisons a single agent matched fixed multi-agent decomposition at about half the tokens, and graph-expanded retrieval did not improve answer accuracy (`docs/ENGINEERING_EVIDENCE.md`, decisions D7 and D11 in the register), so the shipped default is one agent plus a deterministic controller; the optional multi-agent and retrieval paths remain in the code. The paper's results are cited for context and are **not** carried over as evidence for this version, whose evaluation design, models and judges differ.

If you use this repository, please cite the paper above and this repository.

## Engineering problems addressed
1. An interrupted agent computation can publish an answer built on user information that has since changed.
2. Rebuilding a user model from the conversation on every request is expensive and can personalise inconsistently.
3. A capable language model can still give the wrong kind of help: answer too early, ignore what the learner is trying to do, or ignore a stated preference.

## Three principal contributions
| | Problem | Mechanisms | Evidence (each number belongs to the system that produced it) |
|---|---|---|---|
| **A. Version-aware durable execution** | a resumed or slow turn depends on learner data that may have changed or been deleted | worker leases and fencing, persistent checkpoints, a learner-state version, dependency invalidation, publication in the same transaction as the check, correction and deletion handling | 216 scripted-provider fault trials on PostgreSQL with real `SIGKILL`: ordinary checkpoint resume published stale replies in **15 of 27** correction cases, version-aware resume in **0 of 27**; fenced full restart also 0 of 27 with more recomputation (1.56 vs 0.72 redundant calls). Four real-model recovery cases passed at the final default. |
| **B. Adaptive persistent agent intelligence** | repeated reconstruction is costly; free-form model-written profiles are hard to inspect or correct | rules first and a model only when they find nothing, validation before any write, typed observations, state derived on read, course-scoped records, inspectable correction and deletion | extraction F1 **0.842** with the model on every message (96 calls) vs **0.830** adaptive (68 calls), about 29% fewer extraction calls (interval of the difference includes zero: not shown equivalent); a model-written profile matched the typed record on new cases; memory lifecycle and break-even analysis; negative and inconsistent personalisation findings kept |
| **C. Intent-aware instructional control** | an academically capable model may disclose answers early or ignore what the learner is doing | reading the situation rather than vocabulary, explicit instructional actions, structured hints, a contract on the model's wording, output checks with the course author's text as fallback | `p3` (100 contexts): acceptable replies 40/66 → **55/66**, answers given away 17/48 → **4/48**, help routed to a hint 7/30 → **26/30**. `p6`: conversational handling 0 → **20/24**, wrong-answer handling 1 → **20/24**. `p9`: a targeted defect correction, **qualified with the label "defect not exercised live; the effect rests on the scripted reproducers"**. A strong prompted tutor scored 46/66; superiority over it is **not** claimed. |

Not claimed: formal equivalence of the adaptive and always-on extractors, universally better memory, human learning effectiveness, universal correctness.

## Architecture
```mermaid
flowchart TB
  UI[Streamlit tutor app] -->|HTTP| API[Tutor server / FastAPI<br/>sessions, turns, profile, delete]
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
  LLM -.-> VLLM[Model server<br/>OpenAI-compatible]
  TXT[Textbook search<br/><i>optional, off</i>] -.-> P
  CHK[Reply checks<br/><i>optional, off</i>] -.-> G
```
Details and the 20 design decisions: `reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md`, `FINAL_ENGINEERING_DECISION_REGISTER.md`.

## The application
Screenshots from the real-browser qualification run (real application, real model, default `p9`); workflows in `docs/DEMO.md`.

| Hints and assessment | Preferences and course scope | Mechanics, depth, progress record |
|---|---|---|
| ![calculus hint and assessment](evidence/m28/fr/browser/1_calculus_hint_and_assessment.png) | ![preferences](evidence/m28/fr/browser/2_preferences.png) | ![mechanics and depth](evidence/m28/fr/browser/3_mechanics_and_depth.png) |

## Quick start
Python 3.12 and either a model server or Docker with the scripted stand-in. Complete guide, requirements and troubleshooting: `docs/INSTALL.md`.
```bash
# no GPU: a scripted stand-in answers (its replies are NOT model output)
docker compose -f deploy/compose.yml --profile stub up --build
# a real model: any OpenAI-compatible server serving Qwen/Qwen3.8-27B-INT4
EDUMAS_LLM_BASE_URL=http://host.docker.internal:8006/v1 EDUMAS_LLM_MODEL=Qwen/Qwen3.8-27B-INT4 docker compose -f deploy/compose.yml up --build
```
Open <http://127.0.0.1:8501> (loopback only). Native start:
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements/runtime.lock -r requirements/app.txt
cp .env.example .env     # fill the endpoints; git-ignored
PYTHONPATH=src .venv/bin/python demo/tutor/server.py --port 8765
PYTHONPATH=src EDUMAS_API_URL=http://127.0.0.1:8765 .venv/bin/streamlit run demo/tutor/streamlit_app.py
```
**Requirements.** Only `Qwen/Qwen3.8-27B-INT4` behind an OpenAI-compatible server was qualified (context cap 8,192 tokens per request in the code; hardware needs were **not** measured: see `docs/INSTALL.md`). SQLite needs nothing else; PostgreSQL 16 is for concurrency and durable turns; Qdrant and an embedding server are optional and off by default. Install `requirements/dev.lock` (tests) and `requirements/app.txt` (app) in **separate** environments: they pin different pandas versions.

| Setting | Effect |
|---|---|
| `EDUMAS_LLM_BASE_URL`, `EDUMAS_LLM_MODEL` | the model server |
| `EDUMAS_STATE_BACKEND=sqlite\|postgres` | where learner state lives |
| `EDUMAS_PEDAGOGY` | unset = `p9`; `p6` is the sealed previous behaviour (rollback), `p3` and `m26` older ones. Never change it to improve a number |
| `EDUMAS_ACADEMIC=k1` (off), `EDUMAS_ASSURANCE=det` (off), `EDUMAS_COURSES_REGISTRY=...` (off) | optional textbook search, deterministic reply checks, draft linear-algebra course |

## Supported educational workflows
Explain a concept · progressive hints on an open exercise (three levels) · plain feedback on a wrong answer without giving the right one · prerequisite review · independent assessment (a helped answer is recorded as assisted) · persistent depth and style preferences with their scope · course switching with isolated records · inspect, correct and delete what the system believes about you.

## Representative evaluation results
| Question | Result | System, workload, n |
|---|---|---|
| Does adaptive extraction save calls? | 68 vs 96 calls, F1 0.830 vs 0.842 | rules-first vs always-on; 96 live cases (class B/C) |
| Is the typed record better than a model-written profile? | no demonstrated difference on fresh cases (40/66 vs 40/66) | M28-I, 100 contexts |
| Did the instructional control help? | 55/66 vs 40/66 (`p3`); 20/24 and 20/24 (`p6`) | reviewer-written messages; each level separately |
| Did textbook retrieval or graph expansion help? | no: correct 54 / 54 / 53 of 60 | 60 questions |
| Does a model-based reply check help? | no extra catch for about 34% more calls | 50 contexts |
| Does recovery stay correct? | stale replies 15/27 → 0/27 | 216 scripted-provider trials, PostgreSQL |
| Does isolation hold? | 0 cross-learner or cross-course reads | 39,813 scripted turns; peak data-path throughput 90.2 turns/s (**scripted** model) |
| Release qualification (developer-run, research revision `64701bb`) | 2,368 tests passed with PostgreSQL and Qdrant, 2,239 in a fresh virtual environment, 0 failed; the process-death test 60/60 after a synchronisation fix; actual-model browser 24/25 checks; actual-model recovery 4/4 | see `docs/ENGINEERING_EVIDENCE.md` |

**Independent reproduction.** An independent reviewer reproduced five of nine recent analyses from the sanitized artifact; the other four need restricted inputs (a benchmark file or benchmark text that is not distributed). Not every historical evaluation is reproducible from this repository alone: `docs/REPRODUCING.md` says which are, which need an authorized dataset, which need a model server, and which are records only.

## Documentation map
| You want | Read |
|---|---|
| every result by engineering question, with alternatives, evidence and reproduction class | `docs/ENGINEERING_EVIDENCE.md` |
| the system in one page, then in detail | `reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md` |
| why each choice was made, including rejected alternatives | `reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md` |
| what may and may not be claimed | `reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md` |
| datasets, baselines, data classes | `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md` |
| capacity, and what production would need | `reports/EDUMAS3_M28/PRODUCTION_CAPACITY_AND_SCALABILITY.md` |
| installing, running the demo, reproducing | `docs/INSTALL.md`, `docs/DEMO.md`, `docs/REPRODUCING.md` |
| evaluation protocols and results of each round | `reports/EDUMAS3_M28/` (`PROTOCOL_*.md`, `*_RESULT*.md`) and earlier `reports/EDUMAS3_M2*/` |
| licence and third-party material | `docs/LICENSE_DECISION.md`, `docs/LICENSE_INVENTORY.md`, `reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md` |
| what is planned | `ROADMAP.md`; what changed: `CHANGELOG.md` |

## The three engineering articles (`reports/EDUMAS3_M28/articles/`, draft technical reports)
- **A. When agent checkpoints go stale**: exactly-once execution is not "still true when delivered".
- **B. The economics of persistent agent intelligence**: when explicit user state beats reconstruction, and when it does not.
- **C. Why correct answers do not make good AI tutors**: a failure-driven account of the teaching defects and fixes.

`reports/EDUMAS3_M28/articles/ARTICLE_EVIDENCE_INDEX.md` links every major claim to its evidence. Code excerpts and figures are checked by `python scripts/m28/verify_excerpts.py` and `python scripts/m28/figures.py --check`. Standalone publication awaits further editorial review.

## Reproduce
```bash
PYTHON=.venv/bin/python PYTHONPATH=src bash scripts/ci.sh -rs          # tests (skips say why)
python scripts/m28/reproduce_analyses.py                              # nine analyses: REPRODUCED / DIFFERENT / SKIPPED with reason
python scripts/m28/verify_excerpts.py && python scripts/m28/figures.py --check
```
A history-free copy has no git: `scripts/ci.sh` and the test configuration use `SOURCE_REVISION` (the research revision this copy came from) when `git` is unavailable, or set `EDUMAS_SOURCE_REVISION` yourself.

## Known limitations
- Synthetic learners, coding-agent reviewers, one model, 40 to 100 contexts per comparison: wide intervals, no equivalence claims, no human outcome.
- **Publication-time freshness under concurrency is unqualified.** The learner-state check runs inside the publication transaction; SQLite serializes writers, but on PostgreSQL at default isolation a correction committing between the check and the publication is not excluded by any lock and has not been tested (planned: `ROADMAP.md`, P0).
- Still weak: following a stated style; permitted full solutions (2 of 6 given in the last confirmation); some concept questions asked during an exercise (3 to 4 of 8 acceptable); the answer guard and computation check are lexical and do not stop every way of giving an answer away.
- Recovery was tested for process faults only; deletion is logical erasure. One diagnostic worker exit (code 1, once in about 70 runs) is unexplained.
- Real-model concurrency was never measured; no scale is claimed supported. Hosted CI has not yet been run for this repository.
- Content: 15 concepts, 61 numeric exercises written by the project, not reviewed by an educator; English only.

## Before any production use
Real authentication and authorisation; a **server-authoritative** record of the help shown (today the client reports it); protected assessment information; privacy, retention and physical-erasure controls; admission and overload management at the edge; batched model serving; monitoring; educator review of the content; a data-protection review before any real student data.

## Roadmap
`ROADMAP.md`: reliability and correctness first (PostgreSQL concurrency qualification, publication-time consistency), then educational quality, scalability evidence, production prerequisites and human research. These are candidates, not commitments.

## Layout, provenance, licence
`src/edumas/` runtime · `demo/tutor/` server and app · `deploy/` containers · `data/` courses · `tests/` · `scripts/` · `evidence/` permitted evidence · `reports/` design, registers, protocols, articles. Exported from a recorded research revision without git history (`RELEASE_MANIFEST.json`, `SOURCE_REVISION`). Benchmark text, reviewer message files, credentials and private learner data are not included. Licensed under the **Apache License 2.0** (`LICENSE`, `NOTICE`); third-party material keeps its own terms (`docs/LICENSE_INVENTORY.md`, `reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md`); how the choice was made: `docs/LICENSE_DECISION.md`.
