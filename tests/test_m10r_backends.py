"""Opt-in tests for an explicitly coordinated, isolated PostgreSQL/Qdrant endpoint."""
import asyncio
import os
import time
import uuid

import pytest

from conftest import REQ
from edumas.auth import Principal
from edumas.durable import Durable, FencedOut
from edumas.memory.index import MemoryIndex, pid
from edumas.memory.store import Candidate, MemoryStore
from edumas.storage import Repo
from test_m8_memory import FakeLLM

APPROVED = os.environ.get("EDUMAS_M10R_BACKENDS_APPROVED") == "1"
DSN = os.environ.get("EDUMAS_M10R_ISOLATED_PG_DSN")
QURL = os.environ.get("EDUMAS_M10R_ISOLATED_QDRANT")
pytestmark = pytest.mark.skipif(not APPROVED or not DSN, reason="no coordinated isolated PostgreSQL envelope")


@pytest.fixture
def pg(monkeypatch):
    namespace = "m10r_" + uuid.uuid4().hex[:12]
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", namespace)
    first, second = Repo("postgres", dsn=DSN), Repo("postgres", dsn=DSN)
    try:
        yield first, second
    finally:
        second.conn.close()
        first.conn.rollback()
        first.conn.execute(f'DROP SCHEMA "{namespace}" CASCADE')
        first.conn.commit()
        first.conn.close()


def test_postgres_row_lock_timeout_skip_locked_and_server_clock(pg):
    import psycopg

    first, second = pg
    a, b = Durable(first, lease_s=.5), Durable(second, lease_s=.5)
    sid = first.create_session()
    locked = a.submit("TUTOR", REQ, sid, "selective", "compiled")
    unrelated = a.submit("TUTOR", REQ, sid, "selective", "compiled")
    with first.tx():
        first.q("SELECT wf_id FROM wf_workflows WHERE wf_id=? FOR UPDATE", (locked,))
        assert b.acquire("other").wf_id == unrelated
        with pytest.raises(psycopg.errors.LockNotAvailable):
            b.acquire("targeted", locked)
    lease = b.acquire("first", locked)
    assert lease.epoch == 1
    postgres_time = second.q("SELECT EXTRACT(EPOCH FROM clock_timestamp())::double precision")[0][0]
    assert abs(b.now() - postgres_time) < .2
    assert 0 < b.get(locked)["lease_until"] - postgres_time <= .6
    time.sleep(.6)
    assert not b.heartbeat(lease)
    with first.tx():
        first.q("SELECT wf_id FROM wf_workflows WHERE wf_id=? FOR UPDATE", (locked,))
        assert locked not in b.recover_expired()
    assert locked in b.recover_expired()
    replacement = a.acquire("replacement", locked)
    assert replacement.epoch == 2
    with pytest.raises(FencedOut), second.tx():
        b.fence(lease)


@pytest.mark.skipif(not QURL, reason="no coordinated isolated Qdrant envelope")
def test_postgres_qdrant_unknown_dispatch_and_version_specific_deletion(pg):
    from qdrant_client import QdrantClient
    from qdrant_client.models import PointStruct

    first, second = pg
    owner = Principal("m10r", frozenset({"L"}))
    primary, successor = MemoryStore(first, enforce=True), MemoryStore(second, enforce=True)
    collection = "m10r_" + uuid.uuid4().hex
    client = QdrantClient(url=QURL, timeout=5)
    old = MemoryIndex("", FakeLLM(), primary, collection=collection, client=client)
    new = MemoryIndex("", FakeLLM(), successor, collection=collection, client=client)
    sid = first.create_session()
    primary.bind_session(sid, "L", owner)

    def save(run):
        eid = primary.add_event("L", sid, run, "turn", {"text": run}, actor=owner)
        return primary.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"},
                                            basis="explicit", event_id=eid, run_id=run), actor=owner)

    try:
        original = save("v1")
        item, version = original["item_id"], original["version"]
        asyncio.run(old.ensure())
        token = old._mark("L", item, version)
        assert old.intents.dispatch(token, "L", item, version)
        latest = save("v2")
        asyncio.run(new.sync())
        new.reconcile_inflight("L", now=time.time() + 60)
        assert new._count_learner("L") == 1
        assert client.retrieve(collection, ids=[pid(item, latest["version"])])[0].payload["version"] == latest["version"]

        successor.delete_learner("L", actor=owner)
        first_scan = asyncio.run(new.complete_erasure("L"))
        assert not first_scan["complete"] and first_scan["residual_vectors"] == 0
        point = pid(item, version)
        old.intents.require_ack(client.upsert(
            collection, [PointStruct(id=point, vector=[1.0] + [0.0] * 31,
                                     payload={"learner_id": "L", "item_id": item, "version": version})],
            wait=True))
        cleaned = asyncio.run(new.complete_erasure("L"))
        assert not cleaned["complete"] and cleaned["residual_vectors"] == 0
        old.intents.acknowledge(token, "L", item, version, point)
        assert asyncio.run(new.complete_erasure("L"))["complete"]
    finally:
        if client.collection_exists(collection):
            client.delete_collection(collection)
        client.close()
