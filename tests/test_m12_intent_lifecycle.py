"""M12.2: prepared index-intent lifecycle (ATG M12-DEF-001) and acknowledgement authorization race (ATG M12-RISK-001). SQLite + fake Qdrant; same invariants run on real PG via EDUMAS_TEST_PG_DSN where the store is shared."""
import asyncio, time
import pytest
from qdrant_client.models import PointStruct
from edumas.memory.index import pid
from test_m83_memory import mk, put, P


def setup():
    st, q, idx, sid = mk(); it = put(st, sid, "r1"); return st, q, idx, sid, it["item_id"], it["version"]


def status(st, tok): return st.r.q("SELECT status FROM mem_index_inflight WHERE token=?", (tok,))[0][0]


def test_prepare_erase_dispatch_is_rejected_and_no_external_write():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); assert tok and idx.open_inflight("L") == 1 and idx.intents.unresolved_external("L") == 0
    st.delete_learner("L", actor=P)
    assert idx.intents.dispatch(tok, "L", iid, v) is False and status(st, tok) == "resolved" and not q.pts        # rejected under the owner lock; nothing was ever sent


def test_erase_then_certify_cancels_prepared_atomically_and_stays_live():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); st.delete_learner("L", actor=P); asyncio.run(idx.sync()); gen = st.erasure_state("L")["generation"]
    assert st.mark_erasure_complete("L", gen, 0, {(idx.col, "structured")}) is True          # liveness: a never-dispatched intent does not block certification
    assert status(st, tok) == "cancelled_pre_dispatch" and idx.intents.dispatch(tok, "L", iid, v) is False and not q.pts      # and a late/stale dispatch is still rejected


def test_interrupted_worker_prepared_then_erasure_completes_through_the_normal_path():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v)            # worker 'dies' after prepare
    st.delete_learner("L", actor=P); out = asyncio.run(idx.complete_erasure("L"))
    assert out["complete"] and idx.open_inflight("L") == 0 and not q.pts and status(st, tok) in ("resolved", "cancelled_pre_dispatch")


def test_cancellation_then_stale_worker_resume_cannot_dispatch():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); idx.reconcile_inflight("L", now=time.time() + 3600)       # lease expired -> cancelled pre-dispatch
    assert status(st, tok) == "resolved" and idx.intents.dispatch(tok, "L", iid, v) is False and not q.pts


def test_concurrent_dispatch_and_erase_are_serialized_by_the_owner_lock():
    import threading
    for order in range(6):
        st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); res = {}
        def d(): res["d"] = idx.intents.dispatch(tok, "L", iid, v)
        def e():
            if order % 2: time.sleep(0.002)
            st.delete_learner("L", actor=P)
        ts = [threading.Thread(target=d), threading.Thread(target=e)]; [t.start() for t in ts]; [t.join() for t in ts]
        if not res["d"]: asyncio.run(idx.sync())      # erase-first ordering: the pending delete outbox must be drained before certification can be considered (timing-dependent branch; found under CPU load)
        gen = st.erasure_state("L")["generation"]; cert = st.mark_erasure_complete("L", gen, 0, {(idx.col, "structured")})
        if res["d"]: assert status(st, tok) == "dispatched" and cert is False          # dispatched first => unknown external write blocks certification
        else: assert cert is True and not q.pts                                        # erased first => rejected, certification live


def test_dispatch_unknown_outcome_then_erasure_never_certifies():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); assert idx.intents.dispatch(tok, "L", iid, v)
    st.delete_learner("L", actor=P); gen = st.erasure_state("L")["generation"]      # worker died after dispatch: no acknowledgement
    assert st.mark_erasure_complete("L", gen, 0, {(idx.col, "structured")}) is False and status(st, tok) == "dispatched" and st.erasure_state("L")["state"] == "index_residue"
    idx.reconcile_inflight("L", now=time.time() + 3600); assert status(st, tok) == "dispatched"           # expiry alone never resolves a dispatched intent


def test_acknowledge_authorization_and_resolution_are_atomic_against_erasure(monkeypatch):
    """Old flow: authorized() ran OUTSIDE the owner lock, so an erasure could land between check and resolution. New flow: erasure must WAIT for the check+resolution transaction."""
    import threading
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); assert idx.intents.dispatch(tok, "L", iid, v)
    q.upsert(idx.col, [PointStruct(id=pid(iid, v), vector=[1.0], payload={"learner_id": "L", "item_id": iid, "version": v})])      # external upsert acknowledged
    real = idx.intents.authorized; inside = threading.Event(); order = []
    def slow(l, i, ver):
        out = real(l, i, ver); inside.set(); time.sleep(0.4); return out
    monkeypatch.setattr(idx.intents, "authorized", slow)
    def ack(): idx.intents.acknowledge(tok, "L", iid, v, pid(iid, v)); order.append("ack_done")
    def erase(): inside.wait(5); st.delete_learner("L", actor=P); order.append("erase_done")
    ts = [threading.Thread(target=ack), threading.Thread(target=erase)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert order == ["ack_done", "erase_done"]                                       # erasure could not interleave inside the check/resolution transaction
    monkeypatch.setattr(idx.intents, "authorized", real)
    out = asyncio.run(idx.complete_erasure("L")); assert out["complete"] and not q.pts and idx.open_inflight("L") == 0      # point removed by erasure sync/reconcile, nothing orphaned


def test_acknowledge_for_superseded_version_deletes_stale_point_before_resolving():
    st, q, idx, sid, iid, v = setup(); tok = idx._mark("L", iid, v); assert idx.intents.dispatch(tok, "L", iid, v)
    put(st, sid, "r2", value={"value": "detailed"}); q.upsert(idx.col, [PointStruct(id=pid(iid, v), vector=[1.0], payload={"learner_id": "L", "item_id": iid, "version": v})])
    idx.intents.acknowledge(tok, "L", iid, v, pid(iid, v)); assert pid(iid, v) not in q.pts and status(st, tok) == "resolved"
