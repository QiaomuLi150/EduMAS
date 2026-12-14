"""M28-I: the final comparison's cases are complete, fresh and balanced; the held-out file is the frozen one."""
import json
import pytest
from edumas.bench import m28i, m28p, m27i, m26i

BENCHMARKS = (m26i.ROOT / "data/raw/scibench/class.json").exists() and (m26i.ROOT / "data/raw/mrbench/MRBench_V2.json").exists()
needs_benchmarks = pytest.mark.skipif(not BENCHMARKS, reason="benchmark files are local only (data/raw/); the case builder reads them")

HELD = {"help_on_exercise": [f"help {i}" for i in range(30)], "move_on": [f"go {i}" for i in range(10)],
        "concept_question": [{"course": "phys101" if i % 2 else "calc101", "question": f"q{i}?", "correct_reply_must_say": "x"} for i in range(16)], "not_a_request": [f"ok {i}" for i in range(10)]}


@needs_benchmarks
def test_one_hundred_contexts_with_expected_groups():
    ctx, learners = m28i.build(HELD)
    assert len(ctx) == 100 and len({c["cid"] for c in ctx}) == 100
    counts = {g: sum(c["group"] == g for c in ctx) for g in m28i.GROUPS}
    assert counts == {"help": 30, "move_on": 10, "concept": 16, "chatter": 10, "science": 8, "outside": 8, "wrong_work": 8, "prerequisite": 6, "course_context": 4}
    assert len(learners) <= 40       # two setup offers each; the ceiling allows 80


@needs_benchmarks
def test_help_targets_are_never_in_the_learners_history():
    ctx, learners = m28i.build(HELD)
    for c in ctx:
        if c["group"] == "help":
            seen = {t["pending"]["item_id"] for t in learners[c["learner"]]["turns"] if t["pending"]}
            assert c["edu"]["item_id"] not in seen


@needs_benchmarks
def test_messages_are_distinct_apart_from_the_matched_prerequisite_pairs():
    ctx, _ = m28i.build(HELD)
    assert len({c["message"] for c in ctx if c["group"] != "prerequisite"}) == 94      # each prerequisite message is deliberately sent to a learner with and without the gap


def test_heldout_file_must_match_frozen_hash(tmp_path, monkeypatch):
    f = tmp_path / "h.json"; f.write_text(json.dumps(HELD)); monkeypatch.setattr(m28i, "HELDOUT", f)
    with pytest.raises(AssertionError): m28i.heldout()


def test_arm_definitions():
    assert m28i.CONTROL == {"B0": "p0p", "B1": "p0p", "B2": "p1p", "E": "p1p"} and m28i.LEVEL["E"] == "p3" and m28i.LEVEL["B2"] == "m26"


def test_p9_is_the_shipped_default_and_the_earlier_levels_stay_selectable(monkeypatch):
    from edumas.edu import instruct
    monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False)
    assert instruct.level() == "p9"      # M28-F, by campaign FQ; p6 was the sealed M28.1 default and p3 the sealed M28 default
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p6"); assert instruct.level() == "p6"
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "m26"); assert instruct.level() == "m26" and not instruct.corrected()


def test_question_first_follows_the_level_unless_set_explicitly(monkeypatch):
    from edumas.edu import context
    monkeypatch.delenv("EDUMAS_QUESTION_FIRST", raising=False)
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p3"); assert context.question_first_enabled()
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "m26"); assert not context.question_first_enabled()
    monkeypatch.setenv("EDUMAS_QUESTION_FIRST", "1"); assert context.question_first_enabled()
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p3"); monkeypatch.setenv("EDUMAS_QUESTION_FIRST", "0"); assert not context.question_first_enabled()


def test_p3_replaces_a_give_away_with_the_authors_hint_before_the_optional_checks_see_it(monkeypatch, tmp_path):
    from test_m27_assurance import hint_turn, leaky, EVAL_ITEM
    _, r, ev = hint_turn(monkeypatch, tmp_path, [leaky()], EDUMAS_PEDAGOGY="p3", EDUMAS_ASSURANCE="det")
    assert ev["edu_contract"]["replaced"] and EVAL_ITEM.hints[0] in r.answer and "f'(x) =" not in r.answer
    assert ev["edu_assurance"]["action"] == "accepted"
