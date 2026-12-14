"""M26-F section 9, the multi-course cases: durable course turns, preference changes while a course reply is being generated, and concurrent writes to two courses.
Scripted provider behind the real app path; SQLite by default, PostgreSQL when EDUMAS_TEST_PG_DSN is set."""
import asyncio, time
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.profile import ProfileStore
from test_m23_concurrency import w, par      # noqa: F401
from test_m23_durable import estack, run, q, obs, LEARNER, PR, CTL      # noqa: F401
from test_m26_stale_learner_state import Spy, prefer, replans, says

MULTI = Curriculum.multi()
CALC = MULTI.view("calc101"); PHYS = MULTI.view("phys101")
C_ITEM = sorted(CALC.items)[0]


def submit(st, text, course, item, key):
    return st.rt.submit(st.sid, {"text": text, "edu": {"course": course, "item_id": item}}, "E2", st.reserve(), st.lid, idempotency_key=key, principal=PR, arm="A5", controls=CTL)


def tutor(p): return [x for x in p.prompts if "STEM tutor" in x]      # the replying model's prompts, not the verifier's


def during_generation(st, p, work, change):
    async def go():
        t = asyncio.ensure_future(st.rt.execute(st.rt.acquire("w1", work["wf_id"]))); await asyncio.sleep(0.3); assert len(p.calls) == 1
        change(); p.gate.set(); return await t
    return asyncio.run(go())


def test_a_durable_course_turn_records_evidence_in_that_course_only(estack):
    st = estack(Spy()); work = submit(st, f"I got {CALC.items[C_ITEM].answer + 1000:g}", "calc101", C_ITEM, "k1")
    assert run(st, work)["status"] == "completed"
    assert [o[:2] for o in obs(st)] == [(C_ITEM, "incorrect")]
    edu = st.svc._ensure_edu()[1]; seen = lambda course: {k for k, v in edu.for_course(course).snapshot(LEARNER, None, time.time(), PR)["states"].items() if v["n_eligible"]}
    assert seen("calc101") == {CALC.items[C_ITEM].concept} and seen("phys101") == set()


def test_course_preference_changed_during_generation_is_not_published_stale(estack):
    p = Spy(block_at=1); st = estack(p); prefer_course = lambda v, ago=0.0: st.svc._ensure_profile().correct_preference(LEARNER, "pref.style@calc101", v, time.time() - ago, PR)
    prefer_course("example", ago=10); work = submit(st, "I'm stuck, can I get a hint?", "calc101", C_ITEM, "k1")
    assert during_generation(st, p, work, lambda: prefer_course("analogy"))["status"] == "completed" and replans(st, work) == 1
    t = tutor(p); assert says(t[0], "example") and says(t[-1], "analogy") and not says(t[-1], "example")


def test_global_preference_changed_during_generation_keeps_the_course_override(estack):
    p = Spy(block_at=1); st = estack(p); st.svc._ensure_profile().correct_preference(LEARNER, "pref.style@calc101", "mathematical", time.time() - 10, PR)
    work = submit(st, "I'm stuck, can I get a hint?", "calc101", C_ITEM, "k1")
    assert during_generation(st, p, work, lambda: prefer(st, "visual"))["status"] == "completed"
    t = tutor(p); assert len(t) > 1 and says(t[-1], "mathematical") and not says(t[-1], "visual")


def test_concurrent_writes_to_two_courses_stay_separate(w):
    def stores():
        m, _, _ = w.stores(w.conn()); e = EduStore(m, MULTI); return e, ProfileStore(e)
    stores()      # create tables
    c_item, p_item = C_ITEM, "I-N2"
    def go(i):
        e, prof = stores(); course, cur, item = (("calc101", CALC, c_item) if i % 2 else ("phys101", PHYS, p_item))
        got = [e.for_course(course).observe("L", concept_id=cur.items[item].concept, item_id=item, outcome="correct", assistance="independent", misconception_id=None, error_type=None, answer=cur.items[item].answer,
                                            observed_at=1000.0 + i * 10 + j, idem_key=f"{course}-{i}-{j}")["action"] for j in range(4)]
        prof.correct_preference("L", f"pref.style@{course}", "visual" if i % 4 < 2 else "example", 2000.0 + i)
        return got
    assert all(a == "recorded" for r in par(8, go) for a in r)
    e, _ = stores()
    for course, cur, item in (("calc101", CALC, c_item), ("phys101", PHYS, p_item)):
        states = e.for_course(course).snapshot("L", None, 9999.0)["states"]
        assert {k: v["n_eligible"] for k, v in states.items() if v["n_eligible"]} == {cur.items[item].concept: 16}
    active = w.main.q("SELECT key, COUNT(*) FROM edu_profile_obs WHERE learner_id='L' AND status='active' AND dim='preference' GROUP BY key")
    assert sorted((k, n) for k, n in active) == [("pref.style@calc101", 1), ("pref.style@phys101", 1)]
