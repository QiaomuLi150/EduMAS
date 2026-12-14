"""M20: generation-free history ingestion (operator endpoint; off by default; same write path as a completed turn)."""
import pytest
from test_m81_auth import api_env   # noqa: F401  (fixture: keys, sqlite, memory on)

TURNS = [{"text": "I prefer worked examples.", "observed_at": 1796126500.0}, {"text": "My pendulum string measured 42 cm.", "observed_at": 1796126520.0}]


def _body(sid, mode="m1"): return {"session_id": sid, "memory_mode": mode, "turns": TURNS}


def test_raw_index_delete_event_removes_only_that_interactions_points():
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    from edumas.memory.baselines import RawIndex
    c = QdrantClient(":memory:"); c.create_collection("raw", vectors_config=VectorParams(size=2, distance=Distance.COSINE))
    c.upsert("raw", points=[PointStruct(id=i, vector=[1.0, 0.0], payload={"learner_id": l, "event_id": e, "text": "secret " + e}) for i, (l, e) in enumerate([("L", "e1"), ("L", "e2"), ("M", "e1")])])
    r = object.__new__(RawIndex); r.c, r.col = c, "raw"; r.intents = type("I", (), {"require_ack": staticmethod(lambda ack: None)})()
    assert r.delete_event("L", "e1") == 1 and c.count("raw", exact=True).count == 2
    assert r.delete_event("L", "e1") == 0 and r.delete_event("L", "nope") == 0
    left = {(p.payload["learner_id"], p.payload["event_id"]) for p in c.scroll("raw", limit=10)[0]}; assert left == {("L", "e2"), ("M", "e1")}
