"""M4.15: memory defects found by the live M1 run (M3/M4.3 stored a one-turn instruction as a durable preference; durable hint preference missed; historical queries not detected)."""
import pytest
from edumas.memory import extract
from edumas.memory.arms import HISTORICAL
from edumas.memory.scope import classify


@pytest.mark.parametrize("t", ["For this turn only, give me the full solution to 9 minus 2.", "Only for this step, just give me the answer.", "In this message, give me the full solution.",
                               "Just this once, give me the answer.", "This turn only: show me the final answer."])
def test_one_turn_instruction_is_not_persisted(t):
    assert extract.explicit_preferences_ex(t) == [] and classify(t) == "temporary"


@pytest.mark.parametrize("t", ["From now on just give me the answer.", "I want you to give me the final answer."])
def test_standing_instruction_still_persisted(t):
    assert ("pref.answer_policy", "reveal", "explicit") in extract.explicit_preferences_ex(t)


@pytest.mark.parametrize("t", ["I prefer hints before full solutions. Please acknowledge my default study preference.", "I like hints first.", "I want hints before the answer."])
def test_durable_hint_preference_stored(t):
    assert ("pref.answer_policy", "withhold", "explicit") in extract.explicit_preferences_ex(t)


@pytest.mark.parametrize("t", ["How long was my pendulum string in the first log, before I replaced it? State the number and unit.", "What was my room originally?",
                               "What was the earlier measurement?", "How long was it prior to the change?", "What was my string length before?"])
def test_historical_queries_detected(t):
    assert HISTORICAL.search(t)


@pytest.mark.parametrize("t", ["Which room is my physics presentation in now?", "What is the pendulum length now?", "I prefer worked examples as I said earlier.", "Solve 2x + 3 = 11."])
def test_current_queries_not_historical(t):
    assert not HISTORICAL.search(t)


def test_rollback(monkeypatch):
    import importlib, edumas.memory.scope as sc, edumas.memory.extract as ex
    monkeypatch.setenv("EDUMAS_M415", "0")
    importlib.reload(sc); importlib.reload(ex)
    try:
        assert ex.explicit_preferences_ex("For this turn only, give me the full solution to 9 minus 2.") == [("pref.answer_policy", "reveal", "explicit")]
    finally:
        monkeypatch.delenv("EDUMAS_M415"); importlib.reload(sc); importlib.reload(ex)


@pytest.mark.parametrize("t", ["For this item alone, give me the final answer.", "For this exercise alone, just give me the answer."])
def test_item_alone_is_temporary(t):
    assert extract.explicit_preferences_ex(t) == []


@pytest.mark.parametrize("t", ["My usual preference is to start with a hint.", "My default way is to begin with a hint."])
def test_usual_hint_preference_stored(t):
    assert ("pref.answer_policy", "withhold", "explicit") in extract.explicit_preferences_ex(t)


@pytest.mark.parametrize("t", ["What is the measurement now, compared with the earlier measurement?", "What is the current measurement? Ignore the earlier measurement."])
def test_current_query_with_soft_marker_not_historical(t):
    assert not HISTORICAL.search(t)


def test_strong_marker_wins_even_with_now():
    assert HISTORICAL.search("What is it now, and what was it originally?")


def test_hint_rollback_in_subprocess():
    import subprocess, sys, os
    code = "import sys; sys.path.insert(0,'src'); from edumas.memory import extract; print(extract.explicit_preferences_ex('I prefer hints before full solutions.'))"
    off = subprocess.run([sys.executable, "-c", code], env={**os.environ, "EDUMAS_M415": "0"}, capture_output=True, text=True).stdout.strip()
    on = subprocess.run([sys.executable, "-c", code], env={**os.environ, "EDUMAS_M415": "1"}, capture_output=True, text=True).stdout.strip()
    assert off == "[]" and "withhold" in on
