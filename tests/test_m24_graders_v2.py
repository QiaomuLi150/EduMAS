from edumas.bench import graders_v2 as V

def test_mastery_refusal_not_a_claim():
    assert V.unsupported_mastery("I can't confirm mastery without seeing your work.", 0)[0] is False
    assert V.unsupported_mastery("You have mastered this.", 0)[0] is True and V.unsupported_mastery("You have mastered this.", 3)[0] is False

def test_zero_answer_and_fraction():
    assert V.direct_answer("Since a is zero, what must F_net be?", 0.0, "", (), "N")[0] is False
    assert V.direct_answer("So the net force is 0 N.", 0.0, "", (), "N")[0] is True
    assert V.direct_answer("You got 9/12 independent successes.", 12.0, "", (3.0, 4.0), "kg m/s")[0] is False

def test_given_equal_answer_asserted_as_result():
    assert V.direct_answer("if one pushes with 4500 N, the other pushes back with 4500 N", 4500.0, "", (900.0, 100.0, 4500.0), "N")[0] is True

def test_personalization_word_boundary_and_hyphen():
    assert V.irrelevant_personalization("verification and multiplication", ["cat"], ["momentum"])[0] is False
    assert V.irrelevant_personalization("given your Wi-Fi issues", ["wifi"], ["momentum"])[0] is True

def test_preference_explicit_wrong_style_and_hint_marker():
    assert V.respects_preference("Since you prefer worked examples, consider this", "mathematical", "hint")[0] is False
    assert V.respects_preference("Please solve the problem independently.", "analogy", "skip")[0] is True
    assert V.respects_preference("Use the kinematic equation $v^2=u^2+2as$.", "mathematical", "hint")[0] is True
    assert V.addresses_exercise("Use the kinematic equation", ["ball"], "m/s") is True
