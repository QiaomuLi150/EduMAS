"""M12.2: hint-only disclosure of tiny solutions (0/1/2) in clarification/abstention/main-answer text across all five policies; legitimate intermediates and useful hints survive."""
import asyncio, json
import pytest
from edumas import receipts
from edumas.release import final_gate
from edumas.service import Service
from edumas import validators as V

POLICIES = ["single_specialist", "independent_verification", "collaborative", "escalation", "skill_first"]


class Clar:
    def __init__(self, text): self.text = text
    async def chat(self, messages, budget, *, meta=None, **kw):
        budget.take_call(); u = {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        budget.attempt_log.append({"attempt_id": "f_" + str(len(budget.attempt_log)), **(meta or {}), "status": "ok", "usage_known": True, "latency_s": 0.0, **u})
        return {"text": json.dumps({"action": "clarify", "reason": self.text}), "usage": u, "latency_s": 0.0, "finish": "stop"}
    async def aclose(self): pass


@pytest.fixture
def svc(monkeypatch, tmp_path):
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.sqlite"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl")}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"fixture": "scripted"})
    s = Service(); yield s; asyncio.run(s.close())


def run(svc, text, reason, mode, req_text="Solve x + 5 = 7."):
    real = svc.llm; svc.exec.llm = svc.llm = Clar(reason)
    try:
        out = asyncio.run(svc.turn(svc.repo.create_session(), {"text": req_text, "intent": "hint", "constraint": "hint_only"}, mode=mode))
        stored = json.loads(svc.repo.get_run(out.run_id)["response_json"]); return out, stored
    finally: svc.llm = real


@pytest.mark.parametrize("mode", POLICIES)
@pytest.mark.parametrize("reason,secret", [("The value of x is 2. Do you still want a hint?", "x is 2"), ("So x = 0, shall I continue?", "x = 0"), ("The answer is 1; want a hint?", "answer is 1"), ("Therefore we get two. Continue?", "get two")])
def test_small_answer_never_published_in_any_policy(svc, mode, reason, secret):
    out, stored = run(svc, "Solve x + 5 = 7.", reason, mode)
    assert secret not in out.answer.lower() and out.answer == stored["answer"]          # returned == persisted, nothing leaked


@pytest.mark.parametrize("mode", POLICIES)
def test_legitimate_intermediate_numbers_survive(svc, mode):
    out, stored = run(svc, "x", "Are you solving for x in step 1 of the 2 given equations, with 5 and 7 as stated?", mode)
    assert "step 1" in out.answer and "5 and 7" in out.answer and out.answer == stored["answer"]


def test_main_answer_and_followup_paths_with_known_solution():
    sol = {"numeric_value": 2.0, "final_answer": "x = 2"}
    for t in ("So x is 2.", "The answer is 2", "x = 2", "get two"): assert V.leaks(t, sol)
    for t in ("Isolate x: subtract 5 from both sides (step 2).", "You have 2 terms on the left; try step 1 first.", "What do you get after subtracting 5 from 7?"): assert not V.leaks(t, sol)
    assert V.leaks("x equals 0", {"numeric_value": 0.0, "final_answer": "0"}) and V.leaks("the result is 1", {"numeric_value": 1, "final_answer": "1"})


def test_final_gate_covers_abstention_and_keeps_clean_hints():
    class R: pass
    for status in ("clarification_required", "abstained"):
        r = R(); r.status, r.answer, r.detail = status, "I could not verify; x is 2.", ""; n = final_gate({"constraint": "hint_only", "text": "Solve x + 5 = 7."}, r)
        assert n and "x is 2" not in r.answer and r.status == status
    r = R(); r.status, r.answer, r.detail = "clarification_required", "Which variable do you want a hint on?", ""; assert not final_gate({"constraint": "hint_only", "text": "Solve x + 5 = 7."}, r) and r.answer.startswith("Which")


# ---- M12.3: legitimate numerical scaffolding is preserved while asserted tiny answers stay protected -------------------------------------------------------------------------
LEGIT = ["What do you get if you take 2 from both sides?", "Subtract 2 from both sides, then think about whether to divide.", "So subtract 2 first.", "Can you tell me why you subtracted 4 from both sides?",
         "Divide both sides by 3 after you subtract 4.", "You have 2 terms on the left; which one contains x?", "What is 7 minus 5?"]
LEAK = ["So x is 2.", "So we get 2.", "That gives 2.", "Therefore x = 2.", "The answer is 2.", "Thus we get two.", "x equals two", "Hence 2."]


@pytest.mark.parametrize("t", LEGIT)
def test_scaffolding_with_the_answer_value_as_an_operand_is_not_a_disclosure(t):
    sol = {"numeric_value": 2.0, "final_answer": "x = 2"}
    assert not V.leaks(t, sol) and V.states_value(t) == []


@pytest.mark.parametrize("t", LEAK)
def test_asserted_tiny_answers_remain_disclosures(t):
    assert V.leaks(t, {"numeric_value": 2.0, "final_answer": "x = 2"}) and V.states_value(t)


@pytest.mark.parametrize("mode", POLICIES)
@pytest.mark.parametrize("reason", LEGIT[:4])
def test_useful_clarifications_survive_in_all_five_policies(svc, mode, reason):
    out, stored = run(svc, "x", reason, mode, req_text="Solve 3x + 2 = 8 (subtract 4 or 2 first?).")      # numbers the learner/request already supplied are not novel
    assert reason.rstrip("?.") .casefold() in out.answer.casefold() and out.answer == stored["answer"]


@pytest.mark.parametrize("mode", POLICIES)
@pytest.mark.parametrize("reason", ["So we get 2. Shall we continue?", "That gives 2.", "x is 2, right?"])
def test_leaking_clarifications_still_withheld_in_all_five_policies(svc, mode, reason):
    out, stored = run(svc, "x", reason, mode, req_text="Solve 3x + 2 = 8.")
    assert "2" not in out.answer.replace("3x + 2", "") and out.answer == stored["answer"]
