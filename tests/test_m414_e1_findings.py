"""M4.14: findings of the live E1 on m41310: parenthetical remarks in the final answer; hint-only solver conflict note."""
import pytest
from edumas import validators as V
from edumas.context import mandatory_block

FA = "x = 5 (correct; substitution gives 28 = 28)"
STUDENT = "8x − 12 = 28. Then 8x = 40, so x = 4. Final answer: x = 4."


def test_remark_number_not_taken_as_claim():
    assert V.final_number(FA) == (5.0, None)
    assert V.claim_agreement(STUDENT, FA, 5) == "disagree"
    assert V.verifier_answer_agrees(FA, {"final_answer": FA, "numeric_value": 5})
    assert V.verifier_answer_agrees("x = 5", {"final_answer": FA, "numeric_value": 5})


@pytest.mark.parametrize("t,exp", [("5 (m/s)", 5.0), ("5 (2)", 5.0)])
def test_short_parentheses_kept(t, exp):
    r = V.final_number(t)
    assert (r[0] if r else None) == exp


def test_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M414", "0")
    assert V.final_number(FA)[0] == 28.0


def test_hint_only_solver_gets_private_reference_note():
    req = {"text": "Three shelves... Do not give the final number.", "constraint": "hint_only"}
    b = mandatory_block(req, 0, "solver")
    assert "private reference step" in b and "[REQ-3 objective] solve the problem completely" in b
    assert "private reference" not in mandatory_block({"text": "x"}, 0, "solver")


def test_hint_only_note_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M414", "0")
    assert "private reference" not in mandatory_block({"text": "x", "constraint": "hint_only"}, 0, "solver")


VE = "x = 5 (student's x = 4 is wrong; 8x = 40 gives x = 5, and 4(2*5-3)=4*7=28 verifies)"


def test_archived_e108_verifier_string_nested_remark():
    sol = {"final_answer": FA, "numeric_value": 5}
    assert V.final_number(VE) == (5.0, None) and V.verifier_answer_agrees(VE, sol)


@pytest.mark.parametrize("t", ["x = 5 [28 = 28]", "x = 5 {28 = 28}", "x = 5 (check: 4*7 = 28)", "x = 5 (2)"])
def test_other_remark_shapes(t):
    assert V.final_number(t) == (5.0, None)


@pytest.mark.parametrize("t", ["x = 5 (not right)", "x = 5 (no)", "x = 5 (isn't right)", "x = 5 [not correct]"])
def test_negation_inside_brackets_still_blocks(t):
    assert V.final_number(t) is None and V.negation_blocked_claim(t)


def test_bracketed_units():
    assert V.final_number("5 (m/s)")[1] == "m/s" and V.claim_agreement("5 (m/s)", "5 m") == "disagree"
    assert not V.verifier_answer_agrees("5 (m/s)", {"final_answer": "5 m", "numeric_value": 5})
    assert V.verifier_answer_agrees("5 m (about 16 ft)", {"final_answer": "5 m", "numeric_value": 5})
    assert V.claim_agreement("5 m (about 16 ft)", "5 m") == "agree"


@pytest.mark.parametrize("t", ["x = 5 {no}", "x = 5 [no]", "x = 5 [not right]", "x = 5 {not right}"])
def test_negation_in_any_bracket(t):
    assert V.final_number(t) is None and V.negation_blocked_claim(t)


@pytest.mark.parametrize("t", ["5 [m/s]", "5 {m/s}", "5 (m/s)"])
def test_unit_in_any_bracket(t):
    assert V.final_number(t)[1] == "m/s" and V.claim_agreement(t, "5 m") == "disagree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["x = 5 -- since 4*7 = 28", "x = 5; 28 = 28", "x = 5, since 4*7 = 28", "x = 5 -- 4*7 = 28", "x = 5 as 28 = 28", "x = 5 because 4*7 = 28"])
def test_tail_justifications_cut(t):
    assert V.final_number(t) == (5.0, None)


@pytest.mark.parametrize("t,exp", [("x = 4; x = 5", 5.0), ("first I got 4; final answer x = 5", 5.0), ("x = 5; x = 4", 4.0)])
def test_corrected_final_claim_kept(t, exp):
    assert V.final_number(t)[0] == exp


@pytest.mark.parametrize("t,exp", [("x = 5, which is wrong; x = 4", 4.0), ("x = 5, since 4*7 = 28", 5.0), ("x = 5 which gives 28 = 28", 5.0), ("x = 5, because x is 5 here", 5.0)])
def test_which_tail_keeps_restated_claim(t, exp):
    assert V.final_number(t)[0] == exp


def test_self_correction_is_not_confirmed():
    assert V.claim_agreement("x = 5, which is wrong; x = 4", "x = 5") == "disagree"
