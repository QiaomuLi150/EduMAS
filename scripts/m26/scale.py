"""M26-F native scalability: the tutoring data path on real PostgreSQL with a SCRIPTED model (zero model time). Synthetic learners, histories, courses and concepts; none of this is educational coverage.
Each client is its own OS process with its own database connection (how the service scales: one connection per worker). One operation = a full tutoring turn through Service.turn plus a course profile read.
Every operation checks isolation: the profile returned may only contain the learner's own observations from the requested course.
usage: EDUMAS_TEST_PG_DSN=... PYTHONPATH=src:tests:.deps-m24 python scripts/m26/scale.py OUT.json"""
from __future__ import annotations
import asyncio, json, multiprocessing as mp, os, platform, random, sys, tempfile, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DSN = os.environ["EDUMAS_TEST_PG_DSN"]
DURATION = float(os.environ.get("SCALE_SECONDS", "20"))


def make_curriculum(tmp: Path, courses: int, concepts_per_course: int) -> Path:
    reg = {"version": "scale", "default": "c0", "courses": {}, "cross_links": []}
    for c in range(courses):
        ids = [f"s{c}.k{i}" for i in range(concepts_per_course)]
        items = [{"split": "final", "id": f"S{c}-{i}-{j}", "concept": k, "prompt": f"Synthetic exercise {c}.{i}.{j}: what is {i} plus {j}?", "unit": "", "answer": i + j, "tol": 0.01, "distractors": [], "hints": ["h1", "h2", "h3"]}
                 for i, k in enumerate(ids) for j in range(2)]
        (tmp / f"o{c}.json").write_text(json.dumps({"version": f"o{c}", "scope": ids, "concepts": [{"id": k, "name": f"synthetic {k}", "definition": "synthetic concept"} for k in ids],
                                                    "edges": [[ids[i], "REQUIRES", ids[i - 1]] for i in range(1, len(ids)) if i % 5], "explanations": {}, "worked_examples": {}, "misconceptions": [], "items": items}))
        reg["courses"][f"c{c}"] = {"name": f"synthetic course {c}", "overlay": f"o{c}.json", "aliases": []}
    (tmp / "courses.json").write_text(json.dumps(reg)); return tmp / "courses.json"


def build_service(schema: str, registry: str, tmp: str):
    os.environ.update(EDUMAS_PG_SCHEMA=schema, EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_RETRIEVAL="local_alias", EDUMAS_STATE_BACKEND="postgres", EDUMAS_POSTGRES_DSN=DSN, EDUMAS_HYBRID_EXTRACT="0", EDUMAS_AUDIT_PAYLOADS="0")
    from edumas.config import Config
    from edumas.edu.curriculum import Curriculum
    from edumas.edu.learner_state import EduStore
    from edumas.service import Service
    from edumas.storage import Repo
    from test_m22_pedagogy_pipeline import EduLLM
    cfg = Config.load(); cfg.backend = "postgres"; cfg.postgres_dsn = DSN
    svc = Service(cfg=cfg, repo=Repo("postgres", dsn=DSN), ledger_path=Path(tmp) / f"l{os.getpid()}.json")
    svc.ledger.max_attempts = 10 ** 9; svc.ledger.max_tokens = 10 ** 15
    svc.llm = svc.exec.llm = EduLLM(cfg, single="Think about the next step. What do you get?")
    cur = Curriculum.multi(Path(registry)); svc._edu_pair = (cur, EduStore(svc.memory, cur)); svc._ensure_profile()
    return svc, cur


def seed(schema, registry, tmp, learners, courses_each, history):
    """Bulk-load synthetic learners: `history` graded observations each, spread over `courses_each` courses."""
    svc, cur = build_service(schema, registry, tmp); rnd = random.Random(7); r = svc.repo; ids = list(cur.courses)[:courses_each]
    from edumas.edu.learner_state import COLS, KEYS
    rows = []
    items = {c: [i for i in cur.items.values() if i.concept in cur.courses[c]["concepts"]] for c in ids}
    for n in range(learners):
        lid = f"L{n}"
        for h in range(history):
            it = rnd.choice(items[ids[h % len(ids)]])
            rows.append((f"o_{n}_{h}", lid, it.concept, it.id, "attempt", rnd.choice(["correct", "incorrect"]), "independent", None, None, float(it.answer), 1e9 + h, None, None, f"seed:{h}", None, "active", "seed", 1e9 + h))
    t = time.time()
    with r.lock:
        with r.conn.cursor() as c:
            c.executemany(f"INSERT INTO edu_observations({COLS}) VALUES({','.join(['%s'] * len(KEYS))})", rows)
        r.conn.commit()
    r.conn.autocommit = True; r.conn.execute("ANALYZE"); r.conn.autocommit = False
    size = r.q("SELECT pg_total_relation_size('edu_observations')")[0][0]; r.conn.commit()
    return {"rows": len(rows), "seed_s": round(time.time() - t, 1), "observation_table_bytes": int(size)}


def client(idx, schema, registry, tmp, learners, courses_each, start_at, q):
    try:
        svc, cur = build_service(schema, registry, tmp)
        from edumas.auth import Principal
        rnd = random.Random(idx); courses = list(cur.courses)[:courses_each]; sessions = {}; lat, read_lat, tokens = [], [], []; fail = {}; leaks = ok = 0
        original = svc._edu_prepare_m23

        def prepare(*a, **k):      # size of the learner context built for the model, in characters / 4 (an estimate)
            out = original(*a, **k); tokens.append(sum(len(v or "") for v in out["_edu"]["blocks"].values()) // 4); return out
        svc._edu_prepare_m23 = prepare

        async def run():
            nonlocal leaks, ok
            while time.time() < start_at: await asyncio.sleep(0.01)
            end = start_at + DURATION
            while time.time() < end:
                n = rnd.randrange(learners); course = rnd.choice(courses); lid = f"L{n}"; pr = Principal(f"p{lid}", frozenset({lid}))
                try:
                    key = (lid, course)
                    if key not in sessions:
                        sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); sessions[key] = sid
                    concept = rnd.choice(cur.courses[course]["concepts"])
                    t = time.time()
                    r = await svc.turn(sessions[key], {"text": "give me another question", "edu": {"course": course, "concept": concept}}, principal=pr, arm="A5", controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p", "semantic_index": False})
                    lat.append(time.time() - t)
                    t = time.time(); _, edu, prof = svc._edu_for(course); p = prof.profile(lid, time.time(), None, sessions[key], pr); read_lat.append(time.time() - t)
                    allowed = set(cur.courses[course]["concepts"])
                    for k in p["concepts"]:
                        if k["concept"] not in allowed or any(e["obs_id"].startswith("o_") and e["obs_id"].split("_")[1] != str(n) for e in k["evidence"]): leaks += 1
                    if r.status in ("completed", "clarification_required"): ok += 1
                    else: fail[r.status] = fail.get(r.status, 0) + 1
                except Exception as e:
                    fail[type(e).__name__] = fail.get(type(e).__name__, 0) + 1
                    try: svc.repo.conn.rollback()
                    except Exception: pass
        asyncio.run(run())
        q.put({"lat": lat, "read": read_lat, "tokens": tokens, "ok": ok, "fail": fail, "leaks": leaks})
    except Exception as e:
        q.put({"lat": [], "read": [], "tokens": [], "ok": 0, "fail": {"client_start:" + type(e).__name__ + ":" + str(e)[:150]: 1}, "leaks": 0})


def pct(xs, p):
    s = sorted(xs); return round(s[min(len(s) - 1, int(p * len(s)))] * 1000, 1) if s else None


def point(name, *, learners, clients, courses, concepts, history, tmp):
    schema = "sc_" + uuid.uuid4().hex[:10]; d = Path(tempfile.mkdtemp(dir=tmp)); registry = str(make_curriculum(d, courses, max(2, concepts // courses)))
    ctx = mp.get_context("spawn"); q = ctx.Queue()
    seeder = ctx.Process(target=_seed_proc, args=(q, schema, registry, str(d), learners, courses, history)); seeder.start(); info = q.get(timeout=900); seeder.join()
    start_at = time.time() + 8 + clients * 0.12
    procs = [ctx.Process(target=client, args=(i, schema, registry, str(d), learners, courses, start_at, q)) for i in range(clients)]
    [p.start() for p in procs]; results = [q.get(timeout=600) for _ in procs]; [p.join(30) for p in procs]
    lat = [x for r in results for x in r["lat"]]; read = [x for r in results for x in r["read"]]; tok = [x for r in results for x in r["tokens"]]; fail = {}
    for r in results:
        for k, v in r["fail"].items(): fail[k] = fail.get(k, 0) + v
    ok = sum(r["ok"] for r in results)
    row = {"series": name, "learners": learners, "clients": clients, "courses": courses, "concepts": concepts, "history_per_learner": history, "seconds": DURATION, **info,
           "turns_ok": ok, "goodput_per_s": round(ok / DURATION, 1), "turn_ms": {"p50": pct(lat, .5), "p95": pct(lat, .95), "p99": pct(lat, .99)}, "profile_read_ms": {"p50": pct(read, .5), "p95": pct(read, .95)},
           "context_tokens_p50": sorted(tok)[len(tok) // 2] if tok else None, "failures": fail, "isolation_violations": sum(r["leaks"] for r in results)}
    print(json.dumps(row), flush=True)
    import psycopg
    with psycopg.connect(DSN, autocommit=True) as c: c.execute(f"DROP SCHEMA {schema} CASCADE")
    return row


def _seed_proc(q, *a): q.put(seed(*a))


# one factor at a time around a base point; not a Cartesian product
BASE = dict(learners=1000, clients=10, courses=3, concepts=100, history=100)
SERIES = {"clients": [1, 10, 25, 50, 100], "learners": [100, 1000, 10000], "courses": [1, 3, 5, 10], "history": [10, 100, 500, 1000], "concepts": [100, 1000, 10000]}

if __name__ == "__main__":
    tmp = tempfile.mkdtemp(prefix="m26scale_"); out = Path(sys.argv[1]); only = sys.argv[2:] or list(SERIES)
    rows = json.loads(out.read_text())["rows"] if out.exists() else []
    import psycopg, subprocess
    with psycopg.connect(DSN) as c: pg = {k: c.execute(f"SHOW {k}").fetchone()[0] for k in ("server_version", "max_connections", "shared_buffers", "synchronous_commit")}
    meta = {"commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "host_cpus": os.cpu_count(), "platform": platform.platform(), "postgres": pg,
            "postgres_container_limits": "4 CPUs, 2 GB", "model": "scripted (zero model time)", "load": "closed loop: each client issues its next turn when the previous one finishes", "base_point": BASE}
    for s in only:
        for v in SERIES[s]:
            cfg = {**BASE, s: v}
            rows.append(point(s, tmp=tmp, **cfg)); out.write_text(json.dumps({"meta": meta, "rows": rows}, indent=1) + "\n")
