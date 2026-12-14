"""M13-A: failure recovery under concurrent execution + atomic admission on real PostgreSQL (same tests run on SQLite by default; PG with EDUMAS_TEST_PG_DSN / isolated schema)."""
import asyncio, json, os, threading, uuid
import pytest
from conftest import REQ, FakeLLM
from edumas.admission import AdmissionError, Governor
from edumas.durable import Durable
from edumas.executor import Executor
from edumas.knowledge import Graph
from edumas.storage import Repo
from edumas.workflows import build
from test_m10_durable import Clock, Crash, CrashAfter


def test_concurrent_workflows_with_worker_crashes_publish_exactly_once(env):
    clk = Clock(); d = Durable(env.repo, lease_s=10.0, clock=clk); n = 12
    sids = [env.repo.create_session() for _ in range(n)]; wfs = [d.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)) for sid in sids]
    crash_nodes = {i: ["diagnostic", "solver", "curriculum", "teaching"][i % 4] for i in range(n) if i % 3 == 0}      # a third of the workers die mid-run
    async def worker(i, wf, sem):
        async with sem:
            lease = d.acquire(f"w{i}", wf); row = d.get(wf)
            if lease is None: return "no_lease"
            ex = Executor(env.cfg, FakeLLM(env.cfg), env.repo, Graph(), CrashAfter(crash_nodes[i]) if i in crash_nodes and row["attempts"] == 1 else None); ex.node_timeout = 5
            try:
                r = await ex.run(build(*json.loads(row["workflow"])), json.loads(row["request_json"]), row["session_id"], policy=row["policy"], ctx_mode=row["ctx_mode"], run_id=row["run_id"], dur=d, lease=lease); return r.status
            except Crash: return "crashed"
    async def go():
        sem = asyncio.Semaphore(4); first = await asyncio.gather(*[worker(i, wf, sem) for i, wf in enumerate(wfs)])
        assert first.count("crashed") == len(crash_nodes)
        clk.t += 11; assert len(d.recover_expired()) == len(crash_nodes)                           # dead workers' leases expire; their workflows are requeued
        second = await asyncio.gather(*[worker(i, wf, sem) for i, wf in enumerate(wfs) if i in crash_nodes]); assert all(s == "completed" for s in second)
    asyncio.run(go())
    for sid, wf in zip(sids, wfs):
        assert d.get(wf)["status"] == "succeeded" and env.repo.session_version(sid) == 1 and len(env.repo.q("SELECT 1 FROM messages WHERE session_id=? AND role='assistant'", (sid,))) == 1
    resumed = env.repo.q("SELECT COUNT(*) FROM events WHERE kind='run_resumed'")[0][0]; assert resumed == len(crash_nodes)


DSN = os.environ.get("EDUMAS_TEST_PG_DSN")


@pytest.mark.skipif(not DSN, reason="needs an isolated PostgreSQL")
def test_atomic_group_reservations_under_real_postgres_contention(monkeypatch):
    sch = "m13a_" + uuid.uuid4().hex[:8]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); r0 = Repo("postgres", dsn=DSN)
    try:
        g0 = Governor(r0, running_candidate="cand-A"); g0.create_campaign("c", "cand-A", 40, 10**6, turn_max_attempts=4); lid = g0.acquire_lease("c", "cand-A", "h"); ok = []; lock = threading.Lock()
        def worker(i):
            r = Repo("postgres", dsn=DSN); g = Governor(r, running_candidate="cand-A")
            for k in range(4):
                try: g.reserve_group("c", lid, f"g{i}_{k}", {"a": {"attempts": 4, "tokens": 10}, "b": {"attempts": 4, "tokens": 10}})
                except AdmissionError: continue
                with lock: ok.append(1)
            r.conn.close()
        ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
        st = g0.status("c"); assert len(ok) == 5 and st["reserved_attempts"] == 40 and st["invariant_ok"]
    finally:
        r0.conn.rollback(); r0.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); r0.conn.commit(); r0.conn.close()
