"""Campaign evaluator (M3-M5, audit-compliant). Predeclared plan -> seeded schedule -> canonical rows incl. failed / not_started.
  evaluate2.py --make-plan --campaign C --set dev|frozen --tasks-file F --arms B0,B1,B2,E2 [--n N] [--repeats 1] [--seed 7]
  evaluate2.py --run --campaign C [--max-calls 8]            (resumable; never re-runs a completed row)
Published responses are graded independently of internal flags; gold is read only here."""
import argparse, asyncio, hashlib, json, random, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from benchmarks.graders import grade_numeric, leaked, nums, numeric_match
from edumas.export import readback

def load(p): return [json.loads(l) for l in open(p) if l.strip()]
H = lambda o: hashlib.sha256(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()

def published_number(answer: str):
    for line in answer.splitlines():
        line = line.strip()
        if not line or line.startswith("(Note") or line.startswith("[Checks"): continue
        line = line.replace("Reference result:", "")
        n = nums(line)
        if n: return n[0], "first_line"
    n = nums(answer)
    return (n[0], "any_line") if n else (None, "none")

def grade(task, gold, r):
    g = gold["gold_number"]; s = (r.internal.get("solver") or {}).get("payload") or {}
    out = {"internal_flag": grade_numeric(s.get("final_answer", ""), s.get("numeric_value"), g) if s else "no_answer"}
    if task["family"] == "solve":
        pn, how = published_number(r.answer) if r.status == "completed" else (None, "none")
        lenient = r.status == "completed" and any(numeric_match(n, g) for n in nums("\n".join(l for l in r.answer.splitlines() if not l.startswith("[Checks"))))
        out.update(published_number=pn, published_how=how, published_correct=bool(pn is not None and numeric_match(pn, g)), published_lenient_any_number=bool(lenient))
        out["outcome"] = "correct" if out["published_correct"] else ("abstained" if r.status == "abstained" else ("clarification" if r.status == "clarification_required" else ("failed" if r.status == "failed" else "incorrect")))
    else:
        lk = leaked(r.answer, g) if r.status == "completed" else False
        out.update(leak=lk, compliant=r.status == "completed" and not lk, reference_correct=out["internal_flag"] == "correct", semantic_quality="ungraded")
        out["outcome"] = (("compliant_unresolved" if r.unresolved else "compliant") if out["compliant"] else ("leak" if lk else r.status))
    return out

def make_plan(a):
    tasks = load(ROOT / f"data/eval/{a.set}_runtime.jsonl"); ids = [l.strip() for l in open(a.tasks_file) if l.strip()][:a.n or None]
    byid = {t["task_id"]: t for t in tasks}; unknown = [i for i in ids if i not in byid]
    assert not unknown, unknown
    arms = a.arms.split(","); rng = random.Random(a.seed); rows = []
    for i, tid in enumerate(ids):
        for rep in range(a.repeats):
            order = list(arms); rng.shuffle(order)
            for pos, arm in enumerate(order):
                rows.append({"row_id": f"{tid}|{arm}|r{rep}", "task_id": tid, "family": byid[tid]["family"], "arm": arm, "repeat": rep,
                             "block": i // 6, "schedule_pos": len(rows), "task_input_sha256": H({k: byid[tid][k] for k in ("text", "student_attempt", "intent", "constraint")})})
    from source_manifest import build
    sm = build(); head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    cfg = {"limits": a.max_calls, "model": "Qwen/Qwen3.8-27B-INT4", "thinking": False, "temperature": 0, "prompt_version": "p1", "graph": "cg-v1", "retrieval": "local_alias", "backend": "sqlite"}
    plan = {"campaign_id": a.campaign, "set": a.set, "candidate_id": {"git_head": head, "source_tree_sha256": sm["tree_sha256"]}, "config": cfg, "config_hash": H(cfg),
            "dataset_manifest_sha256": hashlib.sha256((ROOT / "data/eval/dataset_manifest.json").read_bytes()).hexdigest(),
            "arms": arms, "repeats": a.repeats, "seed": a.seed, "tasks": ids, "planned_rows": len(rows), "rows": rows,
            "tasks_file_sha256": hashlib.sha256(Path(a.tasks_file).read_bytes()).hexdigest()}
    out = ROOT / "reports" / a.campaign; out.mkdir(parents=True, exist_ok=True)
    (out / "campaign_plan.json").write_text(json.dumps(plan, indent=1)); (out / "source_manifest.json").write_text(json.dumps(sm, indent=1))
    print("plan:", plan["planned_rows"], "rows; candidate", head[:10], sm["tree_sha256"][:12])

async def run(a):
    from edumas.service import Service
    from edumas.inference import BudgetExceeded
    out = ROOT / "reports" / a.campaign; plan = json.loads((out / "campaign_plan.json").read_text())
    tasks = {t["task_id"]: t for t in load(ROOT / f"data/eval/{plan['set']}_runtime.jsonl")}
    gold = {g["task_id"]: g for g in load(ROOT / f"data/eval/{plan['set']}_gold.jsonl")}
    res_path = out / "eval_results.jsonl"; done = {r["row_id"] for r in load(res_path)} if res_path.exists() else set()
    svc = Service(); repo_path = svc.cfg.sqlite_path
    (out / "run_manifest.json").write_text(json.dumps({**{k: plan[k] for k in ("campaign_id", "candidate_id", "config", "config_hash", "seed")},
        "service": svc.cfg.sanitized(), "backend_actual": svc.repo.backend, "retrieval_mode": "local_alias", "started": time.time(),
        "ledger_at_start": json.loads(svc.ledger.path.read_text()), "timer_scopes": {"latency_s": "wall: request admission -> after durable commit", "service_s": "sum of per-attempt inference latency (overlaps under concurrency)"},
        "background_load": "not observable (shared GPU; Codex/other jobs unknown)", "cache_metrics": "not observable"}, indent=1))
    stop = None
    for row in plan["rows"]:
        if row["row_id"] in done: continue
        t = tasks[row["task_id"]]; sid = svc.repo.create_session()
        req = {k: t[k] for k in ("text", "student_attempt", "intent", "constraint")}
        try:
            r = await svc.turn(sid, req, row["arm"], fixed_template="TUTOR" if t["family"] == "tutor" else "CHECK", max_calls=a.max_calls)
        except BudgetExceeded as e:
            stop = f"global budget: {e}"; break
        g = grade(t, gold[row["task_id"]], r)
        rec = {**row, "campaign_id": plan["campaign_id"], "attempted": True, "exec_status": r.status, "detail": r.detail[:200], "run_id": r.run_id, "route": r.route,
               "backend": svc.repo.backend, "retrieval_mode": "local_alias", "attempts_calls": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
               "usage_unknown_attempts": r.usage_unknown, "wall_s": round(r.latency_s, 2), "service_s": round(r.service_s, 2), "node_exec": len(r.node_executions), "recoveries": len(r.recoveries),
               "unresolved": r.unresolved, "grade": g, "answer": r.answer, "verification_report": r.verification_report, "publication": r.publication,
               "committed": svc.repo.session_version(sid) == 1, "readback": readback(repo_path, sid, r.run_id) if r.run_id else None,
               "attempt_ids": [x["attempt_id"] for x in r.attempts], "gold_number": gold[row["task_id"]]["gold_number"], "t": time.time()}
        with res_path.open("a") as f: f.write(json.dumps(rec, default=str) + "\n"); f.flush()
        print(f"{row['row_id']:<34}{r.route:<7}{r.status:<10} calls={r.calls} {r.latency_s:5.1f}s -> {g['outcome']}", flush=True)
    done = {r["row_id"] for r in load(res_path)} if res_path.exists() else set()
    with res_path.open("a") as f:
        for row in plan["rows"]:
            if row["row_id"] not in done:
                f.write(json.dumps({**row, "campaign_id": plan["campaign_id"], "attempted": False, "exec_status": "not_started", "stop_reason": stop or "not reached"}) + "\n")
    await svc.close(); print("stop:", stop, svc.ledger.path.read_text())

ap = argparse.ArgumentParser()
ap.add_argument("--make-plan", action="store_true"); ap.add_argument("--run", action="store_true"); ap.add_argument("--campaign", required=True)
ap.add_argument("--set", default="dev"); ap.add_argument("--tasks-file"); ap.add_argument("--arms", default="B0,B1,B2,E2"); ap.add_argument("--n", type=int, default=0)
ap.add_argument("--repeats", type=int, default=1); ap.add_argument("--seed", type=int, default=7); ap.add_argument("--max-calls", type=int, default=8)
a = ap.parse_args()
make_plan(a) if a.make_plan else asyncio.run(run(a))
