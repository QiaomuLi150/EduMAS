"""EXPERIMENTAL M4.1 temporal-aware hybrid memory: fact identity/supersession, present-turn precedence, fact-level deletion, isolation, budget, no hidden calls.
Deterministic embeddings only (no semantic claim)."""
import asyncio, json
from memtext import has, gloss
import pytest
from qdrant_client import QdrantClient
from edumas import armctl, memtemporal as T, memlab41 as L41
from edumas.auth import Principal
from edumas.memlab_control import CONTROL
from edumas.memory.arms import arm_context, _render
from edumas.memory.directives import overrides, persistent_revocations, stored_overridden
from edumas.memory.facts import extract_facts
from edumas.memory.store import MemoryStore
from edumas.memory.temporal41 import TemporalEpisodic
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok, FakeQ2, Emb

P = Principal("p", frozenset({"A", "B"}))


class Counting(Emb):
    n = 0
    async def embed(self, texts, purpose="unspecified"):
        Counting.n += 1; return await super().embed(texts, purpose)


@pytest.fixture
def m41(monkeypatch):
    monkeypatch.setenv("EDUMAS_M41", "1"); Counting.n = 0
    repo = Repo("sqlite", ":memory:"); st = MemoryStore(repo, enforce=True); ep = TemporalEpisodic(st, Counting(), client=QdrantClient(location=":memory:"), collection="ep41")
    return st, ep


def seed(st, ep, learner, texts, day0=0, days=None):
    sid = st.r.create_session(); st.bind_session(sid, learner, P); ids = []
    from edumas.memory.extract import candidates_from_run
    for i, t in enumerate(texts):
        ts = T.T0 + ((days[i] if days else day0 + i)) * 86400; e = st.add_event(learner, sid, f"{learner}{i}", "turn", {"text": t, "attempt": ""}, ts, actor=P); ids.append(e)
        asyncio.run(ep.add_turn(learner, e, t, ts, actor=P))
        for c in candidates_from_run({"text": t}, {}, "completed", e, f"{learner}{i}", ts): st.apply(learner, c, now=ts, actor=P)
    return sid, ids


def q(st, ep, learner, sid, text, budget=600, tok=None, **kw):
    return asyncio.run(arm_context("m41", st, None, None, tok or ExactTok(), learner, sid, {"text": text, **kw}, [], "r", P, budget_tokens=budget, episodic=ep))


def txt(out): return _render(out["blocks"])


def test_m41_disabled_by_default_and_defaults_unchanged(m41, monkeypatch):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My chemistry exam is on Friday."]); monkeypatch.delenv("EDUMAS_M41")
    with pytest.raises(PermissionError): q(st, ep, "A", sid, "exam")
    assert all(armctl.resolve(a).memory not in ("m4", "m41") for a in ("A0", "A1", "A2", "A3", "A4")) and armctl.Controls().memory not in ("m4", "m41")
    from edumas.memory.arms import ARMS
    assert "m41" not in ARMS and "m4" not in ARMS


def test_explicit_correction_supersedes_current_query_gets_new_value(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My maths exam is on Friday the 12th.", "We did quadratics.", "Update: my maths exam moved to Monday the 15th."])
    t = txt(q(st, ep, "A", sid, "When is my maths exam?"))
    assert "Monday the 15th" in t and "Friday" not in t
    rows = {r["status"]: r for r in ep.facts.facts("A")}
    assert rows["superseded"]["valid_until"] == rows["active"]["observed_at"] and rows["active"]["resolution"] == "explicit_correction"


def test_historical_query_and_as_of_return_the_superseded_value_marked(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My maths exam is on Friday the 12th.", "Update: my maths exam moved to Monday the 15th."], days=[0, 5])
    t = txt(q(st, ep, "A", sid, "What was the original date of my maths exam?"))
    assert any("Friday" in ln and "SUPERSEDED" in ln for ln in t.splitlines()) and "Monday" in t
    t2 = txt(q(st, ep, "A", sid, "When was my maths exam then?", time_scope={"since": None, "until": T.T0 + 2 * 86400}))
    assert "Friday" in t2 and "Monday" not in t2      # as of day 2 the learner's statement was Friday; the later correction is outside the scope


def test_independent_subjects_and_similar_subjects_are_never_merged(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My geography presentation is on Monday.", "My geometry presentation is on Wednesday.", "My physics exam is on Thursday.", "My physics exam moved to Friday."])
    t = txt(q(st, ep, "A", sid, "When is my geography presentation?"))
    assert any("geography presentation: Monday" in ln for ln in t.splitlines()) and not any("geography" in ln and "Wednesday" in ln for ln in t.splitlines())
    st_ = {(r["subject"], r["ftype"], r["status"]) for r in ep.facts.facts("A", ("active", "superseded", "uncertain"))}
    assert ("geometry", "presentation", "active") in st_ and ("geography", "presentation", "active") in st_ and ("physics", "exam", "superseded") in st_


def test_ambiguous_correction_is_surfaced_not_resolved(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My chemistry test is on Monday.", "My algebra test is on Thursday.", "The test moved to Friday."])
    t = txt(q(st, ep, "A", sid, "When is my chemistry test?"))
    lines = [ln for ln in t.splitlines() if ln.startswith("- [")]
    assert all("UNCERTAIN" in ln for ln in lines if "test" in ln) and not any("chemistry" in ln and "Friday" in ln for ln in lines)
    assert {r["status"] for r in ep.facts.facts("A", ("active", "uncertain", "superseded"))} == {"uncertain"}


def test_conflict_without_cue_keeps_both_marked_and_single_candidate_records_inference(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My calculus exam is on Monday.", "My calculus exam is on Wednesday."])
    t = txt(q(st, ep, "A", sid, "When is my calculus exam?"))
    assert any("Wednesday" in ln and "CONFLICT" in ln for ln in t.splitlines()) and all("UNCERTAIN" in ln for ln in t.splitlines() if "Monday" in ln)
    sid2, _ = seed(st, ep, "B", ["My biology exam is on Tuesday.", "The exam moved to Friday."])
    f = [r for r in ep.facts.facts("B") if r["status"] == "active"][0]
    assert f["resolution"] == "single_candidate" and f["subject"] == "biology"


def test_reinforcement_does_not_duplicate_and_questions_or_other_people_create_no_fact(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My art exam is on Friday.", "My art exam is on Friday.", "Is my history exam on Monday?", "My friend's maths exam is on Tuesday."])
    fs = ep.facts.facts("A", ("active", "uncertain", "superseded"))
    assert [(r["subject"], r["supports"]) for r in fs] == [("art", 2)]


def test_supported_fact_spans_are_cut_from_episodes_no_cross_representation_duplicate(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["I prefer short answers, and my physics exam is on Monday the 8th."])
    t = q(st, ep, "A", sid, "When is my physics exam?")["blocks"]["teaching"]      # within one recipient's block
    assert sum("physics exam" in ln for ln in t.splitlines()) == 1


def test_present_turn_paraphrased_override_and_reversion(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["From now on lay out explanations as numbered steps."])
    o = q(st, ep, "A", sid, "For this one, answer in a single flowing paragraph without numbering. Explain Ohm's law.")
    assert "step_by_step" not in txt(o) and o["stats"]["present_turn_overrides"]
    assert any(w in txt(q(st, ep, "A", sid, "Explain Kirchhoff's law.")) for w in ("step_by_step", "numbered step-by-step"))      # nothing persisted: the stored preference resumes


def test_temporary_instruction_is_not_persisted_as_history(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["I prefer visual explanations.", "For this one, no pictures or diagrams please, only words. What is torque?"])
    t = txt(q(st, ep, "A", sid, "Explain angular momentum."))
    assert "visual" in t and "no pictures" not in t


def test_persistent_negation_revokes_the_stored_preference(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["I want numbered steps when you explain.", "From now on, no more numbered lists please."])
    assert "step_by_step" not in txt(q(st, ep, "A", sid, "Explain how a transformer works."))
    assert st._live("A", "pref.steps") is None and persistent_revocations("Please stop with the comparisons from now on.") == [("pref.style", "analogy")]


def test_hint_only_task_constraint_outranks_memory_and_a_present_turn_reveal_request(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["Just give me the final answer.", "Honestly the full solution is what helps me most when I am stuck on homework."])
    t = txt(q(st, ep, "A", sid, "Just give me the full answer this time, I'm stuck on this homework problem.", constraint="hint_only"))
    assert "reveal" not in t and "full solution" not in t
    assert "reveal" not in json.dumps(overrides("Just give me the full answer this time.", "hint_only"))


def test_affirmation_without_this_turn_scope_or_as_question_does_not_override(m41):
    assert overrides("Can you explain analogies style for the chain rule?") == {} and overrides("Give me a hint on this momentum problem.") == {}
    assert overrides("Today we went through a long sequence of problems.") == {}
    assert stored_overridden(overrides("No examples please, I need the definition."), "pref.style", "example")


def test_fact_deletion_keeps_unrelated_facts_and_cannot_resurface(m41):
    st, ep = m41; sid, ids = seed(st, ep, "A", ["I like worked examples, and my chemistry lab report is due Thursday the 4th. I keep mixing up moles and molarity in that report.", "My maths exam is on Friday."])
    f = ep.facts.find("A", "chemistry lab report")[0]
    vec_before = ep.c.count(ep.col).count
    out = ep.delete_fact("A", f["fact_id"], actor=P)
    t = txt(q(st, ep, "A", sid, "When is my chemistry lab report due? And my maths exam? Explain how I like."))
    assert "Thursday" not in t and "lab report" not in t and "maths exam: Friday" in t and has(t, "pref.style=example") and "moles and molarity" in t      # the unrelated sentence of the same turn survives
    assert ep.c.count(ep.col).count == vec_before      # derived vectors are not physically erased here; PostgreSQL authority keeps them from rendering
    assert out["raw_turns_erased"] == 1 and not st.r.q("SELECT 1 FROM mem_events WHERE event_id=?", (ids[0],))
    assert not st.r.q("SELECT 1 FROM mem_facts WHERE learner_id='A' AND status<>'deleted' AND span_text LIKE '%lab report%'")


def test_deleting_a_superseded_entity_erases_its_whole_history(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["My maths exam is on Friday the 12th.", "Update: my maths exam moved to Monday the 15th."])
    ep.delete_fact("A", ep.facts.find("A", "maths exam")[-1]["fact_id"], actor=P)
    t = txt(q(st, ep, "A", sid, "What was the original date of my maths exam?"))
    assert "Friday" not in t and "Monday" not in t


def test_preference_deletion_in_mixed_sentence_keeps_the_fact(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", ["I like visual explanations, and my statistics exam is on Thursday the 18th."])
    for it in st._items("A", ("active",)):
        if it["key"] == "pref.style": st.delete_item("A", it["item_id"], actor=P)
    t = txt(q(st, ep, "A", sid, "When is my statistics exam?"))
    assert "statistics exam: Thursday" in t and "visual" not in t


def test_transcript_redaction_is_gated_and_span_level(m41, monkeypatch):
    st, ep = m41; sid = st.r.create_session(); st.bind_session(sid, "A", P)
    text = "I prefer short answers and my art portfolio is due Friday."
    st.r.x("INSERT INTO runs(run_id, session_id, status, created_at) VALUES('run1', ?, 'completed', 0)", (sid,))
    st.r.x("INSERT INTO messages VALUES('m1', ?, 'user', ?, 'run1', 1)", (sid, text)); st.r.x("INSERT INTO messages VALUES('m2', ?, 'assistant', 'Friday it is.', 'run1', 2)", (sid,))
    e = st.add_event("A", sid, "run1", "turn", {"text": text, "attempt": ""}, T.T0, actor=P); asyncio.run(ep.add_turn("A", e, text, T.T0, actor=P))
    f = ep.facts.find("A", "art portfolio")[0]
    out = ep.delete_fact("A", f["fact_id"], actor=P)
    assert "transcript_rows_redacted" not in out and st.r.q("SELECT content FROM messages WHERE msg_id='m1'")[0][0] == text      # off by default
    sid2 = st.r.create_session(); st.bind_session(sid2, "B", P)
    st.r.x("INSERT INTO runs(run_id, session_id, status, created_at) VALUES('run2', ?, 'completed', 0)", (sid2,))
    st.r.x("INSERT INTO messages VALUES('m3', ?, 'user', ?, 'run2', 1)", (sid2, text)); st.r.x("INSERT INTO messages VALUES('m4', ?, 'assistant', 'Friday it is.', 'run2', 2)", (sid2,))
    e2 = st.add_event("B", sid2, "run2", "turn", {"text": text, "attempt": ""}, T.T0, actor=P); asyncio.run(ep.add_turn("B", e2, text, T.T0, actor=P))
    monkeypatch.setenv("EDUMAS_M41_REDACT", "1"); out = ep.delete_fact("B", ep.facts.find("B", "art portfolio")[0]["fact_id"], actor=P)
    u, a = st.r.q("SELECT content FROM messages WHERE msg_id='m3'")[0][0], st.r.q("SELECT content FROM messages WHERE msg_id='m4'")[0][0]
    assert out["transcript_rows_redacted"] == 2 and "portfolio" not in u and "short answers" in u and "Friday" not in a


def test_isolation_facts_and_episodes_with_vector_filter_bypassed(m41, monkeypatch):
    st, ep = m41; seed(st, ep, "B", ["My economics exam is on Friday.", "My economics exam is really hard to revise for, honestly."]); sid, _ = seed(st, ep, "A", ["We covered supply curves."])
    orig = ep.c.query_points
    def leaky(col, query=None, limit=10, with_payload=True, query_filter=None): return orig(col, query=query, limit=limit, with_payload=True)      # the filter is ignored
    monkeypatch.setattr(ep.c, "query_points", leaky)
    t = txt(q(st, ep, "A", sid, "When is my economics exam?"))
    assert "economics" not in t


def test_learner_erasure_removes_facts_and_episodes(m41):
    st, ep = m41; seed(st, ep, "A", ["My maths exam is on Friday.", "I keep confusing sine and cosine."]); st.delete_learner("A", actor=P)
    assert not st.r.q("SELECT 1 FROM mem_facts WHERE learner_id='A'") and not st.r.q("SELECT 1 FROM mem_episodes WHERE learner_id='A'")


def test_exact_budget_never_exceeded_and_inexact_tokenizer_withholds(m41):
    st, ep = m41; sid, _ = seed(st, ep, "A", [f"My subject{i} exam is on Friday the {i + 1}th." for i in range(12)] + ["I keep confusing sine and cosine."])
    for b in (30, 60, 120, 400):
        o = q(st, ep, "A", sid, "When are my exams?", budget=b); assert o["stats"]["tokens_exact"] <= b and ExactTok().count(_render(o["blocks"])) <= b
    class Inexact(ExactTok):
        def __init__(self): super().__init__(); self.exact = False
    assert q(st, ep, "A", sid, "When are my exams?", tok=Inexact())["blocks"] == {}


def test_no_hidden_calls_facts_and_directives_add_no_encoder_request(m41):
    st, ep = m41; Counting.n = 0
    sid, _ = seed(st, ep, "A", ["My maths exam is on Friday.", "Update: my maths exam moved to Monday.", "From now on, no more numbered lists please."])
    n_ingest = Counting.n; q(st, ep, "A", sid, "For this one, no diagrams. When is my maths exam?")
    assert n_ingest <= 3 and Counting.n - n_ingest == 1      # <= one request per turn (fully-structured turns need none) + one episodic query


def test_zero_tolerance_temporal_fixture_m41(m41):
    st, ep = m41
    res = asyncio.run(T.run_fixture(st, None, ExactTok(), arms=("m41",), episodic=ep, ingest_raw=False))
    assert {r["scenario"]: r["violations"] for r in res["rows"] if r["violations"]} == {}
    assert sum(r["delivery"] for r in res["rows"]) == sum(r["required"] for r in res["rows"])


def test_dev_lab_and_frozen_control_m41_has_no_violations(m41):
    st, ep = m41
    for scs in (L41.DEV, CONTROL):
        s = asyncio.run(L41.run41(st, None, ExactTok(), ("m41",), episodic41=ep, scenarios=scs, prefix="t" + str(len(scs))))["summary"]["m41"]
        assert s["violations"] == 0 and s["stale_presented_unmarked"] == 0 and s["over_budget"] == 0
