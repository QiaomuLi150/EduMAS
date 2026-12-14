"""M23 classification of the two historical M10 failures (test_independent_m10_original.py). Both fail identically WITHOUT any M22/M23 change, for reasons in the TEST FIXTURES, not in the product:
  1. test_expired_index_marker_does_not_delete_newer_point looks the point up under the LEGACY shared key pid(item); since the M10-R remediation (commit 46eab5f) points are keyed per (item, version).
  2. test_sigstop_indexer_beyond_marker_expiry (a) adds the source event WITHOUT observed_at, (b) selects the in-flight marker by status=open (now 'dispatched') and (c) expects lease EXPIRY to release the
     marker. The index was hardened afterwards (IndexIntents): expiry no longer excludes a paused or delayed writer, so a dispatched intent keeps erasure UNCERTIFIED until the write is resolved. The replacement asserts
     that stricter contract: never certified while a vector may land or exist; the late vector is found and deleted, but certification stays refused because the dead writer can never acknowledge (fail-closed; LIVENESS LIMITATION documented in EDUCATIONAL_DURABILITY_AND_LIFECYCLE.md). (The original's expectation is the superseded, weaker design.) the temporal memory rule rejects an undated source ('undated_source'), so no item and no outbox row ever exists and the
     worker has nothing to upsert ('process did not reach the requested fault boundary').
The originals are left unchanged as historical evidence. These replacements assert the SAME properties under current semantics; if either failed it would be a real defect."""
import asyncio, signal, subprocess, sys, time
from pathlib import Path
import m10_mem_worker as mem
from edumas.memory.index import pid
from edumas.memory.store import Candidate
from test_independent_m10_original import wait_for
from test_m83_memory import mk, put


def test_expired_marker_does_not_delete_the_newer_version_point():
    store, client, index, sid = mk()
    older = put(store, sid, "old"); item = older["item_id"]
    marker = index._mark("L", item, older["version"]); store.r.x("UPDATE mem_index_inflight SET lease_until=0 WHERE token=?", (marker,))
    new = put(store, sid, "new"); assert new["item_id"] == item and new["version"] > older["version"]
    assert asyncio.run(index.sync())["failed"] == 0
    newer_point = pid(item, new["version"]); assert client.pts[newer_point].payload["version"] == new["version"]
    index.reconcile_inflight("L")
    assert newer_point in client.pts, "stale marker deletion removed the newer valid vector"


def test_sigstop_indexer_beyond_marker_expiry_is_never_certified_complete_while_a_vector_may_exist(tmp_path):
    db, points, ready, go = [tmp_path / n for n in ("state.db", "points.json", "ready", "go")]
    store, client, index = mem.build(str(db), str(points)); session = store.r.create_session(); store.bind_session(session, "L", mem.P)
    eid = store.add_event("L", session, "r", "turn", {"text": "short"}, actor=mem.P, observed_at=time.time())      # DATED source (the fixture fix)
    assert store.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=eid, run_id="r"), actor=mem.P)["action"] != "reject"
    worker = subprocess.Popen([sys.executable, mem.__file__, str(db), str(points), str(ready), str(go), "on", "2.0"])
    try:
        wait_for(ready.exists); worker.send_signal(signal.SIGSTOP); procstat = Path("/proc") / str(worker.pid) / "stat"
        wait_for(lambda: procstat.read_text().rsplit(")", 1)[1].split()[0] == "T")
        assert store.delete_learner("L", actor=mem.P)["items_tombstoned"] == 1
        first = asyncio.run(index.complete_erasure("L")); assert first["open_inflight"] == 1 and not first["complete"]
        deadline = store.r.q("SELECT lease_until FROM mem_index_inflight WHERE status IN ('open','dispatched')")[0][0]; time.sleep(max(0, deadline - time.time()) + .05)
        expired = asyncio.run(index.complete_erasure("L")); assert expired["open_inflight"] == 1 and not expired["complete"] and index._count_learner("L") == 0      # expiry alone does not certify: the writer may still land
        go.write_text("resume"); worker.send_signal(signal.SIGCONT); assert worker.wait(10) == -signal.SIGKILL      # the late write lands, then the writer dies before its compensating delete
        residual = index._count_learner("L"); state = store.erasure_state("L")["state"]
        assert state != "complete" or residual == 0, "erasure was certified while an erased vector existed"
        assert asyncio.run(index.sync())["pending_left"] == 0
        final = asyncio.run(index.complete_erasure("L"))
        assert index._count_learner("L") == 0      # reconciliation found and deleted the late vector ...
        assert final["complete"] is False and final["open_inflight"] == 1 and store.erasure_state("L")["state"] != "complete"      # ... but no acknowledgement can arrive from the dead writer, so certification stays refused (fail-closed; a liveness limitation, not a safety defect)
    finally:
        if worker.poll() is None: worker.kill(); worker.wait(10)
        store.r.conn.close()
