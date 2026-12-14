"""M13-C matched scalability evaluation (offline; hash embedder; no model, no live inference). Runs against ANY source tree (baseline M13 vs M13-C) with IDENTICAL deterministic data.
  M13C_SRC=<path-to-src> m13c_scale_eval.py --backend sqlite|postgres --points 1000,10000,100000 --out file.jsonl [--defer-indexes] [--qdrant]
Per point: builds the same dataset (bulk loaded) -> measures p50/p95 of the five target access paths + per-learner retrieval, query plans, storage (table/index bytes), CPU/RAM; separately
measures insert latency/throughput with the revision's own indexes, and (with --defer-indexes) the cost of applying the M13-C migration to the populated database."""
import argparse, asyncio, json, os, random, resource, sys, tempfile, time, uuid
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]; SRC = os.environ.get("M13C_SRC") or str(ROOT / "src"); sys.path.insert(0, SRC); sys.path.insert(0, str(ROOT / "tests"))
ap = argparse.ArgumentParser(); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--points", default="1000,10000"); ap.add_argument("--out", required=True); ap.add_argument("--defer-indexes", action="store_true")
ap.add_argument("--qdrant", action="store_true"); ap.add_argument("--probe", type=int, default=150); a = ap.parse_args()
T = tempfile.mkdtemp(prefix="m13c_"); pgs = None
os.environ.update(EDUMAS_LEDGER_PATH=f"{T}/l.json", EDUMAS_BUDGET_LOG=f"{T}/l.jsonl", EDUMAS_MAX_ATTEMPTS="10000000", EDUMAS_MAX_TOKENS="1000000000")
if a.backend == "postgres": pgs = "m13c_" + uuid.uuid4().hex[:8]; os.environ.update(EDUMAS_STATE_BACKEND="postgres", EDUMAS_PG_SCHEMA=pgs)
if a.defer_indexes: os.environ["EDUMAS_SCALE_INDEXES"] = "0"
from edumas.config import Config
from edumas.storage import Repo
from edumas.durable import Durable
from edumas.executor import Executor
from edumas.memory.store import MemoryStore
from edumas.auth import Principal

DSN = Config.load().postgres_dsn


def mk_repo():
    return Repo("postgres", dsn=DSN) if a.backend == "postgres" else Repo("sqlite", f"{T}/s.sqlite")


def bulk(repo, sql, rows, chunk=20000):
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        if repo.backend == "postgres":
            with repo.conn.cursor() as cur: cur.executemany(sql.replace("?", "%s"), part)
            repo.conn.commit()
        else:
            repo.conn.execute("BEGIN"); repo.conn.executemany(sql, part); repo.conn.execute("COMMIT")


def pct(v, q): v = sorted(v); return round(v[min(len(v) - 1, int(q * (len(v) - 1)))] * 1000, 3) if v else None


def cpu(): r = resource.getrusage(resource.RUSAGE_SELF); return r.ru_utime + r.ru_stime


def sizes(repo, tables):
    out = {}
    if repo.backend == "postgres":
        for t in tables:
            r = repo.q("SELECT pg_table_size(?::regclass), pg_indexes_size(?::regclass)", (t, t)); out[t] = {"table_bytes": r[0][0], "index_bytes": r[0][1]}
    else:
        try:
            for name, tbl, sz in repo.q("SELECT d.name, i.tbl_name, SUM(d.pgsize) FROM dbstat d LEFT JOIN sqlite_master i ON i.name=d.name GROUP BY d.name"):
                if tbl in tables: e = out.setdefault(tbl, {"table_bytes": 0, "index_bytes": 0}); e["table_bytes" if name == tbl else "index_bytes"] += sz or 0
        except Exception: out["_total_bytes"] = repo.q("PRAGMA page_count")[0][0] * repo.q("PRAGMA page_size")[0][0]
    return out


def plan(repo, sql, args):
    try:
        if repo.backend == "postgres": return " | ".join(r[0] for r in repo.q("EXPLAIN " + sql, args))[:300]
        return " | ".join(r[3] for r in repo.q("EXPLAIN QUERY PLAN " + sql, args))
    except Exception as e: return f"n/a {type(e).__name__}"


def build(repo, N, rnd, learners, heavy_items=1000):
    """Deterministic dataset: N messages (+20 selected learners x 1,000 interactions), N artifacts, N checkpoints, N workflows, 2N events, N memory items across `learners` learners (+1 heavy learner)."""
    t0 = time.time(); now = time.time(); sessions = []
    sel_sessions = [f"sel{i}" for i in range(20)]; bg_sessions = [f"bg{i}" for i in range(max(1, N // 20))]
    bulk(repo, "INSERT INTO sessions VALUES(?,?,?)", [(s, 0, now) for s in sel_sessions + bg_sessions])
    msgs = [(f"m_sel{i}_{h}_{r}", f"sel{i}", r, f"text {h}", None, now - (1000 - h) * 2 - (r == "assistant") * .5) for i in range(20) for h in range(1000) for r in ("user", "assistant")]
    msgs += [(f"m_bg_{k}", bg_sessions[k % len(bg_sessions)], "user", f"bg {k}", None, now - k * .01) for k in range(N)]
    bulk(repo, "INSERT INTO messages VALUES(?,?,?,?,?,?)", msgs)
    runs = [(f"run{k}", bg_sessions[k % len(bg_sessions)], None, "TUTOR", "p", "completed", 0, now, now, None) for k in range(N)]; bulk(repo, "INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)", runs)
    nodes = ["diagnostic", "solver", "curriculum", "teaching", "verifier"]
    arts = [(f"a{k}", f"run{k % N}", "s", nodes[k % 5], nodes[k % 5], "T", "h", f"ck{k}", "checks_passed", k % 2, "{}", "{}", now) for k in range(N)]; bulk(repo, "INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", arts)
    bulk(repo, "INSERT INTO events VALUES(?,?,?,?,?)", [(f"e{k}", f"run{k % N}", now + k * 1e-3, "artifact_committed", "{}") for k in range(2 * N)])
    states = ["succeeded"] * 96 + ["queued"] * 2 + ["running"] * 2
    wf = [(f"wf{k}", f"run{k % N}x", "s", '["TUTOR",true,true]', "selective", "compiled", "{}", states[k % 100], 1, None, (now - 10) if states[k % 100] == "running" else 0.0, 1, 3, None, None, None, now - k * .01, now) for k in range(N)]
    bulk(repo, "INSERT INTO wf_workflows VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", wf)
    bulk(repo, "INSERT INTO wf_nodes VALUES(?,?,?,?,?,?,?,?,?)", [(f"wf{k % N}", nodes[k % 5], k // N, f"a{k}", 1, "checks_passed", "[]", now, "x" * 8) for k in range(N)])
    sig = "INSERT INTO mem_index_outbox VALUES(?,?,?,?,?,?,?,?,?,?)"; ob = [(f"ob{k}", f"L{k % learners}", f"it{k}", 1, "upsert", "pending" if k % 50 == 0 else "done", 0, None, now - k, None) for k in range(N)]; bulk(repo, sig, ob)
    cols = "item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,created_at,observed_at,valid_from,valid_until,superseded_by,contradicts_json"
    items = []
    subs = ["preference", "misconception", "concept_outcome", "concept_outcome", "resolved_question"]
    for k in range(N):
        sub = subs[k % 5]; lid = f"L{k % learners}"; items.append((f"it{k}", lid, "semantic", sub, f"{sub}.{k}", json.dumps({"value": "short"} if sub == "preference" else {"state": "struggling", "problem_hash": f"{k:010x}"}), "observed", "active", 1, 2, json.dumps([f"c{k % 40}"]), now, now - (k % 90) * 3600, now, None, None, None))
    for k in range(heavy_items):   # one heavy learner: 1,000 items
        sub = subs[k % 5]; items.append((f"hv{k}", "HEAVY", "semantic", sub, f"{sub}.hv{k}", json.dumps({"state": "struggling"}), "observed", "active", 1, 2, json.dumps([f"c{k % 60}"]), now, now - k, now, None, None, None))
    bulk(repo, f"INSERT INTO mem_items({cols}) VALUES({','.join('?' * 17)})", items)
    return {"build_s": round(time.time() - t0, 2), "sel_sessions": sel_sessions, "bg_sessions": bg_sessions}


async def measure_retrieval(repo, learners, rnd, n, qdrant=None):
    from edumas.memory.arms import arm_context
    class Tok: exact = True; count = staticmethod(lambda t: len(t) // 4)
    st = MemoryStore(repo, enforce=False); idx = None
    if qdrant is not None: idx = qdrant
    out = {}
    for label, pick in (("typical_learner", lambda: f"L{rnd.randrange(learners)}"), ("heavy_learner_1000_items", lambda: "HEAVY")):
        lat = []; blocks = 0
        for _ in range(n if label == "typical_learner" else max(20, n // 5)):
            lid = pick(); sid = repo.create_session(); st.learner_of = (lambda s, _l=lid: _l)      # session binding is not under test: identity is fixed per probe
            t = time.perf_counter(); r = await arm_context("m3", st, idx, None, Tok(), lid, sid, {"text": "help with fractions", "intent": "hint"}, [f"c{rnd.randrange(40)}", f"c{rnd.randrange(60)}"], "r", None, budget_tokens=600); lat.append(time.perf_counter() - t); blocks += len(r["blocks"])
        out[label] = {"p50_ms": pct(lat, .5), "p95_ms": pct(lat, .95), "n": len(lat), "avg_roles_delivered": round(blocks / len(lat), 2)}
    return out


async def main():
    global pgs
    res_all = []
    for N in map(int, a.points.split(",")):
        if a.defer_indexes: os.environ["EDUMAS_SCALE_INDEXES"] = "0"      # every point starts from a pre-M13-C schema (no scale indexes)
        rnd = random.Random(N); repo = mk_repo(); d = Durable(repo); st = MemoryStore(repo, enforce=False); learners = max(10, N // 10)
        cpu0 = cpu(); built = build(repo, N, rnd, learners)
        mig = None
        if a.defer_indexes:
            from edumas import scale_indexes
            os.environ.pop("EDUMAS_SCALE_INDEXES", None); t = time.perf_counter(); c0 = cpu(); made = []
            for g in ("core", "durable", "memory"):
                with repo.tx(): made += scale_indexes.apply(repo, g)
            mig = {"seconds": round(time.perf_counter() - t, 3), "cpu_s": round(cpu() - c0, 3), "indexes": made}
        repo.conn.execute("ANALYZE")
        if repo.backend == "postgres": repo.conn.commit()
        ex = Executor.__new__(Executor); ex.repo = repo; rs = {}
        def timed(name, fn, n=a.probe):
            lat = []
            for _ in range(n): t = time.perf_counter(); fn(); lat.append(time.perf_counter() - t)
            rs[name] = {"p50_ms": pct(lat, .5), "p95_ms": pct(lat, .95)}
        sels, bgs = built["sel_sessions"], built["bg_sessions"]
        timed("history_selected_learner_1000_turns", lambda: repo.history(rnd.choice(sels)))
        timed("history_background_session", lambda: repo.history(rnd.choice(bgs)))
        S = lambda k: SimpleNamespace(lease=SimpleNamespace(wf_id=f"wf{k}"), run_id=f"run{k}", n_exec={})
        timed("durable_candidates", lambda: ex._durable_candidates(S(rnd.randrange(N))), n=max(30, a.probe // 3))
        timed("recover_expired", lambda: d.recover_expired(), n=max(20, a.probe // 5))
        timed("events_by_run", lambda: repo.events(f"run{rnd.randrange(N)}"))
        timed("outbox_pending_select", lambda: repo.q("SELECT outbox_id,learner_id,item_id,version,op,attempts FROM mem_index_outbox WHERE status='pending' ORDER BY created_at LIMIT ?", (50,)))
        timed("outbox_pending_per_learner", lambda: repo.q("SELECT COUNT(*) FROM mem_index_outbox WHERE learner_id=? AND status='pending'", (f"L{rnd.randrange(learners)}",)))
        plans = {"history": plan(repo, "SELECT role, content FROM messages WHERE session_id=? ORDER BY created_at DESC, msg_id LIMIT ?", ("sel0", 10)),
                 "durable_candidates": plan(repo, "SELECT node,generation,COUNT(*) FROM artifacts WHERE run_id=? GROUP BY node,generation", ("run1",)),
                 "recover_expired": plan(repo, "SELECT wf_id,attempts,max_attempts,run_id FROM wf_workflows WHERE status='running' AND lease_until<?", (time.time(),)),
                 "events": plan(repo, "SELECT ts,kind,data_json FROM events WHERE run_id=? ORDER BY ts", ("run1",)),
                 "outbox_sync": plan(repo, "SELECT outbox_id FROM mem_index_outbox WHERE status='pending' ORDER BY created_at LIMIT ?", (50,))}
        retr = await measure_retrieval(repo, learners, rnd, a.probe)
        # insert overhead with the revision's own indexes (rows into the populated tables)
        ins = {}
        def ins_bench(name, sql, mk, n=3000):
            rows = [mk(k) for k in range(n)]; t = time.perf_counter(); bulk(repo, sql, rows, chunk=1000); ins[name] = {"rows_per_s": round(n / (time.perf_counter() - t))}
            lat = []
            for k in range(200): r = mk(n + k); t = time.perf_counter(); bulk(repo, sql, [r], chunk=1); lat.append(time.perf_counter() - t)
            ins[name]["single_row_p50_ms"] = pct(lat, .5)
        now = time.time(); u = uuid.uuid4().hex[:6]
        ins_bench("messages", "INSERT INTO messages VALUES(?,?,?,?,?,?)", lambda k: (f"ib{u}{k}", sels[k % 20], "user", "x", None, now + k))
        ins_bench("events", "INSERT INTO events VALUES(?,?,?,?,?)", lambda k: (f"ie{u}{k}", f"run{k % N}", now + k, "k", "{}"))
        ins_bench("artifacts", "INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", lambda k: (f"ia{u}{k}", f"run{k % N}", "s", "solver", "solver", "T", "h", f"ick{u}{k}", "checks_passed", 0, "{}", "{}", now))
        ins_bench("outbox", "INSERT INTO mem_index_outbox VALUES(?,?,?,?,?,?,?,?,?,?)", lambda k: (f"iob{u}{k}", f"L{k % learners}", f"iit{u}{k}", 1, "upsert", "pending", 0, None, now, None))
        row = {"revision_src": SRC, "backend": a.backend, "N": N, "learners": learners, "dataset": {"build_s": built["build_s"], "messages": N + 40000, "artifacts": N, "checkpoints": N, "workflows": N, "events": 2 * N, "memory_items": N + 1000},
               "migration_on_populated_db": mig, "latency": rs, "retrieval": retr, "plans": plans, "insert_overhead": ins, "storage": sizes(repo, ["messages", "artifacts", "events", "wf_workflows", "wf_nodes", "mem_index_outbox", "mem_items"]),
               "cpu_s_total": round(cpu() - cpu0, 2), "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)}
        print(json.dumps(row), flush=True); open(a.out, "a").write(json.dumps(row) + "\n"); res_all.append(row)
        if a.backend == "postgres": repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{pgs}" CASCADE'); repo.conn.commit(); pgs = "m13c_" + uuid.uuid4().hex[:8]; os.environ["EDUMAS_PG_SCHEMA"] = pgs
        else:
            for f in Path(T).glob("s.sqlite*"): f.unlink()
asyncio.run(main())
if a.backend == "postgres":
    import psycopg; c = psycopg.connect(DSN); c.execute(f'DROP SCHEMA IF EXISTS "{pgs}" CASCADE'); c.commit()
