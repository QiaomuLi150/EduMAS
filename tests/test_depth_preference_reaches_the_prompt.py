"""A stored preference must REACH THE PROMPT, at every pedagogy level. History: while building `p8` (M28.2, an experimental level whose code is not in this tree) the line that sets `plan.depth` (the learner's own "keep it short" / "more detail") was moved into a p8-only branch, so at `p6`, the shipped default, and at every level below `p8` a stored depth preference was silently ignored. 2,271 tests stayed green because none of them followed a preference from the profile through the controller to the prompt. Found by diffing product code against the sealed candidate. These tests pin the whole chain: extraction and storage are tested elsewhere; this tests the boundary between planning and prompt construction."""
import pytest
from edumas.auth import Principal
from edumas.edu import context as ec
from edumas.edu.policy import decide
from test_m12_memory_budget_receipt import make

LEVELS = ["m26", "p1", "p2", "p3", "p4", "p5", "p6", "p9"]      # every level this tree has
REQ = {"text": "Why does the power rule work?", "edu": {"concept": "calc.power_rule", "intents": {"explain": True}}}


def plan_with(monkeypatch, tmp_path, level, prefs):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", level)
    svc = make(monkeypatch, tmp_path); cur, edu, _ = svc._edu_for("calc101"); pr = Principal("p", frozenset({"L"}))
    return cur, decide(cur, edu, "L", REQ, None, 2000.0, None, pr, prefs=prefs, goals=[], strategies=[], experience=True, hypotheses=[])


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("depth,words", [("brief", 70), ("detailed", 180)])
def test_a_depth_preference_reaches_the_plan_and_the_prompt_at_every_level(monkeypatch, tmp_path, level, depth, words):
    cur, p = plan_with(monkeypatch, tmp_path, level, {"pref.depth": {"value": depth, "avoid": []}})
    assert p.depth == depth
    block = ec.plan_block(cur, p, None)
    assert "DEPTH (the learner's own stated preference)" in block and f"at most {words} words" in block


@pytest.mark.parametrize("level", LEVELS)
def test_no_depth_preference_means_the_default_length(monkeypatch, tmp_path, level):
    cur, p = plan_with(monkeypatch, tmp_path, level, {})
    assert p.depth is None
    block = ec.plan_block(cur, p, None)
    assert "DEPTH" not in block and "at most 120 words" in block
