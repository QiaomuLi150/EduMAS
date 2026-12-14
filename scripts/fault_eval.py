"""Live paired fault evaluation: same task, same injected fault/placement, selective vs full-restart recovery.
Usage: fault_eval.py --run-id X --scenarios late_invalidation:solver,wrong_arith:solver --task md_5000861 [--control]"""
import argparse, asyncio, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.service import Service
from edumas.faults import FaultPlan
from edumas.workflows import build

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default="fault_" + time.strftime("%Y%m%d_%H%M%S")); ap.add_argument("--scenarios", default="late_invalidation:solver")
    ap.add_argument("--task", default="md_5000861"); ap.add_argument("--set", default="dev"); ap.add_argument("--max-calls", type=int, default=14)
    ap.add_argument("--control", action="store_true")
    a = ap.parse_args()
    out = ROOT / "reports" / a.run_id; out.mkdir(parents=True, exist_ok=True)
    task = next(json.loads(l) for l in open(ROOT / f"data/eval/{a.set}_runtime.jsonl") if json.loads(l)["task_id"] == a.task)
    req = {k: task[k] for k in ("text", "student_attempt", "intent", "constraint")}
    svc = Service(call_log=out / "calls.jsonl")
    (out / "run_manifest.json").write_text(json.dumps({"run_id": a.run_id, "task": a.task, "service": svc.cfg.sanitized(),
        "backend_actual": svc.repo.backend, "max_calls_both_policies": a.max_calls, "template": "TUTOR(with diagnostic)", "ctx": "compiled"}, indent=1))
    plans = [(s.split(":")[0], s.split(":")[1]) for s in a.scenarios.split(",") if s] + ([("none", "solver")] if a.control else [])
    path = out / "fault_results.jsonl"
    for kind, node in plans:
        for policy in ("selective", "full"):
            sid = svc.repo.create_session()
            plan = FaultPlan(kind, node, session_id=sid, repo=svc.repo)
            svc.exec.faults = plan
            wf = build("TUTOR", True)
            time.monotonic()
            r = await svc.exec.run(wf, req, sid, policy, "compiled", max_calls=a.max_calls)
            ex = [e["node"] for e in r.node_executions]
            rec = r.recoveries[0] if r.recoveries else None
            row = {"scenario": kind, "node": node, "policy": policy, "run_id": r.run_id, "status": r.status, "detail": r.detail,
                   "injected": bool(plan.fired), "detected": bool(r.recoveries), "attributed_culprit": rec.get("culprit") if rec else None,
                   "expected_culprit_harness": plan.expected_culprit, "recovery_mode": rec.get("mode") if rec else None,
                   "invalidated": rec.get("invalidated") if rec else None, "preserved": rec.get("preserved") if rec else None,
                   "node_executions": len(ex), "executions": ex, "calls": r.calls, "prompt_tokens": r.prompt_tokens,
                   "completion_tokens": r.completion_tokens, "latency_s": round(r.latency_s, 2),
                   "internal_solver": (r.internal.get("solver") or {}).get("payload", {}).get("final_answer"),
                   "answer": r.answer, "arts": svc.repo.artifacts(r.run_id)}
            row["arts"] = [{k: v for k, v in x.items() if k != "payload"} for x in row["arts"]]
            with path.open("a") as f: f.write(json.dumps(row, default=str) + "\n")
            print(f"{kind:<18}{policy:<10} {r.status:<10} detected={row['detected']} culprit={row['attributed_culprit']} nodes={len(ex)} calls={r.calls} tok={r.prompt_tokens+r.completion_tokens} {r.latency_s:.1f}s", flush=True)
    await svc.close(); print(svc.ledger.path.read_text())
asyncio.run(main())
