"""Live operational-resilience tests of the real API + PostgreSQL, with SCRIPTED inference (stub server, zero GPU load).
Each test is scoped; after each the API health and DB consistency are re-verified. Results: reports/<out>/ops_results.json"""
import asyncio, json, os, signal, subprocess, sys, time
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
NONCE = str(int(time.time()))
res = {"inference": "SCRIPTED stub (scripts/stub_llm_server.py) - not model evidence", "backend": "postgres", "tests": {}}
ENV = {**os.environ, "EDUMAS_LLM_BASE_URL": "http://127.0.0.1:8911/v1", "EDUMAS_LLM_MODEL": "stub", "EDUMAS_STATE_BACKEND": "postgres", "EDUMAS_LEDGER_PATH": str(ROOT / "data/ledger_ops.json"),
       "EDUMAS_MAX_ATTEMPTS": "100000", "EDUMAS_MAX_TOKENS": "100000000", "EDUMAS_BUDGET_LOG": str(OUT / "ops_budget_ledger.jsonl"), "EDUMAS_RETRIEVAL": "local_alias"}
procs = []
def start(cmd, env, name):
    p = subprocess.Popen(cmd, env=env, stdout=open(OUT / f"{name}.log", "w"), stderr=subprocess.STDOUT, cwd=ROOT, start_new_session=True); procs.append(p); return p
def stop_all():
    for p in procs:
        try: os.killpg(p.pid, signal.SIGTERM)
        except Exception: pass
async def wait_up(url):
    async with httpx.AsyncClient() as c:
        for _ in range(60):
            try:
                if (await c.get(url, timeout=2)).status_code == 200: return
            except Exception: await asyncio.sleep(0.5)
    raise RuntimeError("not up " + url)
def pg():
    from edumas.config import Config
    from edumas.storage import Repo
    return Repo("postgres", dsn=Config.load().postgres_dsn)
TURN = {"text": "A ball is dropped from rest from 45 m. How long to fall?", "intent": "solve"}
HINT = {"text": "Solve 3(x - 4) = 2x + 5.", "student_attempt": "3x - 4 = 2x + 5, so x = 9", "constraint": "hint_only", "intent": "hint"}

async def main():
    start([sys.executable, "scripts/stub_llm_server.py", "8911"], {**ENV, "STUB_DELAY": "0"}, "stub_fast"); start([sys.executable, "scripts/stub_llm_server.py", "8912"], {**ENV, "STUB_DELAY": "4"}, "stub_slow")
    await wait_up("http://127.0.0.1:8911/v1/models"); await wait_up("http://127.0.0.1:8912/v1/models")
    venv = str(ROOT / ".venv/bin/uvicorn")
    base_cmd = [venv, "edumas.api:app", "--host", "127.0.0.1", "--app-dir", "src", "--log-level", "warning"]
    start(base_cmd + ["--port", "8803"], {**ENV, "EDUMAS_LLM_BASE_URL": "http://127.0.0.1:8912/v1", "EDUMAS_DEADLINE_S": "120"}, "api_slow")      # slow stub: overload/cancel/conflict
    start(base_cmd + ["--port", "8804"], {**ENV, "EDUMAS_LLM_BASE_URL": "http://127.0.0.1:8912/v1", "EDUMAS_DEADLINE_S": "2"}, "api_deadline")     # deadline expiry
    start(base_cmd + ["--port", "8805"], {**ENV}, "api_fast")
    for p in (8803, 8804, 8805): await wait_up(f"http://127.0.0.1:{p}/health")
    A, D, F = "http://127.0.0.1:8803", "http://127.0.0.1:8804", "http://127.0.0.1:8805"
    repo = pg()
    async with httpx.AsyncClient(timeout=120) as c:
        async def health(u): return (await c.get(u + "/health")).json()
        async def sess(u, **k): return (await c.post(u + "/v1/sessions", json=k)).json()["session_id"]
        # 1 concurrent session isolation (6 sessions, distinct text)
        sids = [await sess(F) for _ in range(6)]
        rs = await asyncio.gather(*[c.post(f"{F}/v1/sessions/{s}/turns", json={**TURN, "text": TURN["text"] + f" (case {i})"}) for i, s in enumerate(sids)])
        hist = [repo.history(s) for s in sids]; ver = [repo.session_version(s) for s in sids]
        res["tests"]["concurrent_session_isolation"] = {"statuses": [r.status_code for r in rs], "versions": ver, "own_text_only": all(f"(case {i})" in hist[i][0]["content"] and sum(f"(case {j})" in hist[i][0]["content"] for j in range(6)) == 1 for i in range(6)),
            "messages_each": [len(h) for h in hist], "pass": all(r.status_code == 200 for r in rs) and ver == [1] * 6 and all(len(h) == 2 for h in hist)}
        # 2 admission / 429 (slow stub: 20 concurrent turns vs queue limit 16)
        sids = [await sess(A) for _ in range(20)]
        tasks = [asyncio.create_task(c.post(f"{A}/v1/sessions/{s}/turns", json=TURN)) for s in sids]
        await asyncio.sleep(1.5); mid = await health(A); rs = await asyncio.gather(*tasks)
        codes = [r.status_code for r in rs]; r429 = [r for r in rs if r.status_code == 429]
        res["tests"]["admission_429"] = {"status_counts": {str(k): codes.count(k) for k in set(codes)}, "inflight_midway": mid["inflight"], "retry_after": r429[0].headers.get("retry-after") if r429 else None,
            "rejected_sessions_untouched": all(repo.session_version(s) == 0 for s, r in zip(sids, rs) if r.status_code == 429), "pass": 200 in codes and 429 in codes}
        h = await health(A); res["tests"]["admission_429"]["healthy_after"] = h["inflight"] == 0; res["tests"]["admission_429"]["pass"] &= h["inflight"] == 0
        # 3 cancellation: client disconnects after 1 s
        s = await sess(A)
        try:
            async with httpx.AsyncClient(timeout=1.0) as c2: await c2.post(f"{A}/v1/sessions/{s}/turns", json=TURN)
        except httpx.TimeoutException: pass
        await asyncio.sleep(3.0)
        runs = repo.q("SELECT status FROM runs WHERE session_id=?", (s,)); h = await health(A)
        res["tests"]["cancellation"] = {"run_statuses": [r[0] for r in runs], "session_version": repo.session_version(s), "messages": len(repo.history(s)), "inflight_after": h["inflight"],
            "pass": [r[0] for r in runs] == ["cancelled"] and repo.session_version(s) == 0 and h["inflight"] == 0}
        r = await c.post(f"{A}/v1/sessions/{s}/turns", json=TURN); res["tests"]["cancellation"]["retry_after_cancel"] = r.status_code; res["tests"]["cancellation"]["pass"] &= r.status_code == 200
        # 4 deadline expiry (deadline 2 s < stub 4 s)
        s = await sess(D); r = await c.post(f"{D}/v1/sessions/{s}/turns", json=TURN); runs = repo.q("SELECT status FROM runs WHERE session_id=?", (s,)); h = await health(D)
        res["tests"]["deadline_expiry"] = {"http": r.status_code, "run_statuses": [x[0] for x in runs], "session_version": repo.session_version(s), "messages": len(repo.history(s)), "inflight_after": h["inflight"],
            "pass": r.status_code == 504 and repo.session_version(s) == 0 and h["inflight"] == 0}
        # 5 idempotency: replay + concurrent duplicate
        s = await sess(F, idempotency_key="ops-s-" + NONCE); s2 = await sess(F, idempotency_key="ops-s-" + NONCE); body = {**TURN, "idempotency_key": "ops-k1-" + NONCE}
        r1 = await c.post(f"{F}/v1/sessions/{s}/turns", json=body); r2 = await c.post(f"{F}/v1/sessions/{s}/turns", json=body)
        sd = await sess(A); bd = {**TURN, "idempotency_key": "ops-k2-" + NONCE}
        ra, rb = await asyncio.gather(c.post(f"{A}/v1/sessions/{sd}/turns", json=bd), c.post(f"{A}/v1/sessions/{sd}/turns", json=bd))
        nruns = repo.q("SELECT COUNT(*) FROM runs WHERE idempotency_key IN (?, ?)", ("ops-k1-" + NONCE, "ops-k2-" + NONCE))[0][0]
        res["tests"]["idempotency"] = {"session_idempotent": s == s2, "replay": [r1.status_code, r2.status_code, r2.json().get("detail")], "same_run": r1.json()["run_id"] == r2.json()["run_id"], "concurrent_duplicate_codes": sorted([ra.status_code, rb.status_code]),
            "logical_runs_for_keys": nruns, "versions": [repo.session_version(s), repo.session_version(sd)],
            "pass": s == s2 and r1.json()["run_id"] == r2.json()["run_id"] and sorted([ra.status_code, rb.status_code]) in ([200, 409], [200, 200]) and nruns == 2 and repo.session_version(s) == 1 and repo.session_version(sd) == 1}
        # 5b cross-session key reuse must be refused (no cross-session replay)
        sx = await sess(F); rx = await c.post(f"{F}/v1/sessions/{sx}/turns", json=body)
        res["tests"]["idempotency"]["cross_session_key_reuse_http"] = rx.status_code; res["tests"]["idempotency"]["pass"] &= rx.status_code == 409 and repo.session_version(sx) == 0
        # 6 PostgreSQL version conflict: two concurrent turns on one session (different keys)
        s = await sess(A); ra, rb = await asyncio.gather(c.post(f"{A}/v1/sessions/{s}/turns", json=TURN), c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "text": TURN["text"] + " again"}))
        codes = sorted([ra.status_code, rb.status_code]); v = repo.session_version(s); msgs = len(repo.history(s)); st = sorted(x[0] for x in repo.q("SELECT status FROM runs WHERE session_id=?", (s,)))
        r3 = await c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "text": TURN["text"] + " retry"})    # recovery after rejection
        res["tests"]["pg_version_conflict"] = {"codes": codes, "session_version": v, "messages": msgs, "run_statuses": st, "retry_status": r3.status_code, "version_after_retry": repo.session_version(s), "messages_after_retry": len(repo.history(s)),
            "pass": codes == [200, 409] and v == 1 and msgs == 2 and r3.status_code == 200 and repo.session_version(s) == 2 and len(repo.history(s)) == 4}
        # 7 final health / no orphan inflight / durable readback through a fresh connection
        hs = [await health(u) for u in (A, D, F)]
        fresh = pg(); res["tests"]["final_state"] = {"inflight": [h["inflight"] for h in hs], "no_running_runs": fresh.q("SELECT COUNT(*) FROM runs WHERE status='running' AND created_at > ?", (time.time() - 600,))[0][0] == 0,
            "pass": all(h["inflight"] == 0 for h in hs)}
    res["all_pass"] = all(t["pass"] for t in res["tests"].values()); (OUT / "ops_results.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))
try: asyncio.run(main())
finally: stop_all()
