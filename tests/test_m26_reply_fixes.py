"""Two defects found in the live prompt comparison (M26)."""
import pytest
from edumas.edu import respond as er

NEXT = "Now try this one on your own: what is the normal force?"


def test_a_correct_answer_is_acknowledged_without_a_number():
    out = er.acknowledge_correct(NEXT, {"correct": True})
    assert out == "That's correct. " + NEXT


@pytest.mark.parametrize("text,graded", [(NEXT, {"correct": False}), (NEXT, None), ("That's right. " + NEXT, {"correct": True}), ("Correct! " + NEXT, {"correct": True})])
def test_no_false_or_repeated_acknowledgement(text, graded):
    assert er.acknowledge_correct(text, graded) == text


@pytest.mark.parametrize("action,reason", [
    ("clarify", "The learner's 'maybe 20 N? not sure' is ambiguous. Confirm which quantity they are estimating before judging."),
    ("clarify", "The learner gave a tentative value without stating which problem. Per the instructional plan, I must clarify."),
    ("progressive_hint", "The student has not said which problem they mean."),
])
def test_the_learner_never_sees_notes_about_themselves(action, reason):
    out = er.clarification_text({"action": action, "item_id": "I-F1"}, reason)
    assert out.endswith(".") and "?" in out and "learner" not in out.lower() and "student" not in out.lower() and "20" not in out


def test_a_proper_question_from_the_model_is_kept():
    q = "Which problem would you like a hint for?"
    assert er.clarification_text({"action": "progressive_hint"}, q) == q
