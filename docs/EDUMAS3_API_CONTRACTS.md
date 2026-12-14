# EduMAS 3.0 interface contracts (version `m81-1`; supersedes `m78-1`, which remains the contract of tag `candidate-edumas3-m7m8`)

## Flags (all default OFF / safest)
`EDUMAS_SKILLS=1` (M7). `EDUMAS_MEMORY=1` (M8; **requires authentication**, see below). `EDUMAS_MEMORY_INDEX=0` (disable Qdrant derived index). `EDUMAS_MEMORY_MODE=m3|m2plus` (default `m3`; `m2plus` = raw retrieval baseline, no structured memory). `EDUMAS_MEMORY_EXTRACT=deterministic|hybrid|llm` (default `deterministic`; `llm` is an evaluation arm only). `EDUMAS_ADMIN_ENDPOINTS=1` (default OFF: memory-administration endpoints return 404). `EDUMAS_AUTH_KEYS=<json file>`, `EDUMAS_MEM_SECRET` (optional; random per process otherwise).
With every flag OFF the M6.2 execution path is unchanged.

## Authentication and authorization (M8.1 P0)
`Authorization: Bearer <key>`. The key file holds only SHA-256 hashes: `{"keys":[{"sha256":"…","principal":"p1","learners":["L1"],"admin":false}]}`. A principal may act only on its listed learners (admin: any learner, only through enabled admin endpoints).
- `POST /v1/sessions {learner_id}`: 401 no/invalid key; 403 principal not authorized for that learner (checked **before** anything is created); 409 session already bound to another learner; 403 session already bound to another principal. The binding records the principal.
- `POST /v1/sessions/{sid}/turns` on a learner-bound session: only the binding principal (401/403 otherwise), checked before idempotency lookup, retrieval or execution (no run, no replay, no events for a denied caller).
- Executor boundary: memory text reaches an agent context only with an HMAC proof bound to (session, learner, run, blocks, concept state, used ids); anything else is stripped and a `memory_rejected` event is recorded.
- Storage boundary: every learner-scoped `MemoryStore` read/write/erase/consolidate/bind requires a `Principal` authorized for that learner (`AuthError` otherwise; denials and grants are written to `mem_audit`). `enforce=False` exists only for offline library tests and evaluation harnesses.
- `DELETE /v1/learners/{id}/memory`, `POST /v1/learners/{id}/memory/consolidate`: 404 unless `EDUMAS_ADMIN_ENDPOINTS=1`; then 401/403 unless the principal is authorized for that learner. Erasure also purges the M2+ raw index.

## Trace events (per run, `GET /v1/runs/{run_id}`; ids/versions/hashes only, no learner text)
`memory_extraction` {extractor, candidates[kind,key,basis,event_id], llm_called/approved/rejected/usage when hybrid} → `memory_write` {decisions[key,kind,basis,action,reason,item_id,version,status]} → `memory_retrieval` {eligible[item_id,version,subtype,relevance,selected,not_selected_reason], dropped[], stats} → `memory_injection` {items[item_id,version,roles,subtype,key,value,basis,status,evidence[event_id,artifact_id],checks], block_sha256, current_constraint, current_explicit_overrides} → `memory_validation` {ok, violations[], checks_are:"structural", mandatory_requirements} → `memory_utilization` {items[status: observed|not_observed|consistent|inconsistent|indeterminate|not_observable, method:"lexical/length markers (structural; not a semantic judgment)"]}; plus `memory_used`, `memory_rejected`, `skill_invocation`. A validation violation withholds memory from agents.

## Skills, tables
Unchanged from m78-1 (`skills.Registry`, `skill_invocations`). Tables added in M8.1: `mem_audit`; `mem_session_owner.principal_id`. Qdrant: derived `edumas3_memory_v1` (M3) and `edumas3_raw_v1` (M2+); never authoritative; every point re-validated against PostgreSQL before injection.

## Extraction (library)
`memory.extract.explicit_preferences_ex(text)` → (key, value, basis) with sentence-level scope guards (`memory.scope`: injection ⇒ message ignored; temporary / question / hypothetical / other-person ignored; hedged ⇒ `inferred`). `memory.llm_extract.hybrid_extract(llm, text, …, mode)`; `approve()` is the deterministic gate; storage is decided only by the write policy.

## m10 (durable execution)
Opt-in: `Executor.run(..., dur=Durable, lease=Lease)`. New tables per migration 010/011. `FencedOut` = caller lost the lease epoch (nothing written). `finish_run(in_tx=…)` returns `published|already_published`.
`complete_erasure` additionally returns `open_inflight` and is `complete` only when it is 0. See docs/M10_DURABLE_EXECUTION.md.
