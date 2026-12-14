"""M14-A: (1) no dispatch after ticket expiry/reaping/settlement  (2) cancellation before dispatch releases ALL reservations (generation and encoder)  (3) every encoder request is preceded by a durable
pre-receipt, clarification paths send none  (4) exact-token campaigns fail closed on a tokenizer outage. Codex's M13-D counterexamples are reproduced as regressions."""
import asyncio, json
import httpx, pytest
from conftest import FakeLLM, REQ
from edumas import receipts
from edumas.admission import AdmissionError, Governor
from edumas.config import Config
from edumas.inference import BudgetExceeded, LLM, Ledger, RequestBudget, TURN_ACCOUNT, TurnAccount
from edumas.metrics import Metrics
from edumas.serving import TurnScheduler


def mk_llm(tmp_path, handler, limit=2, counter=lambda m: 100):
    cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.max_concurrent_gen = limit
    llm = LLM(cfg, Ledger(tmp_path / "l.json", 1000, 10**8)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler)); llm.input_counter = counter; return llm


def reply(req):
    if req.url.path.endswith("embeddings"): return httpx.Response(200, json={"data": [{"embedding": [0.1]}], "usage": {"total_tokens": 3}})
    return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})


def wired_account(g, rid, tk):
    a = TurnAccount(tk.max_calls, tk.max_tokens, lambda att: g.mark_dispatched(rid, att), tk.max_embeddings, lambda att, u: g.record_result(att, u)); a.on_check = lambda: g.assert_active(rid); return a


def ticket(env, clock=None, emb=2, attempts=4, ttl=60):
    g = Governor(env.repo, running_candidate="c", **({"clock": clock} if clock else {})); g.create_campaign("camp", "c", 50, 10**6, max_embeddings=10, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h", ttl_s=10**7)
    rid = list(g.reserve_group("camp", lid, "g", {"a": {"attempts": attempts, "tokens": 6000, "embeddings": emb}}, ttl_s=ttl).values())[0]; return g, lid, rid, g.open_turn(rid, lid, ttl_s=ttl)


# ------------------------------------------------------------ 1. no dispatch after expiry / reaping
def test_no_dispatch_after_reap_codex_counterexample(env, tmp_path):
    t = [1000.0]; g, lid, rid, tk = ticket(env, clock=lambda: t[0])
    async def go():
        wire = []; llm = mk_llm(tmp_path, lambda r: (wire.append(1), reply(r))[1]); TURN_ACCOUNT.set(wired_account(g, rid, tk)); b = RequestBudget(max_calls=4, deadline_s=600)
        for _ in range(2): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=16)
        t[0] += 61; g.reap(); before = (llm.ledger.attempts, g.status("camp")["used_attempts"], len(wire))
        with pytest.raises(AdmissionError) as e: await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=16)         # the SAME turn resumes under its reaped ticket
        assert e.value.reason == "ticket_not_active" and (llm.ledger.attempts, g.status("camp")["used_attempts"], len(wire)) == before == (2, 2, 2)
        with pytest.raises(AdmissionError): await llm.embed(["e"])
        assert len(wire) == 2
    asyncio.run(go())


def test_expired_but_not_yet_reaped_ticket_cannot_dispatch(env, tmp_path):
    t = [1000.0]; g, lid, rid, tk = ticket(env, clock=lambda: t[0], ttl=30)
    async def go():
        wire = []; llm = mk_llm(tmp_path, lambda r: (wire.append(1), reply(r))[1]); TURN_ACCOUNT.set(wired_account(g, rid, tk)); t[0] += 31
        with pytest.raises(AdmissionError): await llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=4, deadline_s=600), max_tokens=16)
        assert wire == [] and llm.ledger.attempts == 0                                                   # refused before the file-ledger reservation too
    asyncio.run(go())


def test_settled_ticket_cannot_dispatch(env, tmp_path):
    g, lid, rid, tk = ticket(env)
    async def go():
        wire = []; llm = mk_llm(tmp_path, lambda r: (wire.append(1), reply(r))[1]); TURN_ACCOUNT.set(wired_account(g, rid, tk)); g.settle(rid, 0, 0, False, "completed")
        with pytest.raises(AdmissionError): await llm.embed(["e"])
        assert wire == []
    asyncio.run(go())


# ------------------------------------------------------------ 2. cancellation before dispatch releases everything
def test_encoder_cancelled_while_waiting_for_a_permit_is_released_in_full(env, tmp_path):
    g, lid, rid, tk = ticket(env, emb=1, attempts=0)
    async def go():
        gate = asyncio.Event(); seen = []
        async def handler(req):
            seen.append(req.url.path.rsplit("/", 1)[-1]); await gate.wait(); return reply(req)
        llm = mk_llm(tmp_path, handler, limit=1); s = TurnScheduler(2, 4, 30, Metrics()); await s.start()
        holder = asyncio.create_task(llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=2, deadline_s=60), max_tokens=16))   # occupies the only permit
        await asyncio.sleep(0.2)
        job = await s.submit(lambda: llm.embed(["held encoder"]), ticket=tk, governor=g, name="background"); await asyncio.sleep(0.3); job.cancel()      # Codex: cancelled while both permits were held
        with pytest.raises(asyncio.CancelledError): await job.result()
        await asyncio.sleep(0.1); st = g.status("camp")
        assert seen == ["completions"] and g.journal(rid)["encoder"] == 0                                 # no wire request, no journal row
        assert st["used_embeddings"] == 0 and st["reserved_embeddings"] == 0 and env.repo.q("SELECT status FROM res_reservations WHERE resv_id=?", (rid,))[0][0] == "released_undispatched"
        gate.set(); await holder; await s.drain(1)
    asyncio.run(go())


def test_generation_cancelled_while_waiting_costs_nothing_in_ledger_or_journal(env, tmp_path):
    g, lid, rid, tk = ticket(env, emb=0)
    async def go():
        gate = asyncio.Event()
        async def handler(req): await gate.wait(); return reply(req)
        llm = mk_llm(tmp_path, handler, limit=1); s = TurnScheduler(2, 4, 30, Metrics()); await s.start()
        holder = asyncio.create_task(llm.embed(["holder"])); await asyncio.sleep(0.2); led0 = llm.ledger.attempts
        job = await s.submit(lambda: llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=2, deadline_s=60), max_tokens=16), ticket=tk, governor=g); await asyncio.sleep(0.3); job.cancel()
        with pytest.raises(asyncio.CancelledError): await job.result()
        await asyncio.sleep(0.1)
        assert llm.ledger.attempts == led0 and g.journal(rid)["generation"] == 0 and g.status("camp")["used_attempts"] == 0
        gate.set(); await holder; await s.drain(1)
    asyncio.run(go())


def test_cancel_after_an_observed_encoder_start_stays_charged(env, tmp_path):
    g, lid, rid, tk = ticket(env, emb=1, attempts=0)
    async def go():
        gate = asyncio.Event(); started = asyncio.Event()
        async def handler(req): started.set(); await gate.wait(); return reply(req)
        llm = mk_llm(tmp_path, handler); s = TurnScheduler(1, 2, 30, Metrics()); await s.start()
        job = await s.submit(lambda: llm.embed(["e"]), ticket=tk, governor=g, name="background"); await asyncio.wait_for(started.wait(), 3); job.cancel()
        with pytest.raises(asyncio.CancelledError): await job.result()
        await asyncio.sleep(0.1); assert g.status("camp")["used_embeddings"] == 1 and g.journal(rid)["unknown_outcomes"] == 1; gate.set(); await s.drain(1)
    asyncio.run(go())


# ------------------------------------------------------------ 3. encoder dispatch is always preceded by a durable pre-receipt
def memory_service(monkeypatch, tmp_path):
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_SOURCE_REVISION": "a" * 40, "EDUMAS_RECEIPTS_STRICT": "1",
                 "EDUMAS_DATASET_SHA256": "b" * 64, "EDUMAS_RUNNER_ID": "t", "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3", "EDUMAS_SKILLS": "0"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "_CACHE", {}); monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"f": 1})
    svc = Service(); svc.exec.llm = svc.llm = FakeLLM(svc.cfg); svc._tok = type("T", (), {"exact": True, "count": staticmethod(len)})()
    from edumas.auth import Principal
    lid = "Lm"; pr = Principal("p", frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); return svc, sid, pr


def test_ambiguous_unit_clarification_sends_no_encoder_request_and_has_receipts(monkeypatch, tmp_path):
    import edumas.memory.arms as arms
    svc, sid, pr = memory_service(monkeypatch, tmp_path); called = []
    async def spy(*a, **k): called.append(1); raise AssertionError("retrieval must not run for a deterministic clarification")
    monkeypatch.setattr(arms, "arm_context", spy)
    async def go():
        r = await svc.turn(sid, {"text": "Please check my answer.", "intent": "check"}, mode="escalation", principal=pr)          # learner-bound ambiguous request (Codex counterexample)
        assert r.status == "clarification_required" and r.calls == 0 and called == []
        assert svc.repo.q("SELECT 1 FROM run_receipts WHERE run_id=?", (r.run_id,)) and svc.repo.q("SELECT 1 FROM run_receipts_terminal WHERE run_id=?", (r.run_id,))
        await svc.close()
    asyncio.run(go())


def test_retrieval_encoder_traffic_always_follows_the_pre_receipt(monkeypatch, tmp_path):
    import edumas.memory.arms as arms
    svc, sid, pr = memory_service(monkeypatch, tmp_path); order = []
    real = arms.arm_context
    async def spy(*a, **k):
        order.append(bool(svc.repo.q("SELECT 1 FROM run_receipts WHERE run_id=?", (a[9],)))); return await real(*a, **k)       # a[9] = run_id
    monkeypatch.setattr(arms, "arm_context", spy)
    async def go():
        await svc.turn(sid, dict(REQ), mode="escalation", principal=pr); assert order == [True]            # the pre-receipt existed when retrieval (and any encoder request) ran
        await svc.close()
    asyncio.run(go())


# ------------------------------------------------------------ 4. tokenizer outage fails closed for exact-count campaigns
def tok_outage_llm(tmp_path):
    seen = []; llm = mk_llm(tmp_path, lambda r: (seen.append(1), reply(r))[1]); llm.input_counter = None
    llm._tok_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))         # the tokenizer endpoint returns 503
    return llm, seen


def test_exact_token_campaign_refuses_on_tokenizer_outage(tmp_path, monkeypatch):
    monkeypatch.setenv("EDUMAS_REQUIRE_BUDGET", "1")
    async def go():
        llm, seen = tok_outage_llm(tmp_path); TURN_ACCOUNT.set(TurnAccount(4, 6000, None, 1))
        with pytest.raises(BudgetExceeded) as e: await llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=4, deadline_s=60), max_tokens=16)
        assert "exact token count required" in str(e.value) and seen == [] and llm.ledger.attempts == 0     # Codex: the turn used to send on the serialized-byte bound
    asyncio.run(go())


def test_non_campaign_mode_keeps_the_conservative_byte_bound(tmp_path, monkeypatch):
    monkeypatch.delenv("EDUMAS_REQUIRE_BUDGET", raising=False); monkeypatch.delenv("EDUMAS_REQUIRE_EXACT_TOKENS", raising=False)
    async def go():
        llm, seen = tok_outage_llm(tmp_path); TURN_ACCOUNT.set(None)
        await llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=4, deadline_s=60), max_tokens=16); assert seen == [1]
    asyncio.run(go())


def test_exactness_requirement_is_bound_into_the_receipt(monkeypatch, tmp_path):
    svc, sid, pr = memory_service(monkeypatch, tmp_path); monkeypatch.setenv("EDUMAS_REQUIRE_BUDGET", "1")
    rl = receipts.resource_limits(svc, 4); assert rl["exact_tokens_required"] is True
    monkeypatch.setenv("EDUMAS_REQUIRE_EXACT_TOKENS", "0"); assert receipts.resource_limits(svc, 4)["exact_tokens_required"] is False; asyncio.run(svc.close())


# ------------------------------------------------------------ 5. found by the integrated deployment smoke test: a failed statement must not poison the PostgreSQL connection
import os, uuid
DSN = os.environ.get("EDUMAS_TEST_PG_DSN")


@pytest.mark.skipif(not DSN, reason="needs an isolated PostgreSQL")
def test_failed_statement_outside_a_transaction_does_not_poison_the_postgres_connection(monkeypatch):
    from edumas.storage import Repo
    from edumas.scale import population_stats
    sch = "m14t_" + uuid.uuid4().hex[:8]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); r = Repo("postgres", dsn=DSN)
    try:
        with pytest.raises(Exception): r.q("SELECT 1 FROM table_that_does_not_exist")
        assert r.q("SELECT 1") == [(1,)]                                                         # connection still usable (previously: InFailedSqlTransaction for every later request)
        s = population_stats(r); assert s["learners"] is None and s["sessions"] == 0              # memory tables absent (memory disabled): gauges skip them without issuing a failing statement
        assert r.q("SELECT 1") == [(1,)]
    finally: r.conn.rollback(); r.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); r.conn.commit(); r.conn.close()


def test_population_stats_skips_missing_tables_on_sqlite():
    from edumas.storage import Repo
    from edumas.scale import population_stats
    s = population_stats(Repo("sqlite", ":memory:")); assert s["learners"] is None and s["messages"] == 0
