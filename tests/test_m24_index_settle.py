"""M24: dead index-writer liveness. The M12 test 'expiry alone never resolves a dispatched intent' stays true; settle() adds the safe path."""
import time, asyncio
import pytest
from test_m83_memory import mk, put, P
from test_m12_intent_lifecycle import status


class VQ:
    """FakeQ + retrieve (verification read) with injectable faults."""
    def __init__(self, q): self.q = q; self.retrieve_fail = False; self.stale_reappear = False
    def __getattr__(self, n): return getattr(self.q, n)
    def retrieve(self, col, ids, with_payload=False):
        if self.retrieve_fail: raise RuntimeError("index unavailable")
        return [self.q.pts[i] for i in ids if i in self.q.pts]


def dead_writer():
    from test_m12_intent_lifecycle import setup
    st, q, idx, sid, iid, v = setup(); vq = VQ(q); idx.intents.client = vq; idx.c = vq
    from edumas.memory.index import pid
    tok = idx._mark("L", iid, v); assert idx.intents.dispatch(tok, "L", iid, v)
    from qdrant_client.models import PointStruct
    q.upsert(idx.col, [PointStruct(id=pid(iid, v), vector=[0.0] * 32, payload={"learner_id": "L", "item_id": iid, "version": v})])      # the dead worker's write landed, ack never recorded
    st.delete_learner("L", actor=P)
    return st, q, vq, idx, iid, v, tok


def test_settle_waits_for_the_quiet_horizon_then_deletes_verifies_and_resolves():
    st, q, vq, idx, iid, v, tok = dead_writer(); t = time.time()
    assert idx.intents.settle("L", now=t + 31)["waiting_quiet_horizon"] == 1 and status(st, tok) == "dispatched"      # lease 30 s elapsed, quiet horizon not
    out = idx.intents.settle("L", now=t + 30 + 26)
    assert out["settled"] == 1 and out["deleted"] == 1 and status(st, tok) == "resolved" and not q.pts


def test_verification_error_never_certifies():
    st, q, vq, idx, iid, v, tok = dead_writer(); vq.retrieve_fail = True
    out = idx.intents.settle("L", now=time.time() + 600)
    assert out["uncertain"] == 1 and out["settled"] == 0 and status(st, tok) == "dispatched"
    gen = st.erasure_state("L")["generation"]; assert st.mark_erasure_complete("L", gen, 0, {(idx.col, "structured")}) is False


def test_point_still_present_after_delete_is_uncertain():
    st, q, vq, idx, iid, v, tok = dead_writer(); vq.q.delete = lambda col, points_selector: None      # delete 'acknowledged' but ineffective
    out = idx.intents.settle("L", now=time.time() + 600)
    assert out["uncertain"] == 1 and status(st, tok) == "dispatched"


def test_duplicate_settlers_are_harmless_and_erasure_then_certifies():
    st, q, vq, idx, iid, v, tok = dead_writer(); t = time.time() + 600
    a = idx.intents.settle("L", now=t); b = idx.intents.settle("L", now=t)
    assert a["settled"] + b["settled"] == 1 and status(st, tok) == "resolved"
    asyncio.run(idx.sync()); gen = st.erasure_state("L")["generation"]
    assert st.mark_erasure_complete("L", gen, 0, {(idx.col, "structured")}) is True


def test_client_without_verification_read_fails_closed():
    st, q, vq, idx, iid, v, tok = dead_writer(); idx.intents.client = q      # plain FakeQ has no retrieve
    out = idx.intents.settle("L", now=time.time() + 600)
    assert out["uncertain"] == 1 and status(st, tok) == "dispatched"
