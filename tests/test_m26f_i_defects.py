"""Two product defects the M26-I rehearsal exposed: a wasted model call after every tool use, and no tutoring instructions outside the curriculum."""
import asyncio, json
import pytest
from edumas.agents import run_agent, SINGLE_SCHEMA
from edumas.baselines import SingleOut
from edumas.edu import context as ec, natural, policy
from edumas.edu.curriculum import Curriculum
from edumas.inference import RequestBudget

CUR = Curriculum.multi()


class ToolThenAnswer:
    cfg = None

    def __init__(self): self.output_limits = []

    async def chat(self, messages, budget, max_tokens=None, **k):
        self.output_limits.append(max_tokens)
        if len(self.output_limits) == 1: return {"text": json.dumps({"action": "tool_call", "tool": "calc", "arguments": {"expression": "6*7"}}), "usage": {}, "finish": "stop"}
        return {"text": json.dumps({"action": "complete", "artifact": {"steps": [], "numeric_value": 42, "final_answer": "42", "response_text": "42"}}), "usage": {}, "finish": "stop"}


def test_the_call_after_a_tool_use_keeps_a_usable_output_limit():
    llm = ToolThenAnswer()
    r = asyncio.run(run_agent("single", "Solution", "what is 6 times 7?", llm, RequestBudget(max_calls=8, deadline_s=60), max_tokens=900, schema=SINGLE_SCHEMA, payload_model=SingleOut))
    assert r.kind == "complete" and len(llm.output_limits) == 2
    assert llm.output_limits[1] == llm.output_limits[0] >= 256      # it was the tool cap (a handful of tokens)


def test_outside_the_curriculum_the_tutor_is_told_not_to_give_the_answer_when_asked_not_to():
    held = ec.general_block({"answer_policy": "hint_only"}, {})
    assert "do not state the final answer" in held
    open_ = ec.general_block({}, {"pref.style": {"value": "visual"}})
    assert "solve it completely" in open_ and "diagram" in open_
    assert "do not state the final answer" in ec.general_block({}, {"pref.answer_policy": {"value": "hint_only"}})


def test_in_a_turn_the_general_instructions_reach_the_model(monkeypatch, tmp_path):
    from test_m12_memory_budget_receipt import make
    from edumas.auth import Principal
    svc = make(monkeypatch, tmp_path); pr = Principal("p", frozenset({"L"})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, "L", pr)
    seen = []
    original = svc._edu_prepare_m23

    def record(*a, **k):
        out = original(*a, **k); seen.append(out["_edu"]["blocks"]); return out
    svc._edu_prepare_m23 = record
    from test_m22_pedagogy_pipeline import EduLLM
    svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Look at your second step again.")
    asyncio.run(svc.turn(sid, {"text": "A farm sells sacks of rice. Where did my arithmetic go wrong? Please don't just give me the answer.", "edu": {"course": "calc101"}}, principal=pr, arm="A5",
                         controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p", "semantic_index": False}))
    assert seen and "do not state the final answer" in seen[0]["pedagogy"] and not seen[0]["plan"]


@pytest.mark.parametrize("text", ["Please don't just give me the answer.", "don't give me the answer", "please don't tell me the answer", "don't just tell me the solution", "do not show me the solution",
                                  "I don't want the full solution", "I don't want you to give me the answer"])
def test_asking_not_to_be_told_is_not_read_as_asking_to_be_told(text):
    """The permission pattern matched INSIDE the refusal, so "don't just give me the answer" allowed the answer to be revealed."""
    intents = natural.extract(CUR, text, None).intents
    assert intents.get("answer_policy") == "hint_only" and not intents.get("full_solution") and not natural.not_negated(policy.FULL, text)


@pytest.mark.parametrize("text", ["just give me the answer", "show me the full solution", "I don't know, just give me the answer", "I can't do it, just tell me the answer", "can you walk me through the whole thing"])
def test_asking_for_the_answer_still_works(text):
    intents = natural.extract(CUR, text, None).intents
    assert intents.get("full_solution") and intents.get("answer_policy") != "hint_only"


@pytest.mark.parametrize("text", ["I don't know the answer to this", "why don't you give me a hint", "I never get these right"])
def test_ordinary_negations_are_left_alone(text):
    assert natural.extract(CUR, text, None).intents.get("full_solution") is None
