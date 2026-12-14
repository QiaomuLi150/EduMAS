"""EXPERIMENTAL M4.3 (M18-B): unified temporal rule (preferences + facts), bounded generic attribute facts, EduMAS-wide erasable audit payloads + migration."""
import asyncio, hashlib, json, os, uuid
import pytest
from qdrant_client import QdrantClient
from edumas.auth import Principal
from edumas.memory.arms import arm_context, _render
from edumas.memory.extract import candidates_from_run
from edumas.memory.facts43 import extract_facts43
from edumas.memory.lifecycle import MemoryLifecycle
from edumas.memory.store import MemoryStore
from edumas.memory.temporal43 import TemporalEpisodic43
from edumas.memory.temporal_state import decide
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM as Emb

P = Principal("p", frozenset({"L", "B"})); NOW = 1_790_000_000


def _repo(backend, request, monkeypatch):
    if backend == "postgres":
        dsn = os.environ.get("EDUMAS_TEST_PG_DSN")
        if not dsn: pytest.skip("no EDUMAS_TEST_PG_DSN")
        sch = "m43t_" + uuid.uuid4().hex[:10]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); repo = Repo("postgres", dsn=dsn)
        def _drop():
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{sch}" CASCADE'); repo.conn.commit()
            except Exception: pass
        request.addfinalizer(_drop); return repo
    return Repo("sqlite", ":memory:")


@pytest.fixture(params=["sqlite", "postgres"])
def W(request, monkeypatch):
    monkeypatch.setenv("EDUMAS_M43", "1")
    repo = _repo(request.param, request, monkeypatch); repo.migrate_receipts(); st = MemoryStore(repo, enforce=True)
    return st, TemporalEpisodic43(st, Emb(), client=QdrantClient(location=":memory:"), collection="ep43")


def seed(st, ep, learner, turns):
    sid = st.r.create_session(); st.bind_session(sid, learner, P)
    for i, (ago, t) in enumerate(turns):
        e = st.add_event(learner, sid, f"{learner}r{i}", "turn", {"text": t}, NOW - ago, actor=P); asyncio.run(ep.add_turn(learner, e, t, NOW - ago, actor=P))
        for c in candidates_from_run({"text": t}, {}, "completed", e, f"{learner}r{i}", NOW - ago): st.apply(learner, c, now=NOW - ago, actor=P)
    asyncio.run(ep.index.sync()); return sid


def ctx(st, ep, learner, sid, q):
    return _render(asyncio.run(arm_context("m43", st, None, None, ExactTok(), learner, sid, {"text": q}, [], "q", P, episodic=ep))["blocks"])


# ---------------- unified temporal rule
def test_rule_table():
    same = lambda a, b: a == b
    assert decide(None, {"observed_at": 1}, same) == "new"
    assert decide({"observed_at": 5, "value": "a"}, {"observed_at": 9, "value": "b"}, same) == "supersede"
    assert decide({"observed_at": 9, "value": "a"}, {"observed_at": 5, "value": "b"}, same) == "historical"
    assert decide({"observed_at": 9, "value": "a"}, {"observed_at": 5, "value": "a"}, same) == "reinforce_historical"
    assert decide({"observed_at": 5, "value": "a", "explicit": False}, {"observed_at": 5, "value": "b", "explicit": True}, same) == "supersede"
    assert decide({"observed_at": 5, "value": "a", "arrival": 2}, {"observed_at": 5, "value": "b", "arrival": 1}, same) == "historical"
    assert decide({"observed_at": 5, "value": "a", "arrival": 1, "source": "e2"}, {"observed_at": 5, "value": "b", "arrival": 1, "source": "e1"}, same) == "historical"


def test_atg_c10_out_of_order_preference_kept_as_history(W):
    st, ep = W; sid = seed(st, ep, "L", [(50, "I prefer short explanations."), (500, "I prefer detailed explanations.")])
    t = ctx(st, ep, "L", sid, "Explain acceleration.")
    assert "short" in t and "detailed" not in t
    hist = st.r.q("SELECT value_json, status, valid_until FROM mem_items WHERE learner_id='L' AND key='pref.length' AND status='superseded'")
    assert hist and "detailed" in hist[0][0] and hist[0][2] == NOW - 50      # recorded as history, valid until the newer observation


def test_atg_unseen_b_out_of_order_role_with_abbreviation(W):
    st, ep = W; sid = seed(st, ep, "L", [(30, "My tutor is Dr. Patel."), (400, "My tutor is Dr. Kim.")])
    t = ctx(st, ep, "L", sid, "Who is my tutor?"); assert "Patel" in t and "Kim" not in t


def test_atg_unseen_c_generic_attribute_correction(W):
    st, ep = W; sid = seed(st, ep, "L", [(300, "My graphing calculator is a TI-84."), (100, "Correction: my graphing calculator is a Casio fx-991EX.")])
    t = ctx(st, ep, "L", sid, "Which graphing calculator do I use?"); assert "Casio" in t and "TI-84" not in t
    h = ctx(st, ep, "L", sid, "What graphing calculator did I originally have?"); assert any("TI-84" in ln and "SUPERSEDED" in ln for ln in h.splitlines())


def test_generic_identity_is_exact_never_similarity(W):
    st, ep = W; seed(st, ep, "L", [(300, "My calculator is a Sharp EL-W516."), (100, "My graphing calculator is a TI-84.")])
    fs = {(f["subject"], f["status"]) for f in ep.facts.facts("L", ("active", "uncertain", "superseded"))}
    assert ("calculator", "active") in fs and ("graphing calculator", "active") in fs


def test_generic_grammar_boundaries():
    for t in ["My head is sore.", "My brother is a doctor.", "My plan is to revise.", "My calculator is broken.", "My exam is on Friday.", "Is my calculator a TI-84?"]:
        assert not [f for f in extract_facts43(t) if f["type"] == "attribute"], t


def test_repeated_and_equal_time_observations(W):
    st, ep = W; sid = seed(st, ep, "L", [(100, "My favourite subject is chemistry."), (100, "Actually, my favourite subject is physics."), (90, "My favourite subject is physics.")])
    live = [f for f in ep.facts.facts("L", ("active",)) if f["subject"] == "favourite subject"]
    assert len(live) == 1 and live[0]["value"] == "physics" and live[0]["supports"] == 2


def test_temporary_override_and_reversion_unchanged(W):
    st, ep = W; sid = seed(st, ep, "L", [(100, "I prefer short explanations.")])
    assert "short" not in ctx(st, ep, "L", sid, "Just this time, go into full detail. Explain torque.")
    assert "short" in ctx(st, ep, "L", sid, "Explain torque.")


# ---------------- erasable audit payloads
def _run_with_outbound(st, sid, run, text, monkeypatch):
    monkeypatch.setenv("EDUMAS_AUDIT_PAYLOADS", "1"); monkeypatch.setenv("EDUMAS_RECORD_PROMPTS", "1")
    st.r.x("INSERT INTO runs(run_id, session_id, status, created_at) VALUES(?,?,'completed',?)", (run, sid, NOW))
    att = {"attempt_id": "at_" + run, "node": "teaching", "role": "teaching", "outbound": {"request_sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(text),
           "message_sha256": [hashlib.sha256(text.encode()).hexdigest()[:16]], "memory_refs": [], "body": [{"role": "user", "content": text}], "_messages": [text]}}
    st.r.record_inference(run, [att]) if False else None
    from edumas import audit_payloads as AP
    AP.migrate(st.r)
    with st.r.tx():
        com, body = AP.record_outbound(st.r, run, att)
        st.r.x("INSERT INTO outbound_evidence VALUES(?,?,?,?,?,?,?,?,?,?)", (att["attempt_id"], run, "teaching", "teaching", att["outbound"]["request_sha256"], len(text), com, "[]", body, NOW))
    return att


def test_payload_mode_keeps_metadata_immutable_and_content_erasable(W, monkeypatch):
    st, ep = W; sid = seed(st, ep, "L", [(100, "My chemistry lab report is due Thursday the 4th.")])
    text = "My chemistry lab report is due Thursday the 4th."
    _run_with_outbound(st, sid, "runX", text, monkeypatch)
    row = st.r.q("SELECT body_json, message_sha256_json FROM outbound_evidence WHERE attempt_id='at_runX'")[0]
    assert row[0] is None and hashlib.sha256(text.encode()).hexdigest()[:16] not in row[1] and "hmac_session" in row[1]      # no content, no plain commitment
    assert st.r.q("SELECT COUNT(*) FROM content_payloads WHERE kind='outbound_body' AND run_id='runX'")[0][0] == 1
    MemoryLifecycle(st, episodic=ep).delete_learner("L", actor=P)
    assert st.r.q("SELECT COUNT(*) FROM content_payloads WHERE session_id=?", (sid,))[0][0] == 0      # bodies AND the session HMAC key (crypto-shredding)
    er = st.r.q("SELECT kind FROM content_erasures WHERE session_id=?", (sid,)); assert {k for (k,) in er} >= {"outbound_body", "session_hmac_key"}
    with pytest.raises(Exception): st.r.x("DELETE FROM content_erasures")      # the erasure log is immutable
    st.r.conn.rollback() if st.r.backend == "postgres" else None


def test_payload_body_provenance_invalidates_derived_reply(W, monkeypatch):
    st, ep = W; sid = seed(st, ep, "L", [(100, "My geology exam is on Friday the 19th.")])
    _run_with_outbound(st, sid, "runD", "history: My geology exam is on Friday the 19th. question: plan revision", monkeypatch)
    st.r.x("INSERT INTO messages VALUES('mD', ?, 'assistant', 'Plan three sessions before then.', 'runD', ?)", (sid, NOW + 1))
    st.r.x("INSERT INTO artifacts(artifact_id, run_id, session_id, node, role, artifact_type, content_hash, status, generation, payload_json, created_at) VALUES('arD','runD',?,'teaching','teaching','answer','h','ok',1,?,?)",
           (sid, json.dumps({"text": "geology exam Friday 19th"}), NOW + 1))
    rep = MemoryLifecycle(st, episodic=ep).delete_unit("L", ep.facts.find("L", "geology exam")[0]["fact_id"], actor=P)
    assert rep.get("derived_by_prompt_body") == 1 and st.r.q("SELECT content FROM messages WHERE msg_id='mD'")[0][0].startswith("[erased")
    assert st.r.q("SELECT COUNT(*) FROM content_payloads WHERE run_id='runD' AND kind='outbound_body'")[0][0] == 0
    assert json.loads(st.r.q("SELECT payload_json FROM artifacts WHERE artifact_id='arD'")[0][0]) == {"erased": True} and rep.get("artifacts_erased") == 1      # derived model output


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_migration_forward_and_rollback_on_isolated_db(backend, request, monkeypatch):
    repo = _repo(backend, request, monkeypatch); repo.migrate_receipts(); MemoryStore(repo, enforce=False)
    sid = repo.create_session()
    repo.x("INSERT INTO runs(run_id, session_id, status, created_at) VALUES('r1', ?, 'completed', 0)", (sid,))
    repo.x("INSERT INTO outbound_evidence VALUES('a1','r1','n','r','h',1,'[]','[]',?,0)", (json.dumps([{"content": "legacy prompt"}]),))
    from edumas import audit_payloads as AP
    f = AP.migrate_existing_bodies(repo); assert f["moved"] == 1 and repo.q("SELECT body_json FROM outbound_evidence")[0][0] is None
    with pytest.raises(Exception): repo.x("UPDATE outbound_evidence SET node='x'")      # immutability restored after the move
    repo.conn.rollback() if backend == "postgres" else None
    b = AP.migrate_existing_bodies(repo, rollback=True); assert b["moved"] == 1 and "legacy prompt" in repo.q("SELECT body_json FROM outbound_evidence")[0][0]
    with pytest.raises(Exception): repo.x("DELETE FROM outbound_evidence")
    repo.conn.rollback() if backend == "postgres" else None


def test_payload_mode_default_on_and_opt_out_is_legacy(W, monkeypatch):
    """M4.4 owner decision: payload mode is ON by default; EDUMAS_AUDIT_PAYLOADS=0 restores the legacy byte-identical path."""
    from edumas import audit_payloads as AP
    monkeypatch.delenv("EDUMAS_AUDIT_PAYLOADS", raising=False); assert AP.enabled()
    monkeypatch.setenv("EDUMAS_AUDIT_PAYLOADS", "0")
    assert not AP.enabled()
