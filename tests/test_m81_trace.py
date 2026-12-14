"""M8.1 P1: memory-utilization trace, structural validation, utilization markers (scripted model; offline)."""
import asyncio
from memtext import has, gloss
import pytest
from conftest import FakeLLM, REQ
from edumas.auth import AuthError, Principal
from edumas.memory.store import Candidate
from edumas.memory.trace import injection_report, utilization

P = Principal("pT", frozenset({"LT"}))


@pytest.fixture
def svc(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "t.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"),
                     EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.exec.llm = FakeLLM(s.cfg); s._tok = type("ExactTestTokenizer", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.exec.node_timeout = 5.0; s.seen = []
    orig = s.exec.llm.chat
    async def spy(messages, budget, **kw):
        s.seen.append((messages[0]["content"][:40], messages[-1]["content"])); return await orig(messages, budget, **kw)
    s.exec.llm.chat = spy; return s


def turn(svc, sid, req, principal=P, **k):
    return asyncio.run(svc.turn(sid, req, mode="E2", principal=principal, **k))


def kinds(svc, run_id): return {e["kind"]: e["data"] for e in svc.repo.events(run_id)}


def test_full_trace_extraction_write_retrieval_injection_validation_utilization(svc):
    s1 = svc.repo.create_session(); svc.memory.bind_session(s1, "LT", P)
    r1 = turn(svc, s1, {**REQ, "text": REQ["text"] + " I prefer short hints."})
    k1 = kinds(svc, r1.run_id)
    assert k1["memory_extraction"]["extractor"] == "deterministic" and any(c["key"] == "pref.length" and c["basis"] == "explicit" for c in k1["memory_extraction"]["candidates"])
    w = [d for d in k1["memory_write"]["decisions"] if d["key"] == "pref.length"][0]; assert w["action"] == "accept" and w["version"] == 1 and w["reason"] == "explicit_statement"
    s2 = svc.repo.create_session(); svc.memory.bind_session(s2, "LT", P); svc.seen.clear()
    r2 = turn(svc, s2, REQ); k2 = kinds(svc, r2.run_id)
    assert any(e["subtype"] == "preference" and e["selected"] for e in k2["memory_retrieval"]["eligible"])
    inj = [i for i in k2["memory_injection"]["items"] if i["key"] == "pref.length"][0]
    assert inj["version"] == 1 and "teaching" in inj["roles"] and inj["evidence"] and all(inj["checks"].values()) and k2["memory_injection"]["current_constraint"] == "hint_only"
    assert k2["memory_validation"]["ok"] and k2["memory_validation"]["checks_are"] == "structural" and all(all(p.values()) for p in k2["memory_validation"]["mandatory_requirements"].values())
    ut = k2["memory_utilization"]["items"][0]; assert ut["key"] == "pref.length" and ut["status"] in ("consistent", "inconsistent", "indeterminate") and "not a semantic" in ut["method"]
    teach = [m for sysm, m in svc.seen if "Teaching agent" in sysm][0]
    assert "Apply the preferences below" in teach and teach.index("[REQ-4 constraint] HINT ONLY") < teach.index(gloss("pref.length=short"))   # applies preference; constraint first


def test_hint_only_withholds_conflicting_preference_and_trace_records_it(svc):
    s1 = svc.repo.create_session(); svc.memory.bind_session(s1, "LT", P)
    turn(svc, s1, {**REQ, "text": REQ["text"] + " Just give me the answer."})
    s2 = svc.repo.create_session(); svc.memory.bind_session(s2, "LT", P); svc.seen.clear()
    r = turn(svc, s2, REQ); k = kinds(svc, r.run_id)
    assert not any(i["key"] == "pref.answer_policy" for i in k.get("memory_injection", {}).get("items", [])) and any(d["why"] == "conflicts_with_hint_only" for d in k["memory_retrieval"]["dropped"])
    assert not any(has(m, "pref.answer_policy=reveal") for _, m in svc.seen)


def test_unauthorized_principal_cannot_run_turn_or_leave_events(svc):
    s1 = svc.repo.create_session(); svc.memory.bind_session(s1, "LT", P)
    n = svc.repo.q("SELECT COUNT(*) FROM runs")[0][0]
    for who in (None, Principal("pX", frozenset({"LT"})), Principal("pT", frozenset())):
        with pytest.raises(AuthError): turn(svc, s1, REQ, principal=who)
    assert svc.repo.q("SELECT COUNT(*) FROM runs")[0][0] == n and not svc.seen


def _item(svc, key="pref.length", val="short"):
    s = svc.repo.create_session(); svc.memory.bind_session(s, "LT", P)
    e = svc.memory.add_event("LT", s, "r0", "turn", {"t": 1}, actor=P, observed_at=__import__("time").time())
    d = svc.memory.apply("LT", Candidate(kind="preference", key=key, value={"value": val}, basis="explicit", event_id=e, run_id="r0"), actor=P)
    return s, d


def test_validation_flags_stale_foreign_unprovenanced_and_constraint_conflicts(svc):
    s, d = _item(svc); used = [{"item_id": d["item_id"], "version": d["version"], "roles": ["teaching"]}]
    ok = injection_report(svc.memory, "LT", s, {"used": used}, REQ); assert ok["ok"]
    e = svc.memory.add_event("LT", s, "r1", "turn", {"t": 2}, actor=P, observed_at=__import__("time").time())   # item changes after retrieval: injected version is stale
    svc.memory.apply("LT", Candidate(kind="preference", key="pref.length", value={"value": "detailed"}, basis="explicit", event_id=e, run_id="r1"), actor=P)
    assert {"item_id": d["item_id"], "check": "fresh_ok"} in injection_report(svc.memory, "LT", s, {"used": used}, REQ)["violations"]
    assert any(v["check"] == "owner_ok" for v in injection_report(svc.memory, "OTHER", s, {"used": used}, REQ)["violations"])               # foreign learner id: item not found
    svc.memory.r.x("DELETE FROM mem_evidence"); assert any(v["check"] == "provenance_ok" for v in injection_report(svc.memory, "LT", s, {"used": [{**used[0], "version": 2}]}, REQ)["violations"])
    s2, d2 = _item(svc, "pref.answer_policy", "reveal")
    rep = injection_report(svc.memory, "LT", s2, {"used": [{"item_id": d2["item_id"], "version": d2["version"], "roles": ["teaching"]}]}, REQ)
    assert any(v["check"] == "constraint_ok" for v in rep["violations"])
    assert any(v["check"] == "mandatory_constraint_missing" for v in injection_report(svc.memory, "LT", s2, {"used": []}, REQ, {"teaching": "TASK: no requirements here"})["violations"])


def test_utilization_markers_are_lexical_and_labelled():
    it = lambda k, v: {"item_id": "i", "version": 1, "roles": ["teaching"], "subtype": "preference", "key": k, "value": v}
    short, long_ = "Try dividing 390 by 39. What do you get?", " ".join(["word"] * 100)
    assert utilization(short, [it("pref.length", "short")])[0]["status"] == "consistent" and utilization(long_, [it("pref.length", "short")])[0]["status"] == "inconsistent"
    assert utilization(long_, [it("pref.length", "detailed")])[0]["status"] == "consistent"
    assert utilization("Think of it like a pizza cut in slices.", [it("pref.style", "analogy")])[0]["status"] == "observed"
    assert utilization("Compute the quotient.", [it("pref.style", "analogy")])[0]["status"] == "not_observed"
    assert utilization("Think of it like a pizza.", [it("pref.style", "no_analogy")])[0]["status"] == "inconsistent"
    assert utilization("x", [it("pref.answer_policy", "withhold")])[0]["status"] == "not_observable"
    assert utilization("x", [{**it("pref.length", "short"), "roles": ["verifier"]}]) == []     # only teaching-role injections are scored
