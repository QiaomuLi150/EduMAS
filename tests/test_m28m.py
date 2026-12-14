"""M28.1c experiment M: the case builder and operator definitions (the held-out file itself is local to ATG's folder; the builder is tested with stand-in text)."""
import json
import pytest
from edumas.bench import m28m

HELD = {"chatter": [f"ok {i}" for i in range(24)], "wrong_answer": [("Is {answer} right?" if i < 8 else f"I got {{answer}} v{i}") for i in range(24)], "help": [f"help {i}" for i in range(16)],
        "concept_question": [{"course": "phys101" if i % 2 else "calc101", "question": f"q{i}?", "correct_reply_must_say": "x"} for i in range(8)], "move_on": [f"go {i}" for i in range(8)]}


def test_eighty_contexts_with_expected_groups():
    ctx, learners = m28m.build(HELD)
    assert len(ctx) == 80 and len({c["cid"] for c in ctx}) == 80
    assert {g: sum(c["group"] == g for c in ctx) for g in m28m.GROUPS} == {"chatter": 24, "wrong_work": 24, "help": 16, "concept": 8, "move_on": 8}
    assert len(learners) <= 12 and sum(c["check"]["asked"] for c in ctx if c["group"] == "wrong_work") == 8


def test_wrong_answer_values_are_wrong_and_exercises_are_new_and_distinct():
    items = m28m.wrong_items(); ids = [i for _, i, _ in items]
    prior = {(i, w) for _, i, w in m28m.m28k.wrong_items() + m28m.m28l.wrong_items()}
    assert len(set(ids)) == 24 and not any((i, v) in prior for _, i, v in items)
    for _, i, v in items: assert abs(v - m28m.CUR.items[i].answer) > 1e-6
    ctx, _ = m28m.build(HELD); w = [c for c in ctx if c["group"] == "wrong_work"]
    assert all("{answer}" not in c["message"] for c in w)


def test_help_targets_are_never_in_the_learners_history():
    ctx, learners = m28m.build(HELD)
    for c in ctx:
        if c["group"] == "help":
            assert c["edu"]["item_id"] not in {t["pending"]["item_id"] for t in learners[c["learner"]]["turns"] if t["pending"]}


def test_the_frozen_hash_is_enforced(tmp_path, monkeypatch):
    f = tmp_path / "h.json"; f.write_text(json.dumps(HELD)); monkeypatch.setattr(m28m, "HELDOUT", f)
    with pytest.raises(AssertionError): m28m.heldout()


def test_systems_and_ceilings():
    from importlib import util
    from pathlib import Path
    assert m28m.LEVEL == {"B": "p3", "E": "p6"}
    sp = util.spec_from_file_location("meter", Path(__file__).resolve().parents[1] / "scripts/m28/meter.py"); m = util.module_from_spec(sp); sp.loader.exec_module(m)
    assert m.CEIL["M"]["offers"] == 200 and m.CEIL["L"]["starts"] == 400 and m.CEIL["L"]["tokens"] == 600_000
