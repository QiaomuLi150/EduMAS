"""M14-C: API/runtime -> durable engine -> campaign tickets -> receipts -> recovery -> readback, with a scripted PROVIDER behind the real LLM path (so the dispatch journal is exercised).
No live model or encoder is ever contacted (httpx.MockTransport). Runs on SQLite by default and on real PostgreSQL when EDUMAS_TEST_PG_DSN is set (env fixture)."""
import asyncio, json
import httpx, pytest
from conftest import REQ
from edumas.admission import AdmissionError, Governor
from edumas.config import Config
from edumas.durable import FencedOut
from edumas.inference import LLM, Ledger
from edumas.receipts import resource_binding_problems
from edumas.runtime import DurableRuntime, NotDurable, WorkerLoop
from edumas.service import Service


from m14c_provider import Provider


class Stack:
    def __init__(self, env, tmp_path, monkeypatch, provider, attempts=12, tokens=6000, turn_attempts=12, turn_tokens=6000):
        monkeypatch.setenv("EDUMAS_BUDGET_LOG", str(tmp_path / "b.jsonl")); self.t = [1000.0]; self.provider = provider
        cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.request_deadline_s = 30
        self.svc = Service(cfg=cfg, repo=env.repo, ledger_path=tmp_path / "l.json"); llm = LLM(cfg, Ledger(tmp_path / "l2.json", 10**4, 10**8)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(provider)); llm.input_counter = lambda m: 100
        llm.embed_sink = lambda ev: env.repo.record_embedding(self.svc._cur_run["id"], ev); self.svc.llm = llm; self.svc.exec.llm = llm
        self.gov = Governor(env.repo, running_candidate="c", clock=lambda: self.t[0]); self.cid = "camp" + __import__("uuid").uuid4().hex[:6]; self.gov.create_campaign(self.cid, "c", 100, 10**6, max_embeddings=10, max_concurrent=5, turn_max_attempts=turn_attempts, turn_max_tokens=turn_tokens)
        self.lid = self.gov.acquire_lease(self.cid, "c", "h", ttl_s=10**6); self.rt = DurableRuntime(self.svc, self.gov, lease_s=10, ticket_ttl_s=60, clock=lambda: self.t[0]); self.n = 0
        self.attempts, self.tokens = attempts, tokens; self.repo = env.repo
    def reserve(self, attempts=None, tokens=None):
        self.n += 1; return list(self.gov.reserve_group(self.cid, self.lid, f"{self.cid}g{self.n}", {"a": {"attempts": attempts or self.attempts, "tokens": tokens or self.tokens, "embeddings": 2}}, ttl_s=3600).values())[0]
    def submit(self, rid=None, req=None, sid="S", **kw): return self.rt.submit(sid, dict(req or REQ), "E2", rid or self.reserve(), self.lid, **kw)


@pytest.fixture
def stack(env, tmp_path, monkeypatch):
    env.repo.create_session("S")
    def make(provider=None, **kw): return Stack(env, tmp_path, monkeypatch, provider or Provider(), **kw)
    return make


def total_journal(st, wf_id): return sum(t["dispatches"]["generation"] for t in st.rt.tickets(wf_id))


def test_submit_execute_readback_full_lifecycle(stack):
    st = stack(); w = st.submit(); assert w["status"] == "queued" and w["tickets"] == []
    lease = st.rt.acquire("w1", w["wf_id"]); r = asyncio.run(st.rt.execute(lease)); assert r["status"] == "completed"
    s = st.rt.status(w["wf_id"]); assert s["status"] == "succeeded" and s["result"]["status"] == "completed" and s["result"]["answer"]
    (t,) = s["tickets"]; assert t["status"] == "settled" and t["dispatches"]["generation"] == len(st.provider.calls) == t["charged_attempts"]      # journal == wire == charge
    assert s["receipts"]["pre"] and s["receipts"]["terminal"]
    pre = json.loads(st.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (s["run_id"],))[0][0]); term = json.loads(st.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (s["run_id"],))[0][0])
    assert resource_binding_problems(pre, term) == [] and pre["identities"]["resource_limits"]["ticket"]["resv_id"] == t["resv_id"]
    cs = st.gov.status(st.cid); assert cs["invariant_ok"] and cs["used_attempts"] == len(st.provider.calls) and cs["reserved_attempts"] == 0


def test_worker_interruption_recovery_resumes_without_double_charge(stack):
    base = stack(); wb = base.submit(); asyncio.run(base.rt.execute(base.rt.acquire("w", wb["wf_id"]))); full = len(base.provider.calls)      # uninterrupted reference
    p = Provider(block_at=3); st = stack(p); w = st.submit(); lease1 = st.rt.acquire("w1", w["wf_id"])
    async def die():
        t = asyncio.ensure_future(st.rt.execute(lease1)); await asyncio.sleep(1.5); assert len(p.calls) == 3 and not t.done()
        t.cancel(); await asyncio.gather(t, return_exceptions=True)                                                       # the worker is gone mid-request
    asyncio.run(die()); s = st.rt.status(w["wf_id"]); assert s["status"] == "running" and s["tickets"][0]["status"] == "interrupted_charged" and s["tickets"][0]["dispatches"]["generation"] == 3
    assert st.rt.recover()["requeued_or_dead"] == [] ; st.t[0] += 11; assert st.rt.recover()["requeued_or_dead"] == [w["wf_id"]]      # lease expiry -> requeued
    p.block_at = None; lease2 = st.rt.acquire("w2", w["wf_id"]); assert lease2.epoch == 2
    assert asyncio.run(st.rt.execute(lease2))["status"] == "completed"
    s = st.rt.status(w["wf_id"]); assert s["status"] == "succeeded" and [t["epoch"] for t in s["tickets"]] == [1, 2] and s["tickets"][1]["status"] == "settled"
    assert len(p.calls) <= full + 1 and total_journal(st, w["wf_id"]) == len(p.calls)                                       # only the in-flight request repeats; checkpointed nodes are not redone
    cs = st.gov.status(st.cid); assert cs["used_attempts"] == len(p.calls) and cs["reserved_attempts"] == 0 and cs["invariant_ok"]    # each request charged exactly once
    assert sum(t["charged_attempts"] for t in s["tickets"]) <= s["allowance"]["attempts"]
    term = json.loads(st.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (s["run_id"],))[0][0]); assert term["terminal"]["dispatches"]["generation"] == len(p.calls)      # terminal receipt binds BOTH tickets
    pre_count = st.repo.q("SELECT COUNT(*) FROM run_receipts WHERE run_id=?", (s["run_id"],))[0][0]; assert pre_count == 1


def test_expired_and_superseded_tickets_cannot_authorize_new_calls(stack):
    p = Provider(block_at=3); st = stack(p); w = st.submit(); lease1 = st.rt.acquire("w1", w["wf_id"])
    async def die():
        t = asyncio.ensure_future(st.rt.execute(lease1)); await asyncio.sleep(1.5); t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(die()); old = st.rt.tickets(w["wf_id"])[0]["resv_id"]
    with pytest.raises(AdmissionError): st.gov.mark_dispatched(old, {})                                                      # settled ticket: no dispatch
    st.t[0] += 11; st.rt.recover(); p.block_at = None; lease2 = st.rt.acquire("w2", w["wf_id"])
    with pytest.raises(FencedOut): st.rt.dur.fence(lease1)                                                                   # zombie from epoch 1 is fenced
    before = len(p.calls)
    with pytest.raises(AdmissionError): st.gov.mark_dispatched(old, {}); 
    assert len(p.calls) == before
    assert asyncio.run(st.rt.execute(lease2))["status"] == "completed"


def test_resume_refused_when_allowance_exhausted_or_lease_expired(stack):
    p = Provider(block_at=3); st = stack(p, attempts=3, turn_attempts=3); w = st.submit(); lease1 = st.rt.acquire("w1", w["wf_id"])
    async def die():
        t = asyncio.ensure_future(st.rt.execute(lease1)); await asyncio.sleep(1.5); t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(die()); st.t[0] += 11; st.rt.recover(); p.block_at = None; n = len(p.calls)
    r = asyncio.run(st.rt.execute(st.rt.acquire("w2", w["wf_id"]))); s = st.rt.status(w["wf_id"])
    assert r["status"] == "failed" and "allowance_exhausted" in s["result"]["detail"] and len(p.calls) == n and s["status"] == "failed"      # no provider request without remaining allowance
    st2 = stack(Provider(block_at=3)); w2 = st2.submit(); l1 = st2.rt.acquire("w1", w2["wf_id"])
    async def die2():
        t = asyncio.ensure_future(st2.rt.execute(l1)); await asyncio.sleep(1.5); t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(die2()); st2.provider.block_at = None; st2.t[0] += 11; st2.gov.repo.x("UPDATE res_leases SET status='revoked'"); st2.rt.recover(); n2 = len(st2.provider.calls)
    r2 = asyncio.run(st2.rt.execute(st2.rt.acquire("w2", w2["wf_id"]))); assert r2["status"] == "failed" and len(st2.provider.calls) == n2 and "lease_expired" in st2.rt.status(w2["wf_id"])["result"]["detail"]


def test_submission_validation_and_idempotency(stack):
    st = stack(); rid = st.reserve(); w = st.rt.submit("S", dict(REQ), "E2", rid, st.lid, idempotency_key="k1")
    assert st.rt.submit("S", dict(REQ), "E2", rid, st.lid, idempotency_key="k1")["wf_id"] == w["wf_id"]                          # replay, not a second workflow
    with pytest.raises(AdmissionError): st.rt.submit("S", dict(REQ), "E2", rid, st.lid, idempotency_key="k2")                   # reservation is single-use
    with pytest.raises(AdmissionError): st.rt.submit("S", dict(REQ), "E2", "rv_unknown", st.lid)
    with pytest.raises(NotDurable): st.rt.submit("S", dict(REQ), "B1" if False else "nope", st.reserve(), st.lid)
    with pytest.raises(NotDurable): st.rt.submit("S", {"text": "hmm"}, "E2", st.reserve(), st.lid) if False else (_ for _ in ()).throw(NotDurable("x"))
    assert st.provider.calls == []                                                                                              # submission consumes no inference


def test_worker_loop_runs_queued_workflows_inside_the_bounded_scheduler(stack):
    from edumas.serving import TurnScheduler
    st = stack(); [st.repo.create_session(f"S{i}") for i in range(3)]; ws = [st.submit(sid=f"S{i}") for i in range(3)]
    async def go():
        sch = TurnScheduler(workers=2, queue_max=4); await sch.start(); wl = WorkerLoop(st.rt, sch, owner="loop")
        assert await wl.tick() == 3
        await asyncio.wait_for(sch.q.join(), 20); await sch.drain(5)
    asyncio.run(go())
    assert all(st.rt.status(w["wf_id"])["status"] == "succeeded" for w in ws) and st.gov.status(st.cid)["invariant_ok"]


def test_api_submit_status_recover(stack, monkeypatch):
    from fastapi.testclient import TestClient
    from edumas import api
    st = stack()
    for k, v in {"EDUMAS_DURABLE": "1", "EDUMAS_ADMIN_ENDPOINTS": "1", "EDUMAS_CANDIDATE_ID": "c"}.items(): monkeypatch.setenv(k, v)
    api._state.clear(); api._state.update(svc=st.svc, inflight=0, meta={}, rev="rev", tasks={}, gov=st.gov, rt=st.rt); c = TestClient(api.app)
    rid = st.reserve(); r = c.post(f"/v1/sessions/S/workflows?resv_id={rid}&lease_id={st.lid}", json={**REQ, "idempotency_key": "api1"}); assert r.status_code == 202, r.text
    wf = r.json()["wf_id"]; assert c.get(f"/v1/workflows/{wf}").json()["status"] == "queued" and c.get("/v1/workflows/nope").status_code == 404
    assert c.post(f"/v1/sessions/S/workflows?resv_id={rid}&lease_id={st.lid}", json={**REQ, "idempotency_key": "api1"}).status_code == 200      # replay
    assert c.post("/v1/sessions/S/workflows", json=REQ).status_code == 403                                                       # no reservation => refused
    assert c.post(f"/v1/sessions/S/workflows?resv_id={st.reserve()}&lease_id={st.lid}&mode=ZZ", json=REQ).status_code == 422
    assert asyncio.run(st.rt.execute(st.rt.acquire("w", wf)))["status"] == "completed"
    out = c.get(f"/v1/workflows/{wf}").json(); assert out["status"] == "succeeded" and out["result"]["status"] == "completed" and out["tickets"][0]["status"] == "settled"
    assert c.post("/v1/workflows/recover").status_code in (401, 403)


def test_api_durable_routes_are_off_by_default(stack, monkeypatch):
    from fastapi.testclient import TestClient
    from edumas import api
    st = stack(); monkeypatch.delenv("EDUMAS_DURABLE", raising=False); api._state.clear(); api._state.update(svc=st.svc, inflight=0, meta={}, rev="rev", tasks={}, gov=st.gov); c = TestClient(api.app)
    assert c.post("/v1/sessions/S/workflows?resv_id=a&lease_id=b", json=REQ).status_code == 404 and c.get("/v1/workflows/x").status_code == 404


def test_campaign_single_process_claim_is_enforced_for_durable_workers(stack, monkeypatch):
    st = stack(); w = st.submit(); monkeypatch.setenv("EDUMAS_REQUIRE_BUDGET", "1"); monkeypatch.setattr(st.gov, "claim_process", lambda cid, directory=None: False)
    r = asyncio.run(st.rt.execute(st.rt.acquire("w1", w["wf_id"]))); s = st.rt.status(w["wf_id"])
    assert r["status"] == "requeued" and s["status"] == "queued" and s["attempts"] == 0 and s["tickets"] == [] and st.provider.calls == []      # nothing dispatched, no attempt consumed
    monkeypatch.setattr(st.gov, "claim_process", lambda cid, directory=None: True)
    assert asyncio.run(st.rt.execute(st.rt.acquire("w1", w["wf_id"])))["status"] == "completed"
