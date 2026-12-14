"""M17-A: the EXACT independent reproducers (Codex M17-B m41_dev_probes.py; ATG M17-C controls) re-expressed against M4.2 with the defect expectation inverted.
Phrases, timestamps and queries are transcribed verbatim; where an M4.2 path differs (vectors are written by EpisodicIndex.sync, not add_turn), the
equivalent pause / failure point is used and stated."""
import asyncio, json
import pytest
from qdrant_client import QdrantClient
from edumas import memtemporal as T
from edumas.auth import Principal
from edumas.memory.arms import arm_context, _render
from edumas.memory.directives import stored_overridden
from edumas.memory.directives2 import overrides
from edumas.memory.lifecycle import MemoryLifecycle
from edumas.memory.scope import classify
from edumas.memory.store import MemoryStore
from edumas.memory.temporal42 import TemporalEpisodic42
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM as Emb

P = Principal("p", frozenset({"A", "L1"}))


@pytest.fixture
def m42(monkeypatch):
    monkeypatch.setenv("EDUMAS_M42", "1")
    st = MemoryStore(Repo("sqlite", ":memory:"), enforce=True); ep = TemporalEpisodic42(st, Emb(), client=QdrantClient(location=":memory:"), collection="ep42")
    return st, ep


def seed(st, ep, learner, texts, days=None):
    sid = st.r.create_session(); st.bind_session(sid, learner, P)
    from edumas.memory.extract import candidates_from_run
    for i, t in enumerate(texts):
        ts = T.T0 + (days[i] if days else i) * 86400; e = st.add_event(learner, sid, f"{learner}{i}", "turn", {"text": t}, ts, actor=P)
        asyncio.run(ep.add_turn(learner, e, t, ts, actor=P))
        for c in candidates_from_run({"text": t}, {}, "completed", e, f"{learner}{i}", ts): st.apply(learner, c, now=ts, actor=P, ordered=True)
    asyncio.run(ep.index.sync()); return sid


def q(st, ep, learner, sid, text):
    asyncio.run(ep.index.sync())
    return _render(asyncio.run(arm_context("m42", st, None, None, ExactTok(), learner, sid, {"text": text}, [], "r", P, budget_tokens=600, episodic=ep))["blocks"])


def add_message(st, sid, rid, role, text, when):
    st.r.x("INSERT INTO runs(run_id,session_id,status,created_at) VALUES(?,?,'completed',?)", (rid, sid, when))
    st.r.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", ("msg-" + rid, sid, role, text, rid, when))


# ---------------------------------------------------------------- Codex M17-B reproducers (inverted)
def test_codex_deleted_fact_does_not_resurface_through_later_assistant_echo(m42):
    st, ep = m42; sid = st.r.create_session(); st.bind_session(sid, "A", P)
    phrase = "My geography exam is on Thursday the 14th."
    add_message(st, sid, "source", "user", phrase, 100); add_message(st, sid, "later", "assistant", "You told me geography is Thursday the 14th.", 101)
    event = st.add_event("A", sid, "source", "turn", {"text": phrase}, 100, actor=P); asyncio.run(ep.add_turn("A", event, phrase, 100, actor=P))
    fact = ep.facts.find("A", "geography")[0]["fact_id"]
    MemoryLifecycle(st, episodic=ep).delete_unit("A", fact, actor=P)
    assert "Thursday" not in q(st, ep, "A", sid, "When is my geography exam?")
    assert not st.r.q("SELECT 1 FROM mem_events WHERE event_id=?", (event,))
    assert "Thursday" not in str(st.r.history(sid)), st.r.history(sid)      # was the defect: the later echo survived
    other = st.r.create_session(); st.bind_session(other, "A", P); assert "Thursday" not in str(st.r.history(other))


def test_codex_failed_write_is_retried_not_lost(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["I finished the optometry practice worksheet."])
    sentence = "I practiced azimuth calibration at the observatory several times."
    event = st.add_event("A", sid, "missing-write", "turn", {"text": sentence}, 100, actor=P); asyncio.run(ep.add_turn("A", event, sentence, 100, actor=P))
    upsert = ep.c.upsert
    def fail(*a, **k): raise RuntimeError("scripted write interruption")      # M4.2: the external write happens in sync, so the interruption is injected there
    ep.c.upsert = fail; asyncio.run(ep.index.sync()); ep.c.upsert = upsert
    assert st.r.q("SELECT status FROM mem_index_outbox WHERE op='ep_upsert' AND status<>'done'")      # the committed write is still pending, not lost
    assert "azimuth calibration" in q(st, ep, "A", sid, "azimuth calibration")


def test_codex_learner_erasure_during_admitted_embedding_cannot_resurrect(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["I worked on practice problems about thermodynamics."])
    text = "I repeatedly practiced celestial navigation in the school observatory."
    ev = st.add_event("A", sid, "delayed-write", "turn", {"text": text}, 100, actor=P); asyncio.run(ep.add_turn("A", ev, text, 100, actor=P))
    original = ep.llm.embed
    async def delayed(*a, **k):      # pause INSIDE the admitted embedding of the pending write, erase the learner, then resume
        vec = await original(*a, **k)
        if k.get("purpose") == "episode_index": MemoryLifecycle(st, episodic=ep).delete_learner("A", actor=P); assert not st.r.q("SELECT 1 FROM mem_events WHERE event_id=?", (ev,))
        return vec
    ep.llm.embed = delayed; asyncio.run(ep.index.sync()); ep.llm.embed = original
    assert not st.r.q("SELECT 1 FROM mem_episodes WHERE event_id=? AND status='active'", (ev,))
    eid = "ep_"      # no point of the delayed episode was written after erasure (dispatch re-checks authorization under the owner lock)
    assert not [p for p in ep.index._points("A") if "celestial" in str(p.payload)] and all(p.payload["episode_id"] != ev for p in ep.index._points("A"))
    sid2 = st.r.create_session(); st.bind_session(sid2, "A", P)
    assert "celestial navigation" not in q(st, ep, "A", sid2, "celestial navigation")
    asyncio.run(MemoryLifecycle(st, episodic=ep).complete_index_erasure("A")); assert ep.index.count_learner("A") == 0      # index removal completes separately


def test_codex_write_after_erasure_is_fenced(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["I worked on practice problems about thermodynamics."])
    text = "My astronomy exam is on Friday the 9th and I practiced celestial navigation."
    ev = st.add_event("A", sid, "late", "turn", {"text": text}, 100, actor=P)
    MemoryLifecycle(st, episodic=ep).delete_learner("A", actor=P)      # the erasure lands between the turn row and its memory write
    assert asyncio.run(ep.add_turn("A", ev, text, 100, actor=P)) == 0
    assert not st.r.q("SELECT 1 FROM mem_facts WHERE learner_id='A' AND status<>'deleted'") and not st.r.q("SELECT 1 FROM mem_episodes WHERE learner_id='A'")


def test_codex_distinct_dates_are_kept(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["I attended the astronomy practice session in room eight on May 12.", "I attended the astronomy practice session in room eight on May 19."])
    r = asyncio.run(ep.retrieve42("A", "astronomy practice session", k=6))
    assert r["dropped"]["near_duplicate"] == 0 and len(r["candidates"]) == 2


def test_atg_distinct_date_condition_is_same_entity_supersession_not_dedup(m42):
    st, ep = m42; sid = seed(st, ep, "L3", ["My maths exam is on Friday.", "My maths exam is on Tuesday."]) if False else None
    P3 = Principal("p3", frozenset({"L3"}))
    sid = st.r.create_session(); st.bind_session(sid, "L3", P3)
    for i, t in enumerate(["My maths exam is on Friday.", "My maths exam is on Tuesday."]):
        e = st.add_event("L3", sid, f"r3{i}", "turn", {"text": t}, 1000 + i * 100, actor=P3); asyncio.run(ep.add_turn("L3", e, t, 1000 + i * 100, actor=P3))
    asyncio.run(ep.index.sync())
    cur = _render(asyncio.run(arm_context("m42", st, None, None, ExactTok(), "L3", sid, {"text": "When is my maths exam?"}, [], "r", P3, episodic=ep))["blocks"])
    hist = _render(asyncio.run(arm_context("m42", st, None, None, ExactTok(), "L3", sid, {"text": "What was the original date of my maths exam?"}, [], "r", P3, episodic=ep))["blocks"])
    assert "Tuesday" in cur and not any("Friday" in ln and "SUPERSEDED" not in ln for ln in cur.splitlines() if ln.startswith("- ["))
    assert any("Friday" in ln and "SUPERSEDED" in ln for ln in hist.splitlines())


def test_codex_ambiguous_subjectless_correction_kept_uncertain(m42):
    st, ep = m42; seed(st, ep, "A", ["My botany quiz is on Monday.", "My geology quiz is on Wednesday.", "Update: the quiz moved to Saturday."])
    fs = ep.facts.facts("A")
    assert len(fs) == 3 and all(f["status"] == "uncertain" for f in fs)


def test_codex_out_of_order_older_fact_does_not_become_current(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["Update: my statistics exam moved to Thursday.", "My statistics exam is on Monday."], days=[7, 1])
    out = q(st, ep, "A", sid, "When is my statistics exam?")
    assert "Thursday" in out and "Monday" not in out


def test_codex_separated_negation_overrides_visual():
    request = "Do not, even if that is the familiar format you normally use in this course, use diagrams for this answer."
    assert stored_overridden(overrides(request), "pref.style", "visual")


def test_codex_read_scope_keeps_ordinary_first_person_facts():
    assert classify("I read my botany exam schedule on Monday.") == "ok"
    assert classify("I am reading my botany exam schedule on Monday.") == "ok"
    assert classify("I reviewed my botany exam schedule on Monday.") == "ok"


# ---------------------------------------------------------------- ATG M17-C controls
def test_atg_mixed_fact_preference_deletion_preserves_residual(m42):
    st, ep = m42; P1 = Principal("p1", frozenset({"L1"})); sid = st.r.create_session(); st.bind_session(sid, "L1", P1)
    from edumas.memory.extract import candidates_from_run
    t = "I prefer short explanations and my chemistry lab is on Thursday."
    e = st.add_event("L1", sid, "r1", "turn", {"text": t}, 1000, actor=P1); asyncio.run(ep.add_turn("L1", e, t, 1000, actor=P1))
    for c in candidates_from_run({"text": t}, {}, "completed", e, "r1", 1000): st.apply("L1", c, now=1000, actor=P1)
    asyncio.run(ep.index.sync())
    item = st.live("L1", "pref.length", actor=P1); MemoryLifecycle(st, episodic=ep).delete_unit("L1", item["item_id"], actor=P1); asyncio.run(ep.index.sync())
    txt = _render(asyncio.run(arm_context("m42", st, None, None, ExactTok(), "L1", sid, {"text": "When is my chemistry lab and how long should replies be?", "intent": "hint"}, [], "c1", P1, episodic=ep))["blocks"])
    assert "short" not in txt and "chemistry lab" in txt


def test_atg_c13_schema_specific_setup_vs_public_deletion_contract(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["My secret exam is on June 1."])
    # (i) ATG's original setup: mark ONLY mem_episodes deleted by direct SQL (bypasses the public contract). The fact table is untouched -> the fact still renders.
    st.r.x("UPDATE mem_episodes SET status='deleted' WHERE learner_id='A'")
    assert "June 1" in q(st, ep, "A", sid, "When is my secret exam?")      # NOT a public deletion-contract violation: the test deleted one representation only
    # (ii) the public contract: delete the fact through the lifecycle; inject a stale vector for the deleted episode; nothing may render.
    MemoryLifecycle(st, episodic=ep).delete_unit("A", ep.facts.find("A", "secret exam")[0]["fact_id"], actor=P)
    from qdrant_client.models import PointStruct
    from edumas.memory.episodic_index import pid
    eid = st.r.q("SELECT episode_id FROM mem_episodes WHERE learner_id='A'")[0][0]
    asyncio.run(ep.index.ensure(asyncio.run(Emb().embed(["x"]))[0]))
    ep.c.upsert(ep.col, points=[PointStruct(id=pid(eid, 1), vector=asyncio.run(Emb().embed(["secret exam June"]))[0], payload={"learner_id": "A", "episode_id": eid, "version": 1, "ts": 0})])
    assert "June 1" not in q(st, ep, "A", sid, "When is my secret exam?")


def test_atg_c07_and_c10_exact(m42):
    st, ep = m42; sid = seed(st, ep, "A", ["My lab partner is Alice for physics.", "My lab partner is Bob for physics."])
    t = q(st, ep, "A", sid, "Who is my physics lab partner?"); assert "Bob" in t and "Alice" not in t
    sid2 = seed(st, ep, "L1", ["I prefer short explanations.", "I prefer detailed explanations."], days=[10, 1])      # older observation arrives second
    t2 = _render(asyncio.run(arm_context("m42", st, None, None, ExactTok(), "L1", sid2, {"text": "Explain acceleration."}, [], "r", P, episodic=ep))["blocks"])
    assert "short" in t2 and "detailed" not in t2
