"""M26-F: one learner in two courses through the demo API (scripted model)."""
import importlib.util, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_m12_memory_budget_receipt import make
from test_m22_pedagogy_pipeline import EduLLM

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location("m26f_srv", ROOT / "demo" / "tutor" / "server.py"); m = importlib.util.module_from_spec(spec); sys.modules["m26f_srv"] = m; spec.loader.exec_module(m); return m


@pytest.fixture
def env(monkeypatch, tmp_path):
    srv = load(); svc = make(monkeypatch, tmp_path); svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Here is the next step."); srv.STATE["svc"] = svc
    return srv, svc, TestClient(srv.app)


def new(c, seed="fresh"): return {"X-Demo-Token": c.post("/api/session/new", json={"seed": seed}).json()["token"]}
def turn(c, h, msg, course, **kw):
    r = c.post("/api/turn", json={"message": msg, "course": course, **kw}, headers=h); assert r.status_code == 200, r.text; return r.json()
def prof(c, h, course): return c.get(f"/api/profile?course={course}", headers=h).json()
def evidence(p): return {e["item"] for k in p["concepts"] for e in k["evidence"]}


def test_exercises_and_progress_stay_in_their_course(env):
    srv, svc, c = env; h = new(c)
    calc = turn(c, h, "give me a question", "calc101")["pending_exercise"]; phys = turn(c, h, "give me a question", "phys101")["pending_exercise"]
    assert calc["item_id"].startswith("C-") and phys["item_id"].startswith("I-")
    item = svc._ensure_edu()[0].items[calc["item_id"]]
    turn(c, h, f"I think it's {item.answer:g}", "calc101", exercise=item.id)
    assert evidence(prof(c, h, "calc101")) == {item.id} and evidence(prof(c, h, "phys101")) == set()
    assert all(k["concept"].startswith("calc.") for k in prof(c, h, "calc101")["concepts"])
    assert prof(c, h, "phys101")["pending_exercise"]["item_id"] == phys["item_id"]      # the calculus answer did not consume the physics exercise


def test_course_preference_overrides_global_only_in_its_course(env):
    srv, svc, c = env; h = new(c)
    assert c.put("/api/preference", json={"key": "pref.style", "value": "analogy"}, headers=h).status_code == 200
    assert c.put("/api/preference", json={"key": "pref.style", "value": "mathematical", "course": "calc101"}, headers=h).status_code == 200
    style = lambda course: prof(c, h, course)["preferences"]["effective"]["pref.style"]["value"]
    assert style("calc101") == "mathematical" and style("phys101") == "analogy"
    c.put("/api/preference", json={"key": "pref.style", "value": "visual"}, headers=h)      # a new GLOBAL preference
    assert style("phys101") == "visual" and style("calc101") == "mathematical"


def test_a_spoken_course_preference_is_scoped(env):
    srv, svc, c = env; h = new(c)
    turn(c, h, "For calculus, I prefer worked examples.", "calc101")
    assert prof(c, h, "calc101")["preferences"]["effective"]["pref.style"]["value"] == "example"
    assert "pref.style" not in prof(c, h, "phys101")["preferences"]["effective"]


def test_deleting_in_one_course_leaves_the_other(env):
    srv, svc, c = env; h = new(c, "struggling_fbd")
    item = turn(c, h, "give me a question", "calc101")["pending_exercise"]["item_id"]
    turn(c, h, "I think it's 999", "calc101", exercise=item)
    before = evidence(prof(c, h, "phys101")); obs = [e for k in prof(c, h, "calc101")["concepts"] for e in k["evidence"]]
    assert before and obs
    assert c.delete(f"/api/observation/{obs[0]['obs_id']}", headers=h).status_code == 200
    assert evidence(prof(c, h, "phys101")) == before and evidence(prof(c, h, "calc101")) == set()


def test_progress_survives_a_server_restart(env):
    srv, svc, c = env; h = new(c, "struggling_fbd"); before = prof(c, h, "phys101")
    srv.STATE["users"].clear()      # what a restart loses
    assert evidence(prof(c, h, "phys101")) == evidence(before) != set()


def test_learners_are_isolated_and_bad_input_is_refused(env):
    srv, svc, c = env; a, b = new(c, "struggling_fbd"), new(c)
    assert evidence(prof(c, b, "phys101")) == set()
    obs = [e for k in prof(c, a, "phys101")["concepts"] for e in k["evidence"]][0]["obs_id"]
    assert c.delete(f"/api/observation/{obs}", headers=b).status_code in (403, 404)
    assert c.get("/api/profile?course=bio101", headers=a).status_code == 422
    assert c.post("/api/turn", json={"message": "hi", "course": "calc101", "topic": "phy.fbd"}, headers=a).status_code == 422
