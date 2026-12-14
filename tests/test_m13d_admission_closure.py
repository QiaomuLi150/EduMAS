"""M13-D final resource-admission closure: Codex's independently reproduced counterexamples preserved as regression tests, plus the contract invariants.
 1 shared in-flight limiter (generation + encoder)  2 token bounds / unclipped usage / overrun fails the gate  3 dispatch reconciliation on expiry, cancel, SIGKILL
 4 identity fail-closed  5 effective limits + dispatch journal bound into receipts  6 durable pre-dispatch record for every provider dispatch"""
import asyncio, json, os, subprocess, sys
import httpx, pytest
from conftest import FakeLLM, REQ
from edumas import receipts
from edumas.admission import AdmissionError, Governor
from edumas.config import Config
from edumas.inference import BudgetExceeded, LLM, Ledger, RequestBudget, TURN_ACCOUNT, TurnAccount
from edumas.serving import TurnScheduler
from edumas.metrics import Metrics

ROOT = os.path.dirname(os.path.dirname(__file__))


def llm_with(tmp_path, handler, counter=lambda m: 100, limit=2):
    cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.max_concurrent_gen = limit
    llm = LLM(cfg, Ledger(tmp_path / "l.json", 1000, 10**8)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler)); llm.input_counter = counter; return llm


def ok(tokens=50):
    def f(req):
        if req.url.path.endswith("embeddings"): return httpx.Response(200, json={"data": [{"embedding": [0.1]}], "usage": {"total_tokens": 3}})
        return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": tokens - 10, "completion_tokens": 10, "total_tokens": tokens}})
    return f


# ------------------------------------------------------------------ 1. one shared in-flight limiter
def test_generation_and_encoder_share_one_limiter(tmp_path):
    async def go():
        active, peak, gate = [0], [0], asyncio.Event()
        async def handler(req):
            active[0] += 1; peak[0] = max(peak[0], active[0])
            try: await gate.wait()
            finally: active[0] -= 1
            return ok()(req)
        llm = llm_with(tmp_path, handler); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        TURN_ACCOUNT.set(TurnAccount(max_calls=8, max_tokens=60000, max_embeddings=5)); b = RequestBudget(max_calls=8, deadline_s=60)
        t = [asyncio.create_task(llm.chat([{"role": "user", "content": "a"}], b, max_tokens=16)) for _ in range(2)] + [asyncio.create_task(llm.embed(["e"]))]
        await asyncio.sleep(0.3); assert peak[0] == 2                                           # Codex counterexample: three simultaneous inference requests
        gate.set(); await asyncio.gather(*t); assert peak[0] == 2
    asyncio.run(go())


# ------------------------------------------------------------------ 2. token bound / unclipped accounting / overrun fails the gate
def test_underestimated_serialized_input_is_refused_before_dispatch_with_the_byte_bound(tmp_path, monkeypatch):
    monkeypatch.setenv("EDUMAS_INPUT_BOUND", "bytes")                                            # tokenizer unavailable => serialized UTF-8 bytes (a hard upper bound)
    async def go():
        seen = []
        llm = llm_with(tmp_path, lambda r: (seen.append(1), ok()(r))[1]); llm.input_counter = None
        TURN_ACCOUNT.set(TurnAccount(max_calls=4, max_tokens=6000)); b = RequestBudget(max_calls=4, deadline_s=60)
        with pytest.raises(BudgetExceeded) as e: await llm.chat([{"role": "user", "content": "∷" * 2000}], b, max_tokens=32)       # Codex's synthetic byte-tokenizer control: 6,000+ bytes
        assert "per-turn token cap" in str(e.value) and seen == [] and llm.ledger.attempts == 0
    asyncio.run(go())


def test_exact_tokenizer_count_bounds_the_request(tmp_path):
    async def go():
        seen = []; llm = llm_with(tmp_path, lambda r: (seen.append(1), ok()(r))[1], counter=lambda m: 8000)      # exact count 8,000 > ticket 6,000
        TURN_ACCOUNT.set(TurnAccount(max_calls=4, max_tokens=6000)); b = RequestBudget(max_calls=4, deadline_s=60)
        with pytest.raises(BudgetExceeded): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=32)
        assert seen == []
    asyncio.run(go())


def test_provider_reported_overrun_is_charged_unclipped_and_fails_the_gate(env, tmp_path):
    async def go():
        g = Governor(env.repo, running_candidate="c"); g.create_campaign("camp", "c", 10, 10000, max_concurrent=3); lid = g.acquire_lease("camp", "c", "h")
        rid = list(g.reserve_group("camp", lid, "g", {"a": {"attempts": 1, "tokens": 1000}}).values())[0]; tk = g.open_turn(rid, lid)
        llm = llm_with(tmp_path, ok(tokens=4000), counter=lambda m: 100)                        # estimate 100+16+8 admitted; the provider REPORTS 4,000 tokens
        s = TurnScheduler(1, 2, 5, Metrics()); await s.start()
        async def work(): return await llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=2, deadline_s=30), max_tokens=16)
        j = await s.submit(work, ticket=tk, governor=g); await j.result(); await asyncio.sleep(0.05)
        st = g.status("camp")
        assert st["used_tokens"] == 4000 and st["overrun"]["tokens"] == 3000 and st["admission_gate"] == "FAIL_OVERRUN"      # never truncated to the 1,000 ticket; the gate fails explicitly
        assert llm.ledger.tokens == 4000                                                         # file ledger and campaign agree
        await s.drain(1)
    asyncio.run(go())


# ------------------------------------------------------------------ 3. reconcile every dispatched attempt (expiry / cancellation / worker interruption)
def journalled_turn(env, tmp_path, n_gen=2, n_enc=1, clock=None):
    g = Governor(env.repo, running_candidate="c", **({"clock": clock} if clock else {})); g.create_campaign("camp", "c", 20, 100000, max_embeddings=5, max_concurrent=5); lid = g.acquire_lease("camp", "c", "h", ttl_s=10**7)
    rid = list(g.reserve_group("camp", lid, "g", {"a": {"attempts": 4, "tokens": 6000, "embeddings": 2}}, ttl_s=60).values())[0]; tk = g.open_turn(rid, lid, ttl_s=60); return g, lid, rid, tk


def test_expiry_charges_every_dispatched_attempt_not_one(env, tmp_path):
    t = [1000.0]; g, lid, rid, tk = journalled_turn(env, tmp_path, clock=lambda: t[0])
    async def go():
        llm = llm_with(tmp_path, ok(tokens=300)); acct = TurnAccount(tk.max_calls, tk.max_tokens, lambda a: g.mark_dispatched(rid, a), tk.max_embeddings, lambda a, u: g.record_result(a, u)); TURN_ACCOUNT.set(acct); b = RequestBudget(max_calls=4, deadline_s=60)
        for _ in range(2): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=16)
        await llm.embed(["e"])
    asyncio.run(go())
    t[0] += 61; out = g.reap(); st = g.status("camp")                                             # worker never settled: the reaper reconciles from the journal
    assert out == {"released": 0, "charged": 1} and st["used_attempts"] == 2 and st["used_embeddings"] == 1 and st["used_tokens"] == 600 and st["reserved_attempts"] == 0 and st["invariant_ok"]


def test_cancel_after_dispatch_charges_unknown_outcome_at_its_estimate(env, tmp_path):
    g, lid, rid, tk = journalled_turn(env, tmp_path)
    async def go():
        gate = asyncio.Event()
        async def handler(req): await gate.wait(); return ok()(req)
        llm = llm_with(tmp_path, handler, counter=lambda m: 120); s = TurnScheduler(1, 2, 5, Metrics()); await s.start()
        async def work(): await llm.chat([{"role": "user", "content": "x"}], RequestBudget(max_calls=2, deadline_s=60), max_tokens=64)
        j = await s.submit(work, ticket=tk, governor=g); await asyncio.sleep(0.2); j.cancel()
        with pytest.raises(asyncio.CancelledError): await j.result()
        await asyncio.sleep(0.1); await s.drain(1)
    asyncio.run(go())
    st = g.status("camp"); assert st["used_attempts"] == 1 and st["used_tokens"] == 120 + 64 + 8 and st["reserved_attempts"] == 0         # pre-dispatch estimate stays charged


def test_sigkilled_worker_is_reconciled_from_the_durable_journal(tmp_path):
    db = str(tmp_path / "k.db"); code = f'''
import sys, os, time; sys.path.insert(0, {ROOT!r} + "/src")
from edumas.storage import Repo; from edumas.admission import Governor
g = Governor(Repo("sqlite", {db!r}), running_candidate="c", clock=lambda: 1000.0); g.create_campaign("camp", "c", 20, 100000, max_embeddings=5)
lid = g.acquire_lease("camp", "c", "h"); rid = list(g.reserve_group("camp", lid, "g", {{"a": {{"attempts": 4, "tokens": 6000, "embeddings": 2}}}}, ttl_s=60).values())[0]; g.open_turn(rid, lid, ttl_s=60)
for i in range(3): g.mark_dispatched(rid, {{"kind": "generation", "reserved": 500, "outbound": {{"request_sha256": "h%d" % i}}}})
g.mark_dispatched(rid, {{"kind": "encoder", "reserved": 0}}); os.kill(os.getpid(), 9)'''
    p = subprocess.run([sys.executable, "-c", code], capture_output=True); assert p.returncode == -9
    from edumas.storage import Repo
    g = Governor(Repo("sqlite", db), running_candidate="c", clock=lambda: 1100.0); out = g.reap(); st = g.status("camp")
    assert out["charged"] == 1 and st["used_attempts"] == 3 and st["used_embeddings"] == 1 and st["used_tokens"] == 1500 and st["reserved_attempts"] == 0


def test_codex_orphan_expiry_counterexample_two_starts_two_charges(env):
    t = [1000.0]; g = Governor(env.repo, "c", clock=lambda: t[0]); g.create_campaign("orphan", "c", 3, 6000); lid = g.acquire_lease("orphan", "c", "o"); rid = list(g.reserve_group("orphan", lid, "j", {"single": {"attempts": 3, "tokens": 6000}}).values())[0]
    tk = g.open_turn(rid, lid, ttl_s=1); acct = TurnAccount(tk.max_calls, tk.max_tokens, lambda _: g.mark_dispatched(rid), tk.max_embeddings)      # Codex's exact construction (legacy lambda, no estimate recorded)
    acct.dispatch({}); acct.dispatch({}); t[0] += 2; g.reap(); st = g.status("orphan")
    assert st["used_attempts"] == 2 and st["used_tokens"] == 6000                                 # two observed starts => two attempts; unrecorded size => whole allowance


# ------------------------------------------------------------------ 4. identity fail-closed
def test_missing_or_mismatched_running_identity_fails_closed(env):
    g = Governor(env.repo); g.create_campaign("wrong", "f" * 40, 2, 12000)                      # Codex: Governor(repo) without a pinned identity accepted a foreign-build ticket
    with pytest.raises(AdmissionError) as e: g.acquire_lease("wrong", "f" * 40, "o")
    assert e.value.reason == "running_candidate_missing"
    pinned = Governor(env.repo, running_candidate="a" * 40)
    with pytest.raises(AdmissionError) as e: pinned.acquire_lease("wrong", "f" * 40, "o")
    assert e.value.reason == "candidate_mismatch"
    lid = Governor(env.repo, running_candidate="f" * 40).acquire_lease("wrong", "f" * 40, "o"); rid = list(Governor(env.repo, running_candidate="f" * 40).reserve_group("wrong", lid, "p", {"s": {"attempts": 1, "tokens": 100}}).values())[0]
    with pytest.raises(AdmissionError): pinned.open_turn(rid, lid)                               # an existing foreign lease/ticket cannot be opened by another build


def test_api_without_any_identity_refuses_tickets(monkeypatch, tmp_path):
    from edumas import api
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_REQUIRE_BUDGET": "1"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.delenv("EDUMAS_CANDIDATE_ID", raising=False); monkeypatch.delenv("EDUMAS_SOURCE_REVISION", raising=False)
    async def go():
        s = Service(); s.exec.llm = FakeLLM(s.cfg); api._state.clear(); api._state.update(svc=s, meta={}, rev="unknown", tasks={})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
            sid = (await c.post("/v1/sessions")).json()
            r = await c.post(f"/v1/sessions/{sid.get('session_id', 'x')}/turns?resv_id=rv&lease_id=ls", json={"text": "x"}); assert r.status_code == 403
        await api._shutdown()
    asyncio.run(go())


# ------------------------------------------------------------------ 5. receipts bind effective limits and the dispatch journal
class JournalFake(FakeLLM):
    async def chat(self, messages, budget, **kw):
        acct = TURN_ACCOUNT.get(); att = {"attempt_id": "j_" + str(len(budget.attempt_log)), "kind": "generation", "reserved": 200, "outbound": {"request_sha256": "g%d" % len(budget.attempt_log)}}
        if acct is not None:
            if not getattr(acct, "_enc_done", False): acct._enc_done = True; acct.dispatch({"kind": "encoder", "reserved": 0, "outbound": {"request_sha256": "enc0"}})      # encoder request inside the turn (e.g. retrieval)
            acct.dispatch(att)
        out = await super().chat(messages, budget, **kw)
        if acct is not None: acct.result(att, {"total_tokens": 15})
        return out


def run_ticketed_turn(monkeypatch, tmp_path, attempts=4, tokens=6000, embeddings=3):
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.db"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_SOURCE_REVISION": "a" * 40, "EDUMAS_RECEIPTS_STRICT": "1", "EDUMAS_DATASET_SHA256": "b" * 64, "EDUMAS_RUNNER_ID": "t", "EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "_CACHE", {}); monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"f": 1})
    async def go():
        svc = Service(); svc.exec.llm = svc.llm = JournalFake(svc.cfg); g = Governor(svc.repo, running_candidate="a" * 40); g.create_campaign("camp", "a" * 40, 50, 10**6, max_embeddings=10, max_concurrent=3); lid = g.acquire_lease("camp", "a" * 40, "h")
        rid = list(g.reserve_group("camp", lid, "g", {"a": {"attempts": attempts, "tokens": tokens, "embeddings": embeddings}}).values())[0]; tk = g.open_turn(rid, lid)
        s = TurnScheduler(1, 2, 30, Metrics()); await s.start(); sid = svc.repo.create_session()
        async def work():
            return await svc.turn(sid, dict(REQ), mode="escalation")
        job = await s.submit(work, ticket=tk, governor=g); res = await job.result(); await asyncio.sleep(0.05); await s.drain(1); return svc, g, res
    return asyncio.run(go())


def test_receipts_bind_effective_limits_and_every_dispatch(monkeypatch, tmp_path):
    svc, g, res = run_ticketed_turn(monkeypatch, tmp_path)
    pre = json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (res.run_id,))[0][0]); term = json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (res.run_id,))[0][0])
    rl = pre["identities"]["resource_limits"]
    assert rl["attempts"] == 4 and pre["bindings"]["max_calls"] == 4 and rl["tokens"] == 6000 and rl["encoders"] == 3 and rl["ticket"]["campaign_id"] == "camp"     # Codex: receipt said 8 calls under a 4-call ticket
    d = term["terminal"]["dispatches"]; assert d["encoder"] == 1 and d["generation"] >= 3 and term["bindings"]["dispatch_journal_sha256"] == receipts._sha(d["journal"])
    assert receipts.resource_binding_problems(pre, term) == [] and receipts.memory_binding_problems(pre, term) == []
    assert min(r[0] for r in svc.repo.q("SELECT created_at FROM run_receipts WHERE run_id=?", (res.run_id,))) <= min(r[0] for r in svc.repo.q("SELECT created_at FROM res_dispatches"))      # pre-receipt before the first dispatch
    asyncio.run(svc.close())


import copy
@pytest.mark.parametrize("mutate,expect", [
    (lambda p, t: p["identities"]["resource_limits"].update(attempts=8), "resource_limits_binding_mismatch"),
    (lambda p, t: p["identities"]["resource_limits"].update(tokens=999999), "resource_limits_binding_mismatch"),
    (lambda p, t: p["bindings"].update(max_calls=8), "max_calls_differs_from_effective_attempt_limit"),
    (lambda p, t: t["terminal"]["dispatches"]["journal"].pop(), "dispatch_journal_binding_mismatch"),
    (lambda p, t: t["terminal"]["dispatches"].update(encoder=99), "encoder_dispatches_exceed_effective_encoder_limit"),
])
def test_resource_limit_and_journal_mutations_invalidate_attestation(monkeypatch, tmp_path, mutate, expect):
    svc, g, res = run_ticketed_turn(monkeypatch, tmp_path)
    pre = json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (res.run_id,))[0][0]); term = json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (res.run_id,))[0][0])
    pre, term = copy.deepcopy(pre), copy.deepcopy(term); mutate(pre, term); assert expect in receipts.resource_binding_problems(pre, term); asyncio.run(svc.close())


# ------------------------------------------------------------------ 6. every provider dispatch has a durable pre-dispatch record
def test_every_wire_request_has_a_durable_record_written_first(env, tmp_path):
    g, lid, rid, tk = journalled_turn(env, tmp_path)
    async def go():
        order = []
        def handler(req):
            order.append(("wire", req.url.path.rsplit("/", 1)[-1], env.repo.q("SELECT COUNT(*) FROM res_dispatches WHERE resv_id=?", (rid,))[0][0])); return ok()(req)
        llm = llm_with(tmp_path, handler); acct = TurnAccount(tk.max_calls, tk.max_tokens, lambda a: g.mark_dispatched(rid, a), tk.max_embeddings, lambda a, u: g.record_result(a, u)); TURN_ACCOUNT.set(acct); b = RequestBudget(max_calls=4, deadline_s=60)
        await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=16); await llm.embed(["e"]); await llm.chat([{"role": "user", "content": "y"}], b, max_tokens=16)
        assert [o[2] for o in order] == [1, 2, 3] and len(order) == g.journal(rid)["generation"] + g.journal(rid)["encoder"]      # at each wire request the journal already held its row
    asyncio.run(go())


def test_a_failing_pre_dispatch_record_aborts_the_request(env, tmp_path):
    async def go():
        seen = []
        def boom(att): raise RuntimeError("journal unavailable")
        llm = llm_with(tmp_path, lambda r: (seen.append(1), ok()(r))[1]); TURN_ACCOUNT.set(TurnAccount(4, 6000, boom, 2)); b = RequestBudget(max_calls=4, deadline_s=60)
        with pytest.raises(RuntimeError): await llm.chat([{"role": "user", "content": "x"}], b, max_tokens=16)
        with pytest.raises(RuntimeError): await llm.embed(["e"])
        assert seen == []                                                                          # fail closed: nothing was sent
    asyncio.run(go())
