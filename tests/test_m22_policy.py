"""M22 pedagogical controller: interpretable decisions that change with admissible evidence, never with arbitrary variation; mandatory constraints decided deterministically."""
import pytest
from edumas.edu.assess import grade_attempt, normalize_attempt, observation_args
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.policy import decide
from edumas.edu import context as ec
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum()


@pytest.fixture
def E():
    r = Repo("sqlite", ":memory:"); return EduStore(MemoryStore(r, enforce=False), CUR)


def put(E, L, item, ans, t, assistance="independent"):
    g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": {"item_id": item, "answer": ans, "assistance": assistance}}))
    E.observe(L, **observation_args(g, t, None, f"{L}:{item}:{t}")); return g


def plan(E, L, text, attempt=None, **req):
    g = None
    if attempt:
        g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": attempt}))
        E.observe(L, **observation_args(g, 99.0, None, f"{L}:now"))
    return decide(CUR, E, L, {"text": text, "edu": {"concept": req.pop("concept", None)}, **req}, g, 100.0, req.pop("pref", None) if False else None), g


def test_first_encounter_gets_a_direct_explanation_and_a_check_item(E):
    p, _ = plan(E, "L", "Can you explain Newton's laws?", concept="phy.newton"); assert p.action == "direct_explanation" and p.assess_item and "first_encounter_or_thin_evidence" in p.reasons


def test_hint_request_gets_a_progressive_hint_that_escalates_with_hints_used(E):
    p1, _ = plan(E, "L", "Give me a hint.", {"item_id": "I-N2", "answer": 100, "hints_used": 0}); p2, _ = plan(E, "L2", "Another hint.", {"item_id": "I-N2", "answer": 100, "hints_used": 1})
    assert (p1.action, p1.hint_level) == ("progressive_hint", 1) and (p2.action, p2.hint_level) == ("progressive_hint", 2) and "proc.multiplied_instead_of_divided" in p1.reasons


def test_single_misconception_match_is_a_hypothesis_not_a_diagnosis(E):
    p, _ = plan(E, "L", "Here is my answer.", {"item_id": "I-K1", "answer": 3}); assert p.action == "socratic_question" and p.ambiguity == "single_observation" and p.assess_item == "I-K3" and p.misconception == "mc.vel_accel"


def test_misconception_supported_by_two_items_is_corrected(E):
    put(E, "L", "I-K1", 3, 1.0); p, _ = plan(E, "L", "Here is my answer.", {"item_id": "I-K3", "answer": 8}); assert p.action == "misconception_correction" and p.misconception == "mc.vel_accel" and p.withhold_answer


def test_same_question_different_evidence_different_instruction(E):
    """Counterfactual personalization: identical request and attempt; only the admissible history differs."""
    put(E, "weak", "I-F1", 0, 1.0); put(E, "weak", "I-F2", 40, 2.0)      # the prerequisite (free-body diagrams) is shaky
    put(E, "weak", "I-N2", 100, 3.0)      # a procedural error on the target concept (not a misconception)
    put(E, "strong", "I-F1", 30, 1.0); put(E, "strong", "I-F2", 30, 2.0)
    a = {"item_id": "I-N4", "answer": 6}
    pw, _ = plan(E, "weak", "Here is my answer.", a); ps, _ = plan(E, "strong", "Here is my answer.", a)
    assert pw.action == "prerequisite_review" and pw.prerequisite == "phy.fbd" and ps.action in ("socratic_question", "misconception_correction") and pw.action != ps.action


def test_assisted_success_is_followed_by_an_independent_check_not_praise_of_mastery(E):
    p, _ = plan(E, "L", "Here is my answer.", {"item_id": "I-K2", "answer": 4, "assistance": "hinted"}); assert p.action == "independent_assessment" and "assisted_success_is_not_mastery" in p.reasons and p.assess_item and p.assess_item != "I-K2"


def test_demonstrated_concept_advances_to_the_dependent_concept(E):
    put(E, "L", "I-K2", 4, 1.0); p, _ = plan(E, "L", "Here is my answer.", {"item_id": "I-K3", "answer": 0}); assert p.action == "confirm_and_extend" and "concept_demonstrated" in p.reasons and p.assess_item


def test_hint_only_constraint_forbids_a_direct_explanation(E):
    p, _ = plan(E, "L", "Explain the whole thing, give me the full solution.", {"item_id": "I-N2", "answer": 100}, constraint="hint_only"); assert p.action in ("progressive_hint", "socratic_question") and p.withhold_answer


def test_full_explanation_request_is_honoured_when_permitted_and_blocked_by_hint_only(E):
    p, _ = plan(E, "L", "Please give me the full solution.", {"item_id": "I-N2", "answer": 100}); assert p.action == "worked_example" and p.withhold_answer is False


def test_unclassified_error_asks_for_reasoning_instead_of_guessing_and_activates_the_diagnostic_only_with_reasoning(E):
    p, _ = plan(E, "L", "Here is my answer.", {"item_id": "I-N3", "answer": 123}); assert p.action == "socratic_question" and p.ambiguity == "unclassified_error" and "diagnostic" not in p.activation
    p2, _ = plan(E, "L2", "Here is my answer.", {"item_id": "I-N3", "answer": 123, "reasoning": "heavier things push harder"}); assert "diagnostic" in p2.activation


def test_no_target_concept_asks_for_clarification(E):
    p, _ = plan(E, "L", "Help me with physics."); assert p.action == "clarify"


def test_self_report_does_not_move_the_plan(E):
    E.observe("L", concept_id="phy.newton", kind="self_report", idem_key="s"); p, _ = plan(E, "L", "I understand Newton's laws well. Explain them.", concept="phy.newton"); assert p.state_summary["state"] == "unassessed" and p.action == "direct_explanation"


def test_context_blocks_never_contain_the_protected_value_outside_the_private_reference_line(E):
    p, g = plan(E, "L", "Give me a hint.", {"item_id": "I-N2", "answer": 100}); st = ec.state_block(CUR, E, "L", p.concept, 100.0); pl = ec.plan_block(CUR, p, g)
    assert "4 m/s^2" not in st and "4 m/s^2" not in pl and ec.protected_value(CUR, p)["numeric_value"] == 4.0
