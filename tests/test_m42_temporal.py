"""EXPERIMENTAL M4.2: temporal resolution v2, typed directives, signature-guarded de-dup; third-party (ATG/Codex) counterexamples; zero-tolerance fixture."""
import asyncio, os, sys
from pathlib import Path
import pytest
from qdrant_client import QdrantClient
from edumas import memtemporal as T, memlab41 as L41
from edumas.auth import Principal
from edumas.directive_corpus import evaluate
from edumas.memlab_control import CONTROL
from edumas.memory import directives2 as D2
from edumas.memory.scope import classify
from edumas.memory.store import MemoryStore
from edumas.memory.temporal42 import TemporalEpisodic42, signature
from edumas.storage import Repo
from test_m15mem_temporal import ExactTok
from test_m8_memory import FakeLLM as Emb

P = Principal("p", frozenset({"A"}))


@pytest.fixture
def E(monkeypatch):
    monkeypatch.setenv("EDUMAS_M42", "1")
    st = MemoryStore(Repo("sqlite", ":memory:"), enforce=True); return st, TemporalEpisodic42(st, Emb(), client=QdrantClient(location=":memory:"), collection="ep42")


def seed(st, ep, texts):
    sid = st.r.create_session(); st.bind_session(sid, "A", P)
    for day, t in texts:
        ts = T.T0 + day * 86400; e = st.add_event("A", sid, f"r{day}", "turn", {"text": t}, ts, actor=P); asyncio.run(ep.add_turn("A", e, t, ts, actor=P))
    asyncio.run(ep.index.sync()); return sid


def facts(ep): return {(r["subject"], r["ftype"], r["attribute"], r["value"], r["status"]) for r in ep.facts.facts("A", ("active", "uncertain", "superseded"))}


def test_out_of_order_observation_never_becomes_current(E):
    st, ep = E; seed(st, ep, [(4, "My statistics exam is on Friday the 20th."), (1, "My statistics exam is on Tuesday the 17th.")])
    assert ("statistics", "exam", "date", "friday 20", "active") in facts(ep) and ("statistics", "exam", "date", "tuesday 17", "superseded") in facts(ep)


def test_same_subject_type_group_and_distinct_subjects(E):
    st, ep = E; seed(st, ep, [(0, "The chemistry exam starts Monday at noon."), (1, "My physics exam is on Monday."), (2, "Correction: The chemistry final was rescheduled to Thursday morning.")])
    f = facts(ep)
    assert ("chemistry", "exam", "date", "monday", "superseded") in f and ("chemistry", "final", "date", "thursday", "active") in f and ("physics", "exam", "date", "monday", "active") in f


def test_later_statement_supersedes_role_and_location_change_is_uncertain(E):
    st, ep = E; seed(st, ep, [(0, "My lab partner is Alice for physics."), (1, "My lab partner is Bob for physics."), (2, "My math quiz is room 201."), (3, "Actually change the room.")])
    f = facts(ep)
    assert ("physics", "lab partner", "person", "bob", "active") in f and ("physics", "lab partner", "person", "alice", "superseded") in f
    assert ("math", "quiz", "location", "room 201", "uncertain") in f


def test_distinct_dates_are_never_near_duplicates():
    assert signature("I attended the session in room six on May 12.") != signature("I attended the session in room six on May 19.")
    assert signature("I keep confusing sine and cosine.") == signature("I keep confusing sine and cosine!")


def test_directive_grammar_corpus_and_read_fix():
    r = evaluate(D2.overrides)
    assert r["false_positive_items"] == 0 and r["missed_items"] == 0
    assert classify("I'm reading on a train.") == "ok" and classify('The sign reads: "no entry".') == "quoted"
    assert D2.overrides("Explain what happens in a short circuit.") == {} and D2.overrides("My teacher said no diagrams on the exam.") == {}
    assert "reveal" not in str(D2.overrides("Just give me the full answer this time.", "hint_only"))


def test_third_party_suite_all_pass_for_m42(monkeypatch):
    for k in ("EDUMAS_M4", "EDUMAS_M41", "EDUMAS_M42"): monkeypatch.setenv(k, "1")      # the scripts set these at import: monkeypatch restores them afterwards (no session leak)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    m = pytest.importorskip("m42_thirdparty", reason="scripts/ not exported")
    from edumas.memlab_thirdparty import ATG, CODEX
    from m41_offline_eval import Tok
    bad = []
    for case in ATG + CODEX:
        W = m._world(); W = (*W, TemporalEpisodic42(W[1], W[6]["m41"], client=W[2].c, collection="ep42"))
        r = asyncio.run(m.run_case(case, "m42", W, Tok()))
        if not r["pass"]: bad.append(case["id"])
    assert bad == []


def test_zero_tolerance_fixture_and_lab_controls(E):
    st, ep = E
    async def drain(): await ep.index.sync()
    res = asyncio.run(T.run_fixture(st, None, ExactTok(), arms=("m42",), episodic=ep, ingest_raw=False, after_seed=drain))
    assert {r["scenario"]: r["violations"] for r in res["rows"] if r["violations"]} == {} and sum(r["delivery"] for r in res["rows"]) == sum(r["required"] for r in res["rows"])
    for scs in (L41.DEV, CONTROL):
        s = asyncio.run(L41.run41(st, None, ExactTok(), ("m42",), episodic42=ep, scenarios=scs, prefix="t" + str(len(scs))))["summary"]["m42"]
        assert s["violations"] == 0 and s["stale_presented_unmarked"] == 0 and s["over_budget"] == 0
