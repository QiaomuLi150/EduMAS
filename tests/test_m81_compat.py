"""M8.1 compatibility: skills + memory + selective recovery + session-scoped idempotency + outbox together (scripted model; offline)."""
import asyncio
from memtext import has, gloss
import pytest
from conftest import FakeLLM, REQ
from edumas.auth import AuthError, Principal
from edumas.faults import FaultPlan

P = Principal("pC", frozenset({"LC"}))


def mk(monkeypatch, tmp_path, faults=None):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_SKILLS="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "c.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"),
                     EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(faults=faults); s.exec.llm = FakeLLM(s.cfg); s._tok = type("ExactTestTokenizer", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.exec.node_timeout = 5.0; s.seen = []
    orig = s.exec.llm.chat
    async def spy(messages, budget, **kw):
        s.seen.append((messages[0]["content"][:50], messages[-1]["content"])); return await orig(messages, budget, **kw)
    s.exec.llm.chat = spy; return s


def test_selective_recovery_keeps_memory_context_and_lineage(monkeypatch, tmp_path):
    s = mk(monkeypatch, tmp_path, FaultPlan("late_invalidation", "solver"))
    s1 = s.repo.create_session(); s.memory.bind_session(s1, "LC", P)
    asyncio.run(s.turn(s1, {**REQ, "text": REQ["text"] + " I prefer short hints."}, mode="E2", principal=P)); s.exec.faults = None
    s.exec.faults = FaultPlan("late_invalidation", "solver"); s2 = s.repo.create_session(); s.memory.bind_session(s2, "LC", P); s.seen.clear()
    r = asyncio.run(s.turn(s2, REQ, mode="E2", principal=P))
    assert r.status == "completed" and r.recoveries and r.recoveries[0]["mode"] == "selective"
    teach = [m for sysm, m in s.seen if "Teaching agent" in sysm]
    assert len(teach) == 2 and all(has(m, "pref.length=short") and "[REQ-4 constraint] HINT ONLY" in m for m in teach)   # memory + constraint survive regeneration
    assert not any("PREVIOUS ATTEMPT REJECTED" in m for sysm, m in s.seen if "Verifier" in sysm)                       # M6.2 fix intact
    ev = {e["kind"] for e in s.repo.events(r.run_id)}; assert {"memory_injection", "memory_validation", "memory_utilization", "skill_invocation"} <= ev
    arts = s.repo.artifacts(r.run_id); assert any(a["status"] == "superseded" for a in arts)


def test_idempotency_is_session_scoped_with_memory_on(monkeypatch, tmp_path):
    s = mk(monkeypatch, tmp_path); sa, sb = s.repo.create_session(), s.repo.create_session(); s.memory.bind_session(sa, "LC", P); s.memory.bind_session(sb, "LC", P)
    req = {**REQ, "idempotency_key": "k-shared"}
    ra = asyncio.run(s.turn(sa, req, mode="E2", principal=P)); assert ra.status == "completed" and ra.answer
    rb = asyncio.run(s.turn(sb, req, mode="E2", principal=P))    # same learner, same principal, DIFFERENT session: must not replay session A's answer
    assert rb.answer == "" and rb.status == "failed" and "another session" in rb.detail
    rr = asyncio.run(s.turn(sa, req, mode="E2", principal=P)); assert rr.run_id == ra.run_id and rr.answer == ra.answer
    with pytest.raises(AuthError): asyncio.run(s.turn(sa, req, mode="E2", principal=Principal("other", frozenset({"LC"}))))     # other principal cannot even replay


def test_deterministic_skill_path_unaffected_by_memory(monkeypatch, tmp_path):
    s = mk(monkeypatch, tmp_path); s1 = s.repo.create_session(); s.memory.bind_session(s1, "LC", P)
    r = asyncio.run(s.turn(s1, {"text": "Solve 4x + 6 = 30.", "intent": "solve"}, mode="E2", principal=P))
    assert r.status == "completed" and r.calls == 0 and "x = 6" in r.answer
    assert s.repo.q("SELECT skill_id, status FROM skill_invocations WHERE run_id=?", (r.run_id,))[0] == ("symbolic_equation_solve", "applied")


def test_outbox_rows_authorized_and_erase_removes_everything(monkeypatch, tmp_path):
    s = mk(monkeypatch, tmp_path); s1 = s.repo.create_session(); s.memory.bind_session(s1, "LC", P)
    asyncio.run(s.turn(s1, {**REQ, "text": REQ["text"] + " I prefer short hints."}, mode="E2", principal=P))
    assert s.repo.q("SELECT COUNT(*) FROM mem_index_outbox WHERE status='pending'")[0][0] >= 1
    out = s.memory.delete_learner("LC", P); assert out["items_tombstoned"] >= 1 and s.memory.items("LC", actor=P) == []
