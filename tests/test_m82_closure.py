"""M8.2 audit closure: answer classification, quoted statements, receipts, outbound evidence, embedding accounting, immutability (offline)."""
import asyncio
import pytest
from edumas.memory.extract import classify_attempt as C, candidates_from_run, explicit_preferences_ex
from edumas.memory.scope import classify


@pytest.mark.parametrize("attempt,gold,units,expect", [
    ("First 10*1=10 then 10+5=15 so the answer is 15", 10.0, None, ("incorrect", "correct_value_only_in_intermediate_work")),     # correct distractor, wrong final
    ("I tried 12 first, then fixed it. Final answer: 10", 10.0, None, ("correct", "final_number_matches")),                          # wrong distractor, correct final
    ("The answer is 10 or maybe 12", 10.0, None, ("unknown", "ambiguous_final_alternatives")),                                     # ambiguous final
    ("10 then 12", 10.0, None, ("unknown", "ambiguous_no_final_marker")),
    ("answer: 10 kg", 10.0, "m/s", ("unknown", "unit_mismatch")),                                                                  # units disagree
    ("answer: 10 m/s", 10.0, "m/s", ("correct", "final_number_matches")),
    ("no idea", 10.0, None, ("unknown", "no_number")),
])
def test_final_answer_classification(attempt, gold, units, expect):
    assert C(attempt, gold, units) == expect


def test_concept_outcome_candidate_uses_final_answer_not_any_number():
    internal = {"solver": {"payload": {"numeric_value": 10.0, "final_answer": "10", "units": None}, "status": "checks_passed", "artifact_id": "a"}, "curriculum": {"payload": {"concepts": [{"id": "c1"}]}}}
    wrong = candidates_from_run({"text": "q", "student_attempt": "10*1=10 so the answer is 15"}, internal, "completed", "e", "r", 1.0)
    assert [c.value["outcome"] for c in wrong if c.kind == "concept_outcome"] == ["incorrect"]
    amb = candidates_from_run({"text": "q", "student_attempt": "answer is 10 or maybe 12"}, internal, "completed", "e", "r", 1.0)
    assert not [c for c in amb if c.kind == "concept_outcome"]       # ambiguous => no evidence recorded


@pytest.mark.parametrize("text", ['My textbook says "students should prefer short hints".', 'He told me "I prefer visual explanations".', 'The video says you like analogies.'])
def test_quoted_or_reported_preferences_are_not_the_learners_statement(text):
    assert explicit_preferences_ex(text) == [] and classify(text.split(".")[0]) == "quoted"


def test_learner_own_statement_with_a_quote_still_counts():
    assert explicit_preferences_ex("I prefer short hints.") == [("pref.length", "short", "explicit")]


def test_new_independently_observable_preference_values_are_typed():
    from edumas.memory.store import PREF_VALUES
    assert {"pref.guidance", "pref.order", "pref.numeric", "pref.steps"} <= set(PREF_VALUES) and "socratic" in PREF_VALUES["pref.guidance"]


def test_receipts_immutable_and_secret_free(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "r.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    from edumas.receipts import build_receipt, seal
    s = Service(); rc = build_receipt(s, "run_x", "sess_secret_id"); sha, js = seal(rc); s.repo.record_receipt("run_x", sha, js)
    blob = js.lower()
    assert "sess_secret_id" not in js and "password" not in blob and "api_key" not in blob and rc["source"]["src_tree_sha256"] and rc["config"]["memory_enabled"] is True and rc["backend"]["state"] == "sqlite"
    assert rc["receipt_version"] == "r1" and set(rc) >= {"source", "config", "model", "embedding", "backend"}
    with pytest.raises(Exception, match="immutable"): s.repo.x("UPDATE run_receipts SET receipt_json='{}' WHERE run_id='run_x'")
    with pytest.raises(Exception, match="immutable"): s.repo.x("DELETE FROM run_receipts WHERE run_id='run_x'")
    with pytest.raises(Exception): s.repo.record_receipt("run_x", sha, js)     # one receipt per run


def test_outbound_evidence_records_wire_hash_and_memory_refs(monkeypatch, tmp_path):
    import hashlib, httpx
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget
    cfg = Config.load(); led = Ledger(tmp_path / "l.json", 100, 100000, log_path=tmp_path / "b.jsonl"); llm = LLM(cfg, led); seen = {}
    async def fake_post(url, content=None, headers=None, json=None, timeout=None):
        seen["wire"] = content; return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}}, request=httpx.Request("POST", url))
    llm.client.post = fake_post; b = RequestBudget(max_calls=2, deadline_s=30)
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "x\n- [M:mi_abc123@v3] preference pref.length=short\n- [2026-11-20 E:me_77ff] raw"}]
    asyncio.run(llm.chat(msgs, b, meta={"purpose": "t", "node": "teaching", "role": "teaching"}))
    o = b.attempt_log[0]["outbound"]
    assert o["request_sha256"] == hashlib.sha256(seen["wire"]).hexdigest() and o["bytes"] == len(seen["wire"]) and {"id": "mi_abc123", "version": 3} in o["memory_refs"] and {"id": "me_77ff", "version": 0} in o["memory_refs"]
    assert "body" not in o                                           # prompt bodies are not stored unless explicitly enabled in an evaluation namespace


def test_embedding_accounting_and_cap(monkeypatch, tmp_path):
    import httpx
    from edumas.config import Config
    from edumas.inference import BudgetExceeded, LLM, Ledger
    monkeypatch.setenv("EDUMAS_EMBED_COUNTER", str(tmp_path / "e.json")); monkeypatch.setenv("EDUMAS_MAX_EMBED", "2")
    llm = LLM(Config.load(), Ledger(tmp_path / "l.json", 10, 1000, log_path=tmp_path / "b.jsonl")); ev = []; llm.embed_sink = ev.append
    async def fake_post(url, json=None, timeout=None, **k): return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}], "usage": {"total_tokens": 7}}, request=httpx.Request("POST", url))
    llm.client.post = fake_post
    asyncio.run(llm.embed(["a"], purpose="memory_search")); asyncio.run(llm.embed(["bb"], purpose="index_sync"))
    assert [e["purpose"] for e in ev] == ["memory_search", "index_sync"] and ev[0]["tokens"] == 7 and ev[1]["chars"] == 2
    with pytest.raises(BudgetExceeded): asyncio.run(llm.embed(["c"], purpose="x"))


def test_validation_does_not_withhold_memory_because_solver_lacks_the_hint_constraint():
    """Regression for a defect found by the live authenticated run (candidate m82): a solver 'prior resolution' block made validation fail on the (intentionally absent)
    hint-only constraint, which withheld ALL memory from every agent."""
    from edumas.memory.store import Candidate, MemoryStore
    from edumas.memory.trace import injection_report
    from edumas.context import build_context
    from edumas.storage import Repo
    st = MemoryStore(Repo("sqlite", ":memory:"), enforce=False); sid = st.r.create_session(); st.bind_session(sid, "L"); e = st.add_event("L", sid, "r1", "turn", {"t": 1}, observed_at=__import__("time").time())
    d = st.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id="r1"))
    req = {"text": "Solve 3x+2=11", "student_attempt": "x=4", "intent": "hint", "constraint": "hint_only"}
    blocks = {"teaching": "LEARNER MEMORY x", "verifier": "MEMORY USED y", "solver": "PRIOR RESOLUTION (data) z"}
    ctx = {r: build_context("compiled", r, {**req, "_mem": blocks}, 0, [], {})[0] for r in blocks}
    rep = injection_report(st, "L", sid, {"used": [{"item_id": d["item_id"], "version": 1, "roles": ["teaching"]}]}, req, ctx)
    assert rep["ok"] and not rep["violations"]
    bad = {**ctx, "teaching": "TASK: nothing"}                       # a real omission in the teaching context is still caught
    assert any(v["check"] == "mandatory_constraint_missing" and v["role"] == "teaching" for v in injection_report(st, "L", sid, {"used": []}, req, bad)["violations"])
