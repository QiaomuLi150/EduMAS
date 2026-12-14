# M10 — Durable Agent Execution (architecture)

Branch `edumas3-m10`, base `candidate-edumas3-m9b.1`. No Codex durable-execution design or reference implementation existed
(searched `codex_*`, `atg_trace_analysis`); the contracts below are therefore a *proposed* interface for Codex to review.

## Guarantees (and non-guarantees)
* **At-least-once execution** of a node: a worker that dies mid-call leaves a lost inference; the resumed workflow repeats it. Counted, never hidden.
* **Effectively-once logical state**: an artifact, its checkpoint and the publication are committed only by the holder of the current lease epoch, inside one
  transaction that re-reads the epoch; publication is idempotent. **There is no exactly-once LLM inference claim.**

## Components (`src/edumas/durable.py`, no new infrastructure: PostgreSQL/SQLite through `Repo`)
| Piece | Mechanism |
|---|---|
| `wf_workflows` | status queued/running/succeeded/failed/dead, `epoch` (monotonic fencing token), owner, `lease_until`, attempts/max_attempts, scheduler-state blob |
| Acquisition | one transaction: `SELECT … FOR UPDATE SKIP LOCKED` (PG) / `BEGIN IMMEDIATE` (SQLite); every grant does `epoch+1` |
| Heartbeat | extends the lease only `WHERE epoch=? AND owner=?`; `False` ⇒ fenced, the worker cancels its run |
| `recover_expired()` | expired running → queued; `attempts>=max_attempts` → `dead` + run marked failed (bounded retries, terminal failure) |
| Fence | `Durable.fence()` runs **inside** the artifact-commit and publication transactions; mismatch ⇒ `FencedOut`, transaction rolls back |
| `wf_nodes` | node checkpoint (artifact id, generation, epoch, tool log) written in the same transaction as the artifact (`commit_artifact(in_tx=…)`) |
| Publication | `finish_run/abort_run(in_tx=…)`: fence + terminal workflow marker in the CAS transaction; a terminal run is a no-op (`already_published`) |
| Resume (`Executor._resume`) | scheduler counters are **event-sourced** from `recovery` events (a crash may precede the last state blob); a node is restored only if its artifact is committed at the current generation, validated, hashes to `content_hash`, and its lineage inputs are restored with matching ids/hashes; otherwise it and its dependents are recomputed; in-flight attempts of the dead epoch are recorded `abandoned_by_crash` |

## Memory consistency
`mem_index_inflight` (migration 011): marker committed **before** the vector can become visible, resolved after the post-upsert authoritative fence.
`reconcile_inflight()` re-validates expired markers against PostgreSQL and deletes unauthorised vectors. `complete_erasure` is **not** complete while a marker is open.
Control (m9b.1 behaviour) reproduced the defect: erasure declared `complete`, then a delayed worker's stale upsert + death left a visible vector with nothing recording it.

## Flags / compatibility
Durability is opt-in per call (`Executor.run(..., dur, lease)`); without it behaviour is byte-identical to m9b.1 (all 212 prior tests + Codex 59/59 pass).
`FOR UPDATE` contention and SQLite single-writer are the only locking assumptions. A SIGSTOP-frozen process holding a SQLite write lock blocks others (PostgreSQL does not have this property).

## Known limits
Inference attempt records of a dead worker are not persisted (only `attempt_started` events); the provider-side log is the source of truth in the evaluation.
Lease-based detection adds up to one lease of recovery latency (D1 median 1.64 s with a 1.0 s lease vs D0 0.46 s); an early-release on `waitpid` is not implemented.
Not exercised: multi-host clock skew (leases use the DB-writer's clock), live LLM runs.
