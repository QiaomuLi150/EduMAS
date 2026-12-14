"""M26 live check: the two rule errors behind the new false answers."""
import pytest
from edumas.edu import extract_hybrid as H, live_extract as LE

PEND = {"item_id": "EXT", "concept": "alg.linear_eq", "hints_used": 0, "solution_shown": False}


def rules(message):
    got, _ = LE._from_rules(H._curriculum_with_external_exercise(["Tutor: what is it?"]), message, PEND, [])
    return [a["answer"] for a in got]


@pytest.mark.parametrize("message,value", [("Thirty-two over forty.", 0.8), ("32/40", 0.8), ("Three plus three is six.", 6)])
def test_the_offered_number_is_recorded(message, value):
    assert rules(message) == [pytest.approx(value)]


@pytest.mark.parametrize("message", ["Eight hundred two minus one hundred twenty-three.", "Three times six is...", "Three twelve minus seventy-eight.", "So, nine minus six."])
def test_a_calculation_read_aloud_is_not_an_answer(message):
    assert rules(message) == []


@pytest.mark.parametrize("span,value,expected", [("24 divided by 4, 6 m/s^2", 6, 6), ("it's 6 because 3 plus 3", 6, 6), ("5 x 4 = 20", 20, 20), ("I got 100 m/s^2", 100, 100), ("the speed is 20 m/s", 20, 20)])
def test_ordinary_answers_are_unchanged(span, value, expected):
    assert LE.settle_value(span, value) == expected
