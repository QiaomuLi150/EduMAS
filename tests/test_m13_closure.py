"""M13 serving correctness closure: same-session replay terminality, encoder admission/accounting before dispatch, single-process campaign guard, concurrent reservation+settlement."""
import asyncio, json, os, subprocess, sys, threading
import httpx, pytest
from conftest import FakeLLM, REQ
from edumas.admission import AdmissionError, Governor, Overloaded
from edumas.config import Config
from edumas.inference import BudgetExceeded, LLM, Ledger, TURN_ACCOUNT, TurnAccount
from edumas.serving import TurnScheduler
from edumas.metrics import Metrics

MODES = ["single_specialist", "independent_verification", "collaborative", "escalation", "skill_first"]


class Slow(FakeLLM):
    async def chat(self, *a, **k): await asyncio.sleep(0.15); return await super().chat(*a, **k)


@pytest.fixture
def svc(monkeypatch, tmp_path):
    from edumas import receipts
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_RETRIEVAL": "local_alias"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"f": 1})
    s = Service(); s.exec.llm = s.llm = Slow(s.cfg); yield s; asyncio.run(s.close())


@pytest.mark.parametrize("mode", MODES)
def test_same_session_loser_is_terminal_and_replay_is_not_in_flight(svc, mode):
    async def go():
        sid = svc.repo.create_session(); rs = await asyncio.gather(*[svc.turn(sid, {**REQ, "idempotency_key": f"k{i}"}, mode=mode) for i in range(2)])
        rows = {k: st for _, st, k in svc.repo.q("SELECT run_id,status,idempotency_key FROM runs WHERE session_id=?", (sid,))}
        assert "running" not in rows.values() and sorted(rows.values())[-1] != "running" and "stale_rejected" in rows.values()
        assert svc.repo.session_version(sid) == 1 and len(svc.repo.q("SELECT 1 FROM messages WHERE session_id=? AND role='assistant'", (sid,))) == 1
    asyncio.run(go())


def test_api_replay_of_a_stale_rejected_key_is_explicit_and_winner_replays_original(monkeypatch, tmp_path):
    from edumas import api, receipts
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_RETRIEVAL": "local_alias"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"f": 1})
    async def go():
        s = Service(); s.exec.llm = s.llm = Slow(s.cfg); api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev="rev", tasks={})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
            for mode in ("B0", "B2"):
                sid = (await c.post("/v1/sessions")).json()["session_id"]
                rs = await asyncio.gather(*[c.post(f"/v1/sessions/{sid}/turns?mode={mode}", json={"text": REQ["text"], "student_attempt": REQ["student_attempt"], "intent": "hint", "constraint": "hint_only", "idempotency_key": f"{mode}-{i}"}) for i in range(2)])
                codes = sorted(r.status_code for r in rs); assert codes == [200, 409], (mode, codes)
                for i in range(2):                         # after both finished, replay each key
                    rr = await c.post(f"/v1/sessions/{sid}/turns?mode={mode}", json={"text": REQ["text"], "student_attempt": REQ["student_attempt"], "intent": "hint", "constraint": "hint_only", "idempotency_key": f"{mode}-{i}"})
                    if rr.status_code == 409: assert "in flight" not in rr.json()["detail"] and "stale" in rr.json()["detail"]
                    else: assert rr.json()["detail"] == "idempotent replay"
            assert not s.repo.q("SELECT 1 FROM runs WHERE status='running'")
        await api._shutdown()
    asyncio.run(go())


def test_cancelled_turn_never_leaves_its_run_running(svc):
    async def go():
        sid = svc.repo.create_session(); t = asyncio.create_task(svc.turn(sid, {**REQ, "idempotency_key": "kc"}, mode="escalation")); await asyncio.sleep(0.1); t.cancel()
        with pytest.raises(asyncio.CancelledError): await t
        assert not svc.repo.q("SELECT 1 FROM runs WHERE status='running'")
    asyncio.run(go())


# ---------------- encoder admission / accounting ----------------------------------------------------------------------------------------------------------------------------------
def enc_llm(tmp_path, ledger_max=100):
    cfg = Config.load(); cfg.embed_base_url = "http://enc.invalid/v1"; seen = []
    def reply(req): seen.append(1); return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}], "usage": {"total_tokens": 3}})
    llm = LLM(cfg, Ledger(tmp_path / "l.json", 100, 10**6)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(reply)); return llm, seen


def test_zero_encoder_ticket_sends_no_embedding_request(tmp_path):      # Codex counterexample: campaign and turn encoder allowances both zero
    async def go():
        llm, seen = enc_llm(tmp_path); TURN_ACCOUNT.set(TurnAccount(max_calls=4, max_tokens=6000, max_embeddings=0))
        with pytest.raises(BudgetExceeded) as e: await llm.embed(["x"], purpose="retrieval")
        assert "encoder allowance" in str(e.value) and seen == [] and TURN_ACCOUNT.get().embeddings_used == 0 and not TURN_ACCOUNT.get().dispatched
    asyncio.run(go())


def test_exhausted_allowance_and_retries_are_counted_before_dispatch(tmp_path):
    async def go():
        llm, seen = enc_llm(tmp_path); acct = TurnAccount(max_embeddings=2); TURN_ACCOUNT.set(acct)
        await llm.embed(["a"]); await llm.embed(["a"])                # the second is a retry of the same text: still a separate encoder request
        with pytest.raises(BudgetExceeded): await llm.embed(["a"])
        assert len(seen) == 2 and acct.embeddings_used == 2 and acct.dispatched
    asyncio.run(go())


def test_encoder_call_outside_a_ticket_is_refused_in_campaign_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("EDUMAS_REQUIRE_BUDGET", "1")
    async def go():
        llm, seen = enc_llm(tmp_path); TURN_ACCOUNT.set(None)
        with pytest.raises(BudgetExceeded): await llm.embed(["background indexing"])
        assert seen == []
    asyncio.run(go())


def test_encoder_usage_is_charged_on_settlement_and_unknown_outcomes_stay_charged(env, tmp_path):
    async def go():
        g = Governor(env.repo, running_candidate="c"); g.create_campaign("camp", "c", 100, 10**6, max_embeddings=10, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h")
        done, cancelled, unused = list(g.reserve_group("camp", lid, "g", {k: {"attempts": 1, "tokens": 100, "embeddings": 2} for k in ("done", "cancelled", "unused")}).values())
        llm, seen = enc_llm(tmp_path); s = TurnScheduler(2, 4, 5, Metrics()); await s.start()
        async def ok(): await llm.embed(["a"]); await llm.embed(["b"]); return 1
        async def hang(): await llm.embed(["a"]); await asyncio.sleep(10)
        async def idle(): return 1
        j1 = await s.submit(ok, ticket=g.open_turn(done, lid), governor=g); await j1.result()
        j2 = await s.submit(hang, ticket=g.open_turn(cancelled, lid), governor=g); await asyncio.sleep(0.1); j2.cancel()
        j3 = await s.submit(idle, ticket=g.open_turn(unused, lid), governor=g); await j3.result(); await asyncio.sleep(0.1)
        st = g.status("camp")
        assert st["used_embeddings"] == 2 + 1 + 0 and st["reserved_embeddings"] == 0 and st["invariant_ok"]       # completed 2, cancelled-after-dispatch 1 (unknown outcome stays charged), idle 0 (released)
        await s.drain(1)
    asyncio.run(go())


def test_background_operation_runs_under_a_ticket_and_is_accounted(env, tmp_path):
    async def go():
        g = Governor(env.repo, running_candidate="c"); g.create_campaign("camp", "c", 100, 10**6, max_embeddings=5, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h")
        bg = list(g.reserve_group("camp", lid, "bg", {"background": {"attempts": 0, "tokens": 0, "embeddings": 3}}).values())[0]
        llm, seen = enc_llm(tmp_path); s = TurnScheduler(1, 2, 5, Metrics()); await s.start()
        async def index_sync():                                       # e.g. outbox drain / consolidation indexing
            for _ in range(3): await llm.embed(["item"])
            return 3
        j = await s.submit(index_sync, ticket=g.open_turn(bg, lid), governor=g, name="background"); assert await j.result() == 3
        await asyncio.sleep(0.05); assert g.status("camp")["used_embeddings"] == 3 and len(seen) == 3; await s.drain(1)
    asyncio.run(go())


def test_zero_exhausted_and_expired_tickets(env):
    t = [1000.0]; g = Governor(env.repo, running_candidate="c", clock=lambda: t[0]); g.create_campaign("camp", "c", 10, 1000, max_embeddings=1, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h", ttl_s=50)
    zero = list(g.reserve_group("camp", lid, "z", {"a": {"attempts": 0, "tokens": 0, "embeddings": 0}}).values())[0]; tk = g.open_turn(zero, lid)
    assert (tk.max_calls, tk.max_tokens, tk.max_embeddings) == (0, 0, 0)                          # zero ticket really means zero
    with pytest.raises(AdmissionError): g.reserve_group("camp", lid, "big", {"a": {"attempts": 1, "tokens": 10, "embeddings": 2}})      # exceeds the campaign encoder ceiling (1)
    g.settle(zero, 0, 0, False, "completed"); with_pytest = pytest.raises(AdmissionError)
    with with_pytest: g.open_turn(zero, lid)                                                      # single use
    one = list(g.reserve_group("camp", lid, "o", {"a": {"attempts": 1, "tokens": 10, "embeddings": 1}}).values())[0]; t[0] += 51
    with pytest.raises(AdmissionError) as e: g.open_turn(one, lid)
    assert e.value.reason == "lease_expired"


def test_concurrent_reservation_and_settlement_keep_the_invariant(tmp_path):
    from edumas.storage import Repo
    db = str(tmp_path / "g.db"); r0 = Repo("sqlite", db); g0 = Governor(r0, running_candidate="c"); g0.create_campaign("c1", "c", 60, 10**6, max_embeddings=60, max_concurrent=50, turn_max_attempts=4); lid = g0.acquire_lease("c1", "c", "h"); errs = []
    def worker(i):
        try:
            r = Repo("sqlite", db); g = Governor(r, running_candidate="c")
            for k in range(6):
                try: ids = list(g.reserve_group("c1", lid, f"g{i}_{k}", {"a": {"attempts": 2, "tokens": 50, "embeddings": 1}, "b": {"attempts": 2, "tokens": 50, "embeddings": 1}}).values())
                except AdmissionError: continue
                for j, rid in enumerate(ids):
                    g.open_turn(rid, lid); g.settle(rid, 1, 20, True, "completed" if j else "cancelled", 1)
                assert g.status("c1")["invariant_ok"]
        except Exception as e: errs.append(repr(e))
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]; [t.start() for t in ts]; [t.join() for t in ts]
    st = g0.status("c1"); assert not errs and st["invariant_ok"] and st["reserved_attempts"] == 0 and st["used_attempts"] <= 60 and st["used_embeddings"] <= 60


def test_second_process_cannot_claim_a_campaign(tmp_path):
    d = str(tmp_path); g = Governor.__new__(Governor); Governor._claims.clear()
    assert g.claim_process("camp", d) is True
    code = "import sys;sys.path.insert(0,'src');from edumas.admission import Governor;g=Governor.__new__(Governor);print(g.claim_process('camp', %r))" % d
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__))).stdout.strip()
    assert out == "False"                                         # another serving process is refused: evaluation is restricted to one process
    Governor._claims.clear()
