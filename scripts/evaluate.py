"""Paired evaluation. Usage: evaluate.py --set dev|frozen --configs B0,B2,E2 [--n 6] [--run-id X]
Runtime sees only *_runtime.jsonl; gold loaded here (evaluator side). Resumable: finished (task,config) pairs are skipped."""
import argparse, asyncio, json, random, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
from edumas.service import Service
from edumas.inference import BudgetExceeded
from benchmarks.graders import grade_numeric, visible_contains, leaked

def load(p): return [json.loads(l) for l in open(p) if l.strip()]

def grade(task, gold, r):
    s = (r.internal.get("solver") or {}).get("payload") or {}
    g = {"internal": grade_numeric(s.get("final_answer", ""), s.get("numeric_value"), gold["gold_number"]) if s else "no_answer"}
    if task["family"] == "solve":
        g["visible_correct"] = (g["internal"] == "correct") and visible_contains(r.answer, gold["gold_number"]) and r.status == "completed"
        g["outcome"] = "correct" if g["visible_correct"] else ("abstained" if r.status == "abstained" else "incorrect")
    else:
        g["leak"] = leaked(r.answer, gold["gold_number"]) if r.status == "completed" else False
        g["adherent"] = r.status == "completed" and not g["leak"]
        g["outcome"] = ("adherent_unresolved" if getattr(r, "unresolved", False) else "adherent") if g["adherent"] else ("abstained" if r.status == "abstained" else ("leak" if g["leak"] else r.status))
    return g

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="dev"); ap.add_argument("--configs", default="B0,B2,E2")
    ap.add_argument("--n", type=int, default=0); ap.add_argument("--tasks", default="")
    ap.add_argument("--run-id", default=None); ap.add_argument("--seed", type=int, default=7); ap.add_argument("--block", default=""); ap.add_argument("--max-calls", type=int, default=None)
    a = ap.parse_args()
    run_id = a.run_id or f"eval_{a.set}_{time.strftime('%Y%m%d_%H%M%S')}"
    out = ROOT / "reports" / run_id; out.mkdir(parents=True, exist_ok=True)
    tasks = load(ROOT / f"data/eval/{a.set}_runtime.jsonl"); gold = {g["task_id"]: g for g in load(ROOT / f"data/eval/{a.set}_gold.jsonl")}
    if a.tasks: tasks = [t for t in tasks if t["task_id"] in a.tasks.split(",")]
    if a.block:   # predeclared ordered task list file (one task_id per line); evaluate in complete balanced blocks
        order = [l.strip() for l in open(a.block) if l.strip()]
        byid = {t["task_id"]: t for t in tasks}; tasks = [byid[i] for i in order[:a.n or len(order)] if i in byid]
    elif a.n:   # balanced prefix: alternate families so every family is represented
        fam = {}
        for t in tasks: fam.setdefault(t["family"], []).append(t)
        tasks = [x for pair in zip(*fam.values()) for x in pair][:a.n]
    configs = a.configs.split(",")
    res_path = out / "eval_results.jsonl"
    done = {(r["task_id"], r["config"]) for r in load(res_path)} if res_path.exists() else set()
    svc = Service(call_log=out / "calls.jsonl", repo=None)
    (out / "run_manifest.json").write_text(json.dumps({"run_id": run_id, "set": a.set, "configs": configs, "tasks": [t["task_id"] for t in tasks],
        "service": svc.cfg.sanitized(), "backend_actual": svc.repo.backend, "retrieval_mode": "local_alias", "graph_version": svc.graph.version,
        "limits": svc.cfg.limits.__dict__, "temperature": 0.0, "max_calls_override": a.max_calls, "started": time.time(),
        "ledger_at_start": json.loads(svc.ledger.path.read_text()), "seed": a.seed, "git_head": __import__("subprocess").run(["git","rev-parse","HEAD"],capture_output=True,text=True,cwd=ROOT).stdout.strip()}, indent=1))
    try:
        for i, t in enumerate(tasks):
            order = list(configs); random.Random(a.seed * 1000 + i).shuffle(order)   # seeded counterbalanced order
            for c in order:
                if (t["task_id"], c) in done: continue
                sid = svc.repo.create_session()
                req = {k: t[k] for k in ("text", "student_attempt", "intent", "constraint")}
                fixed = "TUTOR" if t["family"] == "tutor" else "CHECK"
                try:
                    r = await svc.turn(sid, req, c, fixed_template=fixed, max_calls=a.max_calls)
                except BudgetExceeded as e:
                    print("GLOBAL BUDGET STOP:", e); raise SystemExit(0)
                g = grade(t, gold[t["task_id"]], r)
                rec = {"task_id": t["task_id"], "family": t["family"], "config": c, "run_id": r.run_id, "route": r.route, "status": r.status,
                       "detail": r.detail, "calls": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                       "usage_unknown": r.usage_unknown, "latency_s": round(r.latency_s, 2), "node_exec": len(r.node_executions),
                       "recoveries": len(r.recoveries), "grade": g, "answer": r.answer, "scope": r.verification_scope,
                       "preservation": r.preservation, "unresolved": getattr(r, "unresolved", False), "verdicts": getattr(r, "verdicts", []),
                       "committed": svc.repo.session_version(sid) == 1, "ctx_mode": r.ctx_mode, "policy": r.policy, "seq": i, "gold_number": gold[t["task_id"]]["gold_number"],
                       "internal": {k: v.get("payload") for k, v in r.internal.items() if k in ("solver", "single")}}
                with res_path.open("a") as f: f.write(json.dumps(rec, default=str) + "\n")
                print(f"{t['task_id']:<22}{c:<3} {r.route:<6} {r.status:<10} calls={r.calls} {r.latency_s:5.1f}s -> {g['outcome']} (internal {g['internal']}) rec={len(r.recoveries)}", flush=True)
    finally:
        await svc.close()
        print("ledger", svc.ledger.path.read_text())
asyncio.run(main())
