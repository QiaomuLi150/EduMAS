"""M9-B erasure remediation: explicit completion semantics and every adversarial schedule (fake index; the real PostgreSQL + Qdrant schedules are in scripts/m9b_erasure_live.py)."""
import asyncio, itertools, random, threading, time
import pytest
from test_m83_memory import P, mk, put


def run(c): return asyncio.run(c)


def seed(n=3):
    st, q, idx, sid = mk()
    for i, k in enumerate(("pref.length", "pref.style", "pref.steps")[:n]): put(st, sid, f"r{i}", key=k, value={"value": {"pref.length": "short", "pref.style": "visual", "pref.steps": "summary"}[k]})
    return st, q, idx, sid


def vecs(q): return [p for p in q.pts.values() if p.payload["learner_id"] == "L"]


def test_erasure_between_validation_and_upsert_leaves_no_vector():
    for delay in (0.0, 0.02, 0.05):
        st, q, idx, sid = seed(); real = q.upsert; gate = threading.Event(); seen = threading.Event()
        def slow(col, points): seen.set(); gate.wait(5); real(col, points)
        q.upsert = slow; t = threading.Thread(target=lambda: run(idx.sync())); t.start(); assert seen.wait(5)
        st.delete_learner("L", actor=P); time.sleep(delay); gate.set(); t.join(8)
        out = run(idx.complete_erasure("L")); assert out["complete"] and not vecs(q), (delay, out)


def test_erasure_after_upsert_but_before_acknowledgment():
    st, q, idx, sid = seed(1)
    upsert = q.upsert

    def erase_between_write_and_ack(col, points):
        upsert(col, points)
        st.delete_learner("L", actor=P)

    q.upsert = erase_between_write_and_ack
    run(idx.sync())
    out = run(idx.complete_erasure("L"))
    assert out["complete"] and not vecs(q) and st.erasure_state("L")["state"] == "complete"


def test_worker_interruption_after_upsert_then_restart_and_erase():
    st, q, idx, sid = seed(2); real_x = st.r.x; calls = {"n": 0}
    def crash(sql, args=()):
        if sql.startswith("UPDATE mem_index_outbox SET status='done'"):
            calls["n"] += 1
            if calls["n"] == 1: raise KeyboardInterrupt("worker killed after upsert, before ack")
        return real_x(sql, args)
    st.r.x = crash
    with pytest.raises(KeyboardInterrupt): run(idx.sync())
    st.r.x = real_x
    assert len(vecs(q)) >= 1                                  # vector exists, outbox row still pending (the crash window)
    st.delete_learner("L", actor=P)                            # erase while the "dead" worker's row is still pending
    out = run(idx.complete_erasure("L")); assert out["complete"] and not vecs(q)


def test_duplicate_outbox_delivery_is_idempotent_across_two_concurrent_workers():
    for seed_ in range(15):
        rnd = random.Random(seed_); st, q, idx, sid = seed(3); real = q.upsert
        def jitter(col, points): time.sleep(rnd.random() * 0.01); real(col, points)
        q.upsert = jitter; errs = []
        def w():
            try: run(idx.sync())
            except Exception as e: errs.append(e)
        ts = [threading.Thread(target=w) for _ in range(2)]; [t.start() for t in ts]
        time.sleep(rnd.random() * 0.02)
        if seed_ % 2: st.delete_learner("L", actor=P)
        [t.join(8) for t in ts]; assert not errs
        if seed_ % 2:
            assert run(idx.complete_erasure("L"))["complete"] and not vecs(q), seed_
        else:
            run(idx.sync()); assert len(vecs(q)) == 3 and len({p.id for p in vecs(q)}) == 3          # duplicates collapse to one point per item


def test_reconcile_removes_orphans_and_stale_versions_and_completion_is_never_claimed_early():
    st, q, idx, sid = seed(2); run(idx.sync()); assert len(vecs(q)) == 2
    p0 = vecs(q)[0]; p0.payload = {**p0.payload, "version": 99}                                  # stale-version vector (no authoritative twin at v99)
    q.upsert("c", [type("P", (), {"id": 424242, "payload": {"learner_id": "L", "item_id": "mi_ghost", "version": 1}})()])   # orphan point
    rec = idx.reconcile_learner("L"); assert rec["deleted"] == 2 and rec["residual_stale"] == 0 and len(vecs(q)) == 1
    st.delete_learner("L", actor=P); assert st.erasure_state("L")["state"] == "authoritative_erased" and st.erasure_state("L")["index_clean_at"] is None   # not complete yet
    out = run(idx.complete_erasure("L")); assert out["complete"] and st.erasure_state("L")["state"] == "complete" and st.erasure_state("L")["generation"] == 1
    # an index that cannot be cleaned is reported as residue, never as complete
    st2, q2, idx2, _ = seed(1); run(idx2.sync()); st2.delete_learner("L", actor=P); q2.delete = lambda *a, **k: None
    out2 = run(idx2.complete_erasure("L", max_rounds=2)); assert not out2["complete"] and st2.erasure_state("L")["state"] == "index_residue"


def test_erasure_generation_increments_per_erasure():
    st, q, idx, sid = seed(1); st.delete_learner("L", actor=P); sid2 = st.r.create_session(); st.bind_session(sid2, "L", P); put(st, sid2, "again"); st.delete_learner("L", actor=P)
    assert st.erasure_state("L")["generation"] == 2
