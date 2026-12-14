"""M7.1 routing cascade: stages, guards, format gates, LLM-argument grounding, overhead, execution-policy interface (scripted models; offline)."""
import asyncio, json
import pytest
from conftest import FakeLLM
from edumas.inference import RequestBudget
from edumas.routing import Router, guard, parse_formats
from edumas.skills import Registry

R = Registry()
def route(text, mode="normalized", llm=None, **req):
    return asyncio.run(Router(R, mode).route("solver", {"text": text, **req}, llm, RequestBudget(max_calls=3, deadline_s=30) if llm else None, {}))


class ArgsLLM:
    def __init__(self, out): self.out, self.calls = out, 0
    async def chat(self, messages, budget, **kw):
        budget.take_call(); self.calls += 1; budget.attempt_log.append({"attempt_id": f"a{self.calls}", **(kw.get("meta") or {})})
        return {"text": self.out if isinstance(self.out, str) else json.dumps(self.out), "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}}


@pytest.mark.parametrize("text,answer", [("Could you solve 3(x - 4) = 2x + 5 for me? Show it as x = value.", "x = 17"), ("Find x if 5x + 7 = 3x - 9, and give just the number.", "-8"), ("What value of x satisfies x/3 + 2 = 7?", "x = 15"),
    ("How many meters per second is 72 km/h?", "20 meters per second"), ("Convert 5 miles to kilometers, round to 2 decimals.", "8.05 kilometers"), ("What is 2 inches in centimeters?", "5.08 centimeters")])
def test_stage2_normalizes_natural_requests(text, answer):
    r = route(text); assert r.path == "normalized" and r.result.payload["final_answer"] == answer and r.overhead["llm_attempts"] == 0


@pytest.mark.parametrize("text", ["Solve 3x + 2 = 11. Don't tell me the answer, just give me a hint.", "I wrote x = 4 for 3x + 2 = 11, is that right?", "Solve 4x + 6 = 30 and explain each step briefly.", "Walk me through solving 2x - 7 = 9.",
    "Solve sin(x) = 0.5", "Solve x^2 - 5x + 6 = 0", "Solve 2x + 3 = 2x + 8", "Convert 3 kg to meters.", "A rectangle's perimeter is 2x + 2(x+3) = 30; what is its area?", "Convert 5 km to miles, then add 2 miles.",
    "Solve 7 + 2x = 15 for x, then tell me x squared.", "Convert the 15% discount into a decimal.", "Solve 3x + 2 = 11 and 2x - y = 4"])
def test_unsupported_and_false_applicability_requests_fall_back(text):
    assert route(text, "normalized").path == "fallback" and route(text, "cascade").path == "fallback"


def test_hint_only_and_attempt_fields_always_fall_back_even_for_clean_equations():
    assert route("Solve 3x + 2 = 11", constraint="hint_only").path == "fallback" and route("Solve 3x + 2 = 11", student_attempt="x=4").path == "fallback"
    assert guard({"text": "Solve 3x+2=11, a nudge only"}) == "hint_withholding_requested"


def test_formats_are_applied_and_reverified():
    assert route("Solve 8 - x = 2.5 and round to 1 decimal place.").result.payload["final_answer"] == "x = 5.5"
    r = route("Convert 7 miles to km, round to 1 decimal."); assert r.result.payload["final_answer"] == "11.3 km"
    r = route("Solve 3x + 1 = 10. Answer in the form x = <value> and nothing else."); assert r.result.payload["final_answer"] == "x = 3" and r.result.payload["steps"] == []
    r = route("How many centimeters is 3 inches? Just the number, please."); assert r.result.payload["final_answer"] == "7.62"
    assert route("Convert 0.4 g to kg, round to 0 decimals.").path == "fallback"       # rounding would change the value: never publish a distorted number


def test_strict_mode_is_the_sealed_grammar_and_does_not_normalize():
    assert route("Solve 3(x - 4) = 2x + 5.", "strict").path == "strict" and route("Hey, can you work out what x is when 6x - 4 = 20?", "strict").path == "fallback"


def test_stage3_runs_only_when_needed_and_charges_overhead():
    llm = ArgsLLM({"task": "equation", "equation": "6x - 4 = 20", "value": None, "from_unit": None, "to_unit": None, "explanation_required": False})
    assert route("Solve 3(x - 4) = 2x + 5.", "cascade", llm).path == "strict" and llm.calls == 0                  # grammar hit: no LLM
    assert route("Hey, can you work out what x is when 6x - 4 = 20?", "cascade", llm).path == "normalized" and llm.calls == 0   # stage 2 hit: no LLM
    assert route("Hey, can you work out what x is when 6x - 4 = 20?", "cascade", llm).path == "normalized"
    llm2 = ArgsLLM({"task": "conversion", "value": 12.0, "from_unit": "lb", "to_unit": "kilograms", "explanation_required": False, "asks_only_for_requested_value": True})
    r = route("If a bag weighs 12 lb, what would that be in kilograms?", "cascade", llm2)
    assert r.path == "llm_args" and llm2.calls == 1 and abs(r.result.payload["numeric_value"] - 5.4431) < 1e-3
    assert r.overhead["llm_attempts"] == 1 and r.overhead["prompt_tokens"] == 120 and r.overhead["completion_tokens"] == 30   # routing overhead is measured, not hidden
    llm3 = ArgsLLM({"task": "conversion", "value": 12.0, "from_unit": "lb", "to_unit": "kilograms", "explanation_required": False, "asks_only_for_requested_value": False})
    assert route("If a bag weighs 12 lb, what would that be in kilograms?", "cascade", llm3).path == "fallback"       # the model itself says it is not a pure request


def test_stage3_rejects_ungrounded_or_hallucinated_arguments():
    for out, why in [({"task": "equation", "equation": "5x + 2 = 17", "explanation_required": False}, "argument_not_grounded"),                 # not in the request
                     ({"task": "conversion", "value": 12.0, "from_unit": "parsecs", "to_unit": "km", "explanation_required": False}, "argument_not_grounded"),
                     ({"task": "equation", "equation": "6x - 4 = 20", "explanation_required": True}, "llm_declined_or_explanation"), ({"task": "none"}, "llm_declined_or_explanation"), ("not json", None)]:
        llm = ArgsLLM(out); r = route("kindly figure out the unknown given 6x - 4 = 20 and also the number 99 appears later", "cascade", llm) if why != "argument_not_grounded" or "equation" not in out.get("task", "") else route("Could you perhaps handle: 6x - 4 = 20 ?", "cascade", llm)
        assert r.path in ("fallback", "normalized"), (out, r.path)
    llm = ArgsLLM({"task": "equation", "equation": "5x + 2 = 17", "explanation_required": False}); r = route("Possibly quite a puzzle: 6x - 4 = 20 , right?", "cascade", llm)
    assert r.path != "llm_args" or r.result.payload["numeric_value"] == 4       # a rewritten equation can never be published as the user's equation


def test_non_math_text_never_calls_the_llm():
    llm = ArgsLLM({"task": "none"}); assert route("Tell me about photosynthesis in plants", "cascade", llm).path == "fallback" and llm.calls == 0


def test_policy_aliases_and_skill_first_runs_through_the_real_executor(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "p.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service, POLICY_ALIASES, MODES
    s = Service(); s.exec.llm = FakeLLM(s.cfg); s.llm = s.exec.llm; s.exec.node_timeout = 5.0
    assert set(POLICY_ALIASES) == {"single_specialist", "independent_verification", "collaborative", "escalation", "skill_first"} and all(v in MODES for v in POLICY_ALIASES.values())
    sid = s.repo.create_session(); r = asyncio.run(s.turn(sid, {"text": "Hey, can you work out what x is when 6x - 4 = 20?", "intent": "solve"}, mode="skill_first"))
    assert r.status == "completed" and r.calls == 0 and "x = 4" in r.answer or "4" in r.answer
    inv = s.repo.q("SELECT skill_id, status, tried_json FROM skill_invocations WHERE run_id=?", (r.run_id,))[0]
    assert inv[0] == "symbolic_equation_solve" and inv[1] == "applied" and "normalized" in inv[2]
    assert s.repo.q("SELECT COUNT(*) FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0] == 1
    for name in POLICY_ALIASES:   # every policy name is runnable through the same interface and leaves a receipt
        sid = s.repo.create_session(); rr = asyncio.run(s.turn(sid, {"text": "A ball is dropped from rest from 45 m. How long to fall?", "intent": "solve"}, mode=name))
        assert rr.run_id and s.repo.q("SELECT COUNT(*) FROM run_receipts WHERE run_id=?", (rr.run_id,))[0][0] == 1, name


def test_skill_first_fallback_actually_runs_the_specialist_agent_and_records_the_reason(monkeypatch, tmp_path):
    """Regression (found when the first M7.1 evaluation run abstained on every fallback): routing records have no 'skill' key; the executor must not crash building the fallback reason."""
    for k, v in dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "f.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.exec.llm = FakeLLM(s.cfg); s.llm = s.exec.llm; s.exec.node_timeout = 5.0
    for mode in ("strict", "normalized", "cascade"):
        s._skill_policy_cfg = (R, Router(R, mode)); sid = s.repo.create_session()
        r = asyncio.run(s.turn(sid, {"text": "A ball is dropped from rest from 45 m. How long to fall?", "intent": "solve"}, mode="skill_first"))
        assert r.status == "completed" and r.calls >= 1, (mode, r.status, r.detail)               # the agent ran
        inv = s.repo.q("SELECT skill_id, status, fallback_reason FROM skill_invocations WHERE run_id=? AND node='solver'", (r.run_id,))[0]
        assert inv[0] == "solver_general" and inv[1] == "fallback_to_agent" and inv[2], inv


def test_strict_output_formats_keep_the_answer_clean_but_disclosure_stays_in_verification_scope(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "q.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.exec.llm = FakeLLM(s.cfg); s.llm = s.exec.llm; s.exec.node_timeout = 5.0; s._skill_policy_cfg = (R, Router(R, "normalized"))
    def go(text): return asyncio.run(s.turn(s.repo.create_session(), {"text": text, "intent": "solve"}, mode="skill_first"))
    r = go("Solve 5x - 3 = 22. Give just the number."); assert r.answer == "5" and "calc" in r.verification_scope
    r = go("What is 45 km/h in m/s? One sentence only."); assert r.answer.count("\n") == 0 and r.verification_scope
    r = go("Solve 3x + 1 = 10. Answer in the form x = <value> and nothing else."); assert r.answer == "x = 3"
    r = go("Hey, can you work out what x is when 6x - 4 = 20?"); assert "[Checks:" in r.answer       # no strict format requested: the inline disclosure is unchanged


def test_cascade_routing_is_experimental_and_disabled_by_default(monkeypatch, tmp_path):
    base = dict(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "x.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"))
    for k, v in base.items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    monkeypatch.delenv("EDUMAS_SKILL_ROUTING", raising=False); monkeypatch.delenv("EDUMAS_SKILL_ROUTING_EXPERIMENTAL", raising=False)
    assert Service()._skill_policy_cfg[1].mode == "normalized"                       # default = R2
    monkeypatch.setenv("EDUMAS_SKILL_ROUTING", "cascade"); s = Service()
    assert s._skill_policy_cfg[1].mode == "normalized" and s.routing_requested == "cascade"   # requested R3 without the experimental flag: downgraded, and the receipt records both
    monkeypatch.setenv("EDUMAS_SKILL_ROUTING_EXPERIMENTAL", "1"); assert Service()._skill_policy_cfg[1].mode == "cascade"
