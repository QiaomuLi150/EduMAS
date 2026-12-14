"""M4.8 acceptance: Codex m47 upgrade check (legacy undated index entries written by M4.6 must be readable and never served)."""
import asyncio
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from edumas.auth import Principal
from edumas.memory.arms import arm_context
from edumas.memory.baselines import RawIndex, _pid
from edumas.memory.store import MemoryStore
from edumas.memory.temporal43 import TemporalEpisodic43
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM

P = Principal("t48", frozenset({"L"}))
TEXT = "I practiced belt tension calibration with a handheld meter."


def test_legacy_undated_index_entries_are_readable_and_excluded(tmp_path):
    repo = Repo("sqlite", str(tmp_path / "s.db")); store = MemoryStore(repo, enforce=True)
    s = repo.create_session(); store.bind_session(s, "L", P)
    rc, ec = QdrantClient(location=":memory:"), QdrantClient(location=":memory:")
    raw = RawIndex("", FakeLLM(), store, collection="raw", client=rc)
    ep = TemporalEpisodic43(store, FakeLLM(), ec, collection="ep")

    async def go():
        legacy = store.add_event("L", s, "legacy", "turn", {"text": TEXT}, actor=P)            # undated raw history
        dated = store.add_event("L", s, "dated", "turn", {"text": TEXT + " Again."}, observed_at=150, actor=P)
        # recreate exactly what M4.6 wrote for the undated import: a raw point and an episode with ts=None
        await raw.add_turn("L", dated, "student", TEXT + " Again.", 150, s)
        v = (await raw.llm.embed([TEXT]))[0]
        rc.upsert("raw", [PointStruct(id=_pid("L", legacy), vector=v, payload={"learner_id": "L", "event_id": legacy, "role": "student", "text": TEXT, "ts": None, "session_id": s})])
        assert await ep.add_turn("L", dated, TEXT + " Again.", 150, actor=P) >= 1
        await ep.index.sync()
        repo.x("UPDATE mem_episodes SET observed_at=NULL WHERE event_id=?", (dated,))       # legacy undated episode row
        m2 = await arm_context("m2", store, None, raw, ExactTok(), "L", s, {"text": "belt tension calibration"}, [], "x", P)
        m2p = await raw.retrieve_plus("L", "belt tension calibration")
        m43 = await ep.retrieve42("L", "belt tension calibration")
        return legacy, dated, m2, m2p, m43
    legacy, dated, m2, m2p, m43 = asyncio.run(go())
    assert all(p["event_id"] != legacy for p in m2p) and any(p["event_id"] == dated for p in m2p)
    assert legacy not in str(m2["blocks"])
    assert not m43.get("candidates") and m43["dropped"].get("undated", 0) >= 1
    assert repo.q("SELECT 1 FROM mem_events WHERE event_id=? AND observed_at IS NULL", (legacy,))   # raw history preserved
    repo.conn.close()
