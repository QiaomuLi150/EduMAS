"""Candidate C fixes found by the live M4 cohort on candidate B (not benchmarked live)."""
import asyncio, json
from edumas.agents import run_agent
from edumas.inference import RequestBudget


def test_tool_cap_enforced_in_code():
    class L:
        def __init__(self): self.i = 0
        async def chat(self, messages, budget, **kw):
            budget.take_call(); self.i += 1
            budget.attempt_log.append({"attempt_id": f"c{self.i}", "status": "ok", "usage_known": True, "total_tokens": 1})
            a = ({"action": "tool_call", "tool": "calc", "arguments": {"expression": f"{self.i}+1"}} if self.i <= 4
                 else {"action": "complete", "artifact": {"final_answer": "9", "numeric_value": 9.0}})
            return {"text": json.dumps(a), "usage": None, "latency": 0, "finish": "stop"}
    r = asyncio.run(run_agent("solver", "Solution", "x", L(), RequestBudget(max_calls=8)))
    assert r.kind == "complete" and sum(1 for t in r.tool_log if not t.get("reused")) == 2


def test_cancelled_inflight_attempt_is_closed_with_unknown_usage(tmp_path):
    from edumas.config import Config
    from edumas.inference import LLM, Ledger
    cfg = Config.load(); led = Ledger(tmp_path / "l.json", 10, 100000)
    llm = LLM(cfg, led)
    async def hang(*a, **k): await asyncio.sleep(3600)
    llm.client.post = hang
    async def go():
        b = RequestBudget(); t = asyncio.create_task(llm.chat([{"role": "user", "content": "x"}], b, max_tokens=10, meta={"node": "n"}))
        await asyncio.sleep(0.2); t.cancel()
        try: await t
        except asyncio.CancelledError: pass
        return b
    b = asyncio.run(go())
    assert b.attempt_log[0]["status"] == "cancelled" and not b.attempt_log[0]["usage_known"] and led.unknown_usage == 1 and led.tokens > 0
