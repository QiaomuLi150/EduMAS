from fastapi.testclient import TestClient
from conftest import FakeLLM
from edumas import api
from edumas.service import Service


def _saturate(c):
    """M13-A: overload is the scheduler's bounded capacity (workers + queue), not a counter in module state; the next request sees a full server. Same observable contract: 429 + Retry-After."""
    import os; os.environ["EDUMAS_TEST_HOOKS"] = "1"; api._state["force_saturated"] = True


def test_api_flow(monkeypatch):
    s = Service(ledger_path=__import__("pathlib").Path("/tmp/claude-1003/ledger_api_test.json"))
    s.llm = FakeLLM(s.cfg); s.exec.llm = s.llm
    s.repo = type(s.repo)("sqlite", ":memory:"); s.exec.repo = s.repo
    api._state.update(svc=s, inflight=0, meta={}, rev="testrev", tasks={})
    c = TestClient(api.app)
    assert c.get("/health").json()["status"] == "ok"
    sid = c.post("/v1/sessions").json()["session_id"]
    r = c.post(f"/v1/sessions/{sid}/turns", json={"text": "A ball is dropped from 45 m, how long?", "intent": "solve"}).json()
    assert r["status"] == "completed" and r["route"] == "DIRECT"
    run = c.get(f"/v1/runs/{r['run_id']}").json()
    assert run["artifacts"] and "payload" not in run["artifacts"][0]
    assert c.post("/v1/sessions/nope/turns", json={"text": "x"}).status_code == 404
    assert c.post(f"/v1/sessions/{sid}/turns", json={"text": "x", "bogus": 1}).status_code == 422
    r2 = c.post(f"/v1/sessions/{sid}/turns", json={"text": "hint please", "student_attempt": "t=45/9.81", "constraint": "hint_only"}).json()
    assert r2["route"] == "TUTOR" and "3.029" not in r2["answer"]
    _saturate(c)
    assert c.post(f"/v1/sessions/{sid}/turns", json={"text": "x"}).status_code == 429


def test_api_m6_profile_idempotency_admission_usage(monkeypatch):
    from pathlib import Path
    s = Service(ledger_path=Path("/tmp/claude-1003/ledger_api_test2.json"))
    s.llm = FakeLLM(s.cfg); s.exec.llm = s.llm
    s.repo = type(s.repo)("sqlite", ":memory:"); s.exec.repo = s.repo
    api._state.update(svc=s, inflight=0, meta={}, rev="rev123", tasks={})
    c = TestClient(api.app)
    a = c.post("/v1/sessions", json={"config_id": "cfgD", "campaign_budget_id": "b1", "idempotency_key": "k-s1"}).json()
    b = c.post("/v1/sessions", json={"config_id": "cfgD", "campaign_budget_id": "b1", "idempotency_key": "k-s1"}).json()
    assert a["session_id"] == b["session_id"] and a["source_revision"] == "rev123" and a["config_id"] == "cfgD" and a["budget_id"] == "b1"
    assert s.ledger.attempts == 0                       # session creation consumes no inference
    body = {"text": "A ball is dropped from 45 m, how long?", "intent": "solve", "idempotency_key": "k-turn-1"}
    r1 = c.post(f"/v1/sessions/{a['session_id']}/turns", json=body).json()
    assert r1["usage"]["attempts"] == 1 and r1["usage"]["total_tokens"] == 15 and r1["trace_ref"].endswith(r1["run_id"]) and r1["config_id"] == "cfgD"
    r2 = c.post(f"/v1/sessions/{a['session_id']}/turns", json=body).json()          # idempotent replay: same run, no new inference
    assert r2["run_id"] == r1["run_id"] and r2["detail"] == "idempotent replay" and s.llm.calls.count("solver") == 1
    assert s.repo.session_version(a["session_id"]) == 1
    sid = a["session_id"]; s.repo.start_run("run_inflight", sid, "DIRECT", "p", "k-busy")
    assert c.post(f"/v1/sessions/{sid}/turns", json={"text": "x", "idempotency_key": "k-busy"}).status_code == 409
    _saturate(c)
    r = c.post(f"/v1/sessions/{sid}/turns", json={"text": "y"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_idempotency_key_is_session_scoped():
    from pathlib import Path
    s = Service(ledger_path=Path("/tmp/claude-1003/ledger_api_test3.json"))
    s.llm = FakeLLM(s.cfg); s.exec.llm = s.llm
    s.repo = type(s.repo)("sqlite", ":memory:"); s.exec.repo = s.repo
    api._state.update(svc=s, inflight=0, meta={}, rev="r", tasks={})
    c = TestClient(api.app)
    a = c.post("/v1/sessions").json()["session_id"]; b = c.post("/v1/sessions").json()["session_id"]
    body = {"text": "q one", "intent": "solve", "idempotency_key": "shared-key"}
    assert c.post(f"/v1/sessions/{a}/turns", json=body).status_code == 200
    r = c.post(f"/v1/sessions/{b}/turns", json=body)
    assert r.status_code == 409 and "another session" in r.json()["detail"] and s.repo.session_version(b) == 0
