# EduMAS 3.0 — unified architecture and capability/limitation inventory (integrated candidate)

Sealed integrated candidate: tag `candidate-edumas3-m12` (branch `edumas3-m12`). Composition, each as an isolated commit so effects stay attributable:
1. `candidate-edumas3-m10` (base; unchanged) → 2. `m12-step1-m10r` Codex M10-R remediation (SOURCE.patch sha256 `b1deeec6…`, reviewed + hash-verified) → 3. `m12-step2-recovery` topology-aware recovery validation → 4. `m12-step3-c3a` C3a context-budget fix (separate commit) → 5. tooling only (adapter, harnesses, tests).
Rejected, not integrated: M11 C1, C2 (verifier/teaching prompts unchanged), C3b (not promoted).

## Layers
* **Runtime:** typed JSON action protocol, async DAG executor, generation fencing, content-addressed artifacts, CAS session versions, idempotency keys, release gate (`release.final_gate`) — unchanged.
* **Durable execution (M10/M10-R):** `wf_workflows` leases + monotonic epochs (PostgreSQL clock, row locks, SKIP LOCKED), transactional acquisition, fenced writes for artifact commit/checkpoint/recovery mutation/publication (`workflow_writes` guard), payload+checkpoint digests and lineage validation on resume, bounded attempts → terminal `dead`, provider-attempt journal (`wf_provider_attempts`: reserved → possibly_invoked → response_received / outcome_unknown → result committed).
* **Memory:** PostgreSQL authoritative, Qdrant derived; dispatch-intent protocol (`index_intents`): prepared intents cannot send after erasure; dispatched intents survive lease expiry and block the erasure certificate; version-specific point reconciliation; M9-B erasure semantics.
* **Recovery topology (M12):** validators name nodes by role; `Executor._sanitize_problems` turns any target absent from the active workflow DAG into an UNATTRIBUTED problem (event `invalid_recovery_target`), which already has a bounded safe path (verifier ⇒ UNRESOLVED/abstain; otherwise one conservative restart then explicit abstention). Verification is never skipped.
* **Memory context budget (C3a):** `arm_context('m3')` enforces `budget_tokens` by role priority (teaching, diagnostic, curriculum, solver, verifier), whole blocks only.

## Capabilities (evidence-backed)
Effectively-once logical state under crash/zombie/duplicate workers (SQLite and real PostgreSQL); at-least-once inference with an explicit accounting of unknown provider outcomes; erasure that is never falsely certified; checkpoint corruption → bounded recompute or terminal failure; budget-compliant m3 memory context; recovery without crashes on invalid verifier targets.
## Limitations (honest inventory)
* Physical erasure stays **pending indefinitely** when a dispatched external index write has an unresolvable outcome (no external quiescence authority); legacy namespaces block completion until retired.
* Provider-side billing for ambiguous calls is not reconciled; a successor may repeat inference.
* C3a keeps only teaching+diagnostic memory blocks inside the 600-token budget (curriculum/solver/verifier blocks starved in the m3 arm); gold-turn coverage 78/114 vs 79/114 baseline; end-to-end correctness measured on a subset only (see C3a report).
* Verifier weakness (conceptual non-numeric errors can be confirmed; seen in baseline) is unfixed; prompt optimizations were rejected.
* Two original independent tests (`expired_index_marker…`, `sigstop_indexer…`) assert the legacy point-key/marker representation and are replaced by schedule-equivalent tests; they are kept unmodified and deselected.
* SQLite: a frozen writer holding the lock blocks other workflows (PostgreSQL does not).
* Not production-ready; no self-certification.
