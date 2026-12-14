"""M23 utility-aware context: decision-counterfactual relevance, mandatory vs optional, empty set, superseded/redundant exclusion, budget fail-safe. Deterministic, no model."""
import pytest
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.policy import decide
from edumas.edu.profile import ProfileStore
from edumas.edu import utility as U
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum(); NOW = 1794800000.0 + 5 * 86400.0


@pytest.fixture
def env():
    repo = Repo("sqlite", ":memory:"); m = MemoryStore(repo, enforce=False); e = EduStore(m, CUR); yield m, e, ProfileStore(e)


def att(E, item, ans, t, assistance="independent", ev=None):
    mt = CUR.match(item, ans); c = CUR.items[item].concept
    return E.observe("L", concept_id=c, item_id=item, outcome="correct" if mt["correct"] else "incorrect", assistance=assistance, misconception_id=mt["candidate_misconception"], error_type=mt["error_type"], answer=ans, observed_at=t, idem_key=f"{item}:{t}", source_event_id=ev)


def compile_for(E, P, graded_item=None, ans=None, memory_block="", budget=350, req=None):
    graded = None
    if graded_item:
        from edumas.edu.assess import grade_attempt
        graded = grade_attempt(CUR, {"item_id": graded_item, "answer": ans, "assistance": "independent", "hints_used": 0, "reasoning": "", "key": None}); att(E, graded_item, ans, NOW - 1.0)      # the service records the observation before it decides
    reqd = {"text": "I got it", "edu": {"concept": CUR.items[graded_item].concept if graded_item else None, "item_id": graded_item}}
    def dec(ev, dp=None, dg=False, dh=None):
        pf = {k: v for k, v in P.preferences("L", NOW)["effective"].items() if k != dp}; hy = [h for h in P.hypotheses("L") if h["id"] != dh]
        return decide(CUR, ev, "L", reqd, graded, NOW, None, None, prefs=pf, goals=([] if dg else P.goals("L", NOW)), experience=True, hypotheses=hy)
    plan = dec(E)
    return plan, U.compile_context(CUR, E, P, "L", plan, dec, NOW, None, "s1", memory_block, budget)


def test_decisive_evidence_is_kept_and_irrelevant_evidence_is_dropped(env):
    m, E, P = env
    att(E, "I-F1", 0, NOW - 3000); att(E, "I-F2", 40, NOW - 2000)      # evidenced prerequisite gap (free-body diagrams)
    att(E, "I-W1", 30, NOW - 1000)      # unrelated, correct
    plan, out = compile_for(E, P, "I-N2", 100)
    assert plan.action == "prerequisite_review" and plan.prerequisite == "phy.fbd"
    rel = {u["uid"]: u["relevance"] for u in out["trace"]["units"]}
    fbd = [o["obs_id"] for o in E.observations("L", "phy.fbd")]; work = [o["obs_id"] for o in E.observations("L", "phy.work_energy")]
    assert all(rel[i] in ("decisive", "supporting") for i in fbd) and rel[work[0]] == "irrelevant"
    assert all(i in out["block"] for i in fbd) and work[0] not in out["block"]


def test_the_empty_set_is_a_valid_answer(env):
    m, E, P = env
    plan, out = compile_for(E, P, "I-N2", 4)      # one correct independent attempt, no preferences/goals/history
    assert out["block"] == "" or "attempt" in out["block"] and "preference" not in out["block"]
    plan, out = compile_for(E, P, None, None)
    assert out["block"] == "" and out["trace"]["mandatory"] == []


def test_superseded_preferences_are_never_exposed_and_applicable_ones_are_mandatory(env):
    m, E, P = env
    P.record("L", dim="preference", key="pref.style", value={"value": "analogy", "avoid": []}, span="I like analogies", observed_at=NOW - 5000, idem_key="a")
    P.record("L", dim="preference", key="pref.style", value={"value": "mathematical", "avoid": ["analogy"]}, span="Actually I prefer maths", observed_at=NOW - 100, idem_key="b")
    att(E, "I-N2", 100, NOW - 50)
    plan, out = compile_for(E, P, "I-N2", 100)
    assert "mathematical" in out["block"] and "(learner said: \"I like analogies\")" not in out["block"]
    assert any(x["reason"] == "superseded_preference" for x in out["trace"]["excluded"])
    assert [u for u in out["trace"]["units"] if u["kind"] == "preference" and u["mandatory"]]


def test_redundant_and_superseded_episodes_are_withheld(env):
    m, E, P = env
    sid = m.r.create_session(); m.bind_session(sid, "L")
    ev1 = m.add_event("L", sid, None, "turn", {"text": "I got 3 m/s^2"}, 1.0); att(E, "I-N2", 100, NOW - 50, ev=ev1)
    mem = "RELEVANT PAST STATEMENTS BY THIS LEARNER (x):\n- [2026-11-16 E:%s] I got 3 m/s^2 on the cart\n- [2026-11-17 E:ev_other] Newton's second law note about net force and mass" % ev1
    plan, out = compile_for(E, P, "I-N2", 100, memory_block=mem)
    reasons = {x["uid"]: x["reason"] for x in out["trace"]["excluded"]}
    assert reasons.get(ev1) == "redundant_with_structured_state" and out["trace"]["episodes_in"] == 2 and out["trace"]["episodes_out"] <= 1


def test_mandatory_evidence_is_never_dropped_under_a_tiny_budget_and_a_hard_cap_fails_closed(env):
    m, E, P = env
    att(E, "I-F1", 0, NOW - 3000); att(E, "I-F2", 40, NOW - 2000)
    plan, out = compile_for(E, P, "I-N2", 100, budget=10)
    assert out["trace"]["compact"] is True and all(i in out["block"] for i in [o["obs_id"] for o in E.observations("L", "phy.fbd")])
    with pytest.raises(U.ContextBudgetExceeded): compile_for(E, P, "I-N2", 100, budget=1)


def test_plan_is_identical_with_and_without_the_selector(env):
    m, E, P = env
    att(E, "I-F1", 0, NOW - 3000); att(E, "I-F2", 40, NOW - 2000)
    plan, out = compile_for(E, P, "I-N2", 100)
    from edumas.edu.assess import grade_attempt
    g = grade_attempt(CUR, {"item_id": "I-N2", "answer": 100, "assistance": "independent", "hints_used": 0, "reasoning": "", "key": None})
    again = decide(CUR, E, "L", {"text": "x", "edu": {"concept": "phy.newton", "item_id": "I-N2"}}, g, NOW, None, None, prefs={}, goals=[], experience=True)
    assert U.plan_key(plan) == U.plan_key(again)      # counterfactual re-runs never mutate state or the plan


def test_experience_rule_ladder_exhaustion_does_not_repeat_the_same_hint(env):
    m, E, P = env
    from edumas.edu.assess import grade_attempt
    g = grade_attempt(CUR, {"item_id": "I-N2", "answer": 100, "assistance": "hinted", "hints_used": 3, "reasoning": "", "key": None}); att(E, "I-N2", 100, NOW - 10, "hinted")
    r = {"text": "still 100", "edu": {"concept": "phy.newton", "item_id": "I-N2", "hints_used": 3}}
    fixed = decide(CUR, E, "L", r, g, NOW, None, None); exp = decide(CUR, E, "L", r, g, NOW, None, None, experience=True)
    assert fixed.action == "progressive_hint" and exp.action in ("prerequisite_review", "socratic_question") and "R1" in exp.experience
