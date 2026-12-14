"""Independent invariants and corruption controls for the exact M10 candidate."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

from edumas.contracts import Artifact, sha
from edumas.executor import Executor
from edumas.memory.index import pid
from edumas.memory.store import Candidate
from edumas.workflows import build
import m10_mem_worker as mem
from test_m10_durable import Crash, CrashAfter, run, setup
from test_m83_memory import P, mk, put


def retry(clock, durable):
    clock.t += 11
    assert len(durable.recover_expired()) == 1
    return durable.acquire("B")


def test_artifact_checkpoint_and_event_rollback_together(env, monkeypatch):
    _, d, sid, wf = setup(env)
    lease = d.acquire("A")
    env.repo.start_run(lease.run_id, sid, "DIRECT", "selective/compiled")
    payload = {"value": 42}
    artifact = Artifact(artifact_id="atomic_art", run_id=lease.run_id, task_id="q", agent_role="solver",
                        artifact_type="Solution", attempt_id="atomic_attempt", input_artifact_ids=[],
                        input_hashes=[], context_hash="ctx", session_version=0, model_id="scripted",
                        prompt_version="test", graph_version="test", content_hash=sha(payload),
                        payload=payload, validation_status="checks_passed", checks=[])
    hook = d.commit_hook(lease, "solver", 0, lambda: artifact.artifact_id,
                         lambda: "checks_passed", lambda: [], lambda: {})
    execute = env.repo.x

    def interrupt(sql, args=()):
        ret = execute(sql, args)
        if sql.startswith("INSERT INTO wf_nodes"):
            assert env.repo.q("SELECT artifact_id FROM artifacts") == [("atomic_art",)]
            raise Crash()
        return ret

    monkeypatch.setattr(env.repo, "x", interrupt)
    with pytest.raises(Crash):
        env.repo.commit_artifact(artifact, "solver", sid, "fixture", 0, in_tx=hook)
    assert d.checkpoints(wf) == []
    assert env.repo.artifacts(lease.run_id) == [] and env.repo.events(lease.run_id) == []
    monkeypatch.setattr(env.repo, "x", execute)
    env.repo.commit_artifact(artifact, "solver", sid, "fixture", 0, in_tx=hook)
    assert [x["artifact_id"] for x in d.checkpoints(wf)] == [artifact.artifact_id]
    assert [x["artifact_id"] for x in env.repo.artifacts(lease.run_id)] == [artifact.artifact_id]


def test_publication_rolls_workflow_and_response_back_together(env, monkeypatch):
    _, d, sid, wf = setup(env)
    lease = d.acquire("A")
    env.repo.start_run(lease.run_id, sid, "DIRECT", "selective/compiled")
    execute = env.repo.x

    def interrupt(sql, args=()):
        ret = execute(sql, args)
        if sql.startswith("INSERT INTO messages") and args[2] == "assistant":
            assert d.get(wf)["status"] == "succeeded"
            raise Crash()
        return ret

    monkeypatch.setattr(env.repo, "x", interrupt)
    with pytest.raises(Crash):
        env.repo.finish_run(lease.run_id, sid, 0, "completed", {"answer": "x"}, "q", in_tx=d.publish_hook(lease))
    assert env.repo.session_version(sid) == 0 and env.repo.history(sid) == []
    assert d.get(wf)["status"] == env.repo.get_run(lease.run_id)["status"] == "running"
    monkeypatch.setattr(env.repo, "x", execute)
    assert env.repo.finish_run(lease.run_id, sid, 0, "completed", {"answer": "x"}, "q", in_tx=d.publish_hook(lease)) == "published"
    with pytest.raises(Exception) as refusal:
        env.repo.finish_run(lease.run_id, sid, 0, "completed", {"answer": "duplicate"}, "q", in_tx=d.publish_hook(lease))
    from edumas.durable import FencedOut
    assert isinstance(refusal.value, FencedOut)
    assert env.repo.session_version(sid) == 1
    assert [(m["role"], m["content"]) for m in env.repo.history(sid)] == [("user", "q"), ("assistant", "x")]


@pytest.mark.parametrize("corruption", ("checkpoint_reference", "dependency_table", "scheduler_blob"))
def test_corrupt_resume_records_never_reuse_invalid_lineage(env, corruption):
    clk, d, _, wf = setup(env)
    a = d.acquire("A")
    row = d.get(wf)
    with pytest.raises(Crash):
        run(env, d, a, row, CrashAfter("teaching"))
    checkpoints = {n["node"]: n["artifact_id"] for n in d.checkpoints(wf)}
    if corruption == "checkpoint_reference":
        env.repo.x("UPDATE wf_nodes SET artifact_id=? WHERE wf_id=? AND node='solver'",
                   (checkpoints["diagnostic"], wf))
        affected = {"solver", "teaching"}
    elif corruption == "dependency_table":
        assert len([a for a, _ in env.repo.deps(a.run_id) if a == checkpoints["teaching"]]) == 3
        env.repo.x("DELETE FROM artifact_deps WHERE artifact_id=? AND dep_id=?",
                   (checkpoints["teaching"], checkpoints["solver"]))
        affected = {"teaching"}
    else:
        env.repo.x("UPDATE wf_workflows SET state_json=? WHERE wf_id=?", ("{incomplete", wf))
        affected = set()
    b = retry(clk, d)
    try:
        outcome = run(env, d, b, row)
    except json.JSONDecodeError:
        pytest.fail("corrupt scheduler JSON escaped the executor and left the new lease running")
    for node in affected:
        assert outcome.internal[node]["artifact_id"] != checkpoints[node], f"{node} reused after {corruption}"
    assert outcome.status == "completed"


def test_expired_unreassigned_lease_cannot_renew(env):
    clock, durable, _, wf = setup(env)
    lease = durable.acquire("A")
    clock.t += 11
    assert not durable.heartbeat(lease), "heartbeat extended an already-expired lease without a new epoch"


def test_recovery_mutations_fenced_after_takeover(env):
    clock, durable, sid, wf = setup(env)
    a = durable.acquire("A")
    ready, resume = threading.Event(), threading.Event()

    class HeldExecutor(Executor):
        def _gate(self, state):
            ready.set()
            assert resume.wait(7)
            return [{"code": "assurance_retry", "node": "solver", "detail": "forced recovery boundary"}]

    ex = HeldExecutor(env.cfg, env.llm, env.repo, env.make().graph)
    ex.node_timeout = 5

    def first():
        row = durable.get(wf)
        return asyncio.run(ex.run(build(*json.loads(row["workflow"])), json.loads(row["request_json"]), sid,
                                  policy="selective", ctx_mode="compiled", run_id=a.run_id, dur=durable, lease=a))

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(first)
        try:
            assert ready.wait(7), "worker did not reach the publication gate"
            b = retry(clock, durable)
            res = run(env, durable, b, durable.get(wf))
            assert res.status == "completed" and durable.get(wf)["status"] == "succeeded"
            refs = set(json.loads(env.repo.get_run(a.run_id)["response_json"])["artifact_refs"])
        finally:
            resume.set()
        assert old.result(timeout=7).status == "fenced"
    changed = [r for r in env.repo.artifacts(a.run_id)
               if r["artifact_id"] in refs and r["status"] in {"superseded", "rejected"}]
    assert not changed, f"obsolete epoch mutated published artifact lineage: {[r['node'] for r in changed]}"
    assert not any(e["kind"] == "recovery" for e in env.repo.events(a.run_id))


def test_retry_exhaustion_before_first_run_has_terminal_disposition(env):
    clock, d, sid, wf = setup(env, max_attempts=1)
    a = d.acquire("only-worker")
    clock.t += 11
    assert d.recover_expired() == [wf]
    assert d.acquire("other") is None and env.repo.session_version(sid) == 0
    assert d.get(wf)["status"] == "dead"
    run_row = env.repo.get_run(a.run_id)
    assert run_row and run_row["status"] == "failed", "the dead workflow has no terminal application run row"


def test_expired_index_marker_does_not_delete_newer_point():
    store, client, index, sid = mk()
    older = put(store, sid, "old")
    item, point = older["item_id"], pid(older["item_id"])
    marker = index._mark("L", item, older["version"])
    store.r.x("UPDATE mem_index_inflight SET lease_until=0 WHERE token=?", (marker,))
    new = put(store, sid, "new")
    assert new["item_id"] == item and new["version"] > older["version"]
    assert asyncio.run(index.sync())["failed"] == 0
    assert client.pts[point].payload["version"] == new["version"]
    index.reconcile_inflight("L")
    assert point in client.pts, "stale marker deletion removed the newer valid vector at the shared point ID"


def wait_for(test, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if test():
            return
        time.sleep(.025)
    pytest.fail("process did not reach the requested fault boundary")


def test_sigstop_indexer_beyond_marker_expiry(tmp_path):
    db, points, ready, go = [tmp_path / n for n in ("state.db", "points.json", "ready", "go")]
    store, client, index = mem.build(str(db), str(points))
    session = store.r.create_session()
    store.bind_session(session, "L", mem.P)
    eid = store.add_event("L", session, "r", "turn", {"text": "short"}, actor=mem.P)
    store.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"},
                               basis="explicit", event_id=eid, run_id="r"), actor=mem.P)
    worker = subprocess.Popen([sys.executable, mem.__file__, str(db), str(points), str(ready), str(go), "on", "2.0"])
    try:
        wait_for(ready.exists)
        worker.send_signal(signal.SIGSTOP)
        procstat = Path("/proc") / str(worker.pid) / "stat"
        wait_for(lambda: procstat.read_text().rsplit(")", 1)[1].split()[0] == "T")
        assert store.delete_learner("L", actor=mem.P)["items_tombstoned"] == 1
        first = asyncio.run(index.complete_erasure("L"))
        assert first["open_inflight"] == 1 and not first["complete"]
        deadline = store.r.q("SELECT lease_until FROM mem_index_inflight WHERE status='open'")[0][0]
        time.sleep(max(0, deadline - time.time()) + .05)
        expired = asyncio.run(index.complete_erasure("L"))
        assert expired["open_inflight"] == 0
        assert index._count_learner("L") == 0
        go.write_text("resume")
        worker.send_signal(signal.SIGCONT)
        assert worker.wait(10) == -signal.SIGKILL
        residual = index._count_learner("L")
        state = store.erasure_state("L")["state"]
        assert asyncio.run(index.sync())["pending_left"] == 0
        assert asyncio.run(index.complete_erasure("L"))["complete"] and index._count_learner("L") == 0
        assert state != "complete" or residual == 0, "expired marker allowed a resumed/re-killed writer to resurrect an erased vector"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(10)
        store.r.conn.close()


def test_sqlite_stopped_writer_blocks_other_workflow_until_kill(tmp_path):
    """A process holding SQLite's writer lock serializes even unrelated rows."""
    db = tmp_path / "lock.db"
    with sqlite3.connect(db) as dbh:
        dbh.execute("CREATE TABLE control (id INTEGER PRIMARY KEY, value INTEGER)")
        dbh.executemany("INSERT INTO control VALUES (?,0)", [(1,), (2,)])
    dbh.close()
    program = ("import os, signal, sqlite3, sys; "
               "c=sqlite3.connect(sys.argv[1]); c.execute('BEGIN IMMEDIATE'); "
               "c.execute('UPDATE control SET value=1 WHERE id=1'); "
               "print('held', flush=True); os.kill(os.getpid(), signal.SIGSTOP)")
    p = subprocess.Popen([sys.executable, "-c", program, str(db)], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        with sqlite3.connect(db, timeout=.15) as other:
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                other.execute("UPDATE control SET value=2 WHERE id=2")
        other.close()
    finally:
        p.kill()
        assert p.wait(5) == -signal.SIGKILL
        p.stdout.close()
    with sqlite3.connect(db, timeout=.15) as other:
        other.execute("UPDATE control SET value=2 WHERE id=2")
        assert other.execute("SELECT value FROM control ORDER BY id").fetchall() == [(0,), (2,)]
    other.close()
