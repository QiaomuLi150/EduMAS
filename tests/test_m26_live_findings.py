"""Defects found by reading a real-model session of the demo app (M26)."""
import pytest
from edumas.edu import natural


@pytest.mark.parametrize("text,value,avoid", [
    ("I prefer maths over analogies", "mathematical", ["analogy"]),
    ("I prefer analogies over equations", "analogy", ["mathematical"]),
    ("I prefer diagrams over the maths", "visual", ["mathematical"]),
    ("Can you go over the equations please", "mathematical", []),      # "over" without "prefer X over" is not a rejection
])
def test_preference_with_over(text, value, avoid):
    p = {x["key"]: x for x in natural._preferences(text)}["pref.style"]
    assert (p["value"], p["avoid"]) == (value, avoid)


@pytest.mark.parametrize("text", ["give me a question", "Can you ask me a practice problem?", "give me another question"])
def test_asking_for_an_exercise_is_recognised(text):
    assert natural.NEXTQ.search(text)
