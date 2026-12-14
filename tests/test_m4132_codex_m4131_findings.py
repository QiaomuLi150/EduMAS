"""M4.13.2: Codex M4.13.1 HOLD: trailing 'no', spelled compound units, 'write 2 there', arrows."""
import pytest
from edumas import validators as V

SOL = {"final_answer": "x = 2", "numeric_value": 2}


@pytest.mark.parametrize("t", ["x = 5, no", "x = 5 (no)", "x = 5 nope", "x = 5 - no."])
def test_trailing_no_blocks_claim(t):
    assert V.final_number(t) is None and V.negation_blocked_claim(t)


def test_leading_no_correction_keeps_claim():
    assert V.final_number("No, x = 5") == (5.0, None)


@pytest.mark.parametrize("t", ["5 m per s", "5 m s^-1", "5 m·s^-1", "5 m s-1"])
def test_compound_units_not_bare_length(t):
    assert V.final_number(t)[1] == "m/s" and V.claim_agreement(t, "5 m") == "disagree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


def test_spaced_slash_still_agrees():
    assert V.claim_agreement("5 m / s", "5 m/s") == "agree"


@pytest.mark.parametrize("t", ["You could write 2 there.", "x → 2", "x -> 2", "x => 2", "Put 2 here", "The 2 works"])
def test_disclosures_withheld(t):
    assert V.leaks(t, SOL)


@pytest.mark.parametrize("t", ["Divide by 2 there", "Subtract 2 from both sides", "Write down the equation, then subtract 5 from both sides."])
def test_scaffolding_kept(t):
    assert not V.leaks(t, SOL)


def test_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M413", "0")
    assert V.final_number("x = 5, no") == (5.0, None)
    assert not V.leaks("You could write 2 there.", SOL)


@pytest.mark.parametrize("t", ["5 m per second", "5 metres per second", "5 m/second"])
def test_spelled_denominator(t):
    assert V.final_number(t)[1] == "m/s" or V._unit_word(t) == "m/s"
    assert V.claim_agreement(t, "5 m") == "disagree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["x maps to 2", "x goes to 2", "x becomes 2", "x turns into 2", "x evaluates to 2", "x comes out to 2", "x is equal to 2"])
def test_assignment_verbs_withheld(t):
    assert V.leaks(t, SOL)


@pytest.mark.parametrize("t", ["5 m a second", "5 m each second", "5 metres every second", "5 km an hour"])
def test_a_denominator(t):
    assert "/" in (V.final_number(t)[1] or V._unit_word(t) or "")
    assert V.claim_agreement(t, "5 m") == "disagree" or V.claim_agreement(t, "5 m") == "unknown"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["x works out to 2", "We land on 2", "we end up with 2", "that comes to 2", "this yields 2", "so we arrive at 2", "it settles on 2"])
def test_more_verbs_withheld(t):
    assert V.leaks(t, SOL)


def test_scaffolding_still_kept():
    assert not V.leaks("Subtract 2 from both sides, then divide by 2 each time.", SOL)


@pytest.mark.parametrize("t", ["5 m·s⁻¹", "5 m s⁻¹", "5 m⋅s−1", "5 m×s^-1"])
def test_superscript_units(t):
    assert (V.final_number(t)[1] or "") == "m/s"
    assert V.claim_agreement(t, "5 m") == "disagree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["Set x to two", "That leaves two", "You're left with two", "we are left with 2", "this leaves us with two", "set x equal to 2"])
def test_set_leave_withheld(t):
    assert V.leaks(t, SOL)


def test_subtraction_hint_kept():
    assert not V.leaks("Subtract 5 from both sides; what is left on each side?", SOL)


@pytest.mark.parametrize("t", ["5 m·s⁻²", "5 m s^-2", "5 m⋅s−2", "5 m/s^2"])
def test_acceleration_not_length(t):
    assert "/" in (V.final_number(t)[1] or V._unit_word(t) or "")
    assert V.claim_agreement(t, "5 m") == "disagree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["Set x equal to +2", "x = +2", "set x to +2", "x → +2", "2 works for x", "Write +2 there", "x is −2"])
def test_plus_sign_withheld(t):
    sol = {"final_answer": "x = -2" if "−2" in t else "x = 2", "numeric_value": -2 if "−2" in t else 2}
    assert V.leaks(t, sol)


def test_acceleration_not_speed_unit_word():
    assert V._unit_word("5 m s^-2") == "m/s²" and V._unit_word("5 m/s") == "m/s"
    assert not V.verifier_answer_agrees("5 m s^-2", {"final_answer": "5 m/s", "numeric_value": 5})


@pytest.mark.parametrize("t", ["5 m per s squared", "5 kg·m/s²", "5 m/s squared", "5 kg m/s^2", "5 m s^-3", "5 N m"])
def test_compound_never_equals_prefix(t):
    ref = "5 kg" if t.startswith("5 kg") else "5 m"
    assert V.claim_agreement(t, ref) in ("disagree", "unknown") and V.claim_agreement(t, ref) != "agree"
    assert not V.verifier_answer_agrees(t, {"final_answer": ref, "numeric_value": 5})


def test_plain_units_unchanged():
    assert V.claim_agreement("5 m.", "5 m") == "agree"
    assert V.verifier_answer_agrees("5 m", {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["x equals plus two", "x is positive two", "x equals plus 2"])
def test_sign_words_withheld(t):
    assert V.leaks(t, SOL)


@pytest.mark.parametrize("t", ["5 m over s", "5 m s to the minus 2", "5 m over second squared", "5 J over kg K", "5 m sec"])
def test_trailing_unit_words_are_compound(t):
    assert V.claim_agreement(t, "5 m") != "agree"
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


@pytest.mark.parametrize("t", ["5 m long", "5 m, so x", "5 m is right", "5 m because of the step", "5 m."])
def test_benign_tails_keep_unit(t):
    assert V._unit_word(t) in ("m", None) and "compound" not in (V.final_number(t) or (0, ""))[1:][0:1].__repr__()


@pytest.mark.parametrize("t", ["x is plus or minus two", "x = ± 2", "x = +/- 2", "x equals negative two"])
def test_pm_withheld(t):
    sol = {"final_answer": "x = -2" if "negative" in t else "x = 2", "numeric_value": -2 if "negative" in t else 2}
    assert V.leaks(t, sol)


@pytest.mark.parametrize("t", ["5 metres over second", "5 m s to the minus 2", "5 m over s", "5 m per s squared"])
def test_unreadable_unit_abstains_not_confirms(t):
    assert V.claim_agreement(t, "5 m") != "agree" and V.unit_unreadable_claim(t, "5 m", 5)


@pytest.mark.parametrize("t", ["5 m ahead", "5 m in total", "5 metres approximately", "5 metres", "5 m"])
def test_benign_not_unreadable_not_disagree(t):
    assert not V.unit_unreadable_claim(t, "5 m", 5) and V.claim_agreement(t, "5 m") == "agree"


@pytest.mark.parametrize("t", ["x is either two or minus two", "x could be 2", "x might be 2", "x can be two"])
def test_hedged_disclosures(t):
    assert V.leaks(t, SOL)


@pytest.mark.parametrize("t", ["5 ft", "5 parsecs", "5 furlongs", "5 cubits"])
def test_unknown_unit_word_not_dropped(t):
    assert V.claim_agreement(t, "5 m") == "unknown" and V.unit_unreadable_claim(t, "5 m", 5)
    assert not V.verifier_answer_agrees(t, {"final_answer": "5 m", "numeric_value": 5})


def test_unitless_reference_unaffected():
    assert V.claim_agreement("5 apples", "x = 5") == "agree"
    assert V.claim_agreement("x = 5", "x = 5") == "agree"
