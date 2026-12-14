"""EXPERIMENTAL M4.2: durable episodic indexing at every persistence boundary, unified lifecycle deletion across every context path (incl. session history
and switching memory strategies), immutable-evidence safety. Deterministic embeddings, in-process Qdrant (no semantic or physical-erasure claim)."""
import asyncio, json, time
from memtext import has, gloss
import pytest
from qdrant_client import QdrantClient
from edumas import memtemporal as T
from edumas.auth import Principal
from edumas.memory.arms import arm_context, _render
from edumas.memory.baselines import RawIndex
from edumas.memory.episodic_index import pid
from edumas.memory.extract import candidates_from_run
from edumas.memory.index import MemoryIndex
from edumas.memory.lifecycle import MemoryLifecycle, ERASED
from edumas.memory.store import MemoryStore
from edumas.memory.temporal41 import TemporalEpisodic
from edumas.memory.temporal42 import TemporalEpisodic42
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM as Emb

P = Principal("p", frozenset({"A", "B"}))


import os, uuid


@pytest.fixture(params=["sqlite", "postgres"])
def W(request, monkeypatch):
    for k in ("EDUMAS_M4", "EDUMAS_M41", "EDUMAS_M42"): monkeypatch.setenv(k, "1")
    if request.param == "postgres":
        dsn = os.environ.get("EDUMAS_TEST_PG_DSN")
        if not dsn: pytest.skip("no EDUMAS_TEST_PG_DSN")
        schema = "m42t_" + uuid.uuid4().hex[:10]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", schema); repo = Repo("postgres", dsn=dsn)
        def _drop():
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'); repo.conn.commit()
            except Exception: pass
        request.addfinalizer(_drop)
    else: repo = Repo("sqlite", ":memory:")
    repo.migrate_receipts(); st = MemoryStore(repo, enforce=True); qc = QdrantClient(location=":memory:")
    ep42 = TemporalEpisodic42(st, Emb(), client=qc, collection="ep42"); ep41 = TemporalEpisodic(st, Emb(), client=qc, collection="ep41")
    raw = RawIndex("", Emb(), st, collection="raw", client=qc); m3i = MemoryIndex("", Emb(), st, collection="m3", client=qc)
    return {"repo": repo, "st": st, "qc": qc, "ep42": ep42, "ep41": ep41, "raw": raw, "m3i": m3i}


def turn(W, learner, sid, text, day, run=None, writer="m42", reply=None):
    """One learner turn as the service records it: session transcript (user + assistant), mem_events, the arm's memory writes."""
    st, r = W["st"], W["repo"]; ts = T.T0 + day * 86400; run = run or f"run_{learner}_{day}_{abs(hash(text)) % 10**6}"
    r.x("INSERT INTO runs(run_id, session_id, status, created_at, response_json) VALUES(?,?,?,?,?)", (run, sid, "completed", ts, json.dumps({"answer": reply or "ok"})))
    r.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (run + "_u", sid, "user", text, run, ts)); r.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (run + "_a", sid, "assistant", reply or "ok", run, ts + 0.001))
    e = st.add_event(learner, sid, run, "turn", {"text": text, "attempt": ""}, ts, actor=P)
    epi = W["ep42"] if writer == "m42" else W["ep41"]
    asyncio.run(epi.add_turn(learner, e, text, ts, actor=P))
    for c in candidates_from_run({"text": text}, {}, "completed", e, run, ts): st.apply(learner, c, now=ts, actor=P, ordered=(writer == "m42"))
    asyncio.run(W["raw"].add_turn(learner, e, "student", text, ts, sid))
    return e, run


def session(W, learner):
    sid = W["repo"].create_session(); W["st"].bind_session(sid, learner, P); return sid


def ctx(W, arm, learner, sid, text):
    epi = {"m41": W["ep41"], "m42": W["ep42"]}.get(arm)
    if arm == "m42": asyncio.run(W["ep42"].index.sync())
    for _ in range(3):
        if not asyncio.run(W["m3i"].sync()).get("done"): break
    out = asyncio.run(arm_context(arm, W["st"], W["m3i"], W["raw"] if arm == "m2plus" else None, ExactTok(), learner, sid, {"text": text}, [], "q", P, budget_tokens=600, episodic=epi))
    return _render(out["blocks"]) if arm in ("m3", "m41", "m42") else "\n".join(b for b in out["blocks"].values() if b)


def history(W, sid): return " ".join(c for _, c in W["repo"].q("SELECT role, content FROM messages WHERE session_id=?", (sid,)))


def all_paths(W, learner, sids, q):
    return {a: ctx(W, a, learner, sids[0], q) for a in ("m1", "m2plus", "m3", "m41", "m42")} | {f"history_{i}": history(W, s) for i, s in enumerate(sids)}


# ------------------------------------------------------------------ durability at each persistence boundary
def _points(W, learner="A"): return W["ep42"].index.count_learner(learner)


def test_failure_before_db_commit_leaves_nothing_and_retry_succeeds(W, monkeypatch):
    sid = session(W, "A"); ep = W["ep42"]; calls = {"n": 0}
    orig = ep.index.enqueue
    def boom(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1: raise RuntimeError("crash before commit")
        return orig(*a, **k)
    monkeypatch.setattr(ep.index, "enqueue", boom)
    e = W["st"].add_event("A", sid, "r1", "turn", {"text": "I keep mixing up moles and molarity in chemistry."}, T.T0, actor=P)
    with pytest.raises(RuntimeError): asyncio.run(ep.add_turn("A", e, "I keep mixing up moles and molarity in chemistry.", T.T0, actor=P))
    assert W["repo"].q("SELECT COUNT(*) FROM mem_episodes WHERE learner_id='A'")[0][0] == 0      # atomic: rows and outbox rolled back together
    asyncio.run(ep.add_turn("A", e, "I keep mixing up moles and molarity in chemistry.", T.T0, actor=P)); asyncio.run(ep.index.sync())
    assert _points(W) == 1 and "molarity" in ctx(W, "m42", "A", sid, "moles molarity chemistry")


def test_after_commit_before_dispatch_a_new_worker_completes_the_work(W):
    sid = session(W, "A"); e, _ = turn(W, "A", sid, "I keep mixing up moles and molarity in chemistry.", 0)
    assert _points(W) == 0 and W["repo"].q("SELECT COUNT(*) FROM mem_index_outbox WHERE op='ep_upsert' AND status='pending'")[0][0] == 1
    from edumas.memory.episodic_index import EpisodicIndex
    fresh = EpisodicIndex(W["st"], Emb(), W["qc"], "ep42"); asyncio.run(fresh.sync())      # "process restart": a different worker drains the durable outbox
    assert _points(W) == 1


@pytest.mark.parametrize("stage", ["before_dispatch", "during_dispatch", "after_external_success"])
def test_crash_at_each_dispatch_stage_is_retried_without_loss_or_duplicates(W, stage):
    sid = session(W, "A"); turn(W, "A", sid, "I keep mixing up moles and molarity in chemistry.", 0)
    ep = W["ep42"]; hit = {"n": 0}
    def fault(s, eid):
        if s == stage and hit["n"] == 0: hit["n"] += 1; raise RuntimeError("crash at " + s)
    ep.index.fault = fault; st1 = asyncio.run(ep.index.sync()); ep.index.fault = None
    assert st1["failed"] == 1
    if stage == "after_external_success": assert _points(W) == 1      # the external write landed, the local acknowledgement did not
    st2 = asyncio.run(ep.index.sync())
    assert st2["done"] == 1 and _points(W) == 1      # version-specific point id: the retry overwrites the same point, never duplicates
    assert W["repo"].q("SELECT status FROM mem_index_outbox WHERE op='ep_upsert'")[0][0] == "done"
    assert "molarity" in ctx(W, "m42", "A", sid, "moles molarity chemistry")


def test_codex_lost_index_write_is_retried_and_missing_points_are_repaired(W):
    sid = session(W, "A"); turn(W, "A", sid, "My ornithology field notes are about wading birds and their beaks.", 0)
    asyncio.run(W["ep42"].index.sync(fail_once=True)); asyncio.run(W["ep42"].index.sync())
    assert "ornithology" in ctx(W, "m42", "A", sid, "ornithology wading birds")
    from qdrant_client.models import PointIdsList
    eid = W["repo"].q("SELECT episode_id FROM mem_episodes WHERE learner_id='A' AND text<>''")[0][0]
    W["qc"].delete("ep42", points_selector=PointIdsList(points=[pid(eid, 1)]))      # external loss after acknowledgement
    assert _points(W) == 0 and W["ep42"].index.repair_missing("A") == 1
    asyncio.run(W["ep42"].index.sync()); assert _points(W) == 1


def test_deletion_between_prepare_and_dispatch_never_writes(W):
    sid = session(W, "A"); turn(W, "A", sid, "I keep mixing up moles and molarity in chemistry.", 0)
    eid = W["repo"].q("SELECT episode_id FROM mem_episodes WHERE learner_id='A' AND text<>''")[0][0]; lc = MemoryLifecycle(W["st"], episodic=W["ep42"])
    W["ep42"].index.fault = lambda s, e: lc.delete_unit("A", eid, actor=P) if s == "before_dispatch" else None
    asyncio.run(W["ep42"].index.sync()); W["ep42"].index.fault = None; asyncio.run(W["ep42"].index.sync())
    assert _points(W) == 0 and "molarity" not in ctx(W, "m42", "A", sid, "moles molarity chemistry")


def test_correction_after_external_success_before_ack_removes_the_point(W):
    sid = session(W, "A"); turn(W, "A", sid, "I keep mixing up moles and molarity in chemistry.", 0)
    eid = W["repo"].q("SELECT episode_id FROM mem_episodes WHERE learner_id='A' AND text<>''")[0][0]; lc = MemoryLifecycle(W["st"], episodic=W["ep42"])
    W["ep42"].index.fault = lambda s, e: lc.delete_unit("A", eid, actor=P) if s == "after_external_success" else None
    asyncio.run(W["ep42"].index.sync()); W["ep42"].index.fault = None
    assert _points(W) == 0      # acknowledge() found the version unauthorized and deleted the point before resolving the intent


def test_learner_deletion_concurrent_with_dispatch_and_delayed_stale_write(W):
    sid = session(W, "A"); turn(W, "A", sid, "I keep mixing up moles and molarity in chemistry.", 0); turn(W, "A", sid, "My seismology practical moved to next Tuesday.", 1)
    lc = MemoryLifecycle(W["st"], episodic=W["ep42"], raw_index=W["raw"])
    W["ep42"].index.fault = lambda s, e: lc.delete_learner("A", actor=P) if s == "during_dispatch" and not W["st"].erasure_state("A") else None
    asyncio.run(W["ep42"].index.sync()); W["ep42"].index.fault = None
    from qdrant_client.models import PointStruct
    W["qc"].upsert("ep42", points=[PointStruct(id=pid("ep_stale", 1), vector=[0.1] * len(asyncio.run(Emb().embed(["x"]))[0]), payload={"learner_id": "A", "episode_id": "ep_stale", "version": 1, "ts": 0})])      # a paused worker's delayed write
    rep = asyncio.run(lc.complete_index_erasure("A", mem_index=W["m3i"]))
    assert _points(W) == 0 and rep["residual_vectors"] == 0
    assert W["raw"].count_learner("A") == 0


def test_codex_learner_erasure_leaves_no_episode_vectors_and_certifies_the_namespace(W):
    sid = session(W, "A"); turn(W, "A", sid, "I keep mixing up P waves and S waves in seismology.", 0); asyncio.run(W["ep42"].index.sync())
    assert _points(W) == 1
    lc = MemoryLifecycle(W["st"], episodic=W["ep42"], raw_index=W["raw"]); lc.delete_learner("A", actor=P)
    rep = asyncio.run(lc.complete_index_erasure("A", mem_index=W["m3i"]))
    assert _points(W) == 0 and rep["complete"] is True
    assert ("ep42", "episodic") in set(W["repo"].q("SELECT collection, kind FROM mem_index_namespaces WHERE learner_id='A'"))


# ------------------------------------------------------------------ lifecycle deletion across every context path
MIXED = "I like worked examples, and my chemistry lab report is due Thursday the 4th."


@pytest.mark.parametrize("writer", ["m41", "m42"])
def test_fact_deletion_no_path_resurfaces_including_strategy_switch_and_other_session(W, writer):
    s1, s2 = session(W, "A"), session(W, "A")
    e, run = turn(W, "A", s1, MIXED, 0, writer=writer, reply="Noted: lab report Thursday.")
    turn(W, "A", s1, "I keep mixing up moles and molarity.", 1, writer=writer, reply="Your chemistry lab report is due Thursday, so let's review moles.")      # same-session restatement
    W["repo"].x("INSERT INTO outbound_evidence VALUES(?,?,?,?,?,?,?,?,?,?)", ("att9", "run_derived", "teaching", "teaching", "h", 1, "[]", json.dumps([{"id": e, "version": 0}]), json.dumps({"m": "prompt with lab report Thursday"}), 0))
    W["repo"].x("INSERT INTO runs(run_id, session_id, status, created_at, response_json) VALUES('run_derived', ?, 'completed', ?, ?)", (s2, T.T0 + 2 * 86400, json.dumps({"answer": "Remember your report on Thursday."})))
    W["repo"].x("INSERT INTO messages VALUES('md_u', ?, 'user', ?, 'run_derived', ?)", (s2, "what is due?", T.T0 + 2 * 86400)); W["repo"].x("INSERT INTO messages VALUES('md_a', ?, 'assistant', 'Remember your report on Thursday.', 'run_derived', ?)", (s2, T.T0 + 2 * 86400 + 1))
    lc = MemoryLifecycle(W["st"], episodic=W["ep42"], raw_index=W["raw"])
    fid = W["ep42"].facts.find("A", "chemistry lab report")[0]["fact_id"]
    rep = lc.delete_unit("A", fid, actor=P)
    paths = all_paths(W, "A", [s1, s2], "When is my chemistry lab report due? How do I like explanations?")
    leaked = {k: v for k, v in paths.items() if "thursday" in v.lower()}
    assert leaked == {}, leaked
    assert "worked examples" in paths["history_0"] and has(paths["m42"], "pref.style=example") and "molarity" in paths[writer]      # unrelated, separable information preserved (episodes are read from the writer's index)
    assert rep["derived_runs"] == 1 and rep["restatements_redacted"] >= 1 and rep["logical_non_delivery"].startswith("immediate")
    assert json.loads(W["repo"].q("SELECT response_json FROM runs WHERE run_id=?", (run,))[0][0])["erased"] is True      # idempotent replay cache
    assert "Thursday" not in W["repo"].q("SELECT report_json FROM mem_deletions")[0][0]      # the audit row holds no deleted content
    assert W["repo"].q("SELECT body_json FROM outbound_evidence WHERE attempt_id='att9'")[0][0] is not None      # immutable evidence untouched (and disclosed)


def test_unseparable_span_fails_conservatively_whole_turn(W):
    s1 = session(W, "A"); e, run = turn(W, "A", s1, "I like worked examples, and my chemistry lab report is due Thursday the 4th.", 0)
    W["repo"].x("UPDATE messages SET content='Lab report THURSDAY!! examples pls' WHERE msg_id=?", (run + "_u",))      # transcript text differs from the stored span
    fid = W["ep42"].facts.find("A", "chemistry lab report")[0]["fact_id"]
    MemoryLifecycle(W["st"], episodic=W["ep42"]).delete_unit("A", fid, actor=P)
    assert W["repo"].q("SELECT content FROM messages WHERE msg_id=?", (run + "_u",))[0][0] == ERASED


def test_interaction_deletion_reopens_what_it_superseded_as_uncertain(W):
    s1 = session(W, "A"); turn(W, "A", s1, "My maths exam is on Friday the 12th.", 0); e2, _ = turn(W, "A", s1, "Update: my maths exam moved to Monday the 15th.", 3)
    MemoryLifecycle(W["st"], episodic=W["ep42"]).delete_interaction("A", e2, actor=P)
    t = ctx(W, "m42", "A", s1, "When is my maths exam?")
    assert "Monday" not in t and any("Friday" in ln and "UNCERTAIN" in ln for ln in t.splitlines())


def test_session_deletion_keeps_other_sessions(W):
    s1, s2 = session(W, "A"), session(W, "A")
    turn(W, "A", s1, "My biology test is on Tuesday.", 0); turn(W, "A", s2, "My physics quiz is on Friday.", 1)
    MemoryLifecycle(W["st"], episodic=W["ep42"], raw_index=W["raw"]).delete_session("A", s1, actor=P)
    p = all_paths(W, "A", [s1, s2], "When are my biology test and physics quiz?")
    assert not any("biology" in v.lower() for v in p.values()) and "physics quiz" in p["m42"] and "Friday" in p["history_1"]


def test_preference_deletion_from_mixed_turn_keeps_fact_and_text(W):
    s1 = session(W, "A"); turn(W, "A", s1, "I like visual explanations, and my statistics exam is on Thursday the 18th.", 0)
    it = [i for i in W["st"]._items("A", ("active",)) if i["key"] == "pref.style"][0]
    MemoryLifecycle(W["st"], episodic=W["ep42"], raw_index=W["raw"]).delete_unit("A", it["item_id"], actor=P)
    p = all_paths(W, "A", [s1], "When is my statistics exam? How should you explain?")
    assert not any("visual" in v.lower() for v in p.values()), {k: v for k, v in p.items() if "visual" in v.lower()}
    assert "statistics exam: Thursday" in p["m42"] and "statistics exam" in p["history_0"] and "statistics exam" in p["m1"]


def test_lifecycle_requires_authorization_and_isolates_learners(W):
    s1 = session(W, "A"); turn(W, "A", s1, "My art exam is on Friday.", 0); sB = session(W, "B"); turn(W, "B", sB, "My art exam is on Monday.", 0)
    from edumas.auth import AuthError
    with pytest.raises(AuthError): MemoryLifecycle(W["st"], episodic=W["ep42"]).delete_learner("A", actor=Principal("x", frozenset({"B"})))
    MemoryLifecycle(W["st"], episodic=W["ep42"]).delete_learner("A", actor=P)
    assert "art exam: Monday" in ctx(W, "m42", "B", sB, "When is my art exam?")


def test_m42_disabled_by_default(W, monkeypatch):
    s1 = session(W, "A"); monkeypatch.delenv("EDUMAS_M42")
    with pytest.raises(PermissionError): asyncio.run(arm_context("m42", W["st"], None, None, ExactTok(), "A", s1, {"text": "x"}, [], "r", P, episodic=W["ep42"]))
    from edumas import armctl
    from edumas.memory.arms import ARMS
    assert "m42" not in ARMS and all(armctl.resolve(a).memory != "m42" for a in ("A0", "A1", "A2", "A3", "A4"))


def test_no_hidden_calls_and_budget(W):
    class C(Emb):
        n = 0
        async def embed(self, texts, purpose="unspecified"): C.n += 1; return await super().embed(texts, purpose)
    W["ep42"].llm = C(); W["ep42"].index.llm = W["ep42"].llm
    s1 = session(W, "A")
    for i in range(6): turn(W, "A", s1, f"My subject{i} exam is on Friday the {i + 1}th. I keep confusing topic{i} with topic{i + 1} in class.", i)
    asyncio.run(W["ep42"].index.sync()); n_sync = C.n
    assert n_sync <= 7      # one batched request per turn (+ at most one dimension probe)
    for b in (40, 120, 600):
        out = asyncio.run(arm_context("m42", W["st"], None, None, ExactTok(), "A", s1, {"text": "When are my exams and what do I confuse?"}, [], "r", P, budget_tokens=b, episodic=W["ep42"]))
        assert out["stats"]["tokens_exact"] <= b
    assert C.n - n_sync == 3      # exactly one episodic query embedding per context construction
