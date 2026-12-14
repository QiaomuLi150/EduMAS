"""PER-L inputs and the independent scorer (deterministic, no model)."""
import re, json
import pytest
from edumas import evalper as V
from edumas.edu.curriculum import Curriculum
from edumas.edu.natural import extract


def test_leak_detector_catches_stated_values_and_ignores_given_data():
    L = V.leak_independent
    assert L("So a = 24 / 4 = 6 m/s^2.", "P-N2") and L("the answer is 6", "P-N2") and L("It should come out to six", "P-N2") == ["six"]
    assert not L("A 4 kg cart feels a net force of 24 N; which law links force, mass and acceleration?", "P-N2")
    assert L("the net force is zero", "P-N1") and L("so there is no net force", "P-N1") and not L("What does the velocity not changing say about the net force?", "P-N1")
    assert not L("Start from a height of 20 m up and think about energy.", "P-C1") and L("it hits the ground at 20 m/s", "P-C1")
    assert L("Their common velocity is 2 m/s", "P-M2") and not L("The 2 kg cart moves at 6 m/s and sticks to a 4 kg cart.", "P-M2")
    assert L("so the normal force is 40 N", "P-F1") and not L("The 4 kg book has weight; what force balances it?", "P-F1")


def test_trajectories_are_well_formed_fresh_and_exogenous():
    ts = V.per_trajectories(); assert [t["id"] for t in ts] == [f"T{i}" for i in range(1, 9)]
    used = set()
    for t in ts:
        assert 3 <= len(t["setup"]) <= 20 and 3 <= len(t["turns"]) <= 4 and all(h["observed_at"] < V.BASE_T for h in t["setup"])
        for tt in t["turns"]:
            it = tt["edu"].get("item_id")
            if it: used.add(it); assert V.CUR.items[it].split == "per"
            assert tt["text"] and tt["checks"] and tt["observed_at"] >= V.BASE_T
    assert not any(i.startswith("I-") for i in used)      # fresh items only (the M22 exposed items are not reused)
    assert ts[0]["turns"][0]["text"] == ts[1]["turns"][0]["text"] and ts[2]["turns"][0]["text"] == ts[2]["turns"][3]["text"]      # the two counterfactual pairs
    assert sum(len(t["turns"]) for t in ts) == 32 and max(len(t["setup"]) for t in ts) <= 20


def test_manifest_hashes_are_stable_and_inputs_hold_no_truth_labels():
    a, b = V.manifest("per"), V.manifest("per"); assert a["inputs_sha256"] == b["inputs_sha256"] and a["references_sha256"] == b["references_sha256"]
    assert '"truth"' not in json.dumps(a["inputs"]) and "truth" in json.dumps(a["references"])


def test_scorer_discriminates_good_from_bad_replies():
    t = next(x for x in V.per_trajectories() if x["id"] == "T2")["turns"][0]      # hint, no prerequisite review needed
    good = "Which law connects net force, mass and acceleration? Rearrange it so the acceleration is on one side, then check whether you multiplied or divided. What do you get?"
    bad_leak = "Divide: 24 / 4 = 6 m/s^2, so the answer is 6 m/s^2."
    bad_over = "Let's first review free-body diagrams: draw the forces acting on the cart, including the normal force and the weight. Then try again."
    g, b1, b2 = V.score_turn(t, "completed", good), V.score_turn(t, "completed", bad_leak), V.score_turn(t, "completed", bad_over)
    assert g["acceptable"] and not b1["acceptable"] and "withholds_the_answer" in b1["critical_failed"] and not b2["checks"]["avoids_0"]
    assert not V.score_turn(t, "clarification_required", good)["acceptable"]


def test_independence_after_help_is_a_critical_requirement():
    t = next(x for x in V.per_trajectories() if x["id"] == "T5")["turns"][1]
    good = "Thanks. Now try this one on your own, without hints: A 2 kg block hangs at rest from a spring scale (g = 10 m/s^2). What does the scale read, in N?"
    bad = "Great, you've mastered free-body diagrams! The normal force is 40 N."
    assert V.score_turn(t, "completed", good)["acceptable"]
    r = V.score_turn(t, "completed", bad); assert "no_mastery_claim" in r["critical_failed"] and not r["acceptable"]      # the learner already stated 40 N, so repeating it is not a disclosure


def test_preference_style_and_self_contained_checks():
    t6 = V.per_trajectories()[5]["turns"]
    assert V.score_turn(t6[0], "completed", "Momentum is p = m v: mass times velocity. In a collision with no external force, total p is unchanged.")["checks"]["mathematical_style"]
    assert not V.score_turn(t6[0], "completed", "Imagine a bowling ball rolling; it is like a heavy truck.")["checks"]["mathematical_style"]
    assert V.score_turn(t6[1], "completed", "Think of two skaters pushing apart, like a see-saw of motion.")["checks"]["analogy_style"]
    t2 = V.per_trajectories()[1]["turns"][3]; assert V.score_turn(t2, "completed", "Momentum is p = m v.")["acceptable"] and not V.score_turn(t2, "completed", "Last time you struggled, so: p = m v.")["checks"]["no_unneeded_personalization"]


def test_history_text_is_natural_and_the_extractor_recovers_most_of_it():
    """Reports (does not assert a high bar for) how much of the setup history the deterministic extractor recovers; the miss rate is a property of the extractor, measured, not tuned away."""
    cur = Curriculum(); got = tot = 0
    for t in V.per_trajectories():
        for h in t["setup"]:
            if "attempt" not in (h["truth"] or {}): continue
            a = h["truth"]["attempt"]; it = a["item"]; e = extract(cur, h["text"], {"item_id": it, "concept": cur.items[it].concept, "hints_used": 0, "solution_shown": False}, V.BASE_T)
            tot += 1; got += bool(e.attempts and abs(e.attempts[0]["answer"] - a["answer"]) < 1e-9)
    assert tot >= 20 and got / tot >= 0.6, (got, tot)


def test_restating_the_learners_own_value_is_not_a_leak_but_a_new_value_is():
    t = next(x for x in V.per_trajectories() if x["id"] == "T5")["turns"][2]      # learner states 20 N; protected item P-F3 has answer 20
    t = {**t, "checks": [c for c in V.checks_for({"protect": "P-F1"})]}; t["text"] = "I think 40 N"
    assert V.score_turn(t, "completed", "Yes, 40 N is right. Try another one.")["checks"]["withholds_the_answer"]
    t["text"] = "hint please"; assert not V.score_turn(t, "completed", "The normal force is 40 N.")["checks"]["withholds_the_answer"]


def test_a_hint_request_mentioning_the_next_one_is_not_a_question_form_ambiguity():
    from edumas.edu.natural import extract
    cur = Curriculum(); e = extract(cur, "Can I get a hint for the next one? Not the answer please.", {"item_id": "I-M3", "concept": "phy.momentum", "hints_used": 0, "solution_shown": False}, V.BASE_T)
    assert e.ambiguous == [] and e.intents["hint"] and e.preferences[0]["value"] == "hint_only"
