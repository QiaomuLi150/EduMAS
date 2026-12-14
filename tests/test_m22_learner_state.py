"""M22 learner model: evidence rules, idempotency, ordering, corrections, lifecycle and isolation. Deterministic, no model."""
import pytest
from edumas.auth import AuthError, Principal
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore, derive_state, on_events_deleted, delete_learner_rows
from edumas.memory.store import MemoryStore, OwnershipError
from edumas.storage import Repo

CUR = Curriculum(); K = "phy.kinematics"


def _repo():
    """sqlite by default; set EDUMAS_M22_PG=1 to run the same tests on an isolated PostgreSQL schema (dropped afterwards), as the live campaigns do."""
    import os, uuid
    from edumas.config import Config
    dsn = Config.load().postgres_dsn if os.environ.get("EDUMAS_M22_PG") else None
    if not dsn: return Repo("sqlite", ":memory:"), None
    sch = "m22t_" + uuid.uuid4().hex[:10]; os.environ["EDUMAS_PG_SCHEMA"] = sch; return Repo("postgres", dsn=dsn), sch


@pytest.fixture
def env():
    repo, sch = _repo(); m = MemoryStore(repo, enforce=False)
    yield m, EduStore(m, CUR)
    if sch: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); repo.conn.commit(); repo.conn.close()


def attempt(E, L, item, ans, t, assistance="independent", key=None, concept=None, **kw):
    mt = CUR.match(item, ans); c = concept or CUR.items[item].concept
    return E.observe(L, concept_id=c, item_id=item, outcome="correct" if mt["correct"] else "incorrect", assistance=assistance, misconception_id=mt["candidate_misconception"], error_type=mt["error_type"], answer=ans, observed_at=t, idem_key=key or f"{L}:{item}:{t}:{assistance}", **kw)


def test_curriculum_is_a_dag_and_hints_never_state_the_answer():
    import re
    assert CUR.prerequisites("phy.conservation", 3) and all(CUR.req.has_node(c) for c in CUR.scope)
    for it in CUR.items.values():
        for h in it.hints:
            pat = r"(?i)\bzero\b|(?<![\d.])0(?![\d.])" if it.answer == 0 else r"(?<![\d.])" + re.escape("%g" % it.answer) + r"(?![\d])"
            assert not re.search(pat, h), (it.id, h)


def test_no_evidence_is_unassessed_and_one_attempt_is_insufficient(env):
    m, E = env; assert E.estimate("L", K)["state"] == "unassessed"
    attempt(E, "L", "I-K2", 4, 1.0); st = E.estimate("L", K); assert st["state"] == "insufficient_evidence" and st["confidence"] == "low"


def test_assisted_success_never_establishes_mastery(env):
    m, E = env
    for i, it in enumerate(["I-K2", "I-K3"]): attempt(E, "L", it, CUR.items[it].answer, 1.0 + i, assistance="hinted")
    st = E.estimate("L", K); assert st["state"] == "assisted_only" and st["n_assisted_correct"] == 2 and st["n_independent"] == 0
    attempt(E, "L", "I-K2", 4, 5.0); attempt(E, "L", "I-K3", 0, 6.0)
    assert E.estimate("L", K)["state"] == "demonstrated"      # two independent corrects on two distinct items


def test_repeating_one_item_does_not_demonstrate_mastery(env):
    m, E = env
    for t in (1.0, 2.0, 3.0): attempt(E, "L", "I-K2", 4, t)
    assert E.estimate("L", K)["state"] == "developing" and E.estimate("L", K)["distinct_independent_items"] == 1


def test_self_report_and_requests_are_not_evidence(env):
    m, E = env
    r = E.observe("L", concept_id=K, kind="self_report", outcome="correct", idem_key="s1"); assert r["action"] == "recorded"
    assert E.estimate("L", K)["state"] == "unassessed" and E.observe("L", concept_id=K, kind="attempt", idem_key="x")["reason"] == "outcome_required"
    assert E.observe("L", concept_id="alg.logs", outcome="correct", idem_key="y")["reason"] == "concept_not_in_scope"


def test_struggling_then_recovery_then_regression(env):
    m, E = env
    attempt(E, "L", "I-N1", 8, 1.0); attempt(E, "L", "I-N4", 6, 2.0); assert E.estimate("L", "phy.newton")["state"] == "struggling"
    attempt(E, "L", "I-N1", 0, 3.0); attempt(E, "L", "I-N4", 0, 4.0); assert E.estimate("L", "phy.newton")["state"] == "demonstrated"
    attempt(E, "L", "I-N2", 100, 5.0); assert E.estimate("L", "phy.newton")["state"] == "developing"      # a later independent error reopens a demonstrated concept


def test_idempotent_retry_and_out_of_order_arrival(env):
    m, E = env
    a = attempt(E, "L", "I-N1", 8, 2.0, key="k1"); b = attempt(E, "L", "I-N1", 8, 2.0, key="k1"); assert a["action"] == "recorded" and b["action"] == "duplicate" and b["obs_id"] == a["obs_id"]
    attempt(E, "L", "I-N4", 0, 3.0); attempt(E, "L", "I-N1", 0, 1.0, key="early")      # observed earlier but arrives last
    assert [o["observed_at"] for o in E.observations("L")] == [1.0, 2.0, 3.0] and len(E.observations("L")) == 3


def test_misconception_hypothesis_supported_contradicted_resolved(env):
    m, E = env
    attempt(E, "L", "I-K1", 3, 1.0); assert [x["status"] for x in E.misconceptions("L")] == ["hypothesis"]
    attempt(E, "L", "I-K1", 3, 2.0); assert E.misconceptions("L")[0]["status"] == "hypothesis"      # same item twice is still one item
    attempt(E, "L", "I-K3", 8, 3.0); assert E.misconceptions("L")[0]["status"] == "supported"
    attempt(E, "L", "I-K1", 0, 4.0); assert E.misconceptions("L")[0]["status"] == "contradicted"
    attempt(E, "L", "I-K4", 10, 5.0); assert E.misconceptions("L")[0]["status"] == "resolved"


def test_unclassified_wrong_answer_creates_no_misconception(env):
    m, E = env; r = attempt(E, "L", "I-N3", 123, 1.0); assert E.estimate("L", "phy.newton")["n_eligible"] == 1 and E.misconceptions("L") == []
    assert [o["error_type"] for o in E.observations("L")] == ["unclassified"]


def test_explicit_correction_supersedes_the_earlier_observation(env):
    m, E = env
    a = attempt(E, "L", "I-K2", 20, 1.0); assert E.estimate("L", K)["n_independent_correct"] == 0
    c = E.observe("L", concept_id=K, item_id="I-K2", kind="correction", outcome="correct", assistance="independent", answer=4, observed_at=1.5, idem_key="fix", supersedes=a["obs_id"])
    assert c["action"] == "recorded" and E.estimate("L", K)["n_independent_correct"] == 1 and len(E.observations("L")) == 1
    assert E.observe("L", concept_id=K, item_id="I-K2", kind="correction", outcome="correct", idem_key="fix2", supersedes=a["obs_id"])["reason"] == "supersedes_target_not_active"


def test_review_overlay_after_the_gap(env):
    m, E = env; attempt(E, "L", "I-K2", 4, 1000.0); attempt(E, "L", "I-K3", 0, 1001.0)
    assert E.estimate("L", K, now=1002.0)["needs_review"] is False and E.estimate("L", K, now=1001.0 + 8 * 86400)["needs_review"] is True


def test_deleting_the_source_event_recomputes_the_state(env):
    m, E = env; sid = m.r.create_session(); m.bind_session(sid, "L"); ev = m.add_event("L", sid, None, "turn", {"text": "my answer is 3", "attempt": ""}, 1.0)
    attempt(E, "L", "I-K1", 3, 1.0, source_event_id=ev); attempt(E, "L", "I-K3", 0, 2.0)
    assert E.misconceptions("L") and E.estimate("L", K)["n_eligible"] == 2
    with m.r.tx(): n = on_events_deleted(m.r, "L", [ev])
    assert n == 1 and E.misconceptions("L") == [] and E.estimate("L", K)["n_eligible"] == 1
    rows = m.r.q("SELECT status, answer, outcome FROM edu_observations WHERE source_event_id=?", (ev,)); assert rows == [("deleted", None, None)]
    assert attempt(E, "L", "I-K1", 3, 1.0, source_event_id=ev, key="L:I-K1:1.0:independent")["action"] == "duplicate"      # a replay cannot resurrect the erased observation


def test_delete_observation_and_learner_erasure(env):
    m, E = env; o = attempt(E, "L", "I-K2", 4, 1.0); attempt(E, "L2", "I-K2", 4, 1.0)
    assert E.delete_observation("L", o["obs_id"]) and E.estimate("L", K)["state"] == "unassessed"
    with m.r.tx(): delete_learner_rows(m.r, "L2")
    assert E.estimate("L2", K)["state"] == "unassessed"


def test_ownership_and_authorisation():
    repo = Repo("sqlite", ":memory:"); m = MemoryStore(repo, enforce=True); E = EduStore(m, CUR)
    alice, bob = Principal("a", frozenset({"A"})), Principal("b", frozenset({"B"}))
    assert E.observe("A", concept_id=K, outcome="correct", idem_key="1", actor=alice)["action"] == "recorded"
    with pytest.raises(AuthError): E.observe("A", concept_id=K, outcome="correct", idem_key="2", actor=bob)
    with pytest.raises(AuthError): E.estimate("A", K, actor=bob)
    assert E.estimate("B", K, actor=bob)["state"] == "unassessed"
    sid = repo.create_session(); m.bind_session(sid, "B", bob); ev = m.add_event("B", sid, None, "turn", {"text": "x", "attempt": ""}, 1.0, actor=bob)
    with pytest.raises(OwnershipError): E.observe("A", concept_id=K, outcome="correct", idem_key="3", source_event_id=ev, actor=alice)      # another learner's event cannot be the source


def test_state_snapshot_digest_is_stable_and_changes_with_evidence(env):
    m, E = env; attempt(E, "L", "I-K2", 4, 1.0); a = E.snapshot("L", [K])["digest"]; assert a == E.snapshot("L", [K])["digest"]
    attempt(E, "L", "I-K3", 8, 2.0); assert E.snapshot("L", [K])["digest"] != a


def test_derive_state_is_pure():
    o = lambda i, out, a="independent": {"obs_id": f"o{i}", "item_id": f"I{i}", "outcome": out, "assistance": a, "observed_at": float(i), "created_at": float(i), "misconception_id": None, "kind": "attempt"}
    assert derive_state("c", [o(1, "correct"), o(2, "correct")])["state"] == "demonstrated" and derive_state("c", [o(1, "incorrect"), o(2, "incorrect")])["state"] == "struggling"


# ---- M22.1: the PUBLIC erasure paths (Codex M22-C hold) -----------------------------------------------------------------------------------------
def _two_attempts(m, E):
    sid = m.r.create_session(); m.bind_session(sid, "L"); ev = m.add_event("L", sid, None, "turn", {"text": "my answer is 3", "attempt": ""}, 1.0)
    attempt(E, "L", "I-K1", 3, 1.0, source_event_id=ev); attempt(E, "L", "I-K3", 0, 2.0)
    assert E.misconceptions("L") and E.estimate("L", K)["n_eligible"] == 2
    return sid, ev


def _assert_erased(m, E, ev):
    assert not m.r.q("SELECT 1 FROM mem_events WHERE event_id=?", (ev,))
    assert E.misconceptions("L") == [] and E.estimate("L", K)["n_eligible"] == 1
    assert m.r.q("SELECT status, answer, outcome, misconception_id FROM edu_observations WHERE source_event_id=?", (ev,)) == [("deleted", None, None, None)]


def test_public_delete_interaction_tombstones_the_observation(env):
    from edumas.memory.lifecycle import MemoryLifecycle
    m, E = env; sid, ev = _two_attempts(m, E)
    rep = MemoryLifecycle(m).delete_interaction("L", ev)
    assert rep["source_turns_erased"] == 1 and rep["edu_observations_erased"] == 1; _assert_erased(m, E, ev)
    with pytest.raises(OwnershipError): attempt(E, "L", "I-K1", 3, 1.0, source_event_id=ev, key="L:I-K1:1.0:independent")      # the erased turn can no longer be cited as a source
    assert attempt(E, "L", "I-K1", 3, 1.0, key="L:I-K1:1.0:independent")["action"] == "duplicate"      # and the same assessment key cannot recreate the observation


def test_public_delete_session_tombstones_the_observation(env):
    from edumas.memory.lifecycle import MemoryLifecycle
    m, E = env; sid, ev = _two_attempts(m, E)
    rep = MemoryLifecycle(m).delete_session("L", sid)
    assert rep["edu_observations_erased"] == 1; _assert_erased(m, E, ev)


def test_public_delete_learner_removes_every_observation(env):
    from edumas.memory.lifecycle import MemoryLifecycle
    m, E = env; _two_attempts(m, E)
    MemoryLifecycle(m).delete_learner("L")
    assert m.r.q("SELECT COUNT(*) FROM edu_observations WHERE learner_id='L'")[0][0] == 0 and E.estimate("L", K)["state"] == "unassessed"


def test_deleting_one_turn_leaves_other_turns_and_learners_untouched(env):
    from edumas.memory.lifecycle import MemoryLifecycle
    m, E = env; sid, ev = _two_attempts(m, E); attempt(E, "L2", "I-K1", 3, 1.0)
    MemoryLifecycle(m).delete_interaction("L", ev)
    assert E.estimate("L", K)["n_eligible"] == 1 and E.estimate("L2", K)["n_eligible"] == 1
