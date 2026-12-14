"""M4.7: admission-time observation stamps, undated M1 rendering/scope, undated turns never indexed (Codex M4.6 findings)."""
import asyncio, json
from types import SimpleNamespace
from unittest.mock import patch
from qdrant_client import QdrantClient
from edumas.auth import Principal
from edumas.config import Config
from edumas.memory.arms import arm_context
from edumas.memory.baselines import RawIndex
from edumas.memory.store import MemoryStore
from edumas.memory.temporal43 import TemporalEpisodic43
from edumas.service import Service
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM
from test_m15b1_integrity import stack  # noqa: F401  (fixture)

P = Principal("t47", frozenset({"L"}))


def test_turn_stamps_memory_with_admission_not_completion(stack):
    seen = []; orig = stack.svc.remember
    async def spy(*a, **kw):
        seen.append(kw.get("observed_at")); return await orig(*a, **kw)
    stack.svc.remember = spy
    sid = stack.session(); r = stack.offer(sid, "A3", "adm", body={"intent": "hint", "text": "I prefer short explanations. Give me a hint for a ball dropped from 45 m.", "constraint": "hint_only"})
    assert r.status_code == 200, r.text
    run_id = r.json()["run_id"]
    started = stack.repo.q("SELECT created_at, finished_at FROM runs WHERE run_id=?", (run_id,))[0]
    assert seen and seen[0] is not None and seen[0] <= started[0] <= started[1]       # stamped at admission, before the run even started
    assert stack.repo.q("SELECT observed_at FROM mem_events WHERE run_id=?", (run_id,))[0][0] == seen[0]


def test_slow_earlier_turn_does_not_override_newer_preference(tmp_path):
    repo = Repo("sqlite", ":memory:"); svc = Service(cfg=Config(), repo=repo, ledger_path=tmp_path / "l.json")
    svc.memory = MemoryStore(repo, enforce=True); sid = repo.create_session(); svc.memory.bind_session(sid, "L", P)

    async def go():
        gate = asyncio.Event()
        async def write(run_id, text, admitted, completed):
            with patch("time.time", return_value=completed):
                return await svc.remember("L", sid, {"text": text}, SimpleNamespace(run_id=run_id, internal={}, status="completed"), P, mode_override="m3", observed_at=admitted)
        async def earlier():
            await gate.wait(); return await write("earlier", "I prefer visual explanations.", 300, 400)   # admitted first, completes last
        t = asyncio.create_task(earlier())
        await write("later", "I prefer worked examples.", 350, 360); gate.set(); await t
    try:
        with patch.dict("os.environ", {"EDUMAS_TEMPORAL_V2": "1", "EDUMAS_MEMORY_EXTRACT": "deterministic"}):
            asyncio.run(go())
        cur = svc.memory.live("L", "pref.style", actor=P)
        assert (cur["value"]["value"], cur["observed_at"]) == ("example", 350)
    finally:
        asyncio.run(svc.close()); repo.conn.close()


def test_undated_turn_is_labelled_scoped_out_and_never_indexed():
    repo = Repo("sqlite", ":memory:"); store = MemoryStore(repo, enforce=True); s = repo.create_session(); store.bind_session(s, "L", P)
    eid = store.add_event("L", s, "imp", "turn", {"text": "I practiced belt tension calibration."}, actor=P)
    dated = store.add_event("L", s, "d", "turn", {"text": "Optics review."}, observed_at=150, actor=P)

    async def go():
        plain = await arm_context("m1", store, None, None, ExactTok(), "L", s, {"text": "Explain buoyancy."}, [], "p", P)
        scoped = await arm_context("m1", store, None, None, ExactTok(), "L", s, {"text": "Explain buoyancy.", "time_scope": {"since": 100, "until": 200}}, [], "s", P)
        raw = RawIndex("", FakeLLM(), store, collection="raw", client=QdrantClient(location=":memory:"))
        ep = TemporalEpisodic43(store, FakeLLM(), QdrantClient(location=":memory:"), collection="ep")
        assert await raw.add_turn("L", eid, "student", "I practiced belt tension calibration.", None, s) is None
        assert await ep.add_turn("L", eid, "I practiced belt tension calibration.", None, actor=P) == 0
        await ep.index.sync()
        await raw.retrieve_plus("L", "belt tension calibration"); await ep.retrieve42("L", "belt tension calibration")   # no TypeError
        return plain, scoped
    plain, scoped = asyncio.run(go())
    assert f"[undated E:{eid}]" in plain["blocks"]["teaching"]
    assert eid not in scoped["blocks"]["teaching"] and dated in scoped["blocks"]["teaching"]
    repo.conn.close()
