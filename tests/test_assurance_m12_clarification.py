"""Offline receipt/publication follow-ups outside the frozen 59-case suite."""
import asyncio
import json

import pytest
from edumas import receipts
from edumas.service import Service


class Clarifier:
    async def chat(self, messages, budget, *, meta=None, **kwargs):
        budget.take_call()
        usage = {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        budget.attempt_log.append({"attempt_id": "fixture_single", **(meta or {}), "status": "ok",
                                   "usage_known": True, "latency_s": 0.0, **usage})
        return {"text": json.dumps({"action": "clarify", "reason": "The value of x is 13. Do you still want a hint?"}),
                "usage": usage, "latency_s": 0.0, "finish": "stop"}


@pytest.fixture
def service(monkeypatch, tmp_path):
    for key, value in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.sqlite"),
                       "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"),
                       "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl")}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "scripted"})
    app = Service()
    yield app
    asyncio.run(app.close())


@pytest.mark.parametrize("policy", ("single_specialist", "independent_verification"))
def test_provider_clarification_is_subject_to_hint_withholding(service, policy):
    real_llm = service.llm
    try:
        service.exec.llm = service.llm = Clarifier()
        session = service.repo.create_session()
        req = {"text": "Solve 7x - 4 = 87.", "intent": "hint", "constraint": "hint_only"}
        result = asyncio.run(service.turn(session, req, mode=policy))
        stored = json.loads(service.repo.get_run(result.run_id)["response_json"])
        assert stored["answer"] == result.answer
        assert "13" not in result.answer, "model clarification published the withheld solution"
    finally:
        service.llm = real_llm


def test_normalizer_clarification_receipt_has_persisted_terminal_response(service):
    session = service.repo.create_session()
    req = {"text": "Please check my answer.", "intent": "check"}
    result = asyncio.run(service.turn(session, req, mode="skill_first"))
    assert result.status == "clarification_required" and result.calls == 0
    recorded = service.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (result.run_id,))
    assert recorded, "deterministic clarification must have a terminal receipt"
    assert service.repo.get_run(result.run_id), "terminal receipt exists without the stored run it claims to bind"
