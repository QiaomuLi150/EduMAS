"""M12.1 exact memory-budget enforcement: complete rendered cost (headers + item lines + separators) never exceeds the budget; 600/601 boundary; no role starvation while budget remains."""
import asyncio
from types import SimpleNamespace
import pytest
from edumas.memory import arms


class Tok:                      # character tokenizer: every header/separator/newline character costs 1, so formatting overhead is fully measured
    exact = True
    def count(self, t): return len(t)


def block(role, n_items, item_len=40):
    return f"HEAD-{role} — data:\n" + "\n".join(f"- [M:{role[:2]}{i}@v1] " + "x" * item_len for i in range(n_items))


def ctx(blocks, budget, used=None):
    store = SimpleNamespace(_auth=lambda *a: None, learner_of=lambda s: "L")
    async def retrieve(*a, **k): return {"blocks": dict(blocks), "used": used or [], "stats": {}}
    orig = arms.retrieve; arms.retrieve = retrieve
    try: return asyncio.run(arms.arm_context("m3", store, None, None, Tok(), "L", "s", {}, [], "r", budget_tokens=budget))
    finally: arms.retrieve = orig


def rendered(r): return arms._render(r["blocks"])


def test_exact_boundary_600_admitted_601_rejected():
    for n_item_chars, ok in ((None, True),):
        pass
    pad = lambda k: {"teaching": "H:\n- [M:t0@v1] " + "x" * k}
    base = len("H:\n- [M:t0@v1] ")
    r600 = ctx(pad(600 - base), 600); r601 = ctx(pad(601 - base), 600)
    assert "teaching" in r600["blocks"] and len(rendered(r600)) == 600 and r600["stats"]["m3_budget_ok"]
    assert r601["blocks"] == {} or len(rendered(r601)) <= 600                 # a first block that alone exceeds the cap is never admitted unconditionally
    assert "teaching" not in r601["blocks"] and r601["stats"]["tokens_exact"] <= 600


def test_separators_and_headers_are_counted():
    a, b = block("teaching", 1), block("diagnostic", 1)
    r = ctx({"teaching": a, "diagnostic": b}, len(a) + len(b) + 1)           # one char short of block text + 2-char separator
    assert "diagnostic" not in r["blocks"] or len(rendered(r)) <= len(a) + len(b) + 1
    r2 = ctx({"teaching": a, "diagnostic": b}, len(a) + len(b) + 2)
    assert set(r2["blocks"]) == {"teaching", "diagnostic"} and len(rendered(r2)) == len(a) + len(b) + 2


def test_no_role_starvation_when_every_role_minimum_fits():
    blocks = {r: block(r, 6, 60) for r in ("teaching", "diagnostic", "curriculum", "solver", "verifier")}
    used = [{"item_id": f"{r[:2]}{i}", "version": 1, "roles": [r]} for r in blocks for i in range(6)]
    r = ctx(blocks, 600, used)
    assert set(r["blocks"]) == set(blocks) and len(rendered(r)) <= 600     # every role keeps at least its top item
    assert all(f"[M:{role[:2]}0@v1]" in r["blocks"][role] for role in blocks)
    assert {u["item_id"] for u in r["used"]} <= {f"{x[:2]}{i}" for x in blocks for i in range(6)} and all(u["roles"] for u in r["used"])


def test_priority_when_even_minima_do_not_fit():
    blocks = {r: block(r, 3, 100) for r in ("teaching", "diagnostic", "curriculum", "solver", "verifier")}
    r = ctx(blocks, 300)
    assert list(r["blocks"]) [0] == "teaching" and len(rendered(r)) <= 300 and "verifier" not in r["blocks"]


def test_delivery_record_matches_blocks_and_trim_is_appended_not_rewritten(env):
    from edumas.memory.store import MemoryStore
    st = MemoryStore(env.repo, enforce=False); blocks = {"teaching": block("teaching", 1), "verifier": block("verifier", 1, 400)}
    used = [{"item_id": "te0", "version": 1, "roles": ["teaching"]}, {"item_id": "ve0", "version": 1, "roles": ["verifier"]}]
    async def retrieve(*a, **k): return {"blocks": dict(blocks), "used": [dict(u) for u in used], "stats": {}}
    orig = arms.retrieve; arms.retrieve = retrieve
    try:
        sid = env.repo.create_session(); st.bind_session(sid, "L", None) if False else None
        st.learner_of = lambda s: "L"; st._auth = lambda *a: None
        r = asyncio.run(arms.arm_context("m3", st, None, None, Tok(), "L", sid, {}, [], "rX", budget_tokens=200))
    finally: arms.retrieve = orig
    assert [u["item_id"] for u in r["used"]] == ["te0"] and r["stats"]["m3_roles_trimmed_by_budget"] == ["verifier"]
    ev = env.repo.q("SELECT purpose FROM mem_access_events WHERE run_id='rX' AND item_id='ve0'")
    assert ("context_trimmed_by_budget",) in ev
