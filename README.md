<div align="center">

# EduMAS

### Stateful LLM agents engineered for production: crash-safe, memory-aware and controllable

**LLM agents** · **durable execution** · **crash recovery** · **idempotency** · **long-term agent memory** · **guardrails** · **RAG ablation** · **multi-agent vs single-agent** · **LLM evaluation**

[![CI](https://img.shields.io/github/actions/workflow/status/QiaomuLi150/EduMAS/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/QiaomuLi150/EduMAS/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/QiaomuLi150/EduMAS?include_prereleases&style=flat-square&label=release)](https://github.com/QiaomuLi150/EduMAS/releases/tag/v0.1.0)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square)](LICENSE)
[![Paper: IEEE BigData 2024](https://img.shields.io/badge/paper-IEEE%20BigData%202024-00629B?style=flat-square)](https://ieeexplore.ieee.org/abstract/document/10826103)
[![Engineering articles](https://img.shields.io/badge/engineering%20articles-3-4054e0?style=flat-square)](https://qiaomuli150.github.io/EduMAS/)
<br>
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](docs/INSTALL.md)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](docs/INSTALL.md)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](docs/INSTALL.md)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](deploy/compose.yml)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](demo/tutor/streamlit_app.py)
[![Qdrant](https://img.shields.io/badge/Qdrant-optional-DC244C?style=flat-square)](docs/INSTALL.md)
[![OpenAI-compatible API](https://img.shields.io/badge/LLM-OpenAI--compatible%20API-412991?style=flat-square)](docs/INSTALL.md)

**[Engineering articles](#engineering-articles)** &nbsp;·&nbsp; **[Highlights](#highlights)** &nbsp;·&nbsp; **[Architecture](#architecture)** &nbsp;·&nbsp; **[Code tour](#where-to-look-in-the-code)** &nbsp;·&nbsp; **[Quickstart](#quickstart)** &nbsp;·&nbsp; **[Results](#results)** &nbsp;·&nbsp; **[Paper](https://ieeexplore.ieee.org/abstract/document/10826103)**

</div>

> **EduMAS in 30 seconds.** An LLM tutoring agent (FastAPI + PostgreSQL, Qwen3.8-27B) that solves three problems every production agent with user memory meets:
> 1. **Crash-safe, consistent replies.** Durable execution with worker leases, fencing tokens and idempotency keys; each durable turn's reply is re-validated against the user's latest data **in the same database transaction** that publishes it. Stale replies after a crash: **56% → 0%**.
> 2. **Cheap, auditable long-term memory.** Typed per-user records instead of LLM-written profiles; rules first, an LLM only when needed, and a validator before every write. **74% fewer tokens** than the cheapest alternative, and memory-poisoning writes **75% → 0%**.
> 3. **Controllable LLM behaviour.** A deterministic policy layer decides *how* the model helps before it is called, with guardrails on its output. Answers given away **35% → 8%**, acceptable replies **61% → 83%**.

<p align="center">
<img src="docs/assets/console/real/03_record_changed.png" width="100%" alt="EduMAS tutor console with the real model: the conversation, the pinned exercise, and the decision panel showing that evidence the decision read was later removed">
<br>
<sub><b>The tutor console with the real model (Qwen3.8-27B).</b> Each reply shows the teaching move chosen before the model was called. The decision panel lists its reason codes and the evidence it read, and here flags that this evidence was later removed from the learner record. Replies are unedited model output (<a href="docs/assets/console/real/RUN.md">how it was run</a>). More: <a href="docs/assets/console/real/01_conversation_and_record.png">learner record</a> &nbsp;·&nbsp; <a href="docs/assets/console/real/02_decision.png">decision</a> &nbsp;·&nbsp; <a href="docs/assets/console/real/04_trace.png">engineering trace</a> &nbsp;·&nbsp; <a href="docs/assets/console/real/05_dark.png">dark theme</a></sub>
<br>
<sub>The same tour with the scripted stand-in that CI runs in a real browser: <a href="docs/assets/console/03_record_changed.png">record changed</a>, <a href="docs/assets/console/01_conversation_and_record.png">learner record</a>, <a href="docs/assets/console/02_decision.png">decision</a>, <a href="docs/assets/console/04_trace.png">trace</a>, <a href="docs/assets/console/05_dark.png">dark theme</a>; made by <a href="scripts/ui/console_tour.py"><code>scripts/ui/console_tour.py</code></a>.</sub>
</p>

## Engineering articles

Three deep dives into the engineering behind EduMAS, one per contribution. Each takes a production failure mode, measures it and walks through the fix, with every claim linked to its evidence. **Read them on the web at [qiaomuli150.github.io/EduMAS](https://qiaomuli150.github.io/EduMAS/).**

<table>
<tr>
<td width="33%" valign="top">
<a href="https://qiaomuli150.github.io/EduMAS/when-agent-checkpoints-go-stale.html"><img src="site/assets/covers/when-agent-checkpoints-go-stale.svg" width="100%" alt="Article A, When agent checkpoints go stale: stale replies after a crash 56% to 0%"></a>
<br>
<b><a href="https://qiaomuli150.github.io/EduMAS/when-agent-checkpoints-go-stale.html">A. When agent checkpoints go stale</a></b>
<br>
<sub>Durable agent execution. Resume a crashed turn from its checkpoint and still publish an answer that matches the user's latest data. &nbsp;<a href="reports/EDUMAS3_M28/articles/A_WHEN_AGENT_CHECKPOINTS_GO_STALE.md">Markdown</a></sub>
</td>
<td width="33%" valign="top">
<a href="https://qiaomuli150.github.io/EduMAS/economics-of-persistent-agent-intelligence.html"><img src="site/assets/covers/economics-of-persistent-agent-intelligence.svg" width="100%" alt="Article B, The economics of persistent agent intelligence: planted false facts stored 75% to 0%"></a>
<br>
<b><a href="https://qiaomuli150.github.io/EduMAS/economics-of-persistent-agent-intelligence.html">B. The economics of persistent agent intelligence</a></b>
<br>
<sub>Long-term agent memory. When an explicit user record pays off, what it costs against RAG and summaries, and why the validator makes it safe. &nbsp;<a href="reports/EDUMAS3_M28/articles/B_THE_ECONOMICS_OF_PERSISTENT_AGENT_INTELLIGENCE.md">Markdown</a></sub>
</td>
<td width="33%" valign="top">
<a href="https://qiaomuli150.github.io/EduMAS/why-correct-answers-do-not-make-good-tutors.html"><img src="site/assets/covers/why-correct-answers-do-not-make-good-tutors.svg" width="100%" alt="Article C, Why correct answers don't make good AI tutors: acceptable teaching replies 61% to 83%"></a>
<br>
<b><a href="https://qiaomuli150.github.io/EduMAS/why-correct-answers-do-not-make-good-tutors.html">C. Why correct answers don't make good AI tutors</a></b>
<br>
<sub>Controlling LLM behaviour. Reading the request before the model is called, with a deterministic controller and output checks. &nbsp;<a href="reports/EDUMAS3_M28/articles/C_WHY_CORRECT_ANSWERS_DO_NOT_MAKE_GOOD_TUTORS.md">Markdown</a></sub>
</td>
</tr>
</table>

<sub>The [article-to-evidence index](https://qiaomuli150.github.io/EduMAS/evidence-index.html) ([Markdown](reports/EDUMAS3_M28/articles/ARTICLE_EVIDENCE_INDEX.md)) maps every major claim to its evidence. The site is generated from the Markdown by [`scripts/site/build_site.py`](scripts/site/build_site.py) and deployed by GitHub Actions.</sub>

## Highlights

| Area | Result | How it was measured |
|---|---|---|
| **Crash recovery** | stale replies after a crash **56% → 0%** (−56 pts); recovery cost **−54%** model calls vs a full restart | fault injection with real `SIGKILL` on PostgreSQL 16 |
| **Agent memory cost** | **74% to 93% fewer** lifecycle tokens than a recent-window, RAG, LLM-summary or LLM-profile memory, for the same replies | same replies, blind review |
| **Adaptive extraction** | **29% fewer** LLM extraction calls at nearly the same F1 (0.833 vs 0.842) | live tutoring messages |
| **Memory-poisoning defence** | planted false facts stored **75% → 0%** with a validator between the LLM and storage | adversarial controls (quotes, hypotheticals, prompt injection) |
| **LLM behaviour control** | answers given away **35% → 8%** (−27 pts); acceptable teaching replies **61% → 83%** (+23 pts) | fresh contexts, blind A/B review |
| **Lean retrieval** | the default matched textbook RAG and graph-expanded retrieval on accuracy (**90%** vs 90% and 88% correct) with **~45% fewer** prompt tokens | 60 questions, ablation |
| **Multi-tenant isolation** | **0** cross-user or cross-course reads; **90 turns/s** peak data-path throughput | ~40k scripted turns |
| **Engineering quality** | **2,200+ tests**; CI on SQLite and PostgreSQL, lint, container smoke test, a real-browser test of the console; one-command Docker demo; a 20-entry design-decision register | [GitHub Actions](https://github.com/QiaomuLi150/EduMAS/actions) |

<sub>Measured with `Qwen/Qwen3.8-27B-INT4`, synthetic learners and blind coding-agent review; scripted-model rows measure the data path. Each result belongs to the system revision that produced it. Evaluation scope: [Scope and next steps](#scope-and-next-steps). Claim-by-claim grading: <a href="reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md"><code>CLAIM_EVIDENCE_MATRIX.md</code></a>.</sub>

## Techniques at a glance

| Area | What is in this repository |
|---|---|
| **LLM agents and orchestration** | single-agent and multi-agent workflows (ablated: the single agent matched the multi-agent workflow with 51% fewer tokens); tool calling (calculator); prompt contracts compiled from a plan |
| **Reliability and distributed-systems patterns** | durable workflows with checkpoints, worker leases, monotonic fencing tokens, idempotency keys, transactional publish with optimistic version checks, replan-and-retry |
| **Agent memory and personalisation** | typed per-user observations, state derived on read, rules-first extraction with LLM fallback, validation before every write, user-visible correction and deletion |
| **Guardrails and safety** | deterministic policy layer with reason codes, answer-leak guard, output checks with author-written fallback, prompt-injection controls in the evaluation |
| **Retrieval (RAG)** | Qdrant vector search and graph-expanded retrieval, ablated against a lean default; available as opt-in modes, with the default chosen for equal accuracy at lower cost |
| **Serving and infrastructure** | FastAPI with admission control and backpressure (HTTP 429 + `Retry-After`), health and readiness probes, OpenAI-compatible model endpoint, Docker Compose, SQLite or PostgreSQL |
| **LLM evaluation** | blind A/B review, protocols and pass thresholds fixed before each run, ablations, paired confidence intervals, fault-injection benchmarks, reproducible analysis scripts |

## Why this matters beyond tutoring

Any agent that keeps state about its user (a support bot, a coding assistant, a personal agent) hits the same three failures. EduMAS treats each as an engineering problem with a measured fix:

| Problem in production | What EduMAS does |
|---|---|
| **A slow or resumed turn publishes an answer built on data the user has since corrected or deleted.** Checkpointing makes this worse: it reuses work computed before the change. | Every turn records a content-free version of the state it read. Publication re-checks lease, erasure, cited evidence and version **in the same transaction** as the insert; on a mismatch it rolls back, replans and generates again. Worker leases and fencing stop a zombie worker from publishing. |
| **Rebuilding a user model from the conversation on every request is expensive and personalises inconsistently.** Free-form model-written profiles are hard to inspect, correct or delete. | A typed, per-course record of observations. Rules extract first and a model is called only when they find nothing; **the model proposes, a validator decides** what is stored. All state is derived on read, so a correction or deletion changes every conclusion at once. |
| **A capable model still gives the wrong kind of help**: it answers too early, ignores what the user is trying to do, or ignores a stated preference. | A deterministic controller chooses the action (hint, worked example, Socratic question, assessment, …) with recorded reason codes before the model is called, and output checks enforce it, falling back to author-written text. |

<details>
<summary><b>Origin: the EduMAS paper (IEEE BigData 2024)</b></summary>

<br>

EduMAS started as the multi-agent framework in **Q. Li, D. Lee, Y. Xie and S. Chakravarty, "EduMAS: A Novel LLM-Powered Multi-Agent Framework for Educational Support," 2024 IEEE International Conference on Big Data (Big Data), pp. 8281-8288: <https://ieeexplore.ieee.org/abstract/document/10826103>.** ([BibTeX](#citing))

*Motivation.* LLM-based educational support struggles with organising knowledge, keeping expertise consistent across different parts of learning, and adapting to the learner's context. The paper proposed a **Graph Navigator**, a **Learning Coordinator** and **Specialized Agents** (concept clarifier, application analyst, experiment mentor, connection builder). On 60 college-physics questions on Newton's laws, six LLM evaluators preferred it to raw GPT-4o-mini (win rates 59%, 59% and 63% against 31%, 29% and 27% across three question types), and ablations indicated that each component contributed.

*How this repository relates to it.* This is the engineering continuation. It re-tested those design choices in controlled comparisons with adoption rules fixed in advance, and moved the emphasis to what the paper listed as future work: persistent learner state, instructional control and reliable execution. **The comparisons also simplified the default design.** In matched comparisons a single agent matched the fixed multi-agent decomposition at about half the tokens, and the lean default matched graph-expanded retrieval on answer accuracy (decisions D7 and D11 in the [engineering decision register](reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md); [`docs/ENGINEERING_EVIDENCE.md`](docs/ENGINEERING_EVIDENCE.md)). The shipped default is therefore one agent plus a deterministic controller; the multi-agent and retrieval paths remain in the code as options. The paper's results are cited for context; this version is evaluated on its own, with its own design, models and judges.

</details>

## Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <img src="docs/assets/architecture-light.svg" width="880" alt="EduMAS architecture and request flow. A Streamlit tutor app calls a FastAPI tutor server. One turn runs nine numbered steps: 1 admission, 2 normalise, 3 extract, 4 version, 5 control, 6 generate, 7 answer guard, 8 publish in one transaction, 9 remember. If a check in step 8 fails the turn rolls back, replans and generates again. The turn uses the learner record, the curriculum, a PostgreSQL or SQLite store and an OpenAI-compatible model server; textbook search and reply checks are optional and off by default.">
  </picture>
</p>

<p align="center"><sub>Numbers are the request-flow steps. Full-size figure: <a href="docs/assets/architecture-light.svg">light</a> · <a href="docs/assets/architecture-dark.svg">dark</a>.</sub></p>

<details>
<summary><b>Request flow, step by step</b></summary>

<br>

1. **Admission.** A bounded queue; beyond capacity the server answers HTTP 429 with `Retry-After`. The deadline includes queue wait.
2. **Normalise.** Ambiguous units or nothing to check: the tutor asks, with no model call.
3. **Extract.** Rules read the message against the exercise on screen. If they find no answer and the message looks like one, a model proposes and a validator accepts or rejects. Preferences and goals use the same propose-and-validate path. Writes are idempotent.
4. **Version.** Take a content-free digest of the learner's state.
5. **Control.** A deterministic controller reads the derived state and the request, and chooses an action (direct explanation, progressive hint, prerequisite review, misconception correction, Socratic question, worked example, independent assessment, confirm and extend, or clarify), recording reason codes.
6. **Compile and generate.** Build the prompt from the plan; one model call with a calculator tool.
7. **Guard.** Strip or replace a stated protected value.
8. **Publish** in one transaction: lease still current → turn not erased → cited evidence still active and learner version unchanged → insert the reply. Otherwise roll back, replan from current state and generate again.
9. **Remember.** The turn joins the learner's event history.

</details>

<details>
<summary><b>Key design decisions</b></summary>

<br>

The pattern is the same throughout: the cheap deterministic mechanism first, a model only where it earns its cost, and a validator between the model and anything durable.

- **The model proposes, code decides.** Without the validator a model stored 15 of 20 planted ineligible statements as the learner's own; with it, 0 of 20 (recall 0.91 → 0.75).
- **One agent first.** A single agent used 51% fewer tokens than the multi-agent workflow at equal outcomes (10/10); specialists exist in the code but are off.
- **State is derived on read** from graded attempts, so a correction or deletion changes every conclusion at once. The typed record is kept for control (inspect, correct, delete each item) and matches an AI-written profile on quality.
- **A deterministic controller**, not a model-chosen move: in a blind comparison it gave the answer away 2 times against 10 (AI-written profile) and 6 (model decides).
- **Textbook search and model-based reply checks are opt-in**: the lean default matched their measured accuracy at lower cost.

Every choice is recorded with alternatives, evidence level, trade-off and reversal condition in the [engineering decision register](reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md) (20 decisions). The full design is in [`reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md`](reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md).

</details>

## Where to look in the code

Five files carry most of the ideas; each opens with a docstring that states its contract.

| File | What it shows |
|---|---|
| [`src/edumas/edu/accept.py`](src/edumas/edu/accept.py) | the durable-turn contract: an accepted message becomes an idempotent keyed sequence, and publication re-checks freshness in the same transaction |
| [`src/edumas/durable.py`](src/edumas/durable.py) | durable agent execution on the existing database: worker leases, a monotonic fencing token that rolls back a stale worker's write, and checkpoints committed in the same transaction as their artifacts |
| [`src/edumas/edu/learner_state.py`](src/edumas/edu/learner_state.py) | the learner record: one table of typed observations; every estimate is a pure function computed on read, so deletion propagates instantly |
| [`src/edumas/edu/extract_hybrid.py`](src/edumas/edu/extract_hybrid.py) | rules-first extraction with a model fallback, all behind one mandatory validator |
| [`src/edumas/edu/policy.py`](src/edumas/edu/policy.py) | the deterministic controller: an ordered rule ladder that decides the kind of help before any model call |

The tests that pin the hardest guarantees: [`tests/test_publication_freshness_pg.py`](tests/test_publication_freshness_pg.py) forces each interleaving of a publication with a concurrent correction or deletion on PostgreSQL; [`tests/test_m25_recovery.py`](tests/test_m25_recovery.py) and [`scripts/m25/native_faults.py`](scripts/m25/native_faults.py) cover the crash-recovery policies.

## Quickstart

Python 3.12 and either a model server or Docker with the scripted stand-in. Complete guide, requirements and troubleshooting: [`docs/INSTALL.md`](docs/INSTALL.md).

### Run the demo

```bash
# no GPU: a scripted stand-in answers (canned wording; real plans, records and checks)
docker compose -f deploy/compose.yml --profile stub up --build

# a real model: any OpenAI-compatible server serving Qwen/Qwen3.8-27B-INT4
EDUMAS_LLM_BASE_URL=http://host.docker.internal:8006/v1 EDUMAS_LLM_MODEL=Qwen/Qwen3.8-27B-INT4 \
  docker compose -f deploy/compose.yml up --build
```

Open the **tutor console** at <http://127.0.0.1:8765> (loopback only): conversation, learner record with fix and remove, the decision behind each reply, output checks and the engineering trace. The Streamlit version of the same demo is at <http://127.0.0.1:8501>.

<p align="center">
<img src="evidence/m28/fr/browser/1_calculus_hint_and_assessment.png" width="32%" alt="Calculus hint and assessment"> <img src="evidence/m28/fr/browser/2_preferences.png" width="32%" alt="Preferences and course scope"> <img src="evidence/m28/fr/browser/3_mechanics_and_depth.png" width="32%" alt="Mechanics, depth and progress record">
<br>
<sub>The Streamlit version with the real model: progressive hints and an assessment &nbsp;·&nbsp; stated preferences and course scope &nbsp;·&nbsp; depth control and the learner's progress record. Real application and real model in a browser; workflows in <a href="docs/DEMO.md"><code>docs/DEMO.md</code></a>.</sub>
</p>

<details>
<summary><b>Native start (without Docker)</b></summary>

<br>

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements/runtime.lock -r requirements/app.txt
cp .env.example .env     # fill the endpoints; git-ignored
PYTHONPATH=src .venv/bin/python demo/tutor/server.py --port 8765      # tutor console: http://127.0.0.1:8765
PYTHONPATH=src EDUMAS_API_URL=http://127.0.0.1:8765 .venv/bin/streamlit run demo/tutor/streamlit_app.py
```

Health checks: `curl http://127.0.0.1:8765/healthz` (process up) and `/readyz` (database and model server answer).

</details>

### Run the tests

```bash
python3.12 -m venv .venv-test && .venv-test/bin/pip install -r requirements/dev.lock
PYTHON=.venv-test/bin/python PYTHONPATH=src bash scripts/ci.sh -rs    # -rs prints why each test was skipped
```

<details>
<summary><b>Test notes and requirements</b></summary>

<br>

`requirements/dev.lock` (tests) and `requirements/app.txt` (app) pin different pandas versions: install them in **separate** environments. Tests that need a database, benchmark files or the reviewer's message files skip with a reason when those are absent (about 125 in a clean copy); CI runs the database suites on SQLite and PostgreSQL. Some tests compare against the checkout's git revision, so run the suite in a git checkout. For the PostgreSQL and Qdrant tests, start the disposable local pair with `bash scripts/m25/native_infra.sh up` and `eval "$(bash scripts/m25/native_infra.sh env)"`.

**Requirements.** Qualified with `Qwen/Qwen3.8-27B-INT4` behind an OpenAI-compatible server; other models are untested. The code caps a request's context at 8,192 tokens. SQLite needs nothing else. PostgreSQL 16 is for concurrency and durable turns. Qdrant and an embedding server are optional and off by default.

</details>

## Configuration

Copy `.env.example` to `.env` (git-ignored). The most important settings:

| Setting | Effect |
|---|---|
| `EDUMAS_LLM_BASE_URL`, `EDUMAS_LLM_MODEL` | the model server |
| `EDUMAS_STATE_BACKEND=sqlite\|postgres` | where learner state lives; with `EDUMAS_SQLITE_PATH` or `EDUMAS_POSTGRES_DSN` |
| `EDUMAS_PEDAGOGY` | unset = `p9` (shipped default); `p6` is the sealed previous behaviour (rollback); `p3` and `m26` are older ones. Keep it fixed when comparing results. |
| `EDUMAS_ACADEMIC=k1` | optional textbook search (off by default) |
| `EDUMAS_ASSURANCE=det` | optional deterministic reply checks (off by default) |
| `EDUMAS_COURSES_REGISTRY=data/courses_experimental.json` | optional draft linear-algebra course (off by default) |
| `EDUMAS_RETRIEVAL=local_alias` | retrieval mode in the shipped configuration; needs no Qdrant or embedding server |
| `EDUMAS_MAX_CONCURRENT_GEN`, `EDUMAS_MAX_QUEUE`, `EDUMAS_DEADLINE_S` | admission limits (shipped values 2, 16 and 120 s; see [`configs/release.env`](configs/release.env)) |

Defaults at this release: pedagogy `p9`, academic context `k0` (off), extra assurance off.

## Results

Every live experiment fixed its protocol and pass thresholds before running, used an independent reviewer who wrote fresh messages, and was judged blind. All results use `Qwen/Qwen3.8-27B-INT4` with synthetic or benchmark-derived cases and 40 to 100 contexts per comparison; a number belongs to the system revision that produced it. Claim-by-claim grading: [`reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md`](reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md).

<sub>**Reading the labels.** `p3`, `p6`, `p9` are successive levels of the instructional controller, each building on the last (`p9` ships). `M25` to `M28` are the project's evaluation rounds, in order. `R0` to `R3` are the crash-recovery policies (naive retry, full restart, checkpoint resume, version-aware resume), `X0` to `X3` the extraction designs, and `L1` to `L5` the ways of keeping the learner (`L5` is EduMAS).</sub>

### Representative results

| Question | Result | Workload |
|---|---|---|
| Does adaptive extraction save calls? | **29% fewer** extraction calls (rules-first vs always-on) at F1 0.833 vs 0.842 | 96 live cases (class B/C) |
| How does the typed record compare with a model-written profile? | **equal quality** (61% acceptable each), plus item-level inspect, correct and delete | M28-I, 100 contexts |
| Does the instructional controller help? | acceptable replies **61% → 83%** (`p3`); `p6` reaches **83%** on chat and on wrong answers | reviewer-written messages; each level separately |
| Is a lean default as accurate as retrieval? | **yes**: 90% correct vs 90% (textbook search) and 88% (graph-expanded), with ~45% fewer prompt tokens | 60 questions |
| Do deterministic reply checks suffice? | **yes**: a model-based checker caught nothing extra and cost about 34% more calls | 50 contexts |
| Does recovery stay correct? | stale replies **56% → 0%** | 216 scripted-provider trials, PostgreSQL |
| Does isolation hold? | **0** cross-learner or cross-course reads; peak data-path throughput 90.2 turns/s | 39,813 scripted turns (**scripted** model) |
| Release qualification | 2,368 tests passed with PostgreSQL and Qdrant, 2,239 in a fresh virtual environment, 0 failed; process-death test 60/60; real-model browser run 24 of 25 checks; real-model recovery 4 of 4 scenarios | developer-run, research revision `64701bb`; see [`docs/ENGINEERING_EVIDENCE.md`](docs/ENGINEERING_EVIDENCE.md) |

### Evidence levels

> [!TIP]
> **Established** (synthetic learners, one model, blind coding-agent review):
> - The `p3` controller (the shipped `p9` builds on it) reads help requests far better than the earlier default: acceptable teaching **83% vs 61%**, answers given away **8% vs 35%**, help routed to a hint **87% vs 23%** (paired interval of the gain [0.12, 0.33]).
> - It generalises to phrasing the developer never saw: 66 messages written by the reviewing coding agent, help routing 87%.
> - A worker killed or frozen mid-turn, a preference corrected mid-turn, or an erased interaction never produces a duplicate, stale or erased reply at the final default, in all four real-model scenarios (kill, change, delete, zombie; one run each).
> - Crash recovery: stale replies **56% → 0%** on a scripted provider.

> [!NOTE]
> **Promising, next to confirm on larger runs:**
> - Against a strong prompted tutor with no memory, `p3` scored 83% vs 70% acceptable; the paired interval includes zero, so a larger comparison is the next step.
> - `p6` lifts chat and wrong-answer handling to 83% each on a new context set (up from 0% and 38% at `p3`).
> - `p9` halves help disclosures (2 → 1 of 16 help contexts) and adds 2 all-acceptable replies of 40.
> - A real-browser run at the final default passed 24 of 25 checks; the one miss was a wrong expectation in the check itself.
> - Following a learner's stated style is the next improvement target (50% acceptable vs 70% under the previous default).

<details>
<summary><b>Reproducing the results</b></summary>

<br>

The tables in the reports can be recomputed from the recorded rows and judgments; the live model runs and the reviewer's judgments are kept as committed records. In this repository, five of nine recent analyses reproduce from the repository alone; the other four use a benchmark file or benchmark text that needs an authorised download. [`docs/REPRODUCING.md`](docs/REPRODUCING.md) says which are reproducible, which need an authorised dataset, which need a model server, and which are records only.

```bash
python scripts/m28/reproduce_analyses.py                              # REPRODUCED / DIFFERENT / SKIPPED with reason
python scripts/m28/verify_excerpts.py && python scripts/m28/figures.py --check
```

</details>

## Scope and next steps

EduMAS v0.1.0 is a **research preview** for local research, engineering evaluation and educational experimentation. Release identity and checksums: [`RELEASE_MANIFEST.json`](RELEASE_MANIFEST.json).

- **Evaluation setting.** Synthetic learners, blind review by coding agents, one qualified 27B model and 40 to 100 contexts per comparison. Learning-outcome claims await a study with real students and educator graders (a roadmap item).
- **Freshness guarantee.** Publication-time freshness is enforced on durable turns, which take the learner's row lock and re-check what the plan read inside the publication transaction; `tests/test_publication_freshness_pg.py` forces every interleaving with a concurrent add, correction, removal or deletion on PostgreSQL. Freshness on the non-durable path and behaviour under load and across hosts are [roadmap](ROADMAP.md) items.
- **Demo deployment.** The demo uses a server-issued token, binds to `127.0.0.1` and is meant for local use. The help shown to the learner is reported by the client.

<details>
<summary><b>Further scope notes</b></summary>

<br>

- Improvement targets: following a stated style; permitted full solutions (2 of 6 in the last confirmation); some concept questions asked during an exercise (3 to 4 of 8 acceptable). The answer guard and computation check are lexical, and indirect disclosure is a research direction.
- Recovery was tested for process faults; deletion is logical erasure (physical storage and backups are out of scope). One diagnostic worker exit (code 1, once in about 70 runs) is logged as an open item.
- Real-model concurrency and scale are the next measurements; the scripted-model figures above measure the data path.
- Content: 15 concepts and 61 numeric exercises written by the project, in English; educator-reviewed curricula are a roadmap item.

</details>

<details>
<summary><b>Path to production</b></summary>

<br>

Real authentication and authorisation; a **server-authoritative** record of the help shown; protected assessment information; privacy, retention and physical-erasure controls; admission and overload management at the edge; batched model serving; monitoring; educator review of the content; a data-protection review before any real student data.

</details>

## Roadmap

[`ROADMAP.md`](ROADMAP.md): reliability and correctness first (PostgreSQL concurrency qualification, publication-time consistency), then educational quality, scalability evidence, production prerequisites and human research.

## Educational workflows

Explain a concept · progressive hints on an open exercise (three levels) · plain feedback on a wrong answer without giving the right one · prerequisite review · independent assessment (a helped answer is recorded as assisted) · persistent depth and style preferences with their scope · course switching with isolated records · inspect, correct and delete what the system believes about you.

## Documentation and layout

<details>
<summary><b>Documentation map</b></summary>

<br>

| You want | Read |
|---|---|
| the three engineering articles, on the web and as Markdown | [qiaomuli150.github.io/EduMAS](https://qiaomuli150.github.io/EduMAS/), [`reports/EDUMAS3_M28/articles/`](reports/EDUMAS3_M28/articles/) |
| every result by engineering question, with alternatives, evidence and reproduction class | [`docs/ENGINEERING_EVIDENCE.md`](docs/ENGINEERING_EVIDENCE.md) |
| the system in one page, then in detail | [`reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md`](reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md) |
| why each choice was made, including rejected alternatives | [`reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md`](reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md) |
| how each claim is graded against its evidence | [`reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md`](reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md) |
| datasets, baselines, data classes | [`reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md`](reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md) |
| capacity, and what production would need | [`reports/EDUMAS3_M28/PRODUCTION_CAPACITY_AND_SCALABILITY.md`](reports/EDUMAS3_M28/PRODUCTION_CAPACITY_AND_SCALABILITY.md) |
| installing, running the demo, reproducing | [`docs/INSTALL.md`](docs/INSTALL.md), [`docs/DEMO.md`](docs/DEMO.md), [`docs/REPRODUCING.md`](docs/REPRODUCING.md) |
| evaluation protocols and results of each round | `reports/EDUMAS3_M28/` (`PROTOCOL_*.md`, `*_RESULT*.md`) and earlier `reports/EDUMAS3_M2*/` |
| licence and third-party material | [`docs/LICENSE_DECISION.md`](docs/LICENSE_DECISION.md), [`docs/LICENSE_INVENTORY.md`](docs/LICENSE_INVENTORY.md), [`reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md`](reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md) |
| what changed | [`CHANGELOG.md`](CHANGELOG.md), [`docs/RELEASE_NOTES_v0.1.0.md`](docs/RELEASE_NOTES_v0.1.0.md) |

</details>

<details>
<summary><b>Repository layout</b></summary>

<br>

| Path | Contents |
|---|---|
| `src/edumas/` | runtime: service, durable execution (`durable.py`, `edu/accept.py`), storage, admission and serving, the educational layer (`edu/`: extraction, learner state, curriculum, controller, guard) |
| `demo/tutor/` | tutor server, tutor console (`index.html`, `static/`) and Streamlit app |
| `deploy/` | container files (`compose.yml`, `Dockerfile`) |
| `data/` | course packages (mechanics, calculus; an experimental linear-algebra draft) |
| `tests/` | the test suite |
| `scripts/` | CI script, evaluation and reproduction tooling (`scripts/m28/` for the final analyses) |
| `evidence/` | the evidence that may be redistributed |
| `reports/` | design, registers, protocols, results and the three articles |
| `docs/` | install, demo, reproduction, licence and evidence guides |
| `site/` | the engineering-articles web site (generated from `reports/EDUMAS3_M28/articles/` by `scripts/site/build_site.py`) |

Exported from a recorded research revision without git history (`RELEASE_MANIFEST.json`, `SOURCE_REVISION`). Benchmark text, reviewer message files, credentials and private learner data are not included.

</details>

## Citing

If you use this repository, please cite the paper and this repository. GitHub's **Cite this repository** button reads [`CITATION.cff`](CITATION.cff). To report a problem or contribute, see [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md).

```bibtex
@inproceedings{li2024edumas,
  author    = {Li, Q. and Lee, D. and Xie, Y. and Chakravarty, S.},
  title     = {{EduMAS}: A Novel {LLM}-Powered Multi-Agent Framework for Educational Support},
  booktitle = {2024 IEEE International Conference on Big Data (Big Data)},
  year      = {2024},
  pages     = {8281--8288},
  url       = {https://ieeexplore.ieee.org/abstract/document/10826103}
}

@software{edumas_v010,
  title   = {{EduMAS}: persistent, personalised {AI} agents for educational support},
  year    = {2026},
  version = {0.1.0},
  url     = {https://github.com/QiaomuLi150/EduMAS}
}
```

## Licence

Licensed under the **Apache License 2.0** ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)). Third-party material keeps its own terms ([`docs/LICENSE_INVENTORY.md`](docs/LICENSE_INVENTORY.md), [`reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md`](reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md)); how the choice was made: [`docs/LICENSE_DECISION.md`](docs/LICENSE_DECISION.md).
