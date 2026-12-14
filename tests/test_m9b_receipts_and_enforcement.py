"""M9-B: native r2 receipts (linked pre/terminal, immutable, admission) and the shared enforcement layer (normalization + final gate)."""
import asyncio, json, os
import pytest
from conftest import FakeLLM
from edumas import receipts
from edumas.receipts import ReceiptError, admission, binding_problems, project_r2
from edumas.request_norm import enforce_strict_format, normalize
from edumas.service import POLICY_ALIASES, Service


@pytest.fixture
def svc(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "r.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias",
                     EDUMAS_DATASET_SHA256="a" * 64, EDUMAS_RUNNER_ID="runner:test@" + "b" * 12, EDUMAS_SOURCE_REVISION="c" * 40).items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "scripted"})
    monkeypatch.setitem(receipts._CACHE, "src", {"git_head": "c" * 40, "src_tree_sha256": "d" * 64, "src_dirty": False, "n_files": 1, "tag": None})   # a clean sealed source (this test tree is a dev worktree)
    import hashlib
    class Recording(FakeLLM):   # records outbound-request evidence the way the real client does
        async def chat(self, messages, budget, **kw):
            out = await super().chat(messages, budget, **kw); a = budget.attempt_log[-1]; body = json.dumps(messages, sort_keys=True).encode()
            a["outbound"] = {"request_sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "message_sha256": [hashlib.sha256(m["content"].encode()).hexdigest()[:16] for m in messages], "memory_refs": []}; return out
    s = Service(); s.exec.llm = Recording(s.cfg); s.llm = s.exec.llm; s.exec.node_timeout = 5.0; yield s
    asyncio.run(s.close())


def go(s, mode, req, **k): return asyncio.run(s.turn(s.repo.create_session(), req, mode=mode, **k))
EQ = {"text": "Hey, can you work out what x is when 6x - 4 = 20?", "intent": "solve"}


@pytest.mark.parametrize("mode", list(POLICY_ALIASES))
def test_every_policy_leaves_linked_valid_admissible_receipts(svc, mode):
    r = go(svc, mode, EQ, max_calls=6)
    pre = svc.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (r.run_id,))[0]; term = svc.repo.q("SELECT receipt_sha256, receipt_json, pre_receipt_sha256 FROM run_receipts_terminal WHERE run_id=?", (r.run_id,))[0]
    pb, tb = json.loads(pre[1]), json.loads(term[1]); b = project_r2(tb)
    assert term[2] == pre[0] == tb["pre_receipt_sha256"] and binding_problems(b, terminal=True) == [] and b["requested_policy"] == mode and b["max_calls"] == 6 and b["terminal_status"] == r.status
    import hashlib; assert b["response_sha256"] == hashlib.sha256(r.answer.encode()).hexdigest() and b["dataset_sha256"] == "a" * 64 and b["source_commit"] == "c" * 40
    assert pb["identities"]["evaluation_runner"].startswith("runner:test@") and pb["identities"]["effective_budgets"]["max_calls"] == 6
    a = admission(svc.repo, r.run_id); assert a["admissible"], a


def test_receipts_are_immutable_and_tampering_is_detected(svc):
    r = go(svc, "escalation", EQ)
    for sql in ("UPDATE run_receipts_terminal SET receipt_json='{}'", "DELETE FROM run_receipts_terminal", "UPDATE run_receipts SET receipt_json='{}'"):
        with pytest.raises(Exception, match="immutable"): svc.repo.x(sql)
    svc.repo.x("UPDATE runs SET response_json=? WHERE run_id=?", (json.dumps({"status": "completed", "answer": "tampered"}), r.run_id))      # runs is not an evidence table: the digest must expose the edit
    assert "response_digest_mismatch" in admission(svc.repo, r.run_id)["reasons"]


def test_strict_mode_refuses_to_run_without_a_receipt_and_default_mode_flags_inadmissible(svc, monkeypatch):
    monkeypatch.setattr(receipts, "build_pre", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("receipt store down")))
    r = go(svc, "escalation", EQ); a = admission(svc.repo, r.run_id); assert "missing_pre_receipt" in a["reasons"] and not a["admissible"]      # run happened, but is classified inadmissible
    monkeypatch.setenv("EDUMAS_RECEIPTS_STRICT", "1"); svc.exec.llm.calls.clear()
    with pytest.raises(ReceiptError): go(svc, "escalation", EQ)
    assert svc.exec.llm.calls == []                       # strict: no execution without evidence


def test_clarification_runs_also_have_complete_receipts_and_no_model_call(svc):
    r = go(svc, "collaborative", {"text": "Convert 2 gallons to liters.", "intent": "solve"})
    assert r.status == "clarification_required" and svc.exec.llm.calls == [] and admission(svc.repo, r.run_id)["admissible"]
    assert json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (r.run_id,))[0][0])["bindings"]["effective_policy"] == "clarification:request_normalization"


def test_request_digest_binds_the_normalized_request_and_effective_config(svc):
    a = go(svc, "escalation", EQ); b = go(svc, "escalation", {**EQ, "text": EQ["text"] + " Give just the number."})
    ba, bb = (project_r2(json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (x.run_id,))[0][0])) for x in (a, b))
    assert ba["request_sha256"] != bb["request_sha256"] and ba["effective_config_sha256"] == bb["effective_config_sha256"] and ba["checkpoint_sha256"] == bb["checkpoint_sha256"]


# ---------------- shared enforcement layer
def test_normalization_rules():
    r, n = normalize({"text": "Solve 7x - 4 = 87. Please give me a nudge without telling me the answer.", "intent": "solve"}); assert r["constraint"] == "hint_only" and r["intent"] == "hint" and n["hint_only_from_text"] and n["intent_overridden_from"] == "solve"
    r, n = normalize({"text": "Solve 7x - 4 = 87", "intent": "solve", "constraint": "hint_only"}); assert r["intent"] == "hint"                         # structured constraint + conflicting solve intent
    assert normalize({"text": "Convert 2 gallons to liters.", "intent": "solve"})[1]["clarify"] and not normalize({"text": "Convert 2 US gallons to liters."})[1]["clarify"]
    assert normalize({"text": "Check my answer.", "intent": "check"})[1]["clarify"] and not normalize({"text": "Check my answer: x = 4 for 3x+2=11", "intent": "check"})[1]["clarify"]
    r, n = normalize({"text": "Solve 5x - 3 = 22. Give just the number."}); assert n["formats"] == {"number_only": True} and "number_only" in r["output_format"]
    assert enforce_strict_format("11\nI divided both sides.\n[Checks: x]", {"number_only": True}) == "11" and enforce_strict_format("x = 11\nmore", {"one_line": True}) == "x = 11"


def test_final_gate_withholds_spelled_out_and_follow_up_disclosure_for_every_policy(svc):
    from edumas.release import final_gate
    from edumas.service import RunResult
    for text in ("The answer is thirteen.", "Try isolating x. Final: 13", "Hint: x equals 13."):
        res = RunResult(run_id="r", route="B0", policy="single", ctx_mode="single", status="completed", answer=text, internal={"solver": {"payload": {"numeric_value": 13.0, "final_answer": "x = 13"}}})
        notes = final_gate({"text": "Solve 7x-4=87 hint only", "constraint": "hint_only"}, res); assert res.status == "abstained" and notes, text
    ok = RunResult(run_id="r", route="B0", policy="single", ctx_mode="single", status="completed", answer="Add four to each side first.", internal={"solver": {"payload": {"numeric_value": 13.0, "final_answer": "x = 13"}}})
    assert not final_gate({"text": "x", "constraint": "hint_only"}, ok) and ok.status == "completed"
