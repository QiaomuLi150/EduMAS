"""M13-C versioned scalability indexes (SQLite + PostgreSQL, `CREATE INDEX IF NOT EXISTS`, per-table-group migrations in `schema_migrations_app`).
Each index exists because a measured query predicate scanned the whole table (ATG M13 evaluation; plans in reports/EDUMAS3_M13C). Partial indexes are used where the hot predicate selects a small,
bounded status subset (queued/running workflows, pending outbox rows), so their write overhead and size stay proportional to LIVE work, not history.
Disable with EDUMAS_SCALE_INDEXES=0 (matched A/B against the pre-M13-C access paths)."""
from __future__ import annotations
import os, time

# group -> [(index name, table, columns/predicate DDL tail, query it serves)]
INDEXES = {
    "core": [
        ("ix_messages_session_ts", "messages", "(session_id, created_at DESC, msg_id)", "Repo.history: WHERE session_id=? ORDER BY created_at DESC, msg_id LIMIT ?"),
        ("ix_artifacts_run_node_gen", "artifacts", "(run_id, node, generation)", "Executor._durable_candidates GROUP BY node,generation; Repo.artifacts/export WHERE run_id=?"),
        ("ix_events_run_ts", "events", "(run_id, ts)", "Repo.events WHERE run_id=? ORDER BY ts (every durable resume, run views)"),
    ],
    "durable": [
        ("ix_wf_running_lease", "wf_workflows", "(lease_until) WHERE status='running'", "Durable.recover_expired: status='running' AND lease_until<?"),
        ("ix_wf_queued_created", "wf_workflows", "(created_at) WHERE status='queued'", "Durable.acquire: status='queued' ORDER BY created_at LIMIT 1"),
    ],
    "memory": [
        ("ix_outbox_pending_created", "mem_index_outbox", "(created_at) WHERE status='pending'", "MemoryIndex.sync: status='pending' ORDER BY created_at LIMIT ?"),
        ("ix_outbox_pending_learner", "mem_index_outbox", "(learner_id) WHERE status='pending'", "complete_erasure / certification: learner_id=? AND status='pending'"),
        ("ix_inflight_learner_status", "mem_index_inflight", "(learner_id, status)", "unresolved()/certification counts per learner"),
    ],
}


def _table_exists(repo, table: str) -> bool:
    if repo.backend == "postgres":
        return bool(repo.q("SELECT 1 FROM information_schema.tables WHERE table_name=? AND table_schema=current_schema()", (table,)))
    return bool(repo.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def apply(repo, group: str, concurrently: bool = False) -> list[str]:
    """Create the group's indexes (only for tables that exist) and record the migration. Idempotent. `concurrently` (PostgreSQL only; must run OUTSIDE a transaction) avoids blocking writes on big tables."""
    if os.environ.get("EDUMAS_SCALE_INDEXES") == "0": return []
    version = f"014_scale_{group}"
    if repo.q("SELECT 1 FROM schema_migrations_app WHERE version=?", (version,)): return []
    made = []
    for name, table, tail, _q in INDEXES[group]:
        if _table_exists(repo, table):
            conc = " CONCURRENTLY" if (concurrently and repo.backend == "postgres") else ""
            repo.x(f"CREATE INDEX{conc} IF NOT EXISTS {name} ON {table} {tail}"); made.append(name)
    if len(made) == len(INDEXES[group]): repo.x("INSERT INTO schema_migrations_app VALUES(?, ?)", (version, time.time()))      # recorded only when every table of the group existed
    return made
