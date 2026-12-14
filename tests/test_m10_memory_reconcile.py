"""M10 memory consistency under REAL worker death: a worker dies after a stale vector upsert and before its compensating deletion."""
import asyncio, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "tests"))
import m10_mem_worker as M
from edumas.memory.store import Candidate


def scenario(tmp_path, markers):
    db, qp, ready, go = str(tmp_path / "m.db"), str(tmp_path / "q.json"), str(tmp_path / "ready"), str(tmp_path / "go")
    st, q, idx = M.build(db, qp); sid = st.r.create_session(); st.bind_session(sid, "L", M.P)
    e = st.add_event("L", sid, "r0", "turn", {"t": 1}, actor=M.P, observed_at=__import__("time").time())
    st.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id="r0"), actor=M.P)
    w = subprocess.Popen([sys.executable, M.__file__, db, qp, ready, go, markers, "1.0"], cwd=ROOT)
    t = time.time()
    while w.poll() is None and not Path(ready).exists() and time.time() - t < 20: time.sleep(0.02)
    if markers == "off":
        assert w.wait(5) == 0 and not Path(ready).exists()
        st.delete_learner("L", actor=M.P)
        return st, q, idx, asyncio.run(idx.complete_erasure("L"))
    assert Path(ready).exists()
    st.delete_learner("L", actor=M.P)                            # erasure lands while the upsert is in flight
    mid = asyncio.run(idx.complete_erasure("L"))                 # parent completes erasure BEFORE the stale upsert becomes visible
    Path(go).write_text("1"); w.wait(30); assert w.returncode == -9      # SIGKILL: vector now visible, no compensation, no ack
    return st, q, idx, mid


def test_with_inflight_marker_cleanup_retains_dispatch_uncertainty(tmp_path):
    st, q, idx, mid = scenario(tmp_path, "on")
    assert mid["complete"] is False and mid["open_inflight"] == 1 and st.erasure_state("L")["state"] != "complete"      # honest: an upsert is in flight
    assert idx._count_learner("L") == 1                          # the stale vector IS visible after the worker died
    time.sleep(1.2)                                              # lease of the dead worker expires
    out = asyncio.run(idx.complete_erasure("L"))
    assert not out["complete"] and out["open_inflight"] == 1 and idx._count_learner("L") == 0
    assert st.erasure_state("L")["state"] == "index_residue"


def test_worker_without_durable_marker_cannot_invoke_upsert(tmp_path):
    st, q, idx, out = scenario(tmp_path, "off")
    assert out["complete"] and idx._count_learner("L") == 0
