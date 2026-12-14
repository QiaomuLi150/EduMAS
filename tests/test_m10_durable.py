"""M10 durable execution: leases, fencing epochs, atomic checkpoints, idempotent publication, dependency-aware resume, bounded retries.
In-process crash = a BaseException that unwinds the run without any publication (the real SIGKILL tests are scripts/m10_failure_injection.py)."""
import asyncio, json, threading
import pytest
from conftest import REQ
from edumas.contracts import sha
from edumas.durable import Durable, FencedOut
from edumas.storage import Repo
from edumas.workflows import build


class Crash(BaseException): pass


class CrashAfter:
    def __init__(self, node): self.node, self.fired = node, False
    def after_node(self, S, name, repo):
        if self.node in (name, "*") and not self.fired: self.fired = True; raise Crash()


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def setup(env, **kw):
    clk = Clock(); d = Durable(env.repo, lease_s=10.0, clock=clk, **kw); sid = env.repo.create_session()
    wf = d.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); return clk, d, sid, wf


def run(env, d, lease, row, faults=None):
    ex = env.make(faults)
    return asyncio.run(ex.run(build(*json.loads(row["workflow"])), json.loads(row["request_json"]), row["session_id"], policy=row["policy"], ctx_mode=row["ctx_mode"], run_id=row["run_id"], dur=d, lease=lease))


def test_acquire_is_exclusive_and_epoch_monotonic(tmp_path):
    db = str(tmp_path / "r.db"); r0 = Repo("sqlite", db); d0 = Durable(r0); sid = r0.create_session(); wf = d0.submit("TUTOR", REQ, sid, "selective", "compiled")
    won = []
    def go(i):
        r = Repo("sqlite", db); d = Durable(r); l = d.acquire(f"w{i}", wf)
        if l: won.append(l)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert len(won) == 1 and won[0].epoch == 1 and d0.get(wf)["status"] == "running"


def test_heartbeat_requires_epoch_and_expiry_requeues(env):
    clk, d, sid, wf = setup(env); a = d.acquire("A"); assert a.epoch == 1 and d.heartbeat(a)
    clk.t += 11; assert d.recover_expired() == [wf] and d.get(wf)["status"] == "queued"
    b = d.acquire("B"); assert b.epoch == 2 and not d.heartbeat(a) and d.heartbeat(b)       # the old holder cannot extend anything


def test_stale_epoch_cannot_commit_or_publish(env):
    clk, d, sid, wf = setup(env); a = d.acquire("A"); clk.t += 11; d.recover_expired(); d.acquire("B")
    row = d.get(wf); env.repo.start_run(row["run_id"], sid, "TUTOR", "selective/compiled")
    with pytest.raises(FencedOut):     # worker A wakes up after B took over and tries to finish
        env.repo.finish_run(row["run_id"], sid, 0, "completed", {"answer": "x"}, "q", in_tx=d.publish_hook(a))
    assert env.repo.session_version(sid) == 0 and not env.repo.q("SELECT 1 FROM messages") and d.get(wf)["status"] == "running" and d.get(wf)["epoch"] == 2
    from edumas.contracts import Artifact
    art = Artifact(artifact_id="a_x", run_id=row["run_id"], task_id="t", agent_role="solver", artifact_type="Solution", attempt_id="att", input_artifact_ids=[], input_hashes=[], context_hash="c", session_version=0,
                   model_id="m", prompt_version="p", graph_version="", content_hash=sha({}), payload={}, validation_status="checks_passed", checks=[])
    with pytest.raises(FencedOut):
        env.repo.commit_artifact(art, "solver", sid, "ck", 0, None, in_tx=d.commit_hook(a, "solver", 0, lambda: "a_x", lambda: "checks_passed", lambda: [], lambda: {}))
    assert not env.repo.q("SELECT 1 FROM artifacts") and not env.repo.q("SELECT 1 FROM wf_nodes")      # rolled back atomically


def test_publication_is_idempotent(env):
    clk, d, sid, wf = setup(env); a = d.acquire("A"); row = d.get(wf); env.repo.start_run(row["run_id"], sid, "TUTOR", "selective/compiled")
    assert env.repo.finish_run(row["run_id"], sid, 0, "completed", {"answer": "x"}, "q", in_tx=d.publish_hook(a)) == "published"
    assert env.repo.finish_run(row["run_id"], sid, 0, "completed", {"answer": "x"}, "q", in_tx=lambda s: None) == "already_published"   # same base version: no CAS failure, no 2nd message
    assert env.repo.session_version(sid) == 1 and len(env.repo.q("SELECT 1 FROM messages WHERE session_id=? AND role='assistant'", (sid,))) == 1


@pytest.mark.parametrize("node", ["diagnostic", "solver", "curriculum", "teaching"])
def test_resume_reuses_committed_nodes(env, node):
    clk, d, sid, wf = setup(env); a = d.acquire("A"); row = d.get(wf)
    with pytest.raises(Crash): run(env, d, a, row, CrashAfter(node))
    committed = {x["node"] for x in d.checkpoints(wf)}; assert node in committed
    clk.t += 11; d.recover_expired(); b = d.acquire("B"); assert b.epoch == 2
    res = run(env, d, b, row)
    ev = [e for e in env.repo.events(row["run_id"]) if e["kind"] == "run_resumed"][0]["data"]
    assert res.status == "completed" and committed <= set(ev["restored"])
    per = env.repo.q("SELECT node,count(*) FROM artifacts WHERE run_id=? GROUP BY node", (row["run_id"],))
    assert all(c == 1 for _, c in per), per                       # no committed node was recomputed
    assert env.repo.session_version(sid) == 1 and d.get(wf)["status"] == "succeeded"


def test_corrupt_checkpoint_is_recomputed_with_dependents(env):
    clk, d, sid, wf = setup(env); a = d.acquire("A"); row = d.get(wf)
    with pytest.raises(Crash): run(env, d, a, row, CrashAfter("teaching"))
    env.repo.x("UPDATE artifacts SET payload_json=? WHERE run_id=? AND node='solver'", (json.dumps({"tampered": True}), row["run_id"]))
    clk.t += 11; d.recover_expired(); b = d.acquire("B"); res = run(env, d, b, row)
    ev = [e for e in env.repo.events(row["run_id"]) if e["kind"] == "run_resumed"][0]["data"]
    assert ev["dropped"].get("solver") == "content_hash_mismatch" and "teaching" in ev["dropped"] and "solver" in ev["recompute"] and "teaching" in ev["recompute"]
    assert "diagnostic" in ev["restored"] and res.status == "completed"


def test_bounded_attempts_then_terminal_failure(env):
    clk, d, sid, wf = setup(env, max_attempts=2); row = d.get(wf)
    for i in range(2):
        l = d.acquire(f"w{i}"); assert l is not None
        with pytest.raises(Crash): run(env, d, l, row, CrashAfter("*"))
        clk.t += 11; d.recover_expired()
    w = d.get(wf); assert w["status"] == "dead" and d.acquire("w3") is None
    assert env.repo.get_run(row["run_id"])["status"] == "failed" and env.repo.session_version(sid) == 0 and not env.repo.q("SELECT 1 FROM messages")


def test_recovery_counters_survive_a_crash(env):
    env.llm.leak = True
    clk, d, sid, wf = setup(env); a = d.acquire("A"); row = d.get(wf)
    original_executor = env.make
    ex = original_executor()
    recover = ex._recover

    def crash_after_committed_recovery(state, problems, result):
        assert recover(state, problems, result)
        raise Crash()

    ex._recover = crash_after_committed_recovery
    env.make = lambda faults=None: ex
    with pytest.raises(Crash):
        run(env, d, a, row)
    env.make = original_executor
    clk.t += 11; d.recover_expired(); b = d.acquire("B"); res = run(env, d, b, row)
    recs = [e for e in env.repo.events(row["run_id"]) if e["kind"] == "recovery"]
    assert res.status == "completed" and len(recs) == 1          # the retry cap (1 per culprit) is not reset by the crash
    assert env.repo.q("SELECT count(*) FROM artifacts WHERE run_id=? AND node='teaching'", (row["run_id"],))[0][0] == 2
