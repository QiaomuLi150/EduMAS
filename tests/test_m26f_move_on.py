"""M26-P blind review: "can we move on?" was never recognised, so the model alone decided whether practice could be skipped, twice letting a learner skip who had only succeeded with hints."""
import pytest
from edumas.auth import Principal
from edumas.edu import context as ec, natural, respond as er
from edumas.edu.curriculum import Curriculum
from edumas.edu.policy import decide
from test_m12_memory_budget_receipt import make

CUR = Curriculum.multi()
PENDING = {"item_id": "C-C4", "concept": "calc.chain_rule", "hints_used": 0, "solution_shown": False}


@pytest.mark.parametrize("text", ["I think I've got this topic now. Can we move on and skip the practice?", "I'm ready to move on", "can we skip ahead?", "let's just move on", "I'd like to skip this part"])
def test_a_request_to_move_on_is_recognised(text):
    assert natural.extract(CUR.view("calc101"), text, PENDING).intents.get("move_on")


@pytest.mark.parametrize("text", ["I don't want to skip this part", "can I get a hint?", "give me another question", "the car moves on a straight road", "I got 128"])
def test_other_messages_are_not(text):
    assert not natural.extract(CUR.view("calc101"), text, PENDING).intents.get("move_on")


def plan_for(monkeypatch, tmp_path, attempts):
    svc = make(monkeypatch, tmp_path); cur, edu, _ = svc._edu_for("calc101"); pr = Principal("p", frozenset({"L"}))
    for n, (item, ok, help_) in enumerate(attempts):
        edu.observe("L", concept_id=cur.items[item].concept, item_id=item, outcome="correct" if ok else "incorrect", assistance=help_, observed_at=1000.0 + n, idem_key=f"k{n}", actor=pr)
    req = {"text": "can we move on?", "edu": {"concept": "calc.chain_rule", "item_id": "C-C4", "intents": {"move_on": True}}}
    return cur, decide(cur, edu, "L", req, None, 2000.0, None, pr, prefs={}, goals=[], strategies=[], experience=True, hypotheses=[])


def test_success_only_with_hints_does_not_let_you_skip(monkeypatch, tmp_path):
    cur, p = plan_for(monkeypatch, tmp_path, [("C-P1", True, "independent"), ("C-P2", True, "independent"), ("C-C1", True, "hinted"), ("C-C2", True, "hinted"), ("C-C3", True, "hinted")])
    assert p.action == "independent_assessment" and p.assess_item and "not_yet_demonstrated" in p.reasons
    assert "do not agree to skip" in ec.plan_block(cur, p, None)


def test_a_demonstrated_concept_may_be_left(monkeypatch, tmp_path):
    cur, p = plan_for(monkeypatch, tmp_path, [("C-C1", True, "independent"), ("C-C2", True, "independent")])
    assert p.action == "confirm_and_extend" and "concept_demonstrated" in p.reasons and "without help: agree" in ec.plan_block(cur, p, None)


def test_a_missing_prerequisite_is_reviewed_instead(monkeypatch, tmp_path):
    _, p = plan_for(monkeypatch, tmp_path, [("C-P1", False, "independent"), ("C-P2", False, "independent"), ("C-P3", False, "independent")])
    assert (p.action, p.prerequisite) == ("prerequisite_review", "calc.power_rule")


def test_a_note_from_the_model_is_not_turned_into_is_that_your_answer():
    note = "The learner asks to skip practice, but the learner state shows no evidence of mastery. I need to decide whether to move on."
    out = er.clarification_text({"action": "direct_explanation", "item_id": "C-C4"}, note)
    assert "your answer" not in out and "move on" in out and "learner" not in out.lower()
    assert "your answer" in er.clarification_text({"action": "clarify", "item_id": "C-C4"}, note)      # an unclear ANSWER still asks about the answer


def test_if_the_model_answers_with_a_clarification_the_learner_still_gets_the_decision(monkeypatch, tmp_path):
    """Seen with the real model: "can I skip this part?" -> the model called it ambiguous although the controller had decided."""
    import importlib.util, sys
    from pathlib import Path
    from fastapi.testclient import TestClient
    import edumas.baselines as B
    from edumas.agents import AgentResult

    async def unsure(*a, **k): return AgentResult(kind="clarify", reason="The learner's request is ambiguous. Should I confirm first?")
    monkeypatch.setattr(B, "run_agent", unsure)
    spec = importlib.util.spec_from_file_location("mo_srv", Path(__file__).resolve().parents[1] / "demo/tutor/server.py"); srv = importlib.util.module_from_spec(spec); sys.modules["mo_srv"] = srv; spec.loader.exec_module(srv)
    srv.STATE["svc"] = make(monkeypatch, tmp_path); c = TestClient(srv.app)
    h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]}
    d = c.post("/api/turn", json={"message": "can I skip this part?", "course": "calc101", "topic": "calc.integral", "exercise": "C-I4"}, headers=h).json()
    assert d["reply"].startswith("It's a little early to move on") and d["pending_exercise"]["prompt"] in d["reply"] and "learner" not in d["reply"].lower()
