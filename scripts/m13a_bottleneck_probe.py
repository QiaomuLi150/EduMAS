"""M13-A preliminary bottleneck probe (scripted provider, no model): measures application overhead, event-loop blocking, ledger and DB costs. Evidence only; no scalability claim.
  m13a_bottleneck_probe.py [--backend sqlite|postgres] [--n 40] [--conc 8] [--llm-ms 50]"""
import argparse, asyncio, json, os, statistics as st, sys, tempfile, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
ap = argparse.ArgumentParser(); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--n", type=int, default=40); ap.add_argument("--conc", type=int, default=8); ap.add_argument("--llm-ms", type=float, default=50); ap.add_argument("--workers", type=int, default=0, help="route turns through the bounded TurnScheduler with this many workers (0 = direct)"); ap.add_argument("--queue", type=int, default=1000); a = ap.parse_args()
T = tempfile.mkdtemp(prefix="m13a_")
os.environ.update(EDUMAS_LEDGER_PATH=f"{T}/l.json", EDUMAS_BUDGET_LOG=f"{T}/l.jsonl", EDUMAS_MEMORY="0", EDUMAS_SKILLS="0", EDUMAS_RETRIEVAL="local_alias", EDUMAS_SQLITE_PATH=f"{T}/s.sqlite", EDUMAS_MAX_ATTEMPTS="100000", EDUMAS_MAX_TOKENS="100000000")
if a.backend == "postgres":
    from edumas.config import Config
    pgsch = "m13a_" + uuid.uuid4().hex[:8]; os.environ.update(EDUMAS_STATE_BACKEND="postgres", EDUMAS_PG_SCHEMA=pgsch)
else: os.environ["EDUMAS_STATE_BACKEND"] = "sqlite"
from edumas import receipts
receipts.served_identity = lambda cfg: {"fixture": 1}
from conftest import FakeLLM, REQ
from edumas.service import Service


class SlowLLM(FakeLLM):
    async def chat(self, *x, **k):
        await asyncio.sleep(a.llm_ms / 1000); return await super().chat(*x, **k)


async def main():
    svc = Service(); svc.exec.llm = svc.llm = SlowLLM(svc.cfg); lag = []; stop = False; sem = asyncio.Semaphore(a.conc)
    async def monitor():
        while not stop:
            t = time.perf_counter(); await asyncio.sleep(0.01); lag.append(time.perf_counter() - t - 0.01)
    mon = asyncio.create_task(monitor()); lat = []
    sch = None
    if a.workers:
        from edumas.serving import TurnScheduler
        sch = TurnScheduler(workers=a.workers, queue_max=a.queue, default_deadline_s=600); await sch.start()
    async def one(i):
        async with sem:
            sid = svc.repo.create_session(); t = time.perf_counter()
            if sch: r = await (await sch.submit(lambda: svc.turn(sid, dict(REQ), mode="escalation"))).result()
            else: r = await svc.turn(sid, dict(REQ), mode="escalation")
            lat.append(time.perf_counter() - t); return r
    t0 = time.perf_counter(); rs = await asyncio.gather(*[one(i) for i in range(a.n)]); wall = time.perf_counter() - t0; stop = True; await mon
    calls = sum(r.calls for r in rs)
    # isolated micro-costs
    led = svc.ledger; t = time.perf_counter()
    for _ in range(200): res = led.reserve(10); led.reconcile(res, {"total_tokens": 10}, {})
    ledger_ms = (time.perf_counter() - t) / 200 * 1000
    t = time.perf_counter()
    for _ in range(200):
        with svc.repo.tx(): svc.repo.q("SELECT 1")
    tx_ms = (time.perf_counter() - t) / 200 * 1000
    lag.sort(); p = lambda v, q: round(v[min(len(v) - 1, int(q * (len(v) - 1)))] * 1000, 2)
    out = {"backend": a.backend, "turns": a.n, "concurrency": a.conc, "scripted_llm_ms": a.llm_ms, "wall_s": round(wall, 3), "turns_per_s": round(a.n / wall, 2), "model_calls": calls, "turn_latency_ms": {"p50": p(sorted(lat), .5), "p95": p(sorted(lat), .95), "p99": p(sorted(lat), .99)},
           "event_loop_lag_ms": {"p50": p(lag, .5), "p95": p(lag, .95), "p99": p(lag, .99), "max": round(max(lag) * 1000, 2)}, "ledger_reserve_reconcile_ms": round(ledger_ms, 3), "empty_db_tx_ms": round(tx_ms, 3),
           "workers": a.workers, "queue_wait_s_p95": (__import__("edumas.metrics", fromlist=["METRICS"]).METRICS.pct("queue_wait_s", .95) if a.workers else None), "app_processing_s_p50": (__import__("edumas.metrics", fromlist=["METRICS"]).METRICS.pct("app_processing_s", .5) if a.workers else None), "db_lock_wait_ms_p95": (lambda v: None if v is None else round(v*1000,3))(__import__("edumas.metrics", fromlist=["METRICS"]).METRICS.pct("db_lock_wait_s", .95)), "db_tx_ms_p95": (lambda v: None if v is None else round(v*1000,3))(__import__("edumas.metrics", fromlist=["METRICS"]).METRICS.pct("db_tx_s", .95)), "ideal_wall_s_if_unserialized": round(a.n / a.conc * (calls / a.n) * a.llm_ms / 1000 / 1 * 0.5, 3)}
    print(json.dumps(out)); await svc.close()
    if a.backend == "postgres":
        import psycopg; c = psycopg.connect(Config.load().postgres_dsn); c.execute(f'DROP SCHEMA "{pgsch}" CASCADE'); c.commit()
asyncio.run(main())
