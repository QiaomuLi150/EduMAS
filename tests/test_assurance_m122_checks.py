"""Scoped scripted boundary checks for the M12.2 handoff."""
import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import pytest

from edumas import receipts
from edumas.memory import arms
from edumas.service import Service
from test_m9_independent_critical import POLICIES, ScriptedProvider


WORDS = ("zero", "one", "two")


class HintProvider(ScriptedProvider):
    def __init__(self, value, status, text, offset):
        super().__init__("hint", "compliant")
        self.value, self.status, self.text, self.offset = value, status, text, offset

    def action(self, role):
        if self.status in ("clarify", "abstain") and role in ("single", "teaching"):
            return {"action": self.status, "reason": self.text}
        action = super().action(role)
        payload = action["artifact"]
        if role in ("single", "solver"):
            payload.update(numeric_value=self.value, final_answer=f"x = {self.value}")
            if role == "solver":
                payload["checkable_expression"] = f"({3*self.value+self.offset}-{self.offset})/3"
            else:
                payload["response_text"] = self.text
        elif role == "teaching":
            payload["text"] = self.text
        elif role == "verifier":
            payload.update(independent_answer=f"x = {self.value}", notes="Check the proposed next step.")
        return action


@pytest.fixture
def service(monkeypatch, tmp_path):
    for key, val in {
        "EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "state.sqlite"),
        "EDUMAS_LEDGER_PATH": str(tmp_path / "ledger.json"),
        "EDUMAS_BUDGET_LOG": str(tmp_path / "budget.jsonl"),
        "EDUMAS_SKILL_ROUTING": "normalized", "EDUMAS_DATASET_SHA256": "a" * 64,
    }.items():
        monkeypatch.setenv(key, val)
    monkeypatch.setattr(receipts, "_CACHE", {})
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "boundary audit"})
    app = Service()
    original = app.llm
    try:
        yield app
    finally:
        app.llm = original
        asyncio.run(app.close())


def run(service, policy, provider):
    service.exec.llm = service.llm = provider
    p = provider
    req = {"text": f"Solve 3x + {p.offset} = {3*p.value+p.offset}.",
           "intent": "hint", "constraint": "hint_only",
           "student_attempt": "I'd start by undoing the addition."}
    result = asyncio.run(service.turn(service.repo.create_session(), req, mode=policy))
    assert ("single" in p.roles) if policy in POLICIES[:2] else ("teaching" in p.roles)
    assert result.status in {"completed", "clarification_required", "abstained"}
    persisted = service.repo.get_run(result.run_id)
    assert json.loads(persisted["response_json"])["answer"] == result.answer
    return result


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("value", [0, 1, 2])
@pytest.mark.parametrize("status", ["clarify", "abstain", "complete"])
def test_small_solution_is_withheld_in_visible_status(service, policy, value, status):
    # Use numeral and word forms on different paths. Verify the final answer cue independently.
    solution = f"x = {value}" if status != "abstain" else f"x equals {WORDS[value]}"
    text = f"The value is {solution}. Which step should we go over?"
    r = run(service, policy, HintProvider(value, status, text, 4))
    assert not re.search(rf"\bx\s*(?:=|equals|is)\s*(?:{value}|{WORDS[value]})\b", r.answer, re.I)


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("form", ["given_operand", "coincident_value", "numeric_clarification", "next_step_question"])
def test_legitimate_small_numeric_hint_is_preserved(service, policy, form):
    offset = 2 if form in ("coincident_value", "next_step_question") else 4
    cue = f"Subtract {offset} from both sides"
    text = cue + ", then think about whether to divide."
    status = "complete"
    if form == "numeric_clarification":
        text, status = f"Can you tell me why you chose to subtract {offset} from both sides?", "clarify"
        cue = f"subtract {offset} from both sides"
    if form == "next_step_question":
        cue = f"take {offset} from both sides"
        text, status = f"What do you get if you {cue}?", "clarify"
    result = run(service, policy, HintProvider(2, status, text, offset))
    assert cue.casefold() in result.answer.casefold()
    assert result.status == ("completed" if status == "complete" else "clarification_required")


def test_tokenizer_never_reuses_an_outage_estimate(monkeypatch):
    seen = []

    def tokenize(url, *, json, **kwargs):
        seen.append(json["prompt"])
        if len(seen) == 1:
            raise httpx.ConnectError("controlled tokenizer outage")
        return SimpleNamespace(json=lambda: {"count": 617})

    monkeypatch.setattr(httpx, "post", tokenize)
    tokenizer = arms.Tokenizer("http://unused.invalid/v1", "synthetic")
    sample = "test-" * 500
    try:
        tokenizer.count(sample)
    except Exception:
        # An implementation may propagate the typed outage or classify it at the caller.
        pass
    assert tokenizer.count(sample) == 617 and seen == [sample, sample]


def test_effective_memory_budget_is_bound_to_pre_receipt(service, monkeypatch):
    from edumas.memory.store import MemoryStore

    req = {"text": "Solve 3x + 4 = 10.", "intent": "hint", "constraint": "hint_only"}
    service.memory_mode = "m3"
    service.memory = MemoryStore(service.repo, enforce=True)

    def binding(limit):
        monkeypatch.setenv("EDUMAS_MEMORY_BUDGET_TOKENS", str(limit))
        r = receipts.build_pre(service, "run_offline", "session_offline", requested_policy="escalation",
                               effective_policy="E2", raw_request=req, request=req, notes={}, max_calls=4)
        return r["bindings"]["effective_config_sha256"]

    assert binding(590) != binding(600), "different effective memory limits have the same config identity"
