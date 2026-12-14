"""M10 on PostgreSQL (isolated throw-away schema): exclusive acquisition under contention, fenced publication, resume. Skipped without a DSN."""
import asyncio, json, os, threading, uuid
import pytest
from conftest import REQ
from edumas.config import Config
from edumas.durable import Durable, FencedOut
from edumas.storage import Repo
from edumas.workflows import build
from test_m10_durable import Crash, CrashAfter, Clock

cfg0 = Config.load()
pytestmark = pytest.mark.skipif(not cfg0.postgres_dsn or os.environ.get("EDUMAS_SKIP_PG"), reason="no PostgreSQL DSN")


@pytest.fixture
def pg(monkeypatch):
    sch = "edumas_m10_" + uuid.uuid4().hex[:8]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); r = Repo("postgres", dsn=cfg0.postgres_dsn)
    yield sch, r
    r.conn.rollback(); r.conn.execute(f"DROP SCHEMA {sch} CASCADE"); r.conn.commit()


def test_pg_exclusive_acquisition_under_contention(pg):
    sch, r0 = pg; d0 = Durable(r0, lease_s=30); sid = r0.create_session(); ids = [d0.submit("TUTOR", REQ, sid + str(i), "selective", "compiled") for i in range(3)]
    won = []; lock = threading.Lock()
    def go(i):
        r = Repo("postgres", dsn=cfg0.postgres_dsn); d = Durable(r, lease_s=30)
        for _ in range(4):
            l = d.acquire(f"w{i}")
            if l:
                with lock: won.append((l.wf_id, l.epoch))
        r.conn.close()
    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(w for w, _ in won) == sorted(ids) and all(e == 1 for _, e in won)       # each workflow granted exactly once


def test_pg_resume_and_fenced_publication(pg):
    sch, r = pg; clk = Clock(); d = Durable(r, lease_s=10, clock=clk); sid = r.create_session(); wf = d.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True))
    import conftest; cfg = Config.load(); cfg.limits.request_deadline_s = 30
    from edumas.executor import Executor; from edumas.knowledge import Graph
    llm = conftest.FakeLLM(cfg)
    def go(lease, faults=None):
        ex = Executor(cfg, llm, r, Graph(), faults); ex.node_timeout = 5; row = d.get(wf)
        return asyncio.run(ex.run(build(*json.loads(row["workflow"])), json.loads(row["request_json"]), row["session_id"], policy="selective", ctx_mode="compiled", run_id=row["run_id"], dur=d, lease=lease))
    a = d.acquire("A")
    with pytest.raises(Crash): go(a, CrashAfter("solver"))
    clk.t += 11; assert d.recover_expired() == [wf]; b = d.acquire("B"); assert b.epoch == 2
    with pytest.raises(FencedOut):                                   # the dead worker returning cannot publish
        r.finish_run(d.get(wf)["run_id"], sid, 0, "completed", {"answer": "zombie"}, "q", in_tx=d.publish_hook(a))
    res = go(b); assert res.status == "completed"
    assert r.session_version(sid) == 1 and len(r.q("SELECT 1 FROM messages WHERE session_id=? AND role='assistant'", (sid,))) == 1 and d.get(wf)["status"] == "succeeded"
