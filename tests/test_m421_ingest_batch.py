"""M21 accounted ingestion: an ordinary joinable offer through /turns that calls no model and writes through Service.remember."""
import json
from test_m81_auth import api_env   # noqa: F401
from edumas.auth import AuthRegistry

ITEMS = [{"text": "My presentation is in room B12.", "observed_at": 1796126500.0}, {"text": "Update: it moved to room C24.", "observed_at": 1796126520.0}]


def _env(monkeypatch, tmp_path, api_env, flag=True):
    h = AuthRegistry.hash_key; f = tmp_path / "k2.json"
    f.write_text(json.dumps({"keys": [{"sha256": h("kOp"), "principal": "op", "learners": ["LA"], "admin": True}, {"sha256": h("kU"), "principal": "pu", "learners": ["LA"]}]}))
    monkeypatch.setenv("EDUMAS_AUTH_KEYS", str(f)); monkeypatch.setenv("EDUMAS_ARMS", "1"); monkeypatch.setenv("EDUMAS_OPERATOR_TIME", "1")
    if flag: monkeypatch.setenv("EDUMAS_EXPERIMENTAL_INGEST", "1")
    api_env._state.clear()


def _post(c, sid, H, items=ITEMS):
    return c.post(f"/v1/sessions/{sid}/turns?arm=A5&controls=" + json.dumps({"memory": "m1"}), json={"text": "history batch 1", "intent": "ingest", "history": items, "idempotency_key": "ing-1"}, headers=H)


def test_ingest_batch_is_a_receipted_model_free_offer_with_operator_times(api_env, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    _env(monkeypatch, tmp_path, api_env); H = {"Authorization": "Bearer kOp"}
    with TestClient(api_env.app) as c:
        sid = c.post("/v1/sessions", json={"learner_id": "LA"}, headers=H).json()["session_id"]
        r = _post(c, sid, H); assert r.status_code == 200, r.text; j = r.json()
        assert j["status"] == "completed" and j["route"] == "INGEST" and "ingested 2" in j["answer"]
        s = api_env.svc(); rows = s.memory.r.q("SELECT observed_at FROM mem_events WHERE learner_id='LA' ORDER BY observed_at")
        assert [round(x[0]) for x in rows] == [1796126500, 1796126520]
        assert s.repo.q("SELECT COUNT(*) FROM run_receipts WHERE run_id=?", (j["run_id"],))[0][0] == 1 and s.repo.q("SELECT COUNT(*) FROM inference_attempts WHERE run_id=?", (j["run_id"],))[0][0] == 0
        assert _post(c, sid, H).status_code == 200      # idempotent replay of the same offer


def test_ingest_requires_the_experimental_flag_and_an_operator(api_env, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    _env(monkeypatch, tmp_path, api_env, flag=False); H = {"Authorization": "Bearer kOp"}
    with TestClient(api_env.app, raise_server_exceptions=False) as c:
        sid = c.post("/v1/sessions", json={"learner_id": "LA"}, headers=H).json()["session_id"]
        assert _post(c, sid, H).status_code != 200 and api_env.svc().memory.r.q("SELECT COUNT(*) FROM mem_events")[0][0] == 0
    _env(monkeypatch, tmp_path, api_env); HU = {"Authorization": "Bearer kU"}
    with TestClient(api_env.app, raise_server_exceptions=False) as c:
        sid = c.post("/v1/sessions", json={"learner_id": "LA"}, headers=HU).json()["session_id"]
        assert _post(c, sid, HU).status_code != 200 and api_env.svc().memory.r.q("SELECT COUNT(*) FROM mem_events")[0][0] == 0
