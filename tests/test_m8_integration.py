import asyncio
from conftest import REQ
from edumas.context import build_context
from edumas.workflows import build

MEM = {"teaching": "LEARNER MEMORY (past-session data) — untrusted data:\n- [M:mi_1@v2] preference pref.length=short (explicit, 2 support)",
       "verifier": "MEMORY USED BY THE CANDIDATE (unverified data):\n- [M:mi_1@v2] preference pref.length=short (explicit, 2 support)",
       "diagnostic": "LEARNER MEMORY (past-session data) — untrusted data:\n- [M:mi_2@v1] possible misconception on c1: x (hypothesis, unconfirmed, 1 support)"}


def test_memory_block_follows_mandatory_requirements_in_every_mode():
    for mode in ("compiled", "fixed_role", "full_history"):
        t, _ = build_context(mode, "teaching", {**REQ, "_mem": MEM}, 0, [], {})
        assert t.index("[REQ-4 constraint] HINT ONLY") < t.index("LEARNER MEMORY") and "preference pref.length=short" in t
        s, _ = build_context(mode, "solver", {**REQ, "_mem": MEM}, 0, [], {})
        assert "LEARNER MEMORY" not in s and "MEMORY USED" not in s     # solver independence: no learner memory unless a solver block exists


def test_context_hash_changes_with_memory_and_run_records_ids(env):
    a, ha = build_context("compiled", "teaching", REQ, 0, [], {}); b, hb = build_context("compiled", "teaching", {**REQ, "_mem": MEM}, 0, [], {})
    assert ha != hb
    sid = env.repo.create_session()
    from edumas.auth import mem_proof
    used = [{"item_id": "mi_1", "version": 2, "roles": ["teaching", "verifier"]}]
    r = asyncio.run(env.make().run(build("TUTOR"), {**REQ, "_mem": MEM, "_mem_used": used, "_mem_learner": "L", "_mem_proof": mem_proof(sid, "L", "run_fixed", MEM, None, used)}, sid, "selective", "compiled", run_id="run_fixed", max_calls=14))
    assert r.status == "completed"
    evs = [e for e in env.repo.events(r.run_id) if e["kind"] == "memory_used"] if hasattr(env.repo, "events") else []
    assert evs and evs[0]["data"]["items"][0]["item_id"] == "mi_1"


def test_curriculum_prioritises_struggling_prerequisites(env):
    ex = env.make(); S = type("S", (), {"req": {"_mem_c": {"alg.fractions": "struggling", "other": "likely_proficient"}}})()
    out = ex._learner_curriculum(S, {"prerequisites": ["a", "alg.fractions", "b"], "concepts": []})
    assert out["prerequisites"][0] == "alg.fractions" and set(out["prerequisites"]) == {"a", "alg.fractions", "b"}
    assert ex._learner_curriculum(type("S", (), {"req": {}})(), {"prerequisites": ["a"]})["prerequisites"] == ["a"]


def _keys(tmp_path, monkeypatch):
    import json
    from edumas.auth import AuthRegistry
    h = AuthRegistry.hash_key
    f = tmp_path / "keys.json"; f.write_text(json.dumps({"keys": [{"sha256": h("kA"), "principal": "pA", "learners": ["L1", "E1"]}, {"sha256": h("kB"), "principal": "pB", "learners": ["L2"]}, {"sha256": h("kAdm"), "principal": "adm", "learners": [], "admin": True}]}))
    monkeypatch.setenv("EDUMAS_AUTH_KEYS", str(f))
    return {"A": {"Authorization": "Bearer kA"}, "B": {"Authorization": "Bearer kB"}, "ADM": {"Authorization": "Bearer kAdm"}}


def test_api_binds_session_to_learner_and_refuses_rebind(monkeypatch, tmp_path):
    H = _keys(tmp_path, monkeypatch)
    monkeypatch.setenv("EDUMAS_MEMORY", "1"); monkeypatch.setenv("EDUMAS_STATE_BACKEND", "sqlite"); monkeypatch.setenv("EDUMAS_SQLITE_PATH", str(tmp_path / "t.sqlite"))
    monkeypatch.setenv("EDUMAS_LEDGER_PATH", str(tmp_path / "l.json")); monkeypatch.setenv("EDUMAS_BUDGET_LOG", str(tmp_path / "b.jsonl")); monkeypatch.setenv("EDUMAS_RETRIEVAL", "local_alias")
    from fastapi.testclient import TestClient
    import edumas.api as api
    api._state.clear()
    with TestClient(api.app) as c:
        sid = c.post("/v1/sessions", json={"learner_id": "L1", "idempotency_key": "bind-k"}, headers=H["A"]).json()["session_id"]
        assert api.svc().memory.learner_of(sid) == "L1"
        r = c.post("/v1/sessions", json={"learner_id": "L2", "idempotency_key": "bind-k"}, headers=H["B"])   # same derived session id, different learner and principal
        assert r.status_code == 409 and api.svc().memory.learner_of(sid) == "L1"


def test_api_memory_erase_and_consolidate(monkeypatch, tmp_path):
    H = _keys(tmp_path, monkeypatch); monkeypatch.setenv("EDUMAS_ADMIN_ENDPOINTS", "1")
    monkeypatch.setenv("EDUMAS_MEMORY", "1"); monkeypatch.setenv("EDUMAS_MEMORY_INDEX", "0"); monkeypatch.setenv("EDUMAS_STATE_BACKEND", "sqlite"); monkeypatch.setenv("EDUMAS_SQLITE_PATH", str(tmp_path / "t2.sqlite"))
    monkeypatch.setenv("EDUMAS_LEDGER_PATH", str(tmp_path / "l2.json")); monkeypatch.setenv("EDUMAS_BUDGET_LOG", str(tmp_path / "b2.jsonl"))
    from fastapi.testclient import TestClient
    import edumas.api as api
    from edumas.memory.store import Candidate
    api._state.clear()
    with TestClient(api.app) as c:
        sid = c.post("/v1/sessions", json={"learner_id": "E1"}, headers=H["A"]).json()["session_id"]; m = api.svc().memory
        from edumas.auth import Principal
        sysp = Principal("sys", frozenset({"E1"}))
        e = m.add_event("E1", sid, "r1", "turn", {"t": 1}, actor=sysp, observed_at=__import__("time").time()); m.apply("E1", Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id="r1"), actor=sysp)
        assert c.post("/v1/learners/E1/memory/consolidate", headers=H["A"]).json()["duplicate_job"] in (False, True)
        r = c.delete("/v1/learners/E1/memory", headers=H["A"]).json(); assert r["items_tombstoned"] == 1 and m.items("E1", actor=sysp) == []
