"""M25 Investigation D on NATIVE PostgreSQL + Qdrant (dedicated containers; scripts/m25/native_infra.sh). Scripted provider, no model calls.

  eval "$(scripts/m25/native_infra.sh env)"; python scripts/m25/native_faults.py --part recovery|concurrency|zombie|index|all

Counts come from the database and from the provider's append-only call log (which survives SIGKILL), never from a worker's memory.
SIGKILL here is process death. It is not host failure, disk loss or network partition."""
from __future__ import annotations
import argparse, asyncio, json, multiprocessing as mp, os, re, signal, statistics, subprocess, sys, tempfile, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from edumas.storage import Repo
from edumas.durable import Durable

DSN = os.environ["EDUMAS_TEST_PG_DSN"]; QURL = os.environ["EDUMAS_M25_QDRANT_URL"]
OUT = ROOT / "results/m25/reliability"; OUT.mkdir(parents=True, exist_ok=True)
REQ = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}
STAGES = ["before_provider", "mid_diagnostic_call", "mid_solver_call", "after_provider_before_journal", "post_diagnostic_commit", "post_solver_curriculum", "post_teaching_commit", "pre_publish", "post_publish"]
POLICIES = ["R0", "R1", "R2", "R3"]
LEASE = 1.0


def new_schema(prefix):
    s = f"{prefix}_{uuid.uuid4().hex[:8]}"; os.environ["EDUMAS_PG_SCHEMA"] = s; return s, Repo("postgres", dsn=DSN)


def drop(schema, repo):
    repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{schema}" CASCADE'); repo.conn.commit(); repo.conn.close()


def q(repo, sql, args=()):
    rows = repo.q(sql, args); repo.conn.commit(); return rows


# ------------------------------------------------------------------ recovery matrix
def worker(sid, log, policy, kill="", wf=None, run_id=""):
    cmd = [sys.executable, str(ROOT / "scripts/m25/fault_worker.py"), "--sid", sid, "--log", log, "--policy", policy, "--kill", kill, "--lease", str(LEASE), "--req", json.dumps(REQ)]
    if wf: cmd += ["--wf", wf]
    if run_id: cmd += ["--run_id", run_id]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=90); return p


def calls(log): return sum(1 for l in open(log) if l.startswith("S ")) if os.path.exists(log) else 0


def trial(policy, stage, correct_during_outage, tmp):
    schema, repo = new_schema("m25r")
    try:
        repo.x("CREATE TABLE m25_learner(session_id TEXT PRIMARY KEY, version INTEGER)"); repo.conn.commit()
        sid = repo.create_session()
        with repo.tx(): repo.x("INSERT INTO m25_learner VALUES(?,1)", (sid,))
        log = str(tmp / f"{schema}.log"); dur = Durable(repo, lease_s=LEASE); repo.conn.commit()
        wf = None
        if policy != "R0":
            wf = dur.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); repo.conn.commit()
        first = worker(sid, log, policy, stage, wf=wf, run_id="run_first" if policy == "R0" else "")
        t_dead = time.time(); killed = first.returncode == -signal.SIGKILL
        if correct_during_outage:
            with repo.tx(): repo.x("UPDATE m25_learner SET version=2 WHERE session_id=?", (sid,))
        err = ""
        if policy == "R0":
            p = worker(sid, log, "R0", run_id="run_retry"); err = p.stderr[-300:]
        else:
            time.sleep(LEASE + 0.15)
            for _ in range(20):
                dur.recover_expired(); repo.conn.commit()
                st = dur.get(wf)["status"]; repo.conn.commit()
                if st in ("succeeded", "failed", "dead"): break
                p = worker(sid, log, policy, wf=wf); err = p.stderr[-300:]
                if '"no_lease"' not in p.stdout: break
                time.sleep(0.2)
        recovery_s = time.time() - t_dead
        msgs = [r[0] for r in q(repo, "SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY created_at", (sid,))]
        ver = q(repo, "SELECT version FROM sessions WHERE session_id=?", (sid,))[0][0]
        current = q(repo, "SELECT version FROM m25_learner WHERE session_id=?", (sid,))[0][0]
        tags = [m.group(1) for x in msgs for m in [re.search(r"profile-v(\d+|\?)", x)] if m]
        ck_bytes = q(repo, "SELECT COALESCE(SUM(LENGTH(state_json)),0) FROM wf_workflows")[0][0] if policy != "R0" else 0
        ck_rows = q(repo, "SELECT COUNT(*) FROM wf_nodes")[0][0] if policy != "R0" else 0
        published_before_correction = stage == "post_publish"
        return {"policy": policy, "stage": stage, "corrected": correct_during_outage, "killed": killed, "assistant_messages": len(msgs), "session_version": ver, "provider_calls": calls(log),
                "recovery_s": round(recovery_s, 3), "published_profile": tags[-1] if tags else None,
                # stale = a reply published AFTER the correction that was derived from the pre-correction profile
                "stale_publication": bool(correct_during_outage and tags and not published_before_correction and tags[-1] != str(current)),
                "duplicate_publication": len(msgs) > 1, "lost": len(msgs) == 0, "checkpoint_rows": ck_rows, "checkpoint_state_bytes": ck_bytes, "stderr": "" if msgs else err}
    finally:
        drop(schema, repo)


def clean_calls(tmp):
    """Provider calls of an undisturbed execution: the baseline for 'redundant'."""
    r = trial("R2", "", False, tmp); return r["provider_calls"]


def recovery(reps):
    tmp = Path(tempfile.mkdtemp(prefix="m25rec_")); base = clean_calls(tmp); rows = []
    for rep in range(reps):
        for stage in STAGES:
            for policy in POLICIES:
                for corrected in (False, True):
                    r = trial(policy, stage, corrected, tmp); r["rep"] = rep; r["redundant_calls"] = r["provider_calls"] - base; rows.append(r)
    summ = {}
    for p in POLICIES:
        rs = [r for r in rows if r["policy"] == p]; c = [r for r in rs if r["corrected"]]
        lat = sorted(r["recovery_s"] for r in rs)
        summ[p] = {"trials": len(rs), "killed_as_intended": sum(r["killed"] for r in rs), "exactly_one_reply": sum(r["assistant_messages"] == 1 for r in rs), "lost": sum(r["lost"] for r in rs),
                   "duplicate_publication": sum(r["duplicate_publication"] for r in rs), "stale_publication_of_corrected_trials": f"{sum(r['stale_publication'] for r in c)}/{len(c)}",
                   "mean_redundant_calls": round(statistics.mean(r["redundant_calls"] for r in rs), 2), "recovery_s_p50": lat[len(lat) // 2], "recovery_s_p95": lat[int(len(lat) * .95) - 1]}
    return {"clean_execution_calls": base, "lease_s": LEASE, "summary": summ, "rows": rows}


# ------------------------------------------------------------------ concurrency
def _contend(kind, schema, learner, wf, i, barrier, out):
    os.environ["EDUMAS_PG_SCHEMA"] = schema
    try:
        repo = Repo("postgres", dsn=DSN)
        if kind in ("same_observation", "distinct_observations"):
            from edumas.memory.store import MemoryStore
            from edumas.edu.learner_state import EduStore
            from edumas.edu.curriculum import Curriculum
            from edumas.auth import Principal
            cur = Curriculum(); edu = EduStore(MemoryStore(repo, enforce=True), cur); repo.conn.commit(); barrier.wait(30)
            key = "delivery-1" if kind == "same_observation" else f"delivery-{i}"; t0 = time.time()
            r = edu.observe(learner, concept_id="phy.newton", item_id="I-N2", outcome="correct", observed_at=time.time(), run_id=f"r{i}", idem_key=key, actor=Principal("p", frozenset({learner})))
            repo.conn.commit(); out.put({"ok": True, "result": r.get("action") if isinstance(r, dict) else str(r), "s": time.time() - t0})
        else:
            dur = Durable(repo, lease_s=20); repo.conn.commit(); barrier.wait(30); t0 = time.time()
            if kind == "same_submission":
                sid = learner; w = dur.submit("TUTOR", REQ, sid, "selective", "compiled", run_id="run_same", wf_args=(True, True)); repo.conn.commit(); out.put({"ok": True, "result": w, "s": time.time() - t0})
            else:
                lease = dur.acquire(f"w{i}", wf); repo.conn.commit(); out.put({"ok": True, "result": "lease" if lease else "none", "s": time.time() - t0})
    except Exception as e:
        out.put({"ok": False, "result": f"{type(e).__name__}: {str(e)[:150]}", "s": 0})


def concurrency(n=12, rounds=5):
    ctx = mp.get_context("spawn"); results = {}
    for kind in ("same_observation", "distinct_observations", "same_submission", "same_acquire"):
        agg = []
        for _ in range(rounds):
            schema, repo = new_schema("m25c")
            try:
                from edumas.memory.store import MemoryStore
                from edumas.edu.learner_state import EduStore
                from edumas.edu.curriculum import Curriculum
                from edumas.auth import Principal
                st = MemoryStore(repo, enforce=True); EduStore(st, Curriculum()); dur = Durable(repo, lease_s=20); repo.conn.commit()
                sid = repo.create_session(); st.bind_session(sid, "L", Principal("p", frozenset({"L"}))); repo.conn.commit()
                wf = None
                if kind == "same_acquire": wf = dur.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); repo.conn.commit()
                b = ctx.Barrier(n); out = ctx.Queue()
                ps = [ctx.Process(target=_contend, args=(kind, schema, sid if kind == "same_submission" else "L", wf, i, b, out)) for i in range(n)]
                [p.start() for p in ps]; got = [out.get(timeout=90) for _ in range(n)]; [p.join(30) for p in ps]
                if kind.endswith("observation") or kind == "distinct_observations": rows = q(repo, "SELECT COUNT(*) FROM edu_observations WHERE learner_id=?", ("L",))[0][0]
                elif kind == "same_submission": rows = q(repo, "SELECT COUNT(*) FROM wf_workflows")[0][0]
                else: rows = sum(g["result"] == "lease" for g in got)
                expect = n if kind == "distinct_observations" else 1
                agg.append({"rows_or_winners": rows, "expected": expect, "errors": [g["result"] for g in got if not g["ok"]], "latencies_s": [round(g["s"], 4) for g in got if g["ok"]]})
            finally:
                drop(schema, repo)
        lat = sorted(x for a in agg for x in a["latencies_s"])
        results[kind] = {"processes": n, "rounds": rounds, "rounds_correct": sum(a["rows_or_winners"] == a["expected"] for a in agg), "observed": [a["rows_or_winners"] for a in agg], "expected": agg[0]["expected"],
                         "client_errors": sum(len(a["errors"]) for a in agg), "error_examples": sorted({e for a in agg for e in a["errors"]})[:3],
                         "latency_s_p50": lat[len(lat) // 2] if lat else None, "latency_s_p95": lat[int(len(lat) * .95) - 1] if lat else None}
    return results


# ------------------------------------------------------------------ zombie worker
def zombie(rounds=5):
    rows = []; tmp = Path(tempfile.mkdtemp(prefix="m25z_"))
    for _ in range(rounds):
        schema, repo = new_schema("m25z")
        try:
            repo.x("CREATE TABLE m25_learner(session_id TEXT PRIMARY KEY, version INTEGER)"); repo.conn.commit(); sid = repo.create_session()
            with repo.tx(): repo.x("INSERT INTO m25_learner VALUES(?,1)", (sid,))
            dur = Durable(repo, lease_s=LEASE); repo.conn.commit(); wf = dur.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); repo.conn.commit(); log = str(tmp / f"{schema}.log")
            z = subprocess.Popen([sys.executable, str(ROOT / "scripts/m25/fault_worker.py"), "--sid", sid, "--log", log, "--policy", "R2", "--kill", "freeze_mid_solver", "--wf", wf, "--lease", str(LEASE), "--req", json.dumps(REQ)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT)
            for _ in range(300):      # wait for the process to stop itself
                time.sleep(0.05)
                try:
                    if Path(f"/proc/{z.pid}/stat").read_text().split(") ")[1].startswith("T"): break
                except (FileNotFoundError, IndexError): break
            time.sleep(LEASE + 0.2); dur.recover_expired(); repo.conn.commit(); p = worker(sid, log, "R2", wf=wf)
            before = q(repo, "SELECT COUNT(*) FROM messages WHERE session_id=? AND role='assistant'", (sid,))[0][0]
            os.kill(z.pid, signal.SIGCONT); zout, zerr = z.communicate(timeout=60)
            after = q(repo, "SELECT COUNT(*) FROM messages WHERE session_id=? AND role='assistant'", (sid,))[0][0]
            ver = q(repo, "SELECT version FROM sessions WHERE session_id=?", (sid,))[0][0]
            rows.append({"replies_after_successor": before, "replies_after_zombie_woke": after, "session_version": ver, "zombie_exit": z.returncode, "zombie_said": (zout or "").strip()[-160:]})
        finally:
            drop(schema, repo)
    return {"rounds": rounds, "single_publication_preserved": sum(r["replies_after_zombie_woke"] == 1 and r["session_version"] == 1 for r in rows), "rows": rows}


# ------------------------------------------------------------------ external index faults (real Qdrant)
def _index_env(col):
    from test_m8_memory import FakeLLM
    from edumas.memory.index import MemoryIndex
    from edumas.memory.store import MemoryStore
    schema, repo = new_schema("m25i"); st = MemoryStore(repo, enforce=True); idx = MemoryIndex(QURL, FakeLLM(), st, collection=col); repo.conn.commit(); return schema, repo, st, idx


def _learner(st, repo, name):
    from edumas.auth import Principal
    from edumas.memory.store import Candidate
    p = Principal("p" + name, frozenset({name})); sid = repo.create_session(); st.bind_session(sid, name, p); e = st.add_event(name, sid, "r1" + name, "turn", {"t": "x"}, actor=p, observed_at=time.time())
    it = st.apply(name, Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id="r1" + name), actor=p); repo.conn.commit(); return p, it


def _count(idx, learner):
    return idx._count_learner(learner)


async def _index_scenarios():
    from qdrant_client.models import PointStruct
    from edumas.memory.index import pid
    out = []

    async def run(name, body):
        col = "m25_" + uuid.uuid4().hex[:8]; schema, repo, st, idx = _index_env(col); t0 = time.time()
        try:
            await idx.ensure(); res = await body(repo, st, idx); res.update(scenario=name, wall_s=round(time.time() - t0, 2))
        except Exception as e:
            res = {"scenario": name, "pass": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        finally:
            try: idx.c.delete_collection(col)
            except Exception: pass
            drop(schema, repo)
        out.append(res)

    def dispatch_and_write(st, repo, idx, name, item):
        tok = idx._mark(name, item["item_id"], item["version"]); assert idx.intents.dispatch(tok, name, item["item_id"], item["version"]); repo.conn.commit()
        dim = idx.c.get_collection(idx.col).config.params.vectors.size
        point = PointStruct(id=pid(item["item_id"], item["version"]), vector=[0.1] * dim, payload={"learner_id": name, "item_id": item["item_id"], "version": item["version"]})
        return tok, point

    async def writer_dies_after_write(repo, st, idx):
        p, it = _learner(st, repo, "L"); p2, it2 = _learner(st, repo, "M"); await idx.sync(); repo.conn.commit()
        tok, point = dispatch_and_write(st, repo, idx, "L", it); idx.c.upsert(idx.col, [point], wait=True)      # the write landed; the writer is now dead: no acknowledgement
        st.delete_learner("L", actor=p); repo.conn.commit()
        early = await idx.complete_erasure("L"); repo.conn.commit()
        horizon = time.time() + idx.inflight_lease_s + idx.intents.QUIET_S + 1
        settled = idx.intents.settle("L", now=horizon); repo.conn.commit(); late = await idx.complete_erasure("L"); repo.conn.commit()
        return {"certified_before_quiet_horizon": early["complete"], "settle": settled, "certified_after": late["complete"], "learner_vectors_after": _count(idx, "L"), "other_learner_vectors": _count(idx, "M"),
                "pass": (not early["complete"]) and late["complete"] and _count(idx, "L") == 0 and _count(idx, "M") == 1}

    async def delayed_write_after_erasure(repo, st, idx):
        p, it = _learner(st, repo, "L"); tok, point = dispatch_and_write(st, repo, idx, "L", it)
        st.delete_learner("L", actor=p); repo.conn.commit(); mid = await idx.complete_erasure("L"); repo.conn.commit()
        idx.c.upsert(idx.col, [point], wait=True); resurrected = _count(idx, "L")                  # the delayed write arrives after erasure
        idx.intents.acknowledge(tok, "L", it["item_id"], it["version"], point.id); repo.conn.commit(); end = await idx.complete_erasure("L"); repo.conn.commit()
        return {"certified_while_write_in_flight": mid["complete"], "point_visible_when_late_write_landed": resurrected, "learner_vectors_after_ack": _count(idx, "L"), "certified_after": end["complete"],
                "pass": (not mid["complete"]) and _count(idx, "L") == 0 and end["complete"]}

    async def writer_dies_before_dispatch(repo, st, idx):
        p, it = _learner(st, repo, "L"); idx._mark("L", it["item_id"], it["version"]); repo.conn.commit(); st.delete_learner("L", actor=p); repo.conn.commit()
        r = await idx.complete_erasure("L"); repo.conn.commit()
        return {"certified": r["complete"], "learner_vectors_after": _count(idx, "L"), "pass": r["complete"] and _count(idx, "L") == 0}

    async def index_outage_during_erasure(repo, st, idx):
        p, it = _learner(st, repo, "L"); await idx.sync(); repo.conn.commit(); present = _count(idx, "L")
        st.delete_learner("L", actor=p); repo.conn.commit()
        idx.c = idx.intents.client = __import__("qdrant_client").QdrantClient(url=QURL, timeout=2)
        subprocess.run(["docker", "pause", "edumas-m25-qdrant"], check=True, capture_output=True)      # only our own disposable container
        try:
            try: during = (await idx.complete_erasure("L", max_rounds=1))["complete"]
            except Exception as e: during = False
            repo.conn.rollback()
        finally:
            subprocess.run(["docker", "unpause", "edumas-m25-qdrant"], check=True, capture_output=True)
        time.sleep(1.0); after = await idx.complete_erasure("L"); repo.conn.commit()
        return {"vectors_before": present, "certified_during_outage": during, "certified_after_recovery": after["complete"], "learner_vectors_after": _count(idx, "L"),
                "pass": present >= 1 and not during and after["complete"] and _count(idx, "L") == 0}

    await run("writer_dies_after_write_before_ack", writer_dies_after_write)
    await run("delayed_write_lands_after_erasure", delayed_write_after_erasure)
    await run("writer_dies_before_dispatch", writer_dies_before_dispatch)
    await run("index_unavailable_during_erasure", index_outage_during_erasure)
    return {"passed": sum(r.get("pass", False) for r in out), "scenarios": len(out), "rows": out}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--part", default="all"); ap.add_argument("--reps", type=int, default=2); a = ap.parse_args()
    parts = ("recovery", "concurrency", "zombie", "index") if a.part == "all" else (a.part,)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    for part in parts:
        t0 = time.time()
        res = {"recovery": lambda: recovery(a.reps), "concurrency": concurrency, "zombie": zombie, "index": lambda: asyncio.run(_index_scenarios())}[part]()
        res = {"commit": commit, "wall_s": round(time.time() - t0, 1), **res}
        (OUT / f"{part}.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
        print(part, json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1, default=str))


if __name__ == "__main__":
    main()
