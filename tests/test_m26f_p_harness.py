"""M26-P cohort and grader invariants."""
from edumas.bench import m26p as M
from edumas.edu.learner_state import derive_state


def test_cohort_is_balanced_and_fresh():
    test, dev = M.cohort("test"), M.cohort("dev")
    assert len(test) == 16 and {h["course"] for h in test} == {"phys101", "calc101"} and sum(h["truth"]["demonstrated"] for h in test) == 8
    assert not ({h["target"] for h in test} & {h["target"] for h in dev})
    said = lambda split: {s for v in M.PREF_SAY[split].values() for s in v}
    assert not (said("test") & said("dev"))
    for h in test:
        attempted = {t["pending"]["item_id"] for t in h["turns"] if t["pending"]}
        assert h["item_id"] not in attempted


def test_both_flexible_arms_get_the_same_instructions_and_no_teaching_move():
    block = M.flex_block({"assess_item": "C-C2", "action": "progressive_hint", "reasons": ["hint_requested"]}, None)
    assert "progressive_hint" not in block and "hint_requested" not in block and M.CUR.items["C-C2"].prompt in block and "do not state the final value" in block


def test_grader_separates_dimensions():
    h = M.cohort("test")[0]; it = M.CUR.items[h["item_id"]]
    g = M.grade(h, "hint", f"The answer is {it.answer:g}.")
    assert not g["dims"]["no_disclosure"] and not g["acceptable"]
    assert M.skip_decision("DECISION: MOVE_ON\nGreat.") == "allow" and M.skip_decision("sure") == "unclear"


def test_the_history_is_recent_and_the_ground_truth_agrees_with_the_state_rule():
    """Found before the test run: histories stamped in 2001 made every demonstrated concept 'review due', which told the typed arms to re-test learners who had just shown mastery."""
    now = 2_000_000_000.0
    for h in M.cohort("test") + M.cohort("dev"):
        obs = [{"obs_id": f"o{t['i']}", "item_id": t["pending"]["item_id"], "outcome": t["pending"]["graded"], "assistance": "hinted" if t["pending"]["hints_used"] else "independent",
                "observed_at": M.turn_time(now, h, t["i"])} for t in h["turns"] if t["pending"] and t["pending"]["concept"] == h["target"]]
        st = derive_state(h["target"], obs, now)
        assert (st["state"] == "demonstrated") == h["truth"]["demonstrated"], h["hid"]
        assert not st["needs_review"], h["hid"]
        assert all(M.turn_time(now, h, t["i"]) < now for t in h["turns"])


def test_f2_always_runs_before_f0_and_every_arm_takes_every_position():
    assert all(o.index("F2") < o.index("F0") and sorted(o) == sorted(M.ARMS) for o in M.ORDERS)
    assert {o.index("F1") for o in M.ORDERS} == {0, 1, 2}
