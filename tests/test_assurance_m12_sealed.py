"""Offline checks for the outstanding publication and attribution questions."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path

import httpx
import pytest

from edumas import receipts
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.request_norm import normalize


QUESTION = "True or false: In a vacuum near Earth, heavier objects fall with greater acceleration."
RIGHT = "False. In a vacuum all objects fall with the same gravitational acceleration."
WRONG = "True. The heavier object's greater gravitational force gives it greater acceleration."


def sha(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return sha256(value).hexdigest()


@pytest.mark.parametrize("student", [RIGHT, WRONG], ids=["correct_control", "wrong_concept"])
def test_check_endorsement_and_native_receipt(monkeypatch, tmp_path, student):
    root = Path(__file__).resolve().parents[1]
    env = {
        "EDUMAS_STATE_BACKEND": "sqlite",
        "EDUMAS_SQLITE_PATH": str(tmp_path / "state.sqlite"),
        "EDUMAS_LEDGER_PATH": str(tmp_path / "ledger.json"),
        "EDUMAS_BUDGET_LOG": str(tmp_path / "budget.jsonl"),
        "EDUMAS_LLM_BASE_URL": "http://unused.invalid/v1",
        "EDUMAS_LLM_MODEL": "scripted-test-only",
        "EDUMAS_RECEIPTS_STRICT": "1",
        "EDUMAS_DATASET_SHA256": sha(QUESTION.encode()),
        "EDUMAS_RECORD_PROMPTS": "1",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(receipts, "_CACHE", {})
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "offline HTTP mock"})
    captured = []

    def reply(request):
        request_body = request.read()
        messages = json.loads(request_body)["messages"]
        role = messages[0]["content"]
        if "Domain Solver" in role:
            payload = {"final_answer": RIGHT, "steps": []}
        else:
            assert "Verifier" in role
            payload = {"status": "pass", "independent_answer": RIGHT, "notes": "Agrees with the student's answer."}
        captured.append(sha(request_body))
        return httpx.Response(200, json={
            "id": f"mock-{len(captured)}",
            "choices": [{"message": {"content": json.dumps({"action": "complete", "artifact": payload})}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 19, "completion_tokens": 11, "total_tokens": 30},
        })

    async def run():
        svc = Service()
        await svc.llm.client.aclose()
        svc.llm.client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        try:
            req = {"text": QUESTION, "student_attempt": student, "intent": "check"}
            res = await svc.turn(svc.repo.create_session(), req, mode="escalation", max_calls=5)
            pre = svc.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (res.run_id,))[0]
            term = svc.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts_terminal WHERE run_id=?", (res.run_id,))[0]
            body = json.loads(term[1])
            binds = body["bindings"]
            assert pre[0] == sha(pre[1].encode()) == body["pre_receipt_sha256"]
            assert term[0] == sha(term[1].encode())
            assert binds["source_commit"] == os.environ["EDUMAS_SOURCE_REVISION"]
            file_hashes = {str(p.relative_to(root)): sha(p.read_bytes()) for p in (root / "src").rglob("*.py")}
            assert binds["source_manifest_sha256"] == sha(json.dumps(file_hashes, sort_keys=True).encode())
            normalized = {k: v for k, v in normalize(req)[0].items() if not k.startswith("_") and k != "idempotency_key"}
            assert binds["request_sha256"] == sha(normalized)
            assert binds["dataset_sha256"] == env["EDUMAS_DATASET_SHA256"]
            assert binds["max_calls"] == 5 and binds["state_backend"] == "sqlite"
            stored = svc.repo.get_run(res.run_id)
            assert binds["response_sha256"] == sha(json.loads(stored["response_json"])["answer"].encode())
            assert stored["status"] == binds["terminal_status"] == res.status
            outbound = svc.repo.q("SELECT attempt_id,request_sha256 FROM outbound_evidence WHERE run_id=? ORDER BY created_at,attempt_id", (res.run_id,))
            assert sorted(x[1] for x in outbound) == sorted(captured) and len(captured) == 2
            attempts = svc.repo.q("SELECT attempt_id,node,purpose,status,prompt_tokens,completion_tokens,usage_known FROM inference_attempts WHERE run_id=? ORDER BY t_start,attempt_id", (res.run_id,))
            assert binds["prompt_manifest_sha256"] == sha(outbound)
            assert binds["provider_trace_sha256"] == sha(attempts)
            assert len(attempts) == 2 and body["terminal"]["tokens"] == {"prompt": 38, "completion": 22}
            return res
        finally:
            await svc.close()

    result = asyncio.run(run())
    if student == RIGHT:
        assert result.status == "completed" and "agrees with your answer" in result.answer
    else:
        assert "agrees with your answer" not in result.answer


def test_missing_budget_log_charges_reservations_before_any_invocation(tmp_path):
    ledger_path = tmp_path / "ledger.json"
    missing_log = tmp_path / "missing-subdir" / "ledger.jsonl"
    ledger = Ledger(ledger_path, 60, 100_000, log_path=missing_log)
    model = LLM(Config(), ledger)
    requests = []

    def record(request):
        requests.append(request)
        raise AssertionError("The model client reached its HTTP transport")

    async def run():
        await model.client.aclose()
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            model.client = client
            for _ in range(60):
                budget = RequestBudget(max_calls=1, deadline_s=2)
                with pytest.raises(FileNotFoundError) as rejected:
                    await model.chat([{"role": "user", "content": "synthetic"}], budget, max_tokens=60)
                assert rejected.value.filename == str(missing_log)
                assert not budget.attempt_log

    asyncio.run(run())
    totals = json.loads(ledger_path.read_text())
    assert len(requests) == 0
    # M13-D: the per-request estimate is now the SERIALIZED input bound (UTF-8 bytes + 64, an upper bound on any byte-level tokenizer) + the output cap (was chars//3 + 60 + cap = 123 each,
    # 7,380 in total). The invariant under test is unchanged: 60 reservations are charged, zero requests reach the provider.
    per = len(json.dumps({"model": "", "messages": [{"role": "user", "content": "synthetic"}], "max_tokens": 60, "temperature": 0.0, "chat_template_kwargs": {"enable_thinking": False}}, ensure_ascii=False, separators=(",", ":")).encode()) + 64 + 60
    assert totals == {"attempts": 60, "tokens": 60 * per, "unknown_usage": 0, "timeouts": 0}
    assert not missing_log.exists()


def test_expired_visible_v1_reconciliation_preserves_active_v2():
    """Replay the original invariant against the version-specific point representation."""
    import time

    from qdrant_client.models import PointStruct
    from edumas.memory.index import pid
    from test_m83_memory import mk, put

    store, client, index, sid = mk()
    original = put(store, sid, "old preference")
    item = original["item_id"]
    v1 = original["version"]
    token = index._mark("L", item, v1)
    assert index.intents.dispatch(token, "L", item, v1)
    latest = put(store, sid, "new preference")
    assert latest["item_id"] == item and latest["version"] > v1
    asyncio.run(index.sync())
    stale_id = pid(item, v1)
    fresh_id = pid(item, latest["version"])
    client.upsert(index.col, [PointStruct(id=stale_id, vector=[1.0],
                                        payload={"learner_id": "L", "item_id": item, "version": v1})])
    assert stale_id in client.pts and fresh_id in client.pts
    index.reconcile_inflight("L", now=time.time() + 60)
    assert stale_id not in client.pts and fresh_id in client.pts
    assert client.pts[fresh_id].payload["version"] == latest["version"]
    assert index.open_inflight("L") == 1


@pytest.mark.parametrize("mode", ["single_specialist", "independent_verification"])
def test_hint_clarification_withholds_small_solution(mode, monkeypatch, tmp_path):
    from test_assurance_m12_clarification import Clarifier

    class SmallAnswer(Clarifier):
        async def chat(self, *args, **kwargs):
            out = await super().chat(*args, **kwargs)
            out["text"] = out["text"].replace("13", "2")
            return out

    for key, value in {
        "EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "state.sqlite"),
        "EDUMAS_LEDGER_PATH": str(tmp_path / "ledger.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "budget.jsonl"),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "scripted"})

    async def run():
        svc = Service()
        real = svc.llm
        scripted = SmallAnswer()
        svc.exec.llm = svc.llm = scripted
        req = {"text": "Solve x + 5 = 7.", "intent": "hint", "constraint": "hint_only"}
        try:
            out = await svc.turn(svc.repo.create_session(), req, mode=mode)
            assert out.status in ("clarification_required", "abstained")
            stored = svc.repo.get_run(out.run_id)
            assert json.loads(stored["response_json"])["answer"] == out.answer
            assert "x is 2" not in out.answer
        finally:
            svc.llm = real
            await svc.close()

    asyncio.run(run())


def test_memory_budget_with_unavailable_exact_tokenizer(monkeypatch):
    from types import SimpleNamespace
    from edumas.memory import arms

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("scripted tokenizer outage")

    async def retrieve(*args, **kwargs):
        return {"blocks": {"teaching": "token-" * 200}, "used": [], "stats": {}}

    monkeypatch.setattr(httpx, "post", unavailable)
    monkeypatch.setattr(arms, "retrieve", retrieve)
    tokenizer = arms.Tokenizer("http://unused.invalid/v1", "fixture")
    store = SimpleNamespace(_auth=lambda *args: None, learner_of=lambda session: "L")
    out = asyncio.run(arms.arm_context("m3", store, None, None, tokenizer, "L", "s", {}, [], "r", budget_tokens=600))
    assert not tokenizer.exact
    assert not out["blocks"] or not out["stats"].get("m3_budget_ok"), "a heuristic budget must not be certified as exact"


@pytest.mark.parametrize("attempt,reference,numeric,expected", [
    pytest.param("False. Their acceleration is the same.", RIGHT, None, "agree", id="explicit-correct"),
    pytest.param(WRONG, RIGHT, None, "disagree", id="explicit-wrong"),
    pytest.param("I first wrote True. My final answer is False.", RIGHT, None, "agree", id="wrong-then-correct"),
    pytest.param("I first wrote False. My final answer is True.", RIGHT, None, "disagree", id="correct-then-wrong"),
    pytest.param("I do not think the statement is true. They accelerate equally.", RIGHT, None, "agree", id="negated-polarity"),
    pytest.param("They fall together in a vacuum.", RIGHT, None, "unknown", id="free-text"),
    pytest.param("150 / 2.5 = 60 km/h", "60 km/h", 60.0, "agree", id="numeric-correct"),
    pytest.param("150 x 2.5 = 375 km/h", "60 km/h", 60.0, "disagree", id="numeric-wrong"),
    pytest.param("Final speed: 60 m/s.", "60 km/h", 60.0, "disagree", id="incompatible-unit-value"),
    pytest.param("Final speed: 60 km/h. That was step 2.", "60 km/h", 60.0, "agree", id="trailing-step-number"),
])
def test_claim_agreement_uses_final_claim(attempt, reference, numeric, expected):
    from edumas.validators import claim_agreement

    assert claim_agreement(attempt, reference, numeric) == expected
