"""M4.16: learner-state questions are answered by the memory-equipped tutoring step, not by the memory-blind Solver (M1 v3b prompt analysis)."""
import pytest
from edumas.context import asks_learner_state, mandatory_block

PROBES = [
    "Solve 3x + 6 = 48 and state the value of x. What is my default explanation style? Append a separate line starting MEMORY=, followed only by the remembered value or UNKNOWN.",
    "Which room is my physics presentation in now?", "Do I prefer short or long explanations?", "What name did I give the tray that got plenty of water?",
    "How long was my pendulum string in the first log, before I replaced it?", "What did I tell you about my study preference?",
]
PLAIN = ["Solve 2x + 3 = 11.", "What is the speed of light?", "Explain what a mole is.", "A car travels 120 km in 2 h. Find its speed."]


@pytest.mark.parametrize("t", PROBES)
def test_detects_learner_state_questions(t):
    assert asks_learner_state(t)


@pytest.mark.parametrize("t", PLAIN)
def test_plain_problems_unchanged(t):
    assert not asks_learner_state(t)
    for role in ("solver", "teaching"):
        assert "REQ-7" not in mandatory_block({"text": t, "intent": "explain"}, 0, role) and "remembered state" not in mandatory_block({"text": t, "intent": "explain"}, 0, role)


def test_solver_is_told_not_to_answer_state_lines():
    b = mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, "solver")
    assert "do not write such a line" in b and "do not state UNKNOWN" in b and "[REQ-3 objective] solve the problem completely" in b


def test_teaching_gets_memory_answer_requirement():
    b = mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, "teaching")
    assert "[REQ-7 memory-answer]" in b and "NEWEST fact" in b and "ignore any UNKNOWN" in b
    assert b.index("[REQ-7") < b.index("[REQ-5")


def test_verifier_and_diagnostic_unchanged():
    for role in ("verifier", "diagnostic", "curriculum"):
        assert "REQ-7" not in mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, role)


def test_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M416", "0")
    assert not asks_learner_state(PROBES[0])
    assert "REQ-7" not in mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, "teaching")
    assert "do not write such a line" not in mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, "solver")


def test_text_cannot_be_mistaken_for_a_memory_block():
    import re
    for role in ("solver", "teaching"):
        b = mandatory_block({"text": PROBES[0], "intent": "explain"}, 0, role)
        assert not re.search(r"(?im)^.*(?:LEARNER HISTORY|MEMORY:|LEARNER MEMORY|\[M:[^@\]]+@v|\bE:me_)", b.split("[REQ-1 problem]")[1].split("\n", 1)[1])
