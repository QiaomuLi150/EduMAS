"""M26: the experimental prompt without the controller's teaching move (off by default) keeps the facts and constraints the application depends on."""
import pytest
from edumas.edu import context as ec
from edumas.edu.curriculum import Curriculum
from edumas.edu.policy import Plan

CUR = Curriculum()
ITEM, NEXT = "I-F1", "I-N2"


def test_controller_plan_on_by_default_and_switchable(monkeypatch):
    monkeypatch.delenv("EDUMAS_CONTROLLER_PLAN", raising=False); assert ec.controller_plan_enabled()
    monkeypatch.setenv("EDUMAS_CONTROLLER_PLAN", "0"); assert not ec.controller_plan_enabled()


def test_no_teaching_move_but_answer_stays_protected():
    p = Plan("progressive_hint", CUR.items[ITEM].concept, item_id=ITEM, hint_level=2, reasons=["hint_requested"], style="mathematical")
    out = ec.requirements_block(CUR, p, None)
    for gone in ("INSTRUCTIONAL PLAN", "progressive_hint", "hint level", "hint_requested", CUR.items[ITEM].hints[1]): assert gone not in out
    assert "do not state the final value" in out and "STYLE" in out


@pytest.mark.parametrize("action", ["independent_assessment", "confirm_and_extend", "direct_explanation"])
def test_the_recorded_exercise_is_still_given_to_the_learner(action):
    p = Plan(action, CUR.items[ITEM].concept, item_id=ITEM, assess_item=NEXT)
    out = ec.requirements_block(CUR, p, {"correct": True})
    assert CUR.items[NEXT].prompt in out and "graded correct" in out and "do not state or hint at the answer" in out
