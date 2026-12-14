"""M26: health/readiness endpoints, and the HTTP client the Streamlit app uses. No live model."""
import importlib.util, sys
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from test_m12_memory_budget_receipt import make

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "demo" / "tutor" / file); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


@pytest.fixture
def app(monkeypatch, tmp_path):
    srv = load("m26_srv", "server.py"); srv.STATE["svc"] = make(monkeypatch, tmp_path); return srv


def test_liveness_needs_no_dependency(app):
    app.STATE["svc"] = None
    assert TestClient(app.app).get("/healthz").json() == {"status": "ok"} and app.STATE["svc"] is None


@pytest.mark.parametrize("code,ready", [(200, True), (500, False)])
def test_readiness_follows_the_model_server(app, monkeypatch, code, ready):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(code))
    r = TestClient(app.app).get("/readyz")
    assert r.status_code == (200 if ready else 503) and r.json() == {"ready": ready, "database": True, "model_server": ready}


def test_readiness_when_model_server_is_unreachable(app, monkeypatch):
    def boom(*a, **k): raise httpx.ConnectError("secret-host refused")
    monkeypatch.setattr(httpx, "get", boom)
    r = TestClient(app.app).get("/readyz")
    assert r.status_code == 503 and "secret-host" not in r.text


def test_client_drives_the_server(app):
    c = load("m26_client", "client.py"); api = c.ApiClient("http://testserver", http=TestClient(app.app))
    tok = api.new_session({"seed": "struggling_fbd"})["token"]
    evidence = [e for k in api.profile(tok)["concepts"] for e in k["evidence"]]
    assert evidence
    api.preference({"key": "pref.style", "value": "analogy"}, tok)
    assert api.profile(tok)["preferences"]["effective"]["pref.style"]["value"] == "analogy"
    api.remove(evidence[0]["obs_id"], tok)
    assert len([e for k in api.profile(tok)["concepts"] for e in k["evidence"]]) == len(evidence) - 1
    with pytest.raises(c.ApiError, match="start a new session"): api.profile("forged")
    with pytest.raises(c.ApiError, match="422"): api.preference({"key": "pref.style", "value": "nonsense"}, tok)


def test_client_reports_an_unreachable_server():
    c = load("m26_client2", "client.py")
    with pytest.raises(c.ApiError, match="cannot reach"): c.ApiClient("http://127.0.0.1:1", timeout=2).new_session({"seed": "fresh"})


def test_a_new_learner_asking_for_a_question_gets_an_exercise(app):
    """Found with the real model: the server sent no learning objective, so no exercise was ever offered."""
    from test_m22_pedagogy_pipeline import EduLLM
    svc = app.STATE["svc"]; svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Try this one.")
    c = TestClient(app.app); h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]}
    r = c.post("/api/turn", json={"message": "give me a question"}, headers=h).json()
    assert r["pending_exercise"] and r["pending_exercise"]["prompt"]
    assert c.post("/api/turn", json={"message": "hi", "topic": "nonsense"}, headers=h).status_code == 422


def test_the_app_runs_the_qualified_configuration_by_default(app, monkeypatch):
    """M26-P qualified the full learner record (p1p). The utility-aware selection (p3) is experimental and must be asked for."""
    from test_m22_pedagogy_pipeline import EduLLM
    svc = app.STATE["svc"]; svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Try this one.")
    c = TestClient(app.app); h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]}
    assert "pedagogy=p1p" in c.post("/api/turn", json={"message": "give me a question"}, headers=h).json()["inspect"]["path"]
    assert "pedagogy=p3" in c.post("/api/turn", json={"message": "give me a question", "arm": "p3"}, headers=h).json()["inspect"]["path"]
