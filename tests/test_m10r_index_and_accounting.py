"""Independent M10-R schedules using only SQLite and deterministic providers."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

import pytest

import m10_mem_worker as mem
from conftest import REQ
from edumas.durable import Durable
from edumas.memory.baselines import RawIndex
from edumas.memory.index import pid
from edumas.memory.store import Candidate
from edumas.storage import Repo
from test_m83_memory import P, mk, put
from test_m8_memory import FakeLLM, FakeQ

ROOT = Path(__file__).resolve().parents[1]


class FilterableQ(FakeQ):
    def delete(self, col, points_selector):
        if hasattr(points_selector, "points"):
            super().delete(col, points_selector)
        else:
            learner = points_selector.filter.must[0].match.value
            self.pts = {key: p for key, p in self.pts.items() if p.payload["learner_id"] != learner}


def wait_for(predicate, timeout=7):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.025)
    pytest.fail("worker did not reach barrier")


def test_suspended_index_process_cannot_clear_unknown_dispatch(tmp_path):
    database, points, ready, go = [tmp_path / f for f in ("db", "points", "ready", "go")]
    store, _, index = mem.build(str(database), str(points))
    sid = store.r.create_session()
    store.bind_session(sid, "L", mem.P)
    event = store.add_event("L", sid, "r", "turn", {"t": 1}, actor=mem.P, observed_at=__import__("time").time())
    store.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"},
                               basis="explicit", event_id=event, run_id="r"), actor=mem.P)
    worker = subprocess.Popen([sys.executable, mem.__file__, str(database), str(points),
                               str(ready), str(go), "on", "2.0"])
    try:
        wait_for(ready.exists)
        worker.send_signal(signal.SIGSTOP)
        proc = Path("/proc") / str(worker.pid) / "stat"
        wait_for(lambda: proc.read_text().rsplit(")", 1)[1].split()[0] == "T")
        store.delete_learner("L", actor=mem.P)
        initial = asyncio.run(index.complete_erasure("L"))
        assert not initial["complete"] and initial["open_inflight"] == 1
        expiry = store.r.q("SELECT lease_until FROM mem_index_inflight WHERE status='dispatched'")[0][0]
        time.sleep(max(0, expiry - time.time()) + .05)
        after_expiry = asyncio.run(index.complete_erasure("L"))
        assert not after_expiry["complete"] and after_expiry["residual_vectors"] == 0
        go.write_text("resume")
        worker.send_signal(signal.SIGCONT)
        assert worker.wait(8) == -signal.SIGKILL and index._count_learner("L") == 1
        assert store.erasure_state("L")["state"] != "complete"
        cleaned = asyncio.run(index.complete_erasure("L"))
        assert cleaned["residual_vectors"] == 0 and not cleaned["complete"]
        assert cleaned["open_inflight"] == 1 and cleaned["pending_outbox"] == 0
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(7)
        store.r.conn.close()


def test_prepared_missing_ack_cannot_authorize_external_effect():
    store, client, index, sid = mk()
    original = put(store, sid, "v1")
    iid, version = original["item_id"], original["version"]
    prepared = index.intents.prepare("L", iid, version, pid(iid, version), 1)
    store.delete_learner("L", actor=P)
    out = asyncio.run(index.complete_erasure("L"))
    assert out["complete"] and not client.pts
    assert not index.intents.dispatch(prepared, "L", iid, version)


def test_returning_worker_acknowledges_exact_stale_version_after_expiry():
    store, client, index, sid = mk()
    older = put(store, sid, "v1")
    iid, ver = older["item_id"], older["version"]
    init = index._mark("L", iid, ver)
    assert index.intents.dispatch(init, "L", iid, ver)
    fresh = put(store, sid, "v2")
    assert fresh["item_id"] == iid
    asyncio.run(index.sync())
    v2 = pid(iid, fresh["version"])
    assert v2 in client.pts and pid(iid, ver) != v2
    index.reconcile_inflight("L", now=time.time() + 60)
    assert v2 in client.pts and index.open_inflight("L") == 1
    from qdrant_client.models import PointStruct
    client.upsert(index.col, [PointStruct(id=pid(iid, ver), vector=[1.0],
                                          payload={"learner_id": "L", "item_id": iid, "version": ver})])
    index.intents.acknowledge(init, "L", iid, ver, pid(iid, ver))
    assert pid(iid, ver) not in client.pts and v2 in client.pts and index.open_inflight("L") == 0


def test_raw_index_pending_write_blocks_whole_learner_certificate():
    store, _, index, sid = mk()
    raw_client = FilterableQ()
    raw = RawIndex("", FakeLLM(), store, collection="raw-fixture", client=raw_client)
    event = store.add_event("L", sid, "raw", "turn", {"text": "short"}, actor=P, observed_at=__import__("time").time())
    stage, release = threading.Event(), threading.Event()
    upsert = raw_client.upsert

    def delayed(col, points):
        stage.set()
        assert release.wait(7)
        upsert(col, points)

    raw_client.upsert = delayed
    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(asyncio.run, raw.add_turn("L", event, "student", "short", time.time(), sid))
        try:
            assert stage.wait(7)
            store.delete_learner("L", actor=P)
            first = asyncio.run(index.complete_erasure("L", raw_index=raw))
            assert not first["complete"] and first["open_inflight"] == 1
        finally:
            release.set()
        writer.result(timeout=7)
    with_raw = asyncio.run(index.complete_erasure("L", raw_index=raw))
    assert with_raw["complete"] and raw.count_learner("L") == 0
    assert not asyncio.run(index.complete_erasure("L"))["complete"]


@pytest.mark.parametrize("cut,interruption_state,starts", [
    ("before_provider", "not_invoked", 0),
    ("after_provider_before_journal", "outcome_unknown", 1),
    ("after_provider_journal", "response_received", 1),
])
def test_process_loss_at_provider_boundary(tmp_path, cut, interruption_state, starts):
    path = tmp_path / "state.db"
    log = tmp_path / "provider.log"
    repo = Repo("sqlite", str(path))
    clk = [time.time()]
    supervisor = Durable(repo, lease_s=1.0, clock=lambda: clk[0])
    sid = repo.create_session()
    workflow = supervisor.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True))

    def child(stage):
        return subprocess.run([sys.executable, str(ROOT / "scripts/m10_worker.py"),
                               "--db", str(path), "--log", str(log), "--sid", sid, "--arm", "D1",
                               "--wf", workflow, "--kill", stage],
                              capture_output=True, timeout=12)

    assert child(cut).returncode == -signal.SIGKILL
    attempts = len([l for l in log.read_text().splitlines() if l.startswith("S ")]) if log.exists() else 0
    assert attempts == starts
    clk[0] = supervisor.get(workflow)["lease_until"] + 1
    assert supervisor.recover_expired() == [workflow]
    archived = repo.q("SELECT state,usage_json FROM wf_provider_attempts ORDER BY epoch")
    assert len(archived) == 1 and archived[0][0] == interruption_state
    if interruption_state == "response_received":
        assert json.loads(archived[0][1])["total_tokens"] == 15
    else:
        assert archived[0][1] is None
    assert child("").returncode == 0
    assert supervisor.get(workflow)["status"] == "succeeded"
    assert repo.session_version(sid) == 1
    assert archived[0] == repo.q("SELECT state,usage_json FROM wf_provider_attempts WHERE epoch=1")[0]
    assert repo.q("SELECT COUNT(*) FROM wf_provider_attempts WHERE epoch=2 AND state='application_result_committed'") == [(3,)]


def test_duplicate_workflow_submission_replays_only_the_same_identity(env):
    d = Durable(env.repo)
    sid = env.repo.create_session()
    first = d.submit("TUTOR", REQ, sid, "selective", "compiled", run_id="fixed")
    assert d.submit("TUTOR", REQ, sid, "selective", "compiled", run_id="fixed") == first
    with pytest.raises(ValueError, match="different workflow"):
        d.submit("TUTOR", {**REQ, "text": "changed"}, sid, "selective", "compiled", run_id="fixed")
    assert d.acquire("A").epoch == 1
    assert d.acquire("B") is None


def test_native_transport_records_response_and_application_boundary(env, tmp_path):
    import httpx
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget

    async def exercise():
        d = Durable(env.repo)
        sid = env.repo.create_session()
        wf = d.submit("TUTOR", REQ, sid, "selective", "compiled")
        lease = d.acquire("A", wf)
        cfg = Config(llm_base_url="http://scripted.invalid")
        provider = LLM(cfg, Ledger(tmp_path / "ledger.json", 10, 10000, log_path=tmp_path / "calls.jsonl"))
        await provider.aclose()

        def reply(request):
            state, request_hash = env.repo.q("SELECT state,request_sha256 FROM wf_provider_attempts")[0]
            assert state == "possibly_invoked" and hashlib.sha256(request.content).hexdigest() == request_hash
            return httpx.Response(200, json={"id": "mock-provider-1", "choices": [{"message": {"content": "fixture"}}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as provider.client:
            budget = RequestBudget(journal=(d, lease))
            response = await provider.chat([{"role": "user", "content": "fixture"}], budget)
        assert response["usage"] is None
        assert env.repo.q("SELECT state,provider_id,usage_json FROM wf_provider_attempts") == [
            ("response_received", "mock-provider-1", None)]
        env.repo.start_run(lease.run_id, sid, "TUTOR", "selective/compiled")
        with env.repo.workflow_writes(lambda: d.fence(lease)), env.repo.tx():
            env.repo.record_inference(lease.run_id, budget.attempt_log)
            d.commit_provider_results(lease, budget.attempt_log)
        assert env.repo.q("SELECT state,usage_json FROM wf_provider_attempts") == [("application_result_committed", None)]

    asyncio.run(exercise())


def test_corrupt_checkpoint_tool_receipt_is_not_used(env):
    from test_m10_durable import Crash, CrashAfter, setup, run

    clock, d, sid, wf = setup(env)
    lease = d.acquire("A", wf)
    row = d.get(wf)
    with pytest.raises(Crash):
        run(env, d, lease, row, CrashAfter("solver"))
    before = next(c["artifact_id"] for c in d.checkpoints(wf) if c["node"] == "solver")
    env.repo.x("UPDATE wf_nodes SET tool_log_json=? WHERE wf_id=? AND node='solver'",
               (json.dumps([{"tool": "calc", "receipt_id": "wrong"}]), wf))
    clock.t += 11
    assert d.recover_expired() == [wf]
    result = run(env, d, d.acquire("B", wf), row)
    assert result.status == "completed"
    assert result.internal["solver"]["artifact_id"] != before
    assert env.repo.session_version(sid) == 1
    restored = next(e["data"] for e in env.repo.events(lease.run_id) if e["kind"] == "run_resumed")
    assert restored["dropped"]["solver"] == "checkpoint_digest_mismatch"


def test_process_killed_before_run_creation_gets_terminal_record(tmp_path):
    path, log = tmp_path / "state.db", tmp_path / "provider.log"
    repo = Repo("sqlite", str(path))
    now = [time.time()]
    supervisor = Durable(repo, clock=lambda: now[0])
    sid = repo.create_session()
    workflow = supervisor.submit("TUTOR", REQ, sid, "selective", "compiled",
                                 max_attempts=1, wf_args=(True, True))
    child = subprocess.run([sys.executable, str(ROOT / "scripts/m10_worker.py"),
                            "--db", str(path), "--log", str(log), "--sid", sid, "--arm", "D1",
                            "--wf", workflow, "--kill", "before_run_creation"],
                           capture_output=True, timeout=12)
    assert child.returncode == -signal.SIGKILL and not log.read_bytes()
    initial = supervisor.get(workflow)
    assert initial["status"] == "running" and repo.get_run(initial["run_id"]) is None
    now[0] = initial["lease_until"] + 1
    assert supervisor.recover_expired() == [workflow]
    assert supervisor.get(workflow)["status"] == "dead" and repo.get_run(initial["run_id"])["status"] == "failed"
    assert repo.session_version(sid) == 0 and not repo.history(sid)
