"""M26-F: the snapshot reads once, and says exactly what reading concept by concept said."""
import random
import pytest
from edumas.auth import Principal
from test_m12_memory_budget_receipt import make


@pytest.fixture
def store(monkeypatch, tmp_path):
    svc = make(monkeypatch, tmp_path); cur, edu = svc._ensure_edu(); pr = Principal("p", frozenset({"L"})); rnd = random.Random(3)
    items = sorted(cur.items.values(), key=lambda i: i.id); ids = []
    for n in range(80):
        it = rnd.choice(items); mis = next((d.get("misconception") for d in it.distractors if d.get("misconception")), None); ok = rnd.random() < 0.5
        r = edu.observe("L", concept_id=it.concept, item_id=it.id, outcome="correct" if ok else "incorrect", assistance=rnd.choice(["independent", "hinted"]), misconception_id=None if ok else mis,
                        answer=it.answer, observed_at=1000.0 + n, idem_key=f"k{n}", actor=pr)
        ids.append(r["obs_id"])
    edu.observe("L", concept_id=items[0].concept, kind="self_report", observed_at=2000.0, idem_key="sr", actor=pr)
    edu.delete_observation("L", ids[0], pr)
    return svc, edu, pr, ids


def one_by_one(edu, pr, now=3000.0):
    return {"states": {c: edu.estimate("L", c, now, pr) for c in edu.cur.scope}, "misconceptions": edu.misconceptions("L", None, pr)}


@pytest.mark.parametrize("course", [None, "phys101", "calc101"])
def test_snapshot_equals_the_per_concept_reads(store, course):
    svc, edu, pr, ids = store; e = edu.for_course(course) if course else edu
    for view in (e, e.view_excluding(ids[5:25])):
        snap = view.snapshot("L", None, 3000.0, pr); want = one_by_one(view, pr)
        assert snap["states"] == want["states"] and snap["misconceptions"] == want["misconceptions"]


def test_snapshot_reads_do_not_grow_with_the_number_of_concepts(store, monkeypatch):
    svc, edu, pr, _ = store; seen = []
    original = edu.r.q
    monkeypatch.setattr(edu.r, "q", lambda sql, *a: (seen.append(sql), original(sql, *a))[1])
    edu.snapshot("L", None, 3000.0, pr)
    assert len(edu.cur.scope) > 10 and sum("FROM edu_observations" in s for s in seen) == 1


def test_snapshot_still_refuses_another_principal(store):
    svc, edu, pr, _ = store
    from edumas.auth import AuthError
    with pytest.raises(AuthError): edu.snapshot("L", None, 3000.0, Principal("x", frozenset({"someone_else"})))


def test_prerequisite_gaps_from_a_snapshot_match_fresh_reads(store):
    svc, edu, pr, _ = store; snap = edu.snapshot("L", None, 3000.0, pr)
    for c in edu.cur.scope:
        assert edu.prerequisite_gaps("L", c, 3000.0, pr, snap["states"]) == edu.prerequisite_gaps("L", c, 3000.0, pr)
