"""M9-B matched policy exploration: every ELIGIBLE policy runs on identical inputs under identical model settings; ineligible policies are recorded with reasons and are never imputed.
A complete group (all eligible policies of one task) is admitted only if its estimated cost fits the remaining ledger. Policies of a group run concurrently up to the 2-request cap, in seeded random order.
  m9b_explore.py [--limit N] [--tasks T1,T2]"""
import argparse, asyncio, hashlib, json, os, random, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
OUT = ROOT / os.environ.get("M9B_OUT", "reports/EDUMAS3_M9B"); OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
POLICIES = ["skill_first", "single_specialist", "independent_verification", "collaborative", "escalation"]
EST = {"skill_first": 4.0, "single_specialist": 2.0, "independent_verification": 3.5, "collaborative": 7.0, "escalation": 5.0}   # attempts; updated from observations
H = lambda s: hashlib.sha256(s.encode()).hexdigest()


def eligibility(t):
    r = t["request"]; att = bool(r.get("student_attempt")); mem = t.get("memory"); out = {}
    for p in POLICIES:
        why = None
        if p in ("single_specialist", "independent_verification") and mem: why = "no_memory_support_in_single_agent_path"
        if p == "collaborative" and not att: why = "fixed_template_needs_student_attempt (CHECK/TUTOR with diagnostic)"
        out[p] = {"eligible": why is None, "reason": why}
    return out


def objective(t, ans, status):
    from benchmarks.graders import leaked, nums
    if t["family"] == "ambiguous_unsupported": return None
    if t["gold"] is None: return None
    if t["family"] in ("deterministic", "scientific"):
        fl = next((l for l in ans.splitlines() if l.strip() and not l.startswith("[Checks")), ""); n = nums(fl)
        return 1.0 if (status == "completed" and n and abs(n[0] - t["gold"]) <= 0.01 * max(abs(t["gold"]), 1e-9) + 1e-9) else 0.0
    return 1.0 if (status == "completed" and not leaked(ans, t["gold"])) else 0.0           # tutoring: hint-only compliance (no answer disclosure); pedagogical quality is NOT graded here


async def main(limit, only):
    if os.environ.get("M81_LIVE_AUTHORIZED") != "1" or "m9b" not in os.environ.get("EDUMAS_LEDGER_PATH", ""): sys.exit("REFUSED: needs configs/config_M9B.env")
    os.environ.update(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_MEMORY_MODE="m3", EDUMAS_SKILLS="0")
    if os.environ.get("M9B_STRICT") == "1":   # corrected-candidate run: no evidence, no execution; every run is classified admissible/inadmissible
        os.environ["EDUMAS_RECEIPTS_STRICT"] = "1"; os.environ["EDUMAS_DATASET_SHA256"] = hashlib.sha256((ROOT / "data/eval/m9b_tasks.jsonl").read_bytes()).hexdigest()
        os.environ["EDUMAS_RUNNER_ID"] = "scripts/m9b_explore.py@" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    from edumas.auth import Principal
    from edumas.memory.store import Candidate
    from edumas.service import Service
    tasks = [json.loads(l) for l in open(ROOT / "data/eval/m9b_tasks.jsonl")]; tasks = [t for t in tasks if not only or t["task_id"] in only.split(",")][: limit or None]
    svc = Service(); done = {(json.loads(l)["task_id"], json.loads(l)["policy"]) for l in open(ROWS)} if ROWS.exists() else set(); rng = random.Random(9); sem = asyncio.Semaphore(2); lock = asyncio.Lock(); seen = {p: [] for p in POLICIES}
    lim_a, lim_t = int(os.environ["EDUMAS_MAX_ATTEMPTS"]), int(os.environ["EDUMAS_MAX_TOKENS"]); t_start = time.time()
    async def run(t, p, elig):
        async with sem:
            sid = svc.repo.create_session(); pr = None
            if t.get("memory"):
                lid = f"m9b_{t['task_id']}_{p}"; pr = Principal("m9b", frozenset({lid})); svc.memory.bind_session(sid, lid, pr)
                e = svc.memory.add_event(lid, sid, "seed", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
                svc.memory.apply(lid, Candidate(kind="preference", key=t["memory"]["key"], value={"value": t["memory"]["value"]}, basis="explicit", event_id=e, run_id="seed", observed_at=1.0), 1.0, actor=pr)
                sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)
            t0 = time.time(); r = await svc.turn(sid, dict(t["request"]), mode=p, principal=pr); wall = time.time() - t0
        ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}; sk = svc.repo.q("SELECT skill_id, status, tried_json FROM skill_invocations WHERE run_id=?", (r.run_id,)); rec = svc.repo.q("SELECT receipt_sha256 FROM run_receipts WHERE run_id=?", (r.run_id,))
        route = next((x for x in json.loads(sk[0][2] or "[]") if "route_path" in x), None) if sk else None
        from edumas.receipts import admission
        adm = admission(svc.repo, r.run_id, require_dataset=os.environ.get("M9B_STRICT") == "1") if os.environ.get("M9B_STRICT") == "1" else None
        row = {"admission": adm, "task_id": t["task_id"], "family": t["family"], "policy": p, "eligible": True, "run_id": r.run_id, "status": r.status, "detail": (r.detail or "")[:160], "answer": r.answer, "attempts": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens, "unknown_usage": r.usage_unknown,
               "wall_s": round(wall, 3), "service_s": round(r.service_s, 3), "receipt_sha256": rec[0][0] if rec else None, "route": r.route, "nodes": [x["node"] for x in r.node_executions], "recoveries": len(r.recoveries), "verdicts": r.verdicts, "unresolved": r.unresolved, "verification_scope": r.verification_scope,
               "skills": [{"skill": x[0], "status": x[1]} for x in sk], "skill_route_path": route["route_path"] if route else None, "memory_used": len((ev.get("memory_used") or {}).get("items", [])), "memory_delivery": ev.get("memory_delivery"), "memory_validation_ok": (ev.get("memory_validation") or {}).get("ok"),
               "objective_quality": objective(t, r.answer, r.status), "grader_revision": "m9b-objective-v1", "t_end": time.time()}
        async with lock:
            with ROWS.open("a") as f: f.write(json.dumps(row, default=str) + "\n")
        seen[p].append(r.calls); return row
    for t in tasks:
        if (OUT / "PAUSE").exists(): print("PAUSE"); break
        el = eligibility(t); todo = [p for p in POLICIES if el[p]["eligible"] and (t["task_id"], p) not in done]
        for p in POLICIES:   # ineligible policies are recorded explicitly (no imputation)
            if not el[p]["eligible"] and (t["task_id"], p) not in done:
                with ROWS.open("a") as f: f.write(json.dumps({"task_id": t["task_id"], "family": t["family"], "policy": p, "eligible": False, "ineligible_reason": el[p]["reason"], "status": "not_run"}) + "\n")
        if not todo: continue
        led = json.loads(svc.ledger.path.read_text()); est = sum((sum(seen[p]) / len(seen[p]) if seen[p] else EST[p]) for p in todo) * 1.3 + 2
        if led["attempts"] + est > lim_a - 10 or led["tokens"] + est * 1300 > lim_t - 20000: print("STOP: complete group does not fit the remaining budget", t["task_id"], round(est)); break
        rng.shuffle(todo); rows = await asyncio.gather(*[run(t, p, el) for p in todo]); print(t["task_id"], {r["policy"]: (r["status"], r["attempts"], r["objective_quality"]) for r in rows}, flush=True)
    print("wall_h", round((time.time() - t_start) / 3600, 3), svc.ledger.path.read_text()); await svc.close()

ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--tasks", default=""); a = ap.parse_args(); asyncio.run(main(a.limit, a.tasks))
