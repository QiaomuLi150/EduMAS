# EduMAS v0.1.0: Research Preview

*Persistent personalised AI agents for educational support.* A production-oriented research-engineering prototype. **Intended for local research, engineering evaluation and educational experimentation. It is not a qualified public multi-user educational service.**

## What it is
A tutor for introductory mechanics and calculus built from one model agent, a typed per-course learner record, a deterministic controller and a durable execution layer, with a Streamlit app, a FastAPI server, SQLite or PostgreSQL state and container configuration. Education is the application domain; the mechanisms are transferable to other personalised agents.

## Supported educational workflows
Concept explanations · progressive hints · plain feedback on wrong answers · prerequisite review · independent assessment · persistent depth and style preferences · course switching with isolated records · inspecting, correcting and deleting what the system believes.

## Three engineering contributions
- **Version-aware durable execution.** Ordinary checkpoint resume published stale replies in 15 of 27 correction cases in 216 scripted-provider fault trials (real `SIGKILL`, PostgreSQL); version-aware resume 0 of 27; fenced full restart 0 of 27 with more recomputation. Four actual-model recovery cases passed at the shipped default.
- **Adaptive persistent agent intelligence.** Extraction F1 0.842 (model on every message, 96 calls) vs 0.830 (adaptive, 68 calls): about 29% fewer calls, not shown equivalent. A model-written profile matched the typed record on fresh cases; negative findings are kept.
- **Intent-aware instructional control.** `p3`: 55/66 vs 40/66 acceptable, 4/48 vs 17/48 answers given away, 26/30 vs 7/30 help routed to a hint. `p6`: 20/24 conversational and 20/24 wrong-answer handling. The shipped `p9` corrects a targeted defect and carries the label **"defect not exercised live; the effect rests on the scripted reproducers"**. Each result belongs to its level; superiority over a strong prompted tutor (46/66) is not claimed.

## Qualification (developer-run; independent reviewer reproduced five of nine recent analyses from the sanitized artifact)
2,368 tests passed with PostgreSQL and Qdrant and 2,239 in a fresh virtual environment, 0 failed; the process-death test 60/60 after a synchronisation fix; actual-model browser 24/25 checks (the one failed check had a wrong expectation, kept in the record); actual-model recovery 4/4; 39,813 scripted-provider turns at a peak data-path throughput of 90.2 turns/s (a scripted model: not a capacity claim).

## Install and reproduce
`docs/INSTALL.md`, `docs/DEMO.md`, `docs/REPRODUCING.md`. Quick start: `docker compose -f deploy/compose.yml --profile stub up --build` (scripted stand-in, no GPU) or point `EDUMAS_LLM_BASE_URL` at a server for `Qwen/Qwen3.8-27B-INT4`.

## Known limitations
Synthetic learners and coding-agent reviewers; one model; no human or educator evaluation; no real authentication; freshness at publication under concurrent PostgreSQL writers is unqualified; weak on permitted full solutions, concept questions during an exercise and indirect disclosure; real-model concurrency unmeasured; four of nine analyses need restricted inputs. Details in the README.

## Future priorities
Reliability and correctness (PostgreSQL concurrency qualification), educational quality, scalability evidence, production prerequisites, human research: `ROADMAP.md`.

## Licence
Apache License 2.0 (`LICENSE`, `NOTICE`). Third-party material (dependencies, textbooks, datasets, model weights) keeps its own terms; none of the datasets, textbooks or weights is included.
