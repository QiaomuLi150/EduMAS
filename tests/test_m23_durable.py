"""M23 durable educational turns: accept -> recoverable generation -> fenced, freshness-checked publication. Scripted provider behind the real LLM path (no live model). SQLite by default; real PostgreSQL when EDUMAS_TEST_PG_DSN is set."""
import asyncio, json
import pytest
from edumas.auth import Principal
from edumas.durable import FencedOut
from edumas.memory.lifecycle import MemoryLifecycle
from m14c_provider import Provider
from test_m14c_runtime import Stack, total_journal

LEARNER = "L_edu"; PR = Principal("p", frozenset({LEARNER}))
CTL = {"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p"}


@pytest.fixture
def estack(env, tmp_path, monkeypatch):
    for k, v in {"EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3"}.items(): monkeypatch.setenv(k, v)
    def make(provider=None, **kw):
        st = Stack(env, tmp_path, monkeypatch, provider or Provider(), **kw); st.sid = env.repo.create_session(); st.svc.memory.bind_session(st.sid, LEARNER, PR); return st
    return make


def submit(st, text, item=None, key=None, exposure=None):
    raw = {"text": text}
    if item: raw["edu"] = {"item_id": item, **({"exposure": exposure} if exposure else {})}
    return st.rt.submit(st.sid, raw, "E2", st.reserve(), st.lid, idempotency_key=key, principal=PR, arm="A5", controls=CTL)


def run(st, w, owner="w1"): return asyncio.run(st.rt.execute(st.rt.acquire(owner, w["wf_id"])))
def q(st, sql, *a): return st.repo.q(sql, a)
def obs(st): return q(st, "SELECT item_id, outcome, assistance, status, source_event_id FROM edu_observations WHERE learner_id=? ORDER BY observed_at, obs_id", LEARNER)
def mem(st): return st.svc._ensure_edu()[1]


def test_accept_commits_the_evidence_before_the_workflow_and_publication_delivers_once(estack):
    st = estack(); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1")
    o = obs(st); assert len(o) == 1 and o[0][:3] == ("I-N2", "incorrect", "independent") and o[0][4] is not None      # committed at acceptance, linked to the turn event
    assert q(st, "SELECT status FROM edu_accept")[0][0] == "accepted" and q(st, "SELECT status FROM edu_strategy")[0][0] == "planned" and st.provider.calls == []
    r = run(st, w); assert r["status"] == "completed"
    assert q(st, "SELECT status FROM edu_accept")[0][0] == "published" and q(st, "SELECT status FROM edu_strategy")[0][0] == "delivered"
    s = st.rt.status(w["wf_id"]); assert s["status"] == "succeeded" and s["result"]["answer"] and len(obs(st)) == 1
    assert st.svc._ensure_profile().pending(LEARNER, st.sid, PR)["item_id"] == "I-N2"      # the delivered hint defines interaction state


def test_resubmission_with_the_same_key_never_duplicates_state(estack):
    st = estack(); w1 = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); rid = w1["run_id"]
    w2 = st.rt.submit(st.sid, {"text": "I got 100 m/s^2", "edu": {"item_id": "I-N2"}}, "E2", st.reserve(), st.lid, idempotency_key="k1", principal=PR, arm="A5", controls=CTL)
    assert w2["wf_id"] == w1["wf_id"] and w2.get("replayed") and len(obs(st)) == 1 and q(st, "SELECT COUNT(*) FROM edu_strategy")[0][0] == 1 and q(st, "SELECT COUNT(*) FROM edu_accept")[0][0] == 1


def test_crash_between_evidence_commit_and_the_commit_point_is_repaired_by_resubmission(estack, monkeypatch):
    from edumas.edu import accept as A
    st = estack(); real = A.AcceptStore.put; calls = []
    def boom(self, *a, **k): calls.append(1); raise RuntimeError("crash before the commit point")
    monkeypatch.setattr(A.AcceptStore, "put", boom)
    with pytest.raises(RuntimeError): submit(st, "I got 100 m/s^2", item="I-N2", key="k1")
    assert len(obs(st)) == 1 and q(st, "SELECT COUNT(*) FROM edu_accept")[0][0] == 0 and q(st, "SELECT COUNT(*) FROM wf_workflows")[0][0] == 0      # the evidence was received and kept; no workflow exists
    monkeypatch.setattr(A.AcceptStore, "put", real); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1")
    assert len(obs(st)) == 1 and run(st, w)["status"] == "completed" and len(obs(st)) == 1 and q(st, "SELECT COUNT(*) FROM mem_events WHERE learner_id=? AND kind='turn'", LEARNER)[0][0] == 1


def test_worker_death_during_generation_recovers_without_a_second_observation(estack):
    p = Provider(block_at=1); st = estack(p); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); lease1 = st.rt.acquire("w1", w["wf_id"])
    async def die():
        t = asyncio.ensure_future(st.rt.execute(lease1)); await asyncio.sleep(0.3); assert len(p.calls) == 1 and not t.done(); t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(die()); assert len(obs(st)) == 1 and q(st, "SELECT status FROM edu_strategy")[0][0] == "planned"      # nothing delivered yet
    st.t[0] += 11; assert st.rt.recover()["requeued_or_dead"] == [w["wf_id"]]; p.block_at = None
    assert asyncio.run(st.rt.execute(st.rt.acquire("w2", w["wf_id"])))["status"] == "completed"
    assert len(obs(st)) == 1 and q(st, "SELECT status FROM edu_strategy")[0][0] == "delivered" and q(st, "SELECT COUNT(*) FROM edu_strategy")[0][0] == 1
    s = st.rt.status(w["wf_id"]); assert len(s["tickets"]) == 2 and total_journal(st, w["wf_id"]) == len(p.calls)      # the repeated model call is counted, never hidden
    cs = st.gov.status(st.cid); assert cs["used_attempts"] == len(p.calls) and cs["invariant_ok"]


def test_interaction_deleted_before_execution_publishes_nothing_and_erases_the_request_copies(estack):
    st = estack(); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); ev = q(st, "SELECT event_id FROM mem_events WHERE learner_id=?", LEARNER)[0][0]
    MemoryLifecycle(st.svc.memory).delete_interaction(LEARNER, ev, actor=PR)
    assert obs(st)[0][3] == "deleted" and q(st, "SELECT status FROM edu_accept")[0][0] == "erased" and "erased" in q(st, "SELECT raw_request_json FROM wf_admission")[0][0] and "100" not in q(st, "SELECT request_json FROM wf_workflows")[0][0]
    r = run(st, w); assert r["status"] == "failed" and st.provider.calls == []      # no provider call for an erased turn
    s = st.rt.status(w["wf_id"]); assert s["status"] == "failed" and not s["result"]["answer"] and "source_erased" in s["result"]["detail"]
    assert q(st, "SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0] == 0


def test_interaction_deleted_while_the_reply_is_being_generated_is_never_published(estack):
    p = Provider(block_at=1); st = estack(p); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); ev = q(st, "SELECT event_id FROM mem_events WHERE learner_id=?", LEARNER)[0][0]
    async def go():
        t = asyncio.ensure_future(st.rt.execute(st.rt.acquire("w1", w["wf_id"]))); await asyncio.sleep(0.3); assert len(p.calls) == 1
        MemoryLifecycle(st.svc.memory).delete_interaction(LEARNER, ev, actor=PR); p.gate.set(); return await t
    r = asyncio.run(go()); s = st.rt.status(w["wf_id"])
    assert s["status"] == "failed" and not s["result"]["answer"] and "source_erased" in s["result"]["detail"] and obs(st)[0][3] == "deleted"
    assert q(st, "SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0] == 0 and q(st, "SELECT COUNT(*) FROM messages WHERE role<>'user' AND content<>''")[0][0] == 0


def test_evidence_the_plan_cited_changes_during_generation_forces_a_replan_and_no_stale_publication(estack):
    p = Provider(block_at=1); st = estack(p)
    old = mem(st).observe(LEARNER, concept_id="phy.newton", item_id="I-N1", kind="attempt", outcome="incorrect", assistance="independent", misconception_id="mc.motion_needs_force", answer=8.0, observed_at=1.0, idem_key="old", actor=PR)["obs_id"]
    w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); cited = json.loads(q(st, "SELECT evidence_json FROM edu_accept")[0][0]); assert old in cited
    async def go():
        t = asyncio.ensure_future(st.rt.execute(st.rt.acquire("w1", w["wf_id"]))); await asyncio.sleep(0.3); assert len(p.calls) == 1
        mem(st).delete_observation(LEARNER, old, actor=PR); p.gate.set(); return await t
    assert asyncio.run(go())["status"] == "completed"
    kinds = [e["kind"] for e in st.repo.events(w["run_id"])]; assert "edu_stale_publication_rejected" in kinds and "edu_replanned" in kinds
    assert old not in json.loads(q(st, "SELECT evidence_json FROM edu_accept")[0][0]) and q(st, "SELECT replans FROM edu_accept")[0][0] == 1
    assert len(p.calls) >= 3 and total_journal(st, w["wf_id"]) == len(p.calls) and q(st, "SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0] == 1      # the regeneration is counted; one reply delivered
    assert [r for r in obs(st) if r[0] == "I-N1"][0][3] == "deleted"      # the deleted observation did not reappear through the recovered workflow


def test_the_learner_removing_the_turns_own_evidence_before_execution_ends_without_a_reply(estack):
    st = estack(); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); oid = q(st, "SELECT obs_id FROM edu_observations")[0][0]
    mem(st).delete_observation(LEARNER, oid, actor=PR)
    assert run(st, w)["status"] == "failed" and st.provider.calls == []
    again = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); assert again.get("replayed") and q(st, "SELECT status FROM edu_observations WHERE obs_id=?", oid)[0][0] == "deleted"      # replay cannot resurrect it


def test_learner_erasure_while_work_is_queued(estack):
    st = estack(); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1")
    MemoryLifecycle(st.svc.memory).delete_learner(LEARNER, actor=PR)
    assert q(st, "SELECT COUNT(*) FROM edu_observations")[0][0] == 0 and q(st, "SELECT COUNT(*) FROM edu_accept")[0][0] == 0 and "100" not in q(st, "SELECT request_json FROM wf_workflows")[0][0]
    r = run(st, w); assert r["status"] == "failed" and st.provider.calls == []


def test_a_zombie_worker_cannot_publish_personalization(estack):
    p = Provider(block_at=1); st = estack(p); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); lease1 = st.rt.acquire("w1", w["wf_id"])
    async def go():
        t1 = asyncio.ensure_future(st.rt.execute(lease1)); await asyncio.sleep(0.3); assert len(p.calls) == 1      # worker 1 is stuck inside the provider call
        st.t[0] += 11; assert st.rt.recover()["requeued_or_dead"] == [w["wf_id"]]; lease2 = st.rt.acquire("w2", w["wf_id"]); assert lease2.epoch == 2
        r2 = await st.rt.execute(lease2); p.gate.set(); r1 = await t1; return r1, r2
    r1, r2 = asyncio.run(go())
    assert r2["status"] == "completed" and r1["status"] != "completed"      # the zombie is fenced out at publication
    assert q(st, "SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0] == 1 and len(obs(st)) == 1
    assert q(st, "SELECT COUNT(*) FROM messages WHERE role<>'user' AND content<>''")[0][0] == 1      # exactly one logical reply


def test_unauthorized_principal_is_refused_at_submit_and_no_state_is_written(estack):
    st = estack(); other = Principal("intruder", frozenset({"someone_else"}))
    from edumas.auth import AuthError
    with pytest.raises(AuthError): st.rt.submit(st.sid, {"text": "I got 100 m/s^2", "edu": {"item_id": "I-N2"}}, "E2", st.reserve(), st.lid, idempotency_key="k9", principal=other, arm="A5", controls=CTL)
    from edumas.edu.learner_state import table_exists
    assert (not table_exists(st.repo) or obs(st) == []) and q(st, "SELECT COUNT(*) FROM wf_workflows")[0][0] == 0


def test_hybrid_episodic_memory_inside_a_durable_workflow_stays_unsupported(estack):
    st = estack(); w = submit(st, "I got 100 m/s^2", item="I-N2", key="k1"); run(st, w)
    ev = {e["kind"] for e in st.repo.events(w["run_id"])}; assert "memory_utilization" not in ev and not any(k.startswith("memory_") for k in ev)      # structured state only; no episodic retrieval, no encoder request


def test_p4_acknowledgement_and_verdict_survive_the_durable_path(estack, monkeypatch):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p4")
    st = estack(); w = submit(st, "thanks, see you later", key="c1")
    assert obs(st) == [] and q(st, "SELECT action FROM edu_strategy")[0][0] == "acknowledge"      # nothing is graded, nothing is offered
    r = run(st, w); assert r["status"] == "completed" and q(st, "SELECT status FROM edu_strategy")[0][0] == "delivered" and st.rt.status(w["wf_id"])["result"]["answer"]
    st2 = estack(); w2 = submit(st2, "I worked it out to 100 m/s^2, where did I go wrong?", item="I-N2", key="k9")
    assert [o[:3] for o in obs(st2)] == [("I-N2", "incorrect", "independent")]
    r2 = run(st2, w2); assert r2["status"] == "completed"
