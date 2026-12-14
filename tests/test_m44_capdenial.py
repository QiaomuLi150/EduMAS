"""M18-B follow-up: a relay's typed pre-dispatch hard-cap 429 is a CapDenied (never service pressure): zero charge, denied-before-upstream receipt, no cooldown."""
import asyncio, json
import httpx, pytest
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget, BudgetExceeded, CapDenied


def _llm(tmp_path, handler):
    cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; llm = LLM(cfg, Ledger(tmp_path / "ledger.json", 10**4, 10**8))
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler)); llm.input_counter = lambda m: 100
    return llm


def _run(llm, b): return asyncio.run(llm.chat([{"role": "user", "content": "2+2?"}], b, max_tokens=50, tag="t"))


def test_typed_cap_refusal_is_cap_denied(tmp_path):
    llm = _llm(tmp_path, lambda req: httpx.Response(429, json={"error": "edumas_relay_cap_denied", "relay_reason": "offer_gross_commitment_ceiling"}))
    b = RequestBudget()
    with pytest.raises(CapDenied) as ei: _run(llm, b)
    assert isinstance(ei.value, BudgetExceeded)
    a = b.attempt_log[-1]
    assert a["status"] == "denied_cap" and a["upstream_started"] is False and a["total_tokens"] == 0
    assert b.tokens_committed == 0 and llm.ledger.consecutive_fail == 0
    st = json.loads((tmp_path / "ledger.json").read_text()); assert st["tokens"] == 0 and st.get("unknown_usage", 0) == 0


@pytest.mark.parametrize("resp", [httpx.Response(429, text="slow down"), httpx.Response(429, json={"error": "rate limited"}), httpx.Response(503, json={"error": "budget"}),
                                  httpx.Response(429, json={"error": "GPU memory budget exhausted"}), httpx.Response(429, json={"error": "upstream_error"}),
                                  httpx.Response(429, json={"error": {"code": "edumas_relay_cap_denied"}})])   # M4.6: only the exact reserved string code is a cap denial
def test_other_pressure_stays_service_pressure(tmp_path, resp):
    llm = _llm(tmp_path, lambda req: resp)
    b = RequestBudget()
    with pytest.raises(RuntimeError, match="service pressure"): _run(llm, b)
    assert llm.ledger.consecutive_fail == 1 and b.attempt_log[-1]["status"] == "error"


def test_f05_owner_ruling_amends_copy_only():
    from edumas.memlab42_fresh import FRESH, FRESH_RULED
    from edumas.memlab41 import grade41
    q0 = next(s for s in FRESH if s["id"] == "f05_role_other_person")["queries"][0]
    q1 = next(s for s in FRESH_RULED if s["id"] == "f05_role_other_person")["queries"][0]
    text = "- [E:me_1] My lab partner is Tom for biology.\n- [E:me_2] My sister's lab partner is Priya."
    assert any("foreign" in v for v in grade41(q0, text, {})["violations"])
    assert not grade41(q1, text, {})["violations"]
    assert [s["id"] for s in FRESH] == [s["id"] for s in FRESH_RULED]
