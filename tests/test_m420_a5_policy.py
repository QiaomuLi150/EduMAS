"""M20 A5 (single-agent-first, selective escalation): the policy is interpretable and every escalation has an observable reason. Scripted model only; no live inference."""
import asyncio, json
import pytest
from conftest import FakeLLM
from edumas import armctl
from test_m15b_arms import svc, bind, P      # noqa: F401  (fixture reuse: sqlite service with memory off for the single arms)

SOLVE = {"text": "A ball is dropped from rest from 45 m. Use g = 9.81 m/s^2. How long until it lands?", "intent": "solve"}
HINT = {"text": "A ball is dropped from rest from 45 m. Use g = 9.81 m/s^2. How long until it lands? Give me a hint.", "student_attempt": "I divided distance by acceleration.", "intent": "hint", "constraint": "hint_only"}
GOOD = {"steps": ["t=sqrt(2h/g)"], "checkable_expression": "sqrt(2*45/9.81)", "numeric_value": 3.0289126640769135, "units": "s", "final_answer": "3.029 s", "response_text": "It lands after about 3.03 s."}
BAD = {**GOOD, "numeric_value": 4.0, "final_answer": "4.0 s", "response_text": "It lands after 4.0 s."}
CONCEPT = {"steps": ["reason"], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "Heavier objects do not fall faster in vacuum.", "response_text": "In a vacuum they fall together."}


class Script(FakeLLM):
    def __init__(self, cfg, draft, review=None, verifier=None):
        super().__init__(cfg); self.draft, self.review, self.verifier, self.log = draft, review, verifier, []
    async def chat(self, messages, budget, **kw):
        sysm = messages[0]["content"]; user = " ".join(m["content"] for m in messages[1:])
        role = "verifier" if "Verifier" in sysm else ("single" if "single expert" in sysm else "other")
        if role == "other": return await super().chat(messages, budget, **kw)
        budget.take_call(); import uuid, time as t
        budget.attempt_log.append({"attempt_id": "s_" + uuid.uuid4().hex[:10], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
        self.log.append({"role": role, "review": "SELF-REVIEW" in user, "targeted": "DETERMINISTIC CHECK OF YOUR DRAFT" in user, "max_tokens": kw.get("max_tokens")})
        if "TOOL_RESULT" not in user and role == "verifier": out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
        elif "TOOL_RESULT" not in user and self.draft.get("checkable_expression"): out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
        elif role == "verifier": out = {"action": "complete", "artifact": self.verifier}
        else: out = {"action": "complete", "artifact": (self.review if ("SELF-REVIEW" in user and self.review) else self.draft)}
        return {"text": json.dumps(out), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, "latency": 0.0, "finish": "stop"}


def run(svc, req, arm, draft, review=None, verifier=None):
    svc.llm = svc.exec.llm = Script(svc.cfg, draft, review, verifier)
    sid = bind(svc)
    r = asyncio.run(svc.turn(sid, req, principal=P, arm=arm)); return r, svc.llm.log


def test_a5_machine_checked_draft_needs_one_pass_and_no_review(svc):
    r5, log5 = run(svc, SOLVE, "A5", GOOD)
    r1, log1 = run(svc, SOLVE, "A1", GOOD, review=GOOD)
    assert r5.status == "completed" and r1.status == "completed"
    assert not any(c["review"] for c in log5) and len(log5) == 2 and any(c["review"] for c in log1) and len(log1) == 4      # A1 always reviews; A5 spends nothing when V1 passes
    esc = r5.internal["single"]["escalation"]
    assert esc["review_reasons"] == [] and esc["reviewed"] is False and esc["verifier"] is None and esc["v1_draft"]["status"] == "checks_passed"


def test_a5_hint_only_always_gets_the_targeted_review(svc):
    hint_draft = {**GOOD, "numeric_value": None, "checkable_expression": None, "final_answer": "n/a", "response_text": "Which equation links distance, time and g?"}
    r, log = run(svc, HINT, "A5", hint_draft, review=hint_draft)
    assert any(c["review"] and c["targeted"] for c in log) and "hint_only_constraint" in r.internal["single"]["escalation"]["review_reasons"]


def test_a5_arithmetic_mismatch_is_reviewed_and_a_changed_answer_goes_to_the_independent_verifier(svc):
    ok = {"status": "pass", "independent_answer": "3.03 s", "issue_codes": [], "implicated_roles": [], "notes": "ok"}
    r, log = run(svc, SOLVE, "A5", BAD, review=GOOD, verifier=ok)
    esc = r.internal["single"]["escalation"]
    assert any(c["review"] and c["targeted"] for c in log) and esc["review_changed_answer"] is True and esc["verifier"]["why"] == ["review_changed_the_answer"]
    assert r.status == "completed" and "3.03" in r.answer and any(c["role"] == "verifier" for c in log)


def test_a5_independent_verifier_disagreement_is_calibrated_abstention(svc):
    no = {"status": "fail", "independent_answer": "5 s", "issue_codes": ["wrong_answer"], "implicated_roles": ["solver"], "notes": "differs"}
    r, log = run(svc, SOLVE, "A5", BAD, review=GOOD, verifier=no)
    assert r.status == "abstained" and "UNRESOLVED" in r.detail and "3.03" not in r.answer


def test_a5_conceptual_answer_is_reviewed_because_nothing_was_machine_checked(svc):
    r, log = run(svc, SOLVE, "A5", CONCEPT, review=CONCEPT)
    assert r.internal["single"]["escalation"]["review_reasons"][0].startswith("numeric_claim_not_machine_checked") and any(c["review"] for c in log)


def test_pre_m20_arm_digests_and_records_are_unchanged():
    assert armctl.resolve("A1").digest() == "b486f4056ed9b16d" and "escalation" not in armctl.resolve("A1").record()["controls"]
    c = armctl.resolve("A5"); assert c.base_mode == "B5" and c.record()["controls"]["escalation"] == "selective" and c.digest() != armctl.resolve("A1").digest()
    with pytest.raises(armctl.ConfigError): armctl.resolve("A4", escalation="selective")


def test_single_path_memory_use_instruction_only_when_a_memory_block_is_present(svc, monkeypatch):
    seen = []
    class Spy(Script):
        async def chat(self, messages, budget, **kw):
            seen.append(" ".join(m["content"] for m in messages[1:])); return await super().chat(messages, budget, **kw)
    svc.llm = svc.exec.llm = Spy(svc.cfg, GOOD); sid = bind(svc)
    asyncio.run(svc.turn(sid, SOLVE, principal=P, arm="A5")); assert not any("REQ-7 memory-use" in t for t in seen)      # no memory block: E2 prompts are untouched
    seen.clear(); req = {**SOLVE, "_mem": {"single": "LEARNER MEMORY (past-session data)\n- [M:mi_x@v1] learner preference (explanation length): short explanations"}}
    from edumas.baselines import run_single
    asyncio.run(run_single(svc, req, bind(svc), "adaptive")); assert any("REQ-7 memory-use" in t and "NEWEST" in t for t in seen)
    monkeypatch.setenv("EDUMAS_M420", "0"); seen.clear(); asyncio.run(run_single(svc, req, bind(svc), "adaptive")); assert not any("REQ-7 memory-use" in t for t in seen)


def test_hint_only_leak_is_named_in_the_review_and_leaking_sentences_are_dropped_if_it_persists(svc):
    from edumas import hygiene
    sol = {"final_answer": "3.029 s", "numeric_value": 3.0289126640769135}
    assert hygiene.drop_leaking_sentences("Use t = sqrt(2h/g). So t = 3.029 s. Which quantity is h?", sol) == "Use t = sqrt(2h/g). Which quantity is h?"
    assert hygiene.drop_leaking_sentences("The answer is 3.029 s.", sol) is None
    leaky = {**GOOD, "response_text": "Use t = sqrt(2h/g); that gives 3.029 s. Which equation links distance, time and g to start with?"}
    r, log = run(svc, HINT, "A5", leaky, review=leaky)
    assert any(c["review"] and c["targeted"] for c in log) and r.status == "completed" and "3.029" not in r.answer and (r.internal["single"]["escalation"].get("leak_sentences_dropped") is True or r.internal["single"]["escalation"].get("teaching_specialist", {}).get("accepted") is True)      # M21: the Teaching role is tried first; sentence deletion remains the fallback
