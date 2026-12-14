"""M13-A serving: bounded queue + worker pool, overload (429), per-request deadlines, cancellation propagation, graceful drain, ticket settlement, latency decomposition, metrics. Scripted work only."""
import asyncio, json, time
import httpx, pytest
from edumas.admission import Governor, Overloaded
from edumas.metrics import Metrics
from edumas.serving import DeadlineExpired, TurnScheduler, _union_s


def run(coro): return asyncio.run(coro)


async def sched(workers=2, queue_max=2, deadline=5.0):
    s = TurnScheduler(workers=workers, queue_max=queue_max, default_deadline_s=deadline, metrics=Metrics()); await s.start(); return s


def test_overload_is_explicit_and_bounded():
    async def go():
        s = await sched(2, 2); gate = asyncio.Event()
        async def work(): await gate.wait(); return "ok"
        jobs, rejected = [], []
        for i in range(8):
            try: jobs.append(await s.submit(work))
            except Overloaded as e: rejected.append(e)
            await asyncio.sleep(0)      # let workers pick up
        assert len(jobs) == 4 and len(rejected) == 4 and all(e.reason == "queue_full" and e.retry_after >= 1 for e in rejected)     # 2 running + 2 waiting; nothing buffered beyond that
        assert s.m.value("overload_rejections", reason="queue_full") == 4 and s.m.value("queue_depth") <= 2
        gate.set(); assert [await j.result() for j in jobs] == ["ok"] * 4; await s.drain(2)
    run(go())


def test_deadline_covers_queue_wait_and_running_time_and_cancels_work():
    async def go():
        s = await sched(1, 4); started, cancelled = [], []
        async def slow():
            started.append(1)
            try: await asyncio.sleep(5)
            except asyncio.CancelledError: cancelled.append(1); raise
        j1 = await s.submit(slow, deadline_s=0.3); j2 = await s.submit(slow, deadline_s=0.1)       # j2 waits behind j1 and expires in the queue
        with pytest.raises(DeadlineExpired): await j1.result()
        with pytest.raises(DeadlineExpired): await j2.result()
        assert started == [1] and cancelled == [1]                                                 # the queued job never ran; the running one was cancelled
        assert s.m.value("timeouts", where="run") == 1 and s.m.value("timeouts", where="queue") == 1; await s.drain(1)
    run(go())


def test_cancellation_propagates_and_settles_tickets(env):
    async def go():
        g = Governor(env.repo, running_candidate="c"); g.create_campaign("camp", "c", 100, 10**6, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h")
        a, b = list(g.reserve_group("camp", lid, "g", {"a": {"attempts": 4, "tokens": 1000}, "b": {"attempts": 4, "tokens": 1000}}).values())
        s = await sched(1, 4); seen = []
        from edumas.inference import TURN_ACCOUNT
        async def running():
            acct = TURN_ACCOUNT.get(); acct.dispatch({"attempt_id": "x"}); acct.budgets.append(type("B", (), {"attempt_log": [1], "tokens_committed": 800})())      # a model call was dispatched
            try: await asyncio.sleep(5)
            except asyncio.CancelledError: seen.append("cancelled"); raise
        async def queued(): seen.append("started"); return 1
        j1 = await s.submit(running, ticket=g.open_turn(a, lid), governor=g); j2 = await s.submit(queued, ticket=g.open_turn(b, lid), governor=g); await asyncio.sleep(0.05)
        j2.cancel(); j1.cancel()
        for j in (j1, j2):
            with pytest.raises(asyncio.CancelledError): await j.result()
        await asyncio.sleep(0.05); st = g.status("camp")
        assert seen == ["cancelled"]                                                              # propagated into the running turn; the queued turn never started
        assert st["used_attempts"] == 1 and st["used_tokens"] == 1000 and st["reserved_attempts"] == 0 and st["active_slots"] == 0 and st["invariant_ok"]       # dispatched (size unrecorded => the WHOLE turn allowance, 1000) stays charged; undispatched => fully released
        await s.drain(1)
    run(go())


def test_worker_pool_scales_throughput():
    async def timed(workers):
        s = await sched(workers, 64); t = time.perf_counter()
        async def w(): await asyncio.sleep(0.1)
        jobs = [await s.submit(w) for _ in range(16)]; [await j.result() for j in jobs]; d = time.perf_counter() - t; await s.drain(1); return d
    one, four = run(timed(1)), run(timed(4))
    assert one > 1.4 and four < one / 2.5, (one, four)


def test_graceful_drain_finishes_inflight_rejects_new_and_cancels_stragglers(env):
    async def go():
        g = Governor(env.repo, running_candidate="c"); g.create_campaign("camp", "c", 100, 10**6, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h")
        fast, slow = list(g.reserve_group("camp", lid, "g", {"f": {"attempts": 4, "tokens": 100}, "s": {"attempts": 4, "tokens": 100}}).values())
        s = await sched(2, 2); done = []
        async def f(): await asyncio.sleep(0.1); done.append("fast"); return 1
        async def sl(): await asyncio.sleep(10)
        jf = await s.submit(f, ticket=g.open_turn(fast, lid), governor=g); js = await s.submit(sl, ticket=g.open_turn(slow, lid), governor=g); await asyncio.sleep(0.02)
        d = asyncio.create_task(s.drain(timeout=0.5)); await asyncio.sleep(0.05)
        with pytest.raises(Overloaded) as e: await s.submit(f)
        assert e.value.reason == "draining"
        out = await d; assert done == ["fast"] and out["cancelled_at_deadline"] >= 1 and (await jf.result()) == 1
        with pytest.raises(asyncio.CancelledError): await js.result()
        assert g.status("camp")["reserved_attempts"] == 0 and not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and "_worker" in repr(t)]      # nothing leaked
    run(go())


def test_latency_decomposition_uses_the_union_of_model_intervals():
    att = [{"t_start": 10.0, "t_end": 12.0}, {"t_start": 11.0, "t_end": 13.0}, {"t_start": 20.0, "t_end": 21.0}]
    assert _union_s(att) == pytest.approx(4.0) and _union_s([]) == 0.0


def test_metrics_exposition_and_percentiles():
    m = Metrics()
    for v in (0.01, 0.02, 0.5, 1.0, 3.0): m.observe("e2e_latency_s", v)
    m.inc("requests_arrived", 3); m.set("queue_depth", 2); txt = m.text()
    assert "edumas_requests_arrived_total 3" in txt and "edumas_queue_depth 2" in txt and 'edumas_e2e_latency_s_quantile{q="0.99"}' in txt and "edumas_e2e_latency_s_bucket" in txt
    assert m.pct("e2e_latency_s", 0.5) == 0.5 and m.pct("e2e_latency_s", 0.95) == 3.0


def test_real_turns_through_the_scheduler_report_queue_inference_and_app_time(env):
    from conftest import REQ
    from edumas.metrics import METRICS
    async def go():
        from edumas.service import Service
        import os
        s = await sched(2, 16); svc_env = env.make()
        svc = type("S", (), {})()
        async def turn():
            sid = env.repo.create_session(); ex = env.make()
            from edumas.workflows import build
            return await ex.run(build("DIRECT"), dict(REQ, intent="solve"), sid, policy="selective", ctx_mode="compiled")
        jobs = [await s.submit(turn) for _ in range(6)]; rs = [await j.result() for j in jobs]
        assert all(r.status in ("completed", "abstained") for r in rs) and s.m.value("requests_completed", outcome="completed") == 6
        assert s.m.pct("queue_wait_s", 0.5) is not None and s.m.pct("app_processing_s", 0.5) is not None and s.m.value("inference_attempts") >= 6
        await s.drain(2)
    run(go())


def test_api_overload_returns_429_with_retry_after_on_one_event_loop(monkeypatch, tmp_path):
    from conftest import FakeLLM
    from edumas import api
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_WORKERS": "1", "EDUMAS_MAX_QUEUE": "1"}.items(): monkeypatch.setenv(k, v)
    class Slow(FakeLLM):
        async def chat(self, *a, **k): await asyncio.sleep(0.4); return await super().chat(*a, **k)
    async def go():
        s = Service(); s.exec.llm = s.llm = Slow(s.cfg); api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev="rev", tasks={})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
            sids = [(await c.post("/v1/sessions")).json()["session_id"] for _ in range(5)]
            rs = await asyncio.gather(*[c.post(f"/v1/sessions/{sid}/turns", json={"text": "Compute 2+2", "intent": "solve"}) for sid in sids])
            codes = sorted(r.status_code for r in rs); assert codes.count(429) == 3 and codes.count(200) == 2, codes       # 1 running + 1 waiting admitted; 3 rejected, none buffered
            assert all(int(r.headers["retry-after"]) >= 1 for r in rs if r.status_code == 429)
            m = (await c.get("/metrics")).text; assert "edumas_overload_rejections_total" in m and "edumas_queue_wait_s_count" in m
            assert (await c.get("/ready")).status_code == 200
        await api._shutdown()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c: pass
    run(go())
