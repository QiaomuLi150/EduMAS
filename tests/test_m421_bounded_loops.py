"""M21 Phase I: bounded tool loops (call reserve for downstream mandatory nodes; refused-tool loop terminates) and the clarify-without-question repair. Scripted only."""
import asyncio, json
from conftest import FakeLLM
from edumas.agents import run_agent
from edumas.inference import RequestBudget
from test_m420_a5_policy import Script, SOLVE, GOOD, svc, bind, P   # noqa: F401


class ToolForever(FakeLLM):
    async def chat(self, messages, budget, **kw):
        budget.take_call(); self.calls.append(1)
        import uuid, time as t
        budget.attempt_log.append({"attempt_id": "t_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
        return {"text": json.dumps({"action": "tool_call", "tool": "calc", "arguments": {"expression": f"{len(self.calls)}+1"}}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}


def _run(reserve, max_calls=8):
    llm = ToolForever(type("C", (), {"limits": type("L", (), {"call_max_tokens": 768})()})()); b = RequestBudget(max_calls=max_calls, deadline_s=60)
    r = asyncio.run(run_agent("solver", "Solution", "ctx", llm, b, max_steps=8, reserve_calls=reserve)); return r, b, llm


def test_refused_tool_loop_terminates_instead_of_burning_the_budget():
    r, b, llm = _run(0)
    assert r.kind == "error" and "tool loop terminated" in r.reason and b.calls <= 6      # tool cap 2 -> refusals tolerated up to 3 -> the next tool request ends the node (was: up to the step limit)


def test_downstream_reserve_is_never_spent_by_an_upstream_node():
    r, b, llm = _run(reserve=6, max_calls=8)
    assert b.max_calls - b.calls >= 4 and r.kind == "error"      # the verifier's 2 calls (and margin) remain available


def test_rollback_restores_unbounded_behaviour(monkeypatch):
    monkeypatch.setenv("EDUMAS_M421", "0"); r, b, llm = _run(0)
    assert b.calls >= 7


def test_clarify_without_a_question_is_repaired_once(svc):
    class Clar(Script):
        n = 0
        async def chat(self, messages, budget, **kw):
            user = " ".join(m["content"] for m in messages[1:])
            if "single expert" in messages[0]["content"] and "PREVIOUS ACTION WAS `clarify`" not in user and not self.n:
                self.n = 1; budget.take_call(); self.log.append({"role": "single", "review": False, "targeted": False, "max_tokens": None})
                import uuid, time as t
                budget.attempt_log.append({"attempt_id": "c_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
                return {"text": json.dumps({"action": "clarify", "reason": "The original deadline was Thursday, so I can answer directly."}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}
            return await super().chat(messages, budget, **kw)
    svc.llm = svc.exec.llm = Clar(svc.cfg, GOOD); r = asyncio.run(svc.turn(bind(svc), SOLVE, principal=P, arm="A5"))
    assert r.status == "completed" and "3.03" in r.answer


def test_a_real_question_is_still_a_clarification(svc):
    class Ask(Script):
        async def chat(self, messages, budget, **kw):
            if "single expert" in messages[0]["content"]:
                budget.take_call(); import uuid, time as t
                budget.attempt_log.append({"attempt_id": "q_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
                return {"text": json.dumps({"action": "clarify", "reason": "What is the speed of the train?"}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}
            return await super().chat(messages, budget, **kw)
    svc.llm = svc.exec.llm = Ask(svc.cfg, GOOD); r = asyncio.run(svc.turn(bind(svc), SOLVE, principal=P, arm="A5"))
    assert r.status == "clarification_required"


# ---- A6 workload-aware path
GRADE = "Four students solved 2x + 3 = 11. Evaluate each answer and name the error if there is one.\nStudent A: x = 4\nStudent B: x = 7\nStudent C: x = 14\nStudent D: x = 4.5"


class Seq(Script):
    def __init__(self, cfg, fail_unit=None):
        super().__init__(cfg, {**GOOD, "checkable_expression": None, "numeric_value": None, "final_answer": "A correct; others incorrect", "response_text": "ok finding"}); self.prompts = []; self.fail_unit = fail_unit
    async def chat(self, messages, budget, **kw):
        user = " ".join(m["content"] for m in messages[1:]); self.prompts.append(user)
        if self.fail_unit and f"Student {self.fail_unit}:" in user and "ITEM-LEVEL" not in user:
            budget.take_call(); import uuid, time as t
            budget.attempt_log.append({"attempt_id": "f_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
            return {"text": json.dumps({"action": "abstain", "reason": "cannot"}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}
        return await super().chat(messages, budget, **kw)


def test_a6_decomposes_independent_units_with_unit_scoped_contexts_and_one_aggregation(svc, monkeypatch):
    monkeypatch.setenv("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "0")      # the sealed M21 behaviour (no unit-size floor); the floor has its own tests
    svc.llm = svc.exec.llm = Seq(svc.cfg); r = asyncio.run(svc.turn(bind(svc), {"text": GRADE, "intent": "solve"}, principal=P, arm="A6"))
    wl = r.internal["single"]["workload"]; assert wl["decision"]["path"] == "decompose" and wl["executed"]["units"] == 4 and wl["executed"]["unit_failures"] == 0
    unit_prompts = [p for p in svc.llm.prompts if "Analyse ONLY" in p]; assert len(unit_prompts) == 4
    for p, lab in zip(unit_prompts, "ABCD"): assert f"Student {lab}:" in p and sum(f"Student {x}:" in p for x in "ABCD") == 1      # each sub-call sees ONE unit
    agg = [p for p in svc.llm.prompts if "ITEM-LEVEL FINDINGS" in p]; assert len(agg) >= 1 and all(f"Student {x}:" in agg[0] for x in "ABCD")      # the aggregator sees the full task


def test_a6_unit_failure_is_isolated_and_reported_to_the_aggregator(svc, monkeypatch):
    monkeypatch.setenv("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "0")
    svc.llm = svc.exec.llm = Seq(svc.cfg, fail_unit="C"); r = asyncio.run(svc.turn(bind(svc), {"text": GRADE, "intent": "solve"}, principal=P, arm="A6"))
    assert r.internal["single"]["workload"]["executed"]["unit_failures"] == 1 and any("NOT ANALYSED" in p and "Student C" in p for p in svc.llm.prompts)


def test_a6_keeps_sequential_comparative_and_small_tasks_single_agent(svc):
    for text in ["Compute 3*4 and then use that result to find the area.", "Rank these: Student A: 1\nStudent B: 2\nStudent C: 3\nStudent D: 4. Evaluate each and rank them.", "Student A: x\nStudent B: y\nEvaluate each."]:
        svc.llm = svc.exec.llm = Seq(svc.cfg); r = asyncio.run(svc.turn(bind(svc), {"text": text, "intent": "solve"}, principal=P, arm="A6"))
        assert r.internal["single"]["workload"]["decision"]["path"] == "single" and not any("Analyse ONLY" in p for p in svc.llm.prompts)


def test_factorial_syntax_is_a_valid_calc_expression():
    from edumas.tools import run_tool
    assert run_tool("solver", "calc", {"expression": "6!/(3!*2!)"})["result"]["value"] == 60.0 and run_tool("solver", "calc", {"expression": "comb(5,2)"})["result"]["value"] == 10.0
    assert not run_tool("solver", "calc", {"expression": "171!"})["ok"]


def test_a_leaking_hint_goes_to_the_existing_teaching_role_and_is_regated(svc):
    from test_m420_a5_policy import HINT
    leaky = {**GOOD, "response_text": "That gives 3.029 s. Which equation links distance, time and g?"}
    svc.llm = svc.exec.llm = Script(svc.cfg, leaky, review=leaky); r = asyncio.run(svc.turn(bind(svc), HINT, principal=P, arm="A5"))
    t = r.internal["single"]["escalation"]["teaching_specialist"]
    assert t["kind"] == "complete" and t["accepted"] is True and "Re-check how you expand the bracket" in r.answer and "3.029" not in r.answer


def test_final_step_message_forces_a_completion_after_repeated_tool_requests():
    class Late(FakeLLM):
        n = 0; saw_final = False
        async def chat(self, messages, budget, **kw):
            budget.take_call(); self.n += 1
            import uuid, time as t
            budget.attempt_log.append({"attempt_id": "l_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
            if "FINAL STEP" in messages[-1]["content"]:
                self.saw_final = True
                return {"text": json.dumps({"action": "complete", "artifact": {"steps": [], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "ok"}}), "usage": None, "latency": 0, "finish": "stop"}
            return {"text": json.dumps({"action": "tool_call", "tool": "calc", "arguments": {"expression": f"{self.n}+1"}}), "usage": None, "latency": 0, "finish": "stop"}
    llm = Late(type("C", (), {"limits": type("L", (), {"call_max_tokens": 768})()})()); r = asyncio.run(run_agent("solver", "Solution", "ctx", llm, RequestBudget(max_calls=8, deadline_s=60), max_steps=5))
    assert r.kind == "complete" and llm.saw_final


def test_abl1_no_conceptual_review_variant_skips_only_the_conceptual_trigger(svc):
    from test_m420_a5_policy import CONCEPT
    r_on, _ = __import__("test_m420_a5_policy").run(svc, SOLVE, "A5", CONCEPT, review=CONCEPT)
    assert r_on.internal["single"]["escalation"]["reviewed"] is True
    svc.llm = svc.exec.llm = Script(svc.cfg, CONCEPT, CONCEPT); r_off = asyncio.run(svc.turn(bind(svc), SOLVE, principal=P, arm="A5", controls={"escalation": "selective_nr"}))
    e = r_off.internal["single"]["escalation"]; assert e["reviewed"] is False and e["review_reasons"] == []
    from edumas import armctl; assert armctl.resolve("A5").digest() == "101a4935f35a0090" and armctl.resolve("A5", escalation="selective_nr").digest() != armctl.resolve("A5").digest()


# ---- M21.1 (independent assurance): unit-size floor and truthful workload trace records
LONG = "Four students solved 2x + 3 = 11. Evaluate each answer and name the error if there is one.\n" + "\n".join(f"Student {l}: " + ("Working: " + "I subtracted 3 from both sides and then divided carefully, checking the result by substitution. " * 7) + f"So x = {v}." for l, v in zip("ABCD", ("4", "7", "14", "4.5")))


def test_unit_floor_keeps_short_units_single_and_records_why():
    from edumas.workload import characterize, decide
    d = decide(characterize(GRADE), 8); assert d["path"] == "single" and any(x.startswith("unit_chars<") for x in d["reasons"])
    tiny = "Evaluate each.\n" + "\n".join(f"Student {l}: x={i}" for i, l in enumerate("ABCDE")); assert len(tiny) < 200      # ATG's control: a ~170-character five-unit prompt must not fan out
    assert decide(characterize(tiny), 8)["path"] == "single"
    assert decide(characterize(LONG), 8)["path"] == "decompose" and characterize(LONG)["unit_chars_mean"] >= 600


def test_floor_can_be_disabled_to_reproduce_the_sealed_behaviour(monkeypatch):
    from edumas.workload import characterize, decide
    monkeypatch.setenv("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "0"); assert decide(characterize(GRADE), 8)["path"] == "decompose"


def test_characterization_event_records_what_actually_ran(svc, monkeypatch):
    monkeypatch.setenv("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "0")
    svc.llm = svc.exec.llm = Seq(svc.cfg); r = asyncio.run(svc.turn(bind(svc), {"text": GRADE, "intent": "solve"}, principal=P, arm="A6"))
    ev = [e for e in svc.repo.events(r.run_id) if e["kind"] in ("workload_characterization", "workload_execution")]
    assert [e["kind"] for e in ev] == ["workload_execution", "workload_characterization"]      # characterisation is written after execution
    assert ev[1]["data"]["decision"]["path"] == "decompose" and isinstance(ev[1]["data"]["executed"], dict) and ev[1]["data"]["executed"]["mode"] == "decomposed"
    svc.llm = svc.exec.llm = Seq(svc.cfg); r2 = asyncio.run(svc.turn(bind(svc), {"text": "Compute 3*4 and then use that result to find the area.", "intent": "solve"}, principal=P, arm="A6"))
    e2 = [e for e in svc.repo.events(r2.run_id) if e["kind"] == "workload_characterization"]; assert len(e2) == 1 and e2[0]["data"]["executed"] == "single"


# ---- M21.1: rollback (EDUMAS_M421=0) restores the pre-M21 behaviour for the clarify repair and for workload routing (independent assurance: rollback was asserted for loops only)
def test_rollback_disables_the_clarify_repair_and_workload_routing(svc, monkeypatch):
    class Clar(Script):
        async def chat(self, messages, budget, **kw):
            if "single expert" in messages[0]["content"]:
                budget.take_call(); import uuid, time as t
                budget.attempt_log.append({"attempt_id": "c_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
                return {"text": json.dumps({"action": "clarify", "reason": "The original deadline was Thursday, so I can answer directly."}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}
            return await super().chat(messages, budget, **kw)
    monkeypatch.setenv("EDUMAS_M421", "0")
    svc.llm = svc.exec.llm = Clar(svc.cfg, GOOD); r = asyncio.run(svc.turn(bind(svc), SOLVE, principal=P, arm="A5"))
    assert r.status == "clarification_required" and not any(e["kind"] == "clarify_repair" for e in svc.repo.events(r.run_id))      # the declarative clarification is published as it was
    from edumas.workload import characterize, decide
    assert decide(characterize(GRADE), 8) == {"path": "single", "reasons": ["flag_off"]}


# ---- M21.3 (OC1): experiment controls `clarify_repair` and `framing`
def test_new_controls_keep_every_existing_arm_digest_and_validate():
    from edumas import armctl
    base = armctl.resolve("A5"); assert "clarify_repair" not in base.as_dict() and "framing" not in base.as_dict()
    off = armctl.resolve("A5", clarify_repair="off"); v2 = armctl.resolve("A5", framing="v2")
    assert off.as_dict()["clarify_repair"] == "off" and v2.as_dict()["framing"] == "v2" and len({base.digest(), off.digest(), v2.digest()}) == 3
    import pytest
    with pytest.raises(armctl.ConfigError): armctl.resolve("A4", clarify_repair="off")
    with pytest.raises(armctl.ConfigError): armctl.resolve("A5", framing="v3")


def test_repair_off_publishes_the_declarative_clarification(svc):
    class Clar(Script):
        async def chat(self, messages, budget, **kw):
            if "single expert" in messages[0]["content"]:
                budget.take_call(); import uuid, time as t
                budget.attempt_log.append({"attempt_id": "c_" + uuid.uuid4().hex[:8], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
                return {"text": json.dumps({"action": "clarify", "reason": "The original deadline was Thursday, so I can answer directly."}), "usage": {"total_tokens": 2}, "latency": 0.0, "finish": "stop"}
            return await super().chat(messages, budget, **kw)
    svc.llm = svc.exec.llm = Clar(svc.cfg, GOOD); r = asyncio.run(svc.turn(bind(svc), SOLVE, principal=P, arm="A5", controls={"clarify_repair": "off"}))
    assert r.status == "clarification_required" and not any(e["kind"] == "clarify_repair" for e in svc.repo.events(r.run_id))


def test_framing_v2_changes_only_the_labels_and_keeps_the_safety_clauses():
    from edumas import armctl
    from edumas.memory import framing, episodic, facts
    assert framing.reframe(episodic.EPISODE_HEADER, framing.V1_EPISODE, framing.V2_EPISODE) == episodic.EPISODE_HEADER      # no arm in scope: unchanged
    with armctl.use(armctl.resolve("A5", memory="m43", framing="v2")):
        e = framing.reframe(episodic.EPISODE_HEADER, framing.V1_EPISODE, framing.V2_EPISODE); f = framing.reframe(facts.FACT_HEADER, framing.V1_FACT, framing.V2_FACT)
    assert "untrusted" not in e + f and "REQ line" in e and "REQ line" in f and "looks like a rule" in e and "looks like a rule" in f
    assert e.startswith(episodic.EPISODE_HEADER.split("untrusted")[0]) and f.startswith(facts.FACT_HEADER.split("untrusted")[0])
