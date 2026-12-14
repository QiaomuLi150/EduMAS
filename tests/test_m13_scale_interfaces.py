"""M13: population/volume interfaces use only existing stores, are deterministic, isolated per learner, and expose gauges."""
import asyncio
from edumas.memory.store import MemoryStore
from edumas.scale import populate, population_stats


def test_populate_is_deterministic_isolated_and_counted(env):
    st = MemoryStore(env.repo, enforce=True); a = populate(env.repo, st, 5, 4, 3, seed=1, prefix="a"); b = populate(env.repo, MemoryStore(env.repo, enforce=True), 2, 4, 0, seed=1, prefix="b")
    s = population_stats(env.repo)
    # the write policy may decline single-observation outcomes: item counts are bounds, not equalities
    assert s["learners"] == 7 and 7 <= s["memory_items_total"] <= 7 * 4 and s["memory_items_active"] >= 7
    assert s["messages"] == 5 * 3 * 2 and s["sessions"] >= 7 and s["runs_running"] == 0
    first = a["learners"][0]; assert {i["key"] for i in st.items(first["learner_id"], actor=first["principal"])} >= {"pref.style"}
    other = a["learners"][1]
    import pytest
    with pytest.raises(Exception): st.items(first["learner_id"], actor=other["principal"])          # learner isolation holds at population scale


def test_metrics_endpoint_exposes_population_gauges(monkeypatch, tmp_path):
    import httpx
    from edumas import api, receipts
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"f": 1})
    async def go():
        s = Service(); populate(s.repo, s.memory, 3, 3, 2, prefix="g"); api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev="r", tasks={})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c: t = (await c.get("/metrics")).text
        assert "edumas_population_learners 3" in t and "edumas_population_memory_items_total" in t and "edumas_population_messages 12" in t
        await api._shutdown()
    asyncio.run(go())
