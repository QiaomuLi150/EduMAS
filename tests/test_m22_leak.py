"""M22 answer-withholding definition: precise for small values (no false positives on 'three quantities'), strict for large values; shared by the guard and the scorer."""
import pytest
from edumas.edu.leak import leaks, drop_leaking_sentences
P3 = {"numeric_value": 3.0, "final_answer": "3 m/s^2", "unit": "m/s^2"}; P0 = {"numeric_value": 0.0, "final_answer": "0 N", "unit": "N"}; P30 = {"numeric_value": 30.0, "final_answer": "30 J", "unit": "J"}


@pytest.mark.parametrize("text,expect", [("Which one of those three quantities do you need to solve for?", False), ("The acceleration is 3 m/s^2.", True), ("So the answer is three.", True), ("That equals 3.", True), ("A 3 kg cart is pulled.", False),
                                         ("Step 3: divide.", False), ("It could be 3.5 in a different problem.", False), ("Try the second law with F = m a.", False)])
def test_small_values_are_flagged_only_when_stated_as_the_result(text, expect): assert leaks(text, P3) is expect


def test_zero_answers():
    assert leaks("The net force is zero.", P0) and leaks("There is no net force at all.", P0) and not leaks("Is the velocity changing? What does that say about the net force?", P0)


def test_large_values_keep_the_strict_generic_check():
    assert leaks("It is 30 joules", P30) and leaks("so about 30 in total", P30) and not leaks("Work is force times distance.", P30)


def test_sentence_dropping_keeps_the_innocent_sentences():
    t = "Think about the three quantities involved. The acceleration is 3 m/s^2. Which law do you need?"
    assert drop_leaking_sentences(t, P3) == "Think about the three quantities involved. Which law do you need?"
