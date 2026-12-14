"""PRESERVED VERBATIM from Codex M83.2 independent audit (candidate_checks.py::test_two_worker_erasure_interleaving). Do not edit: it must fail on candidate-edumas3-m83.2 / m9b and pass on the fix."""
"""Fresh public development controls against the exported candidate."""
import asyncio
import hashlib
import json
import sqlite3
import threading

import pytest
from conftest import FakeLLM
from edumas import receipts
from edumas.memory.index import retrieve
from edumas.service import Service
from test_m83_memory import P, mk, put

REVISION = "4197214c044f3ae8c7d277eac889bfc3d2e9ea96"


def test_two_worker_erasure_interleaving():
    store, index_client, index, session = mk()
    put(store, session, "fresh")
    staged = threading.Event()
    resume = threading.Event()
    original_upsert = index_client.upsert
    errors = []

    def delayed_upsert(collection, points):
        staged.set()
        if not resume.wait(7):
            raise TimeoutError("late worker release")
        original_upsert(collection, points)

    def sync():
        try:
            stats = asyncio.run(index.sync())
            if stats["failed"]:
                errors.append(stats)
        except Exception as exc:
            errors.append(repr(exc))

    index_client.upsert = delayed_upsert
    late_writer = threading.Thread(target=sync)
    late_writer.start()
    try:
        assert staged.wait(7), "worker never entered vector upsert"
        assert store.delete_learner("L", actor=P)["items_tombstoned"] == 1
        stats = asyncio.run(index.sync())
        assert stats == {"done": 1, "skipped_stale": 1, "failed": 0, "pending_left": 0}
    finally:
        resume.set()
        late_writer.join(8)
    assert not late_writer.is_alive() and not errors
    assert asyncio.run(index.sync())["pending_left"] == 0
    result = asyncio.run(retrieve(store, index, "L", session, {"text": "short"}, [], "query", actor=P))
    assert result["used"] == [] and store.items("L", actor=P) == []
    assert not index_client.pts, "late upsert survived completed erasure, with no pending delete"


