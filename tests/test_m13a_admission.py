"""M13-A resource admission: candidate-bound leases, atomic matched-group reservations, per-turn limits, shared campaign budget, concurrency permits, reconciliation. SQLite here; PG via EDUMAS_TEST_PG_DSN (same tests)."""
import asyncio, json, threading, time
import httpx, pytest
from edumas.admission import AdmissionError, Governor, Overloaded
from edumas.config import Config
from edumas.inference import BudgetExceeded, LLM, Ledger, RequestBudget, TURN_ACCOUNT, TurnAccount
from edumas.storage import Repo


def gov(env, **kw):
    g = Governor(env.repo, running_candidate=kw.pop("running", "cand-A")); g.create_campaign("c1", "cand-A", **{"max_attempts": 10, "max_tokens": 100000, **kw}); return g


def test_lease_is_bound_to_the_candidate_identity(env):
    g = gov(env)
    with pytest.raises(AdmissionError) as e: g.acquire_lease("c1", "cand-B", "h")
    assert e.value.reason == "candidate_mismatch"
    g2 = Governor(env.repo, running_candidate="cand-OTHER")      # a different build trying to spend the campaign
    with pytest.raises(AdmissionError): g2.acquire_lease("c1", "cand-A", "h")
    lid = g.acquire_lease("c1", "cand-A", "h"); assert lid.startswith("ls_")


def test_expired_lease_cannot_reserve(env):
    t = [1000.0]; g = Governor(env.repo, running_candidate="cand-A", clock=lambda: t[0]); g.create_campaign("c1", "cand-A", 10, 1000); lid = g.acquire_lease("c1", "cand-A", "h", ttl_s=10); t[0] += 11
    with pytest.raises(AdmissionError) as e: g.reserve_group("c1", lid, "g", {"a": {"attempts": 1, "tokens": 10}})
    assert e.value.reason == "lease_expired"


def test_matched_group_reservation_is_all_or_nothing(env):
    g = gov(env, max_attempts=10); lid = g.acquire_lease("c1", "cand-A", "h")
    with pytest.raises(AdmissionError): g.reserve_group("c1", lid, "g1", {"base": {"attempts": 4, "tokens": 100}, "c1": {"attempts": 4, "tokens": 100}, "c2": {"attempts": 4, "tokens": 100}})      # 12 > 10
    st = g.status("c1"); assert st["reserved_attempts"] == 0 and not env.repo.q("SELECT 1 FROM res_reservations") and not env.repo.q("SELECT 1 FROM res_groups")
    ids = g.reserve_group("c1", lid, "g2", {"base": {"attempts": 4, "tokens": 100}, "c1": {"attempts": 4, "tokens": 100}}); assert len(ids) == 2
    with pytest.raises(AdmissionError): g.reserve_group("c1", lid, "g3", {"base": {"attempts": 4, "tokens": 100}, "c1": {"attempts": 4, "tokens": 100}})          # 8+8 > 10: no partial arm
    st = g.status("c1"); assert st["reserved_attempts"] == 8 and st["invariant_ok"] and len(env.repo.q("SELECT 1 FROM res_reservations")) == 2


def test_turn_limits_are_configuration_not_constants(env):
    g = gov(env); lid = g.acquire_lease("c1", "cand-A", "h")
    with pytest.raises(AdmissionError) as e: g.reserve_group("c1", lid, "g", {"a": {"attempts": 5, "tokens": 100}}); assert e.value.reason == "exceeds_turn_limit"      # default evaluation limit 4 attempts
    with pytest.raises(AdmissionError): g.reserve_group("c1", lid, "g", {"a": {"attempts": 1, "tokens": 6001}})                                                         # default 6,000 tokens
    g.create_campaign("wide", "cand-A", 100, 1_000_000, turn_max_attempts=8, turn_max_tokens=20000); lid2 = g.acquire_lease("wide", "cand-A", "h")
    assert g.reserve_group("wide", lid2, "g", {"a": {"attempts": 8, "tokens": 20000}})                                                                                 # production-style campaign: other limits


def test_concurrent_reservations_never_oversubscribe(tmp_path):
    db = str(tmp_path / "g.db"); r0 = Repo("sqlite", db); g0 = Governor(r0, running_candidate="cand-A"); g0.create_campaign("c", "cand-A", 40, 10**6, turn_max_attempts=4); lid = g0.acquire_lease("c", "cand-A", "h"); ok = []; lock = threading.Lock()
    def worker(i):
        r = Repo("sqlite", db); g = Governor(r, running_candidate="cand-A")
        for k in range(4):
            try: g.reserve_group("c", lid, f"g{i}_{k}", {"a": {"attempts": 4, "tokens": 10}, "b": {"attempts": 4, "tokens": 10}}); 
            except AdmissionError: continue
            with lock: ok.append(1)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
    st = g0.status("c"); assert len(ok) == 5 and st["reserved_attempts"] == 40 and st["invariant_ok"]       # 40 / 8 per group = exactly 5 admitted of 32 attempted


def test_concurrency_permits_and_settlement_releases_them(env):
    g = gov(env, max_concurrent=2, max_attempts=100); lid = g.acquire_lease("c1", "cand-A", "h"); ids = list(g.reserve_group("c1", lid, "g", {f"a{i}": {"attempts": 1, "tokens": 10} for i in range(3)}).values())
    t1, t2 = g.open_turn(ids[0], lid), g.open_turn(ids[1], lid)
    with pytest.raises(Overloaded): g.open_turn(ids[2], lid)
    g.settle(ids[0], 1, 10, True, "completed"); assert g.open_turn(ids[2], lid).resv_id == ids[2]


def test_reconciliation_rules(env):
    g = gov(env, max_attempts=100, max_concurrent=10); lid = g.acquire_lease("c1", "cand-A", "h"); a, b, c, d = list(g.reserve_group("c1", lid, "g", {k: {"attempts": 4, "tokens": 1000} for k in "abcd"}).values())
    for r in (a, b, c, d): g.open_turn(r, lid)
    assert g.settle(a, 0, 0, False, "cancelled") == "released_undispatched"                    # CANCELLED_BEFORE_DISPATCH: capacity returns
    assert g.settle(b, 2, 700, True, "completed") == "settled"
    assert g.settle(c, 1, 1000, True, "cancelled") == "interrupted_charged"                    # cancelled after dispatch: unknown outcome stays charged
    st = g.status("c1"); assert st["used_attempts"] == 3 and st["used_tokens"] == 1700 and st["reserved_attempts"] == 4 and st["invariant_ok"]
    assert g.settle(b, 9, 9999, True, "completed") == "settled" and g.status("c1")["used_attempts"] == 3      # idempotent


def test_orphaned_reservations_are_reaped_by_ttl(env):
    t = [1000.0]; g = Governor(env.repo, running_candidate="cand-A", clock=lambda: t[0]); g.create_campaign("c1", "cand-A", 100, 100000); lid = g.acquire_lease("c1", "cand-A", "h", ttl_s=10**6)
    x, y, z = list(g.reserve_group("c1", lid, "g", {k: {"attempts": 4, "tokens": 1000} for k in "xyz"}, ttl_s=60).values()); g.open_turn(x, lid, ttl_s=60); g.open_turn(y, lid, ttl_s=60); g.mark_dispatched(y)
    t[0] += 61; out = g.reap(); st = g.status("c1")
    assert out == {"released": 2, "charged": 1} and st["used_attempts"] == 1 and st["used_tokens"] == 1000 and st["reserved_attempts"] == 0 and st["active_slots"] == 0     # x,z released; y (dispatched) charged


def mock_llm(env, tmp_path, tokens_per_call=300):
    env.cfg.llm_base_url = "http://unused.invalid/v1"; led = Ledger(tmp_path / "l.json", 1000, 10**7)
    llm = LLM(env.cfg, led)
    def reply(req): return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": tokens_per_call - 10, "completion_tokens": 10, "total_tokens": tokens_per_call}})
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(reply)); return llm, led


def test_per_turn_attempt_and_token_limits_are_enforced_in_the_model_path(env, tmp_path):
    async def go():
        llm, led = mock_llm(env, tmp_path); acct = TurnAccount(max_calls=4, max_tokens=6000); TURN_ACCOUNT.set(acct); b = RequestBudget(max_calls=8, deadline_s=60)
        assert b.max_calls == 4 and b.max_tokens == 6000
        for _ in range(4): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=64)
        with pytest.raises(BudgetExceeded): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=64)          # 5th attempt refused BEFORE dispatch
        assert led.attempts == 4 and acct.dispatched and acct.attempts() == 4
        TURN_ACCOUNT.set(TurnAccount(max_calls=8, max_tokens=500)); b2 = RequestBudget(max_calls=8, deadline_s=60)
        await llm.chat([{"role": "user", "content": "x"}], b2, max_tokens=64)
        with pytest.raises(BudgetExceeded) as e: await llm.chat([{"role": "user", "content": "y" * 3000}], b2, max_tokens=512)      # estimate would exceed the 500-token turn cap
        assert "per-turn token cap" in str(e.value) and led.attempts == 5                                              # refused before ledger reservation / dispatch
        await llm.aclose()
    asyncio.run(go())


def test_shared_campaign_budget_is_enforced_across_connections(tmp_path):
    from edumas.inference import Ledger
    p = tmp_path / "led.json"; a, b = Ledger(p, 5, 10**6), Ledger(p, 5, 10**6); n = 0
    for led in (a, b, a, b, a, b, a):
        try: led.reserve(10); n += 1
        except BudgetExceeded: pass
    assert n == 5 and Ledger(p, 5, 10**6).attempts == 5          # two independent clients share one ceiling


def test_budget_identifier_alone_is_not_admission(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from conftest import FakeLLM
    from edumas import api
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_CANDIDATE_ID": "cand-A"}.items(): monkeypatch.setenv(k, v)
    s = Service(); s.exec.llm = FakeLLM(s.cfg); api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev="rev", tasks={}); c = TestClient(api.app)
    assert c.post("/v1/sessions", json={"campaign_budget_id": "made-up"}).status_code == 403                    # echoed id naming no campaign
    api._gov().create_campaign("camp", "cand-A", 50, 100000); sid = c.post("/v1/sessions", json={"campaign_budget_id": "camp"}).json()["session_id"]
    assert c.post(f"/v1/sessions/{sid}/turns", json={"text": "x"}).status_code == 403                           # no ticket => no inference
    lid = api._gov().acquire_lease("camp", "cand-A", "h"); rid = list(api._gov().reserve_group("camp", lid, "g", {"base": {"attempts": 4, "tokens": 6000}}).values())[0]
    r = c.post(f"/v1/sessions/{sid}/turns?resv_id={rid}&lease_id={lid}", json={"text": "Compute 2+2", "intent": "solve"}); assert r.status_code == 200
    st = api._gov().status("camp"); assert st["used_attempts"] >= 1 and st["reserved_attempts"] == 0 and st["invariant_ok"]
    r2 = c.post(f"/v1/sessions/{sid}/turns?resv_id={rid}&lease_id={lid}", json={"text": "again"}); assert r2.status_code == 403            # reservation is single-use
