"""M23 demo app: learner scoping, natural conversation, profile inspection / correction, scripted model (no live inference)."""
import importlib.util, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_m22_pedagogy_pipeline import EduLLM
from test_m12_memory_budget_receipt import make

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tutor_server", ROOT / "demo" / "tutor" / "server.py"); srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv)


@pytest.fixture
def client(monkeypatch, tmp_path):
    svc = make(monkeypatch, tmp_path); svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Think about which law links force, mass and acceleration.")
    srv.STATE["svc"] = svc; srv.STATE["users"].clear(); yield TestClient(srv.app); srv.STATE["svc"] = None


def H(tok): return {"X-Demo-Token": tok}


def test_session_turn_profile_explain_correct_and_remove(client):
    tok = client.post("/api/session/new", json={"seed": "struggling_fbd"}).json()["token"]
    r = client.post("/api/turn", headers=H(tok), json={"message": "I think it's 96 m/s^2, I multiplied 24 by 4.", "exercise": "P-N2", "arm": "p3"}).json()
    assert r["status"] == "completed" and r["inspect"]["plan"]["action"] in ("prerequisite_review", "progressive_hint") and r["inspect"]["extraction"]["attempts"][0]["answer"] == 96
    assert r["pending_exercise"]["item_id"] == "P-N2"      # the delivered hint defines what is pending
    prof = client.get("/api/profile", headers=H(tok)).json(); nw = next(c for c in prof["concepts"] if c["concept"] == "phy.newton"); oid = nw["evidence"][0]["obs_id"]
    assert client.get(f"/api/explain/{r['run_id']}", headers=H(tok)).json()["reasons"]
    assert client.post(f"/api/correct/{oid}", headers=H(tok), json={"answer": 6}).status_code == 200      # "sorry, I mistyped"
    assert client.put("/api/preference", headers=H(tok), json={"key": "pref.style", "value": "mathematical"}).status_code == 200
    assert client.put("/api/preference", headers=H(tok), json={"key": "pref.mood", "value": "sad"}).status_code == 422
    assert client.delete(f"/api/observation/{oid}", headers=H(tok)).status_code in (200, 404)


def test_identity_is_a_server_issued_token_never_a_browser_supplied_learner(client):
    a = client.post("/api/session/new", json={"seed": "misconception"}).json()["token"]; b = client.post("/api/session/new", json={"seed": "fresh"}).json()["token"]
    assert client.get("/api/profile").status_code == 401 and client.get("/api/profile", headers=H("forged")).status_code == 401
    pa, pb = client.get("/api/profile", headers=H(a)).json(), client.get("/api/profile", headers=H(b)).json()
    assert pa["learner"] != pb["learner"] and any(m["status"] == "supported" for m in pa["misconceptions"]) and pb["misconceptions"] == []      # no cross-learner exposure
    assert client.post("/api/turn", headers=H(a), json={"message": "hi", "learner_id": pb["learner"]}).status_code == 200      # an injected learner id is simply ignored
    assert client.get("/api/profile", headers=H(a)).json()["learner"] == pa["learner"]


def test_page_and_unknown_profile(client):
    assert "EduMAS tutor demo" in client.get("/").text and client.post("/api/session/new", json={"seed": "nope"}).status_code == 422
