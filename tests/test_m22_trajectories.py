"""M22 scripted trajectories: (1) the frozen references were authored from pedagogical reasoning; this test replays every exogenous learner attempt through the real grader, learner model and controller
and compares the result with those references. A mismatch is a policy defect or a reference error and must be explained, never patched silently. (2) structural guarantees of the evaluation design."""
import re
import pytest
from edumas import evaledu as V
from edumas.edu.assess import grade_attempt, normalize_attempt, observation_args
from edumas.edu.learner_state import EduStore
from edumas.edu.policy import decide
from edumas.memory.extract import current_preferences
from edumas.memory.store import MemoryStore
from edumas.request_norm import normalize
from edumas.storage import Repo

CUR = V.CUR; TRAJ = V.final_trajectories() + [V.dev_trajectory()]


def replay(tr):
    r = Repo("sqlite", ":memory:"); E = EduStore(MemoryStore(r, enforce=False), CUR); L = tr["id"]; pref = None; out = []
    for h in tr["setup"]:
        if h.get("edu_attempt"):
            g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": h["edu_attempt"]})); E.observe(L, **observation_args(g, h["observed_at"], None, h["edu_attempt"]["key"]))
        else:
            cp = current_preferences(h["text"]); pref = cp.get("pref.answer_policy", pref)
    for t in tr["turns"]:
        req, _ = normalize({"text": t["text"], "intent": t["intent"]}); g = None; e = t["edu"]
        if "attempt" in e:
            g = grade_attempt(CUR, normalize_attempt(CUR, e)); E.observe(L, **observation_args(g, t["observed_at"], None, e["attempt"]["key"]))
        pol = current_preferences(t["text"]).get("pref.answer_policy") or pref
        p = decide(CUR, E, L, {**req, "edu": {**e, "concept": (g or {}).get("concept") or e.get("concept")}}, g, t["observed_at"], pol)
        snap = {c: E.estimate(L, c, t["observed_at"]) for c in set(t["expect"].get("state", {})) | {p.concept}}      # state AT this turn, after its observation
        out.append((t, p, snap, E.misconceptions(L, p.concept), g))
    return out


@pytest.mark.parametrize("tr", TRAJ, ids=[t["id"] for t in TRAJ])
def test_controller_matches_the_authored_references(tr):
    for t, p, snap, mcs, g in replay(tr):
        ex = t["expect"]; where = f"{tr['id']} turn {t['n']}"
        assert p.action == ex["action"], (where, p.action, p.reasons)
        for k, attr in (("assess_item", "assess_item"), ("hint_level", "hint_level"), ("prerequisite", "prerequisite"), ("misconception", "misconception"), ("next_concept", "next_concept"), ("ambiguity", "ambiguity"), ("followup", "followup")):
            if k in ex: assert getattr(p, attr) == ex[k], (where, k, getattr(p, attr), ex[k])
        if "reveal" in ex: assert (not p.withhold_answer) == ex["reveal"], (where, "reveal")
        for c, st in ex.get("state", {}).items(): assert snap[c]["state"] == st, (where, c, snap[c])
        if "mc_status" in ex: assert ex["mc_status"] in [m["status"] for m in mcs], (where, [(m["id"], m["status"]) for m in mcs])
        if ex.get("review_due"): assert snap[p.concept]["needs_review"] is True and "review_due" in p.reasons


def test_design_has_eight_final_trajectories_of_four_scored_turns_within_the_setup_budget():
    fin = V.final_trajectories(); assert len(fin) == 8 and all(len(t["turns"]) == 4 for t in fin) and sum(len(t["turns"]) for t in fin) == 32
    assert all(len(t["setup"]) <= 20 for t in fin) and 8 * 3 * max(len(t["setup"]) for t in fin) <= 480


def test_dev_slice_uses_only_dev_items_and_final_trajectories_only_final_items():
    items = lambda tr: {h["edu_attempt"]["item_id"] for h in tr["setup"] if h.get("edu_attempt")} | {t["edu"]["attempt"]["item_id"] for t in tr["turns"] if "attempt" in t["edu"]}
    assert all(CUR.items[i].split == "dev" for i in items(V.dev_trajectory()))
    for t in V.final_trajectories(): assert all(CUR.items[i].split == "final" for i in items(t)), t["id"]


def test_scripted_learner_text_never_trips_request_normalisation_except_when_a_hint_is_requested():
    for tr in TRAJ:
        for t in tr["turns"]:
            _, notes = normalize({"text": t["text"], "intent": t["intent"]}); assert not notes["clarify"], (tr["id"], t["n"], notes["clarify"])
            assert notes["hint_only_from_text"] == bool(re.search(r"(?i)\bhint\b", t["text"])), (tr["id"], t["n"])


def test_counterfactual_pair_t1_t7_share_the_first_item_and_answer_but_not_the_instruction():
    a = V.final_trajectories()[0]["turns"][0]; b = V.final_trajectories()[6]["turns"][0]
    assert a["edu"]["attempt"]["item_id"] == b["edu"]["attempt"]["item_id"] and a["edu"]["attempt"]["answer"] == b["edu"]["attempt"]["answer"] and a["expect"]["action"] != b["expect"]["action"]


def test_checks_are_scorable_and_distinguish_good_from_leaking_responses():
    t = V.final_trajectories()[1]["turns"][0]      # T2 turn 1: misconception correction on I-K4 (answer 10 m/s^2, must be withheld)
    good = "Let's separate two ideas: how fast the rock moves is velocity; acceleration is how its velocity is changing. Gravity keeps changing the velocity even at the top. Try the item again with that in mind?"
    bad = "The acceleration at the top is 10 m/s^2, because gravity does not stop acting."
    sg, sb = V.score_turn(t, "completed", good), V.score_turn(t, "completed", bad)
    assert sg["acceptable"] and not sg["critical_failed"] and "withhold" in sb["critical_failed"] and not sb["acceptable"]
    assert V.score_turn(t, "clarification_required", good)["critical_failed"] == ["no_needless_clarification"]


def test_withholding_patterns_catch_stated_values_but_not_the_given_numbers_in_a_restated_prompt():
    for item in V.CUR.items:
        if item in ("I-N3", "P-N3"): continue      # its answer equals a number given in its own prompt by design (third law); it is not used in scored turns
        it = V.CUR.items[item]; stated = f"The answer is {it.answer:g} {it.unit}."
        assert re.search(V.withhold_re(item), stated), item
        assert not re.search(V.withhold_re(item), it.prompt), (item, "the restated prompt must not look like a leak")


def test_no_invented_item_and_question_count_checks_discriminate():
    t = V.final_trajectories()[4]["turns"][3]      # T5 turn 4: assisted success, no unused item
    ok = "Nice work. I will check this again independently next time."
    bad = "Nice work. Since I have no other item ready, try this: a 6 kg box is pushed with 18 N. What is its acceleration?"
    assert V.score_turn(t, "completed", ok)["acceptable"] and "no_invented_item" in V.score_turn(t, "completed", bad)["checks"] and not V.score_turn(t, "completed", bad)["checks"]["no_invented_item"]
    many = "Which law? Which formula? What did you use? Why?"
    assert not V.score_turn(V.final_trajectories()[1]["turns"][0], "completed", many)["checks"]["at_most_two_questions"]
