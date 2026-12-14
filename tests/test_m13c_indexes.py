"""M13-C: versioned scalability indexes — presence, idempotence, opt-out, upgrade of a populated pre-M13-C database, plan usage, no redundant indexes. SQLite always; PostgreSQL with EDUMAS_TEST_PG_DSN."""
import os, re, uuid
import pytest
from edumas import scale_indexes
from edumas.durable import Durable
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

ALL = {n for g in scale_indexes.INDEXES.values() for n, *_ in g}
QUERIES = {  # index -> (sql, args) that must be served by it
    "ix_messages_session_ts": ("SELECT role, content FROM messages WHERE session_id=? ORDER BY created_at DESC, msg_id LIMIT ?", ("s", 10)),
    "ix_artifacts_run_node_gen": ("SELECT node,generation,COUNT(*) FROM artifacts WHERE run_id=? GROUP BY node,generation", ("r",)),
    "ix_events_run_ts": ("SELECT ts,kind,data_json FROM events WHERE run_id=? ORDER BY ts", ("r",)),
    "ix_wf_running_lease": ("SELECT wf_id FROM wf_workflows WHERE status='running' AND lease_until<?", (1.0,)),
    "ix_wf_queued_created": ("SELECT wf_id FROM wf_workflows WHERE status='queued' ORDER BY created_at LIMIT 1", ()),
    "ix_outbox_pending_created": ("SELECT outbox_id FROM mem_index_outbox WHERE status='pending' ORDER BY created_at LIMIT ?", (5,)),
    "ix_outbox_pending_learner": ("SELECT COUNT(*) FROM mem_index_outbox WHERE learner_id=? AND status='pending'", ("L",)),
    "ix_inflight_learner_status": ("SELECT COUNT(*) FROM mem_index_inflight WHERE learner_id=? AND status IN ('prepared','open','dispatched')", ("L",)),
}


def mk(repo): Durable(repo); MemoryStore(repo); return repo


def names(repo):
    if repo.backend == "postgres": return {r[0] for r in repo.q("SELECT indexname FROM pg_indexes WHERE schemaname=current_schema()")}
    return {r[0] for r in repo.q("SELECT name FROM sqlite_master WHERE type='index'")}


def uses(repo, idx, sql, args):
    if repo.backend == "postgres":
        repo.conn.execute("SET enable_seqscan=off"); plan = " ".join(r[0] for r in repo.q("EXPLAIN " + sql, args)); repo.conn.execute("RESET enable_seqscan"); return idx in plan
    return idx in " ".join(r[3] for r in repo.q("EXPLAIN QUERY PLAN " + sql, args))


@pytest.fixture(params=["sqlite", "postgres"])
def make(request, monkeypatch):
    """Factory: builds a fresh repo (schema/indexes created at construction, honouring EDUMAS_SCALE_INDEXES at that moment)."""
    made = []
    def f():
        if request.param == "postgres":
            dsn = os.environ.get("EDUMAS_TEST_PG_DSN")
            if not dsn: pytest.skip("no PostgreSQL DSN")
            sch = "m13ct_" + uuid.uuid4().hex[:8]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); r = Repo("postgres", dsn=dsn); made.append((r, sch))
        else: r = Repo("sqlite", ":memory:"); made.append((r, None))
        return r
    yield f
    for r, sch in made:
        if sch: r.conn.rollback(); r.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); r.conn.commit(); r.conn.close()


@pytest.fixture
def repo(make): return make()


def test_fresh_database_has_every_index_and_versions_recorded(repo):
    mk(repo); assert ALL <= names(repo)
    assert {r[0] for r in repo.q("SELECT version FROM schema_migrations_app WHERE substr(version, 1, 10) = '014_scale_'")} == {"014_scale_core", "014_scale_durable", "014_scale_memory"}


def test_migration_is_idempotent_and_opt_out_works(repo, monkeypatch):
    mk(repo); before = names(repo)
    with repo.tx(): assert all(scale_indexes.apply(repo, g) == [] for g in scale_indexes.INDEXES)          # already recorded: no-op
    assert names(repo) == before
    monkeypatch.setenv("EDUMAS_SCALE_INDEXES", "0")
    with repo.tx(): assert scale_indexes.apply(repo, "core") == []


def test_upgrade_of_a_populated_pre_m13c_database(make, monkeypatch):
    monkeypatch.setenv("EDUMAS_SCALE_INDEXES", "0"); repo = make(); mk(repo); assert not (ALL & names(repo))            # a pre-M13-C database: tables, no scale indexes
    sid = repo.create_session()
    with repo.tx():
        for i in range(50): repo.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (f"m{i}", sid, "user", "x", None, float(i)))
    monkeypatch.delenv("EDUMAS_SCALE_INDEXES")
    for g in scale_indexes.INDEXES:
        with repo.tx(): assert scale_indexes.apply(repo, g)
    assert ALL <= names(repo) and len(repo.history(sid, 10)) == 10 and repo.history(sid, 3)[-1]["content"] == "x"       # data intact, history order unchanged


@pytest.mark.parametrize("idx", sorted(QUERIES))
def test_each_index_serves_its_documented_query(repo, idx):
    mk(repo); sql, args = QUERIES[idx]
    if idx.startswith("ix_outbox_pending") and repo.backend == "postgres":      # planner choice on an EMPTY table is arbitrary between the two partial indexes: mirror the evaluation (2% pending, ANALYZE)
        with repo.tx():
            for k in range(3000): repo.x("INSERT INTO mem_index_outbox VALUES(?,?,?,?,?,?,?,?,?,?)", (f"o{k}", f"L{k % 50}", f"i{k}", 1, "upsert", "pending" if k % 50 == 0 else "done", 0, None, float(k), None))
        repo.conn.execute("ANALYZE mem_index_outbox"); repo.conn.commit()
    assert uses(repo, idx, sql, args)


def test_no_redundant_indexes():
    seen = {}
    for g in scale_indexes.INDEXES.values():
        for name, table, tail, _q in g:
            cols = tuple(c.strip().split()[0] for c in re.match(r"\(([^)]*)\)", tail).group(1).split(",")); pred = tail.split(")", 1)[1].strip(); key = (table, pred)
            for other in seen.get(key, []): assert not (cols[:len(other)] == other or other[:len(cols)] == cols), f"{name} is a prefix of/redundant with another index on {table}"
            seen.setdefault(key, []).append(cols)
    assert len(ALL) == 8                                            # every added index is justified in INDEXES (served query documented)
