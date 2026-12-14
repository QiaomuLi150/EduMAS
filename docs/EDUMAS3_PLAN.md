# EduMAS 3.0 (M7–M8) implementation plan — branch `edumas3-m7m8` from `candidate-M6.2` (5dc3c33)

Endpoints verified 2026-11-27: BF16 Qwen3.8-27B :8010 (edumas-qwen38-bf16), Qwen3-VL-Embedding-2B :8001, Qdrant :6333, PostgreSQL `edumas` schema. No restarts / GPU changes.
References verified (4 of 5 readable; AWS page body not retrievable, so no AWS-specific claim is used): Uber (3-stage progressive skill loading, per-invocation cost accounting, with/without-skill ablation), Anthropic memory (offline consolidation, one page per entity, bounded injection, fixed write rules can hurt), Google scaling (coordination cost grows with tool count; topology must match task), Anthropic managed agents (append-only event log, recoverable session state).

## Audit-derived targets
- Solver spends 2–3 LLM calls per task on arithmetic/algebra the `solve`/`calc`/`convert` tools already do exactly; curriculum retrieval is deterministic but not a first-class unit.
- Invariants to preserve unchanged: validators, lineage hashing, generation fencing, CAS session versions, session-scoped idempotency (M6.2), verifier independence/no recovery feedback (M6.2), leak checks, per-request call cap.
- Persistence today: messages per session only; context compiler keeps the last 4 messages of one session — no learner identity, no cross-session memory.

## M7 (flag `EDUMAS_SKILLS=1`, default OFF => M6.2 path byte-identical)
`src/edumas/skills.py`: SkillSpec registry (id, version, description, applicability, in/out schema, tools, permissions, mode, budgets, validation, fallback, provenance); compact catalog; detail loaded on selection. Deterministic skills: symbolic_equation_solve, unit_conversion, concept_graph_navigation. LLM/hybrid wrappers (same prompts as p3, so no behaviour drift): misconception_diagnosis, constraint_hint, solution_verification. Not applicable -> specialist agent with recorded fallback reason. Table `skill_invocations`; skill outputs are ordinary artifacts (lineage, selective recovery unchanged).

## M8 (flag `EDUMAS_MEMORY=1`, default OFF)
PostgreSQL authoritative `mem_*` tables; Qdrant `edumas3_memory_v1` derived index via idempotent outbox; deterministic write policy (explicit / observed / inferred / confirmed; no mastery from one success); bounded consolidation worker; owner-scoped retrieval re-validated against PG before injection; typed rendering only (no raw learner text in prompts), injection patterns rejected; explicit current constraints always win.

## Budget
Initial limits 800 attempts / 900k tokens / 2 concurrent / 12 h, separate accounting per category (skills, memory_extraction, consolidation, eval arms). Small DEV pilots first.
