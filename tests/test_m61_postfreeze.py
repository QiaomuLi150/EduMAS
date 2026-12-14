"""Post-freeze fix (candidate M6.1, NOT used in any M6 evaluation): a stale-rejected run must not stay 'running'."""
import asyncio
from conftest import REQ
from edumas.faults import FaultPlan
from edumas.workflows import build


def test_stale_rejected_run_is_closed(env):
    sid = env.repo.create_session()
    plan = FaultPlan("stale_state", "solver", session_id=sid, repo=env.repo)
    res = asyncio.run(env.make(plan).run(build("TUTOR"), REQ, sid))
    assert res.status == "failed" and "stale" in res.detail
    assert env.repo.get_run(res.run_id)["status"] == "stale_rejected"
    assert env.repo.q("SELECT COUNT(*) FROM runs WHERE status='running'")[0][0] == 0 and env.repo.history(sid) == []
