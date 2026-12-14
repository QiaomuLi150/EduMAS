"""M21 MA (progressive memory activation): deterministic dispatch, no encoder for self-contained requests, standing instructions without vector search, mandatory typed state never skipped."""
import asyncio
from edumas.memory import arms, select


class Store:
    class R:
        rows = []
        def q(self, sql, args=()): return list(self.rows)
    r = R()


def run(text, rows=(), monkeypatch=None):
    calls = []
    async def fake(arm, *a, **k):
        calls.append(arm); return {"blocks": {"teaching": f"[{arm} block]"}, "used": [], "stats": {"mode": arm}, "dropped": [], "eligible": []}
    monkeypatch.setattr(arms, "arm_context", fake); Store.R.rows = list(rows)
    tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})()
    out = asyncio.run(arms._ma(Store(), None, None, tok, "L", "S", {"text": text}, [], "run", None, 600, 6, False, ("teaching",), None))
    return calls, out


def test_self_contained_request_uses_typed_state_only_no_hybrid_no_encoder(monkeypatch):
    calls, out = run("Solve 2x + 1 = 9 and show the steps.", monkeypatch=monkeypatch)
    assert calls == ["m3"] and out["stats"]["ma_level"] == "L3" and out["stats"]["ma_encoder_possible"] is False


def test_history_dependent_request_activates_the_full_hybrid(monkeypatch):
    calls, out = run("What was my original deadline before it moved?", monkeypatch=monkeypatch)
    assert calls == ["m43"] and out["stats"]["ma_level"] == "L4" and out["stats"]["ma_encoder_possible"] is True


def test_anaphora_adds_recent_history_to_typed_state(monkeypatch):
    calls, out = run("Continue with the same problem.", monkeypatch=monkeypatch)
    assert calls == ["m3", "m1"] and "[m1 block]" in out["blocks"]["teaching"] and out["stats"]["ma_level"].startswith("L1+L3")


def test_standing_instruction_is_delivered_on_a_self_contained_task_from_sql(monkeypatch):
    rows = [("ep1", "e1", "Please keep every explanation under 35 words.", 1.0), ("ep2", "e2", "I'm in the robotics club.", 2.0)]
    calls, out = run("Explain how a rainbow forms.", rows, monkeypatch)
    assert calls == ["m3"] and "keep every explanation under 35 words" in out["blocks"]["teaching"] and "robotics" not in out["blocks"]["teaching"] and out["stats"]["ma_level"].endswith("+standing")


def test_typed_preference_delivered_to_the_single_agent_role_is_in_scope():
    from edumas.memory.trace import ROLE_SUBTYPES
    assert "preference" in ROLE_SUBTYPES["teaching"] and "single" not in ROLE_SUBTYPES
    import inspect, edumas.memory.trace as T
    assert 'role == "single"' in inspect.getsource(T)


# ---- M21.1 (independent assurance finding): the union of typed state + history + standing instructions is fitted and counted as ONE text.
def _run2(text, fake, rows=(), monkeypatch=None, budget=600):
    monkeypatch.setattr(arms, "arm_context", fake); Store.R.rows = list(rows)
    tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})()
    out = asyncio.run(arms._ma(Store(), None, None, tok, "L", "S", {"text": text}, [], "run", None, budget, 6, False, ("teaching",), None))
    return out, tok.count(arms._render(out["blocks"])) if out["blocks"] else 0


def test_history_is_fitted_into_the_room_the_typed_block_leaves(monkeypatch):
    async def fake(arm, *a, budget_tokens=600, **k):
        n = 400 if arm == "m3" else min(400, budget_tokens)      # a well-behaved m1: fills what it is given
        return {"blocks": {"teaching": "x" * (4 * n)}, "used": [], "stats": {"mode": arm}, "dropped": [], "eligible": []}
    out, total = _run2("Continue with the same problem.", fake, monkeypatch=monkeypatch)
    assert out["stats"]["ma_level"] == "L1+L3" and total <= 600 and out["stats"]["tokens_exact"] == total and out["stats"]["m3_budget_certified"] is True


def test_the_sealed_overflow_reproducer_is_closed_even_if_history_ignores_its_budget(monkeypatch):
    async def fake(arm, *a, budget_tokens=600, **k):      # two independently fitted 400-token blocks: 801 tokens joined (Codex's reproducer)
        return {"blocks": {"teaching": "x" * 1600}, "used": [], "stats": {"mode": arm}, "dropped": [], "eligible": []}
    out, total = _run2("Continue with the same problem.", fake, monkeypatch=monkeypatch)
    assert total <= 600 and out["stats"]["ma_level"] == "L3" and out["stats"]["tokens_exact"] == total == 400


def test_receipt_tokens_count_the_standing_instruction_block(monkeypatch):
    async def fake(arm, *a, **k): return {"blocks": {}, "used": [], "stats": {"mode": arm, "tokens_exact": 0}, "dropped": [], "eligible": []}      # typed block empty (C1-06 shape)
    rows = [("ep1", "e1", "Please keep every explanation under 35 words.", 1.0)]
    out, total = _run2("Explain how a rainbow forms.", fake, rows, monkeypatch)
    assert "35 words" in out["blocks"]["teaching"] and total > 0 and out["stats"]["tokens_exact"] == total and out["stats"]["budget_ok"] is True


def test_union_that_cannot_be_counted_exactly_falls_back_to_the_typed_block(monkeypatch):
    class Inexact:
        exact = False
        def count(self, x): return max(1, len(x) // 4)
    async def fake(arm, *a, **k): return {"blocks": {"teaching": "typed"}, "used": [], "stats": {"mode": arm}, "dropped": [], "eligible": []}
    monkeypatch.setattr(arms, "arm_context", fake); Store.R.rows = [("ep1", "e1", "Please keep every explanation under 35 words.", 1.0)]
    out = asyncio.run(arms._ma(Store(), None, None, Inexact(), "L", "S", {"text": "Explain how a rainbow forms."}, [], "run", None, 600, 6, True, ("teaching",), None))
    assert out["blocks"] == {"teaching": "typed"} and out["stats"]["ma_added_context_withheld"] == "exact_tokenizer_unavailable" and out["stats"]["m3_budget_certified"] is False
