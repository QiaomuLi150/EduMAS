"""M21.3 (OC1 finding): reference cues for remembered statements. 'the temperature I just mentioned' must count as a reference to earlier statements; self-contained tasks must not."""
from edumas.memory import select

REFERENCES = ["Convert the temperature I just mentioned to kelvin. Answer in K.", "Use the number I just told you.", "What is the value I just gave you?", "Using the voltage I mentioned a moment ago, what current flows?",
              "Add the length I said earlier.", "Double the figure I wrote a moment ago.", "Use what I entered just now."]
SELF_CONTAINED = ["Explain how a rainbow forms.", "What is 15% of 240? Answer with the number.", "Convert 54 km/h to m/s.", "A muffin recipe uses 3 eggs for 12 muffins. How many eggs for 36 muffins?", "Solve 6*x + 9 = 57."]


def test_just_mentioned_style_references_are_recognised_as_remote():
    for t in REFERENCES: assert select.cues(t)["remote"], t


def test_self_contained_tasks_stay_self_contained():
    for t in SELF_CONTAINED: assert select.cues(t)["self_contained"] and not select.cues(t)["remote"], t


def test_ordinary_task_gate_keeps_episodes_for_a_just_mentioned_reference_and_drops_them_otherwise():
    cands = [{"episode_id": "e1", "event_id": "m1", "text": "The thermometer in the water tank read 4 degrees Celsius when I checked.", "ts": 1.0, "norm": "thermometer water tank read 4 degrees celsius when i checked", "repeats": 1, "score": 0.5}]
    kept, info = select.select_episodes(cands, "Convert the temperature I just mentioned to kelvin. Answer in K.")
    assert [c["episode_id"] for c in kept] == ["e1"] and info["state_question"] is True
    kept2, info2 = select.select_episodes(cands, "Explain how a rainbow forms.")
    assert kept2 == [] and info2["unrelated_to_ordinary_task"] == 1


def test_flag_restores_the_sealed_cues(monkeypatch):
    monkeypatch.setenv("EDUMAS_CUE_V2", "0")
    assert not select.cues("Convert the temperature I just mentioned to kelvin. Answer in K.")["remote"]
    assert select.cues("Using the voltage I mentioned a moment ago, what current flows?")["remote"]      # the sealed pattern already matched this one
