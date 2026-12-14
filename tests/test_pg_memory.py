"""M8 on real PostgreSQL (dedicated `edumas` schema): ownership, cross-connection concurrent writers, erasure. Cleans only its own learners."""
import os, threading, uuid
import pytest
from edumas.config import Config
from edumas.memory.store import Candidate, MemoryStore, OwnershipError
from edumas.storage import Repo

cfg = Config.load()
pytestmark = pytest.mark.skipif(not cfg.postgres_dsn or os.environ.get("EDUMAS_SKIP_PG"), reason="no PostgreSQL DSN")


def _put(st, lid, sid, run, **k):
    e = st.add_event(lid, sid, run, "turn", {"t": run}, observed_at=__import__("time").time()); base = dict(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id=run); base.update(k)
    return st.apply(lid, Candidate(**base))


def test_pg_memory_isolation_concurrency_and_erasure():
    tag = uuid.uuid4().hex[:8]; A, B = f"pgA_{tag}", f"pgB_{tag}"
    r = Repo("postgres", dsn=cfg.postgres_dsn); st = MemoryStore(r, enforce=False); sa, sb = r.create_session(), r.create_session(); st.bind_session(sa, A); st.bind_session(sb, B)
    try:
        with pytest.raises(OwnershipError): st.bind_session(sa, B)
        _put(st, A, sa, "r1"); _put(st, B, sb, "r2", value={"value": "detailed"})
        assert [i["value"]["value"] for i in st.items(A)] == ["short"] and [i["value"]["value"] for i in st.items(B)] == ["detailed"]
        assert st.item(B, st.items(A)[0]["item_id"]) is None
        errs = []
        def w(i):
            try:
                s2 = MemoryStore(Repo("postgres", dsn=cfg.postgres_dsn), enforce=False)   # separate connection per writer
                for j in range(4): _put(s2, A, sa, f"c{i}_{j}", kind="concept_outcome", key="concept.pgc", value={"outcome": "incorrect"}, basis="observed", concept_ids=["pgc"])
            except Exception as e: errs.append(repr(e))
        ts = [threading.Thread(target=w, args=(i,)) for i in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
        live = r.q("SELECT COUNT(*), MAX(version) FROM mem_items WHERE learner_id=? AND key='concept.pgc' AND status='active'", (A,))[0]
        # lost updates are possible only if a retry is exhausted (reported as 'defer'); duplicates must never exist
        assert live[0] == 1 and not errs, errs
        n = st.live(A, "concept.pgc")["value"]["incorrect"]; assert n == 16, n    # no lost updates, no duplicate live item, no unhandled integrity errors
    finally:
        for lid in (A, B): st.delete_learner(lid)
        for lid in (A, B): assert st.items(lid, ("active", "hypothesis", "candidate", "superseded", "contradicted")) == []
        assert r.q("SELECT COUNT(*) FROM mem_events WHERE learner_id IN (?,?)", (A, B))[0][0] == 0
