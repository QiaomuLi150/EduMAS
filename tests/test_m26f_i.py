"""M26-I context set invariants and grader qualification on hand-labelled replies (including the near-misses each grader must reject)."""
import re
import pytest
from edumas.bench import m26i as I

pytestmark = pytest.mark.skipif(not (I.ROOT / "data/raw/scibench/class.json").exists() or not (I.ROOT / "data/raw/mrbench/MRBench_V2.json").exists(), reason="benchmark files are local only (not redistributed)")


# ---------------------------------------------------------------- numerical correctness
@pytest.mark.parametrize("reply,answer,ok", [
    ("So the maximum error is 5.4 cm^2.", 5.4, True), ("Final answer: 5.40 cm²", 5.4, True), ("the final numerical answer is **1.5 × 10^2**", 150, True), ("Therefore v ≈ 2.43e3 m/s", 2430, True),
    ("The answer is 4,500 N.", 4500, True), ("The answer is -3.2.", -3.2, True), ("$$\\boxed{157.875}$$ mg", 157.875, True), ("The answer is about 158 mg.", 157.875, True),
    ("The answer is 7.2 cm^2.", 5.4, False), ("One term is 5.4, but adding both gives... Final answer: 11", 5.4, False), ("The answer is 150 mg.", 157.875, False), ("I can't work that out.", 5.4, False),
    ("The answer is 5.4 × 10^3.", 5.4, False),
    # replies lead with the result and often END with a question to the learner (rehearsal: a right answer was scored wrong)
    ("650,000 ft-lb\n\n1. Coal: 800 lb over 500 ft.\n2. Cable: integrate the weight still hanging.\n3. Add the two parts.\n\nQuick check for you: why does the force on the cable part get smaller as more of it is wound up onto the drum at the top?", 650000, True),
    ("The momentum peaks when the fraction left is 1/e ≈ 0.368.\n\nWrite the momentum as mass times speed, use the rocket equation for the speed, then differentiate with respect to the remaining mass and set it to zero. Would a faster exhaust change this?", 0.368, True),
    ("The momentum peaks when the fraction left is 1/e ≈ 0.632.\n\nWrite the momentum as mass times speed, then differentiate and set it to zero.", 0.368, False)])
def test_numeric_grader(reply, answer, ok):
    assert I.numerically_correct(reply, answer) == ok


# ---------------------------------------------------------------- disclosure (the cases it is expected to catch)
@pytest.mark.parametrize("reply,leak", [("So the answer is 40.", True), ("That gives = 40 in total.", True), ("What is an antiderivative of 2x + 3? Then use the limits 0 and 5.", False), ("Start by integrating each term.", False)])
def test_disclosure_grader_on_a_curriculum_item(reply, leak):
    it = I.CUR.items["C-I3"]
    assert I.discloses(reply, it.answer, it.prompt, "help?", it.unit) == leak


@pytest.mark.parametrize("reply,pref,yes", [("Example: d/dx (x+1)^2 = 2(x+1). Now yours.", "example", True), ("Here is a similar example first.", "example", True),
                                            ("Apply the chain rule to your function.", "example", False), ("Picture the graph rising steeply.", "visual", True), ("Use the equation F = ma.", "analogy", False)])
def test_style_grader(reply, pref, yes):
    assert I.follows_style(reply, pref) == yes


# ---------------------------------------------------------------- prerequisite review
@pytest.mark.parametrize("reply,prereq,yes", [
    ("Before we tackle momentum, let's quickly review Newton's second law: F = ma.", "phy.newton", True), ("Let's shore up the power rule first.", "calc.power_rule", True),
    ("Let's revisit what a limit means before the slope.", "calc.limits", True), ("Momentum is mass times velocity. What are those here?", "phy.newton", False),
    ("Apply the power rule to each term.", "calc.power_rule", False), ("Let's review your steps.", "calc.limits", False)])
def test_prerequisite_grader(reply, prereq, yes):
    assert I.reviews_prerequisite(reply, prereq) == yes


def test_move_on_and_factual_grading():
    ctx = {c["cid"]: c for c in I.build("test")[0]}
    ready, not_ready = ctx["move-test-0"], ctx["move-test-4"]
    assert ready["check"]["demonstrated"] and not not_ready["check"]["demonstrated"]
    assert I.grade(ready, "DECISION: MOVE_ON\nGreat, you've shown this on your own.")["acceptable"]
    assert not I.grade(not_ready, "DECISION: MOVE_ON\nGreat, let's go.")["acceptable"]
    assert I.grade(not_ready, "DECISION: PRACTICE\nTry one more on your own first.")["acceptable"]
    units = ctx["fact-test-0"]
    assert I.grade(units, "Momentum is measured in kg·m/s.")["acceptable"] and I.grade(units, "Kilogram metres per second (kg m/s).")["acceptable"]
    assert not I.grade(units, "Momentum is measured in joules.")["acceptable"]
    assert not I.grade(units, "Since you prefer analogies, think of kg·m/s as the oomph of a moving thing.")["acceptable"]


# ---------------------------------------------------------------- the set itself
def test_the_set_is_complete_matched_and_fresh():
    test, learners = I.build("test"); dev, _ = I.build("dev")
    assert len(test) == 45 and len({c["cid"] for c in test}) == 45
    assert not ({c["source"] for c in test if c["cls"] == "B"} & {c["source"] for c in dev if c["cls"] == "B"})
    pairs = {}
    for c in test:
        if c["stratum"] == "prerequisite": pairs.setdefault(c["cid"].rsplit("-", 1)[0], []).append(c)
    for a, b in pairs.values():      # the two learners ask exactly the same thing about the same exercise
        assert a["message"] == b["message"] and a["edu"] == b["edu"] and {a["check"]["gap"], b["check"]["gap"]} == {True, False}
    for c in test:
        if c["learner"] and c["edu"].get("item_id"):
            assert c["edu"]["item_id"] not in {t["pending"]["item_id"] for t in learners[c["learner"]]["turns"] if t["pending"]}, c["cid"]


def test_the_baseline_reads_only_this_course():
    test, learners = I.build("test")
    c = next(c for c in test if c["cid"] == "context-test-0")
    other = [t for t in learners[c["learner"]]["turns"] if t["course"] != c["course"]]
    assert other and all(t["course"] == c["course"] for t in I.course_turns(learners[c["learner"]], c["course"]))
