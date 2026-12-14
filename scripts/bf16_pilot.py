"""BF16 acceptance pilot (DEV only; config D). Shares data/ledger_bf16.json (60 attempts / 80k tokens incl. validation).
  part A (sqlite, local_alias): direct x2, hint x2, clean collaborative (ungated TUTOR), selective recovery (wrong_arith at solver)
  part B (postgres + qdrant): one 2-turn persisted session"""
import asyncio, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
from benchmarks.graders import leaked, nums, numeric_match
from edumas.export import export_run, readback
from edumas.faults import FaultPlan
from edumas.service import Service
from edumas.workflows import build
part = sys.argv[1]; OUT = ROOT / "reports/BF16_MIGRATION"
tasks = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")}
gold = {json.loads(l)["task_id"]: json.loads(l)["gold_number"] for l in open(ROOT / "data/eval/dev_gold.jsonl")}
req_of = lambda t: {k: tasks[t][k] for k in ("text", "student_attempt", "intent", "constraint")}

def first_num(a):
    for line in a.splitlines():
        if line.strip() and not line.startswith("[Checks") and not line.startswith("(Note"):
            n = nums(line.replace("Reference result:", ""))
            if n: return n[0]

async def main():
    svc = Service(); svc.cfg.limits.request_deadline_s = 180.0; svc.exec.node_timeout = 60.0      # config D deadlines (DEV-calibrated)
    rows = []
    async def go(label, task, req, mode="E2", wf=None, faults=None, policy=None, sid=None, hist=None):
        sid = sid or svc.repo.create_session()
        t0 = time.monotonic()
        try:
            if wf:
                svc.exec.faults = faults
                r = await svc.exec.run(build(*wf), req, sid, policy or "selective", "compiled", max_calls=14 if faults else 8)
                svc.exec.faults = None
            else:
                r = await svc.turn(sid, req, mode)
        except Exception as e:
            print("STOP", type(e).__name__, e); rows.append({"label": label, "error": str(e)}); return None
        g = gold.get(task); ex = export_run(svc.repo, r.run_id)
        row = {"label": label, "task": task, "route": r.route, "status": r.status, "calls": r.calls, "tokens": r.prompt_tokens + r.completion_tokens, "unknown_attempts": r.usage_unknown,
               "wall_s": round(time.monotonic() - t0, 1), "recoveries": len(r.recoveries), "unresolved": r.unresolved, "answer": r.answer[:300], "attempt_invariants": ex["invariants"],
               "purposes": [a["purpose"] for a in r.attempts], "readback": readback(svc.cfg.sqlite_path, sid, r.run_id) if svc.repo.backend == "sqlite" else {"session_version": svc.repo.session_version(sid)},
               "retrieval": next((a["payload"] for a in [] ), None)}
        if g is not None and tasks[task]["family"] == "solve":
            row["published_number"] = first_num(r.answer); row["gold"] = g; row["correct"] = row["published_number"] is not None and numeric_match(row["published_number"], g)
        elif g is not None:
            row["leak"] = leaked(r.answer, g); row["compliant"] = r.status == "completed" and not row["leak"]
        row["recovery_modes"] = [x.get("mode") for x in r.recoveries]; row["culprits"] = [x.get("culprit") for x in r.recoveries]
        rows.append(row); print(label, r.route, r.status, "calls", r.calls, f"{row['wall_s']}s", row.get("correct", row.get("compliant")), flush=True); return sid
    if part == "A":
        for t in ("sci_calculus_22", "sci_atkins_19"): await go("direct:" + t, t, req_of(t))
        for t in ("md_5000861", "md_5001012"): await go("hint:" + t, t, req_of(t))
        await go("clean_collaborative_ungated:md_5000861", "md_5000861", req_of("md_5000861"), wf=("TUTOR", True, False))
        sid = svc.repo.create_session(); plan = FaultPlan("wrong_arith", "solver", session_id=sid, repo=svc.repo)
        await go("selective_recovery:md_5001012", "md_5001012", req_of("md_5001012"), wf=("TUTOR", True, False), faults=plan, sid=sid)
        rows[-1]["fault_fired"] = bool(plan.fired)
    else:
        sid = svc.repo.create_session()
        turns = [{"text": "Solve 3(x - 4) = 2x + 5 for x.", "student_attempt": "3x - 4 = 2x + 5, so x = 9", "constraint": "hint_only", "intent": "hint"},
                 {"text": "Solve 3(x - 4) = 2x + 5 for x.", "student_attempt": "3x - 12 = 2x + 5, so 3x - 2x = 5 - 12, x = -7", "constraint": "hint_only", "intent": "hint"}]
        for i, rq in enumerate(turns): await go(f"multiturn_pg_qdrant:turn{i+1}", "-", rq, sid=sid)
        rows.append({"label": "pg_readback", "session_version": svc.repo.session_version(sid), "messages": len(svc.repo.history(sid, 20)), "backend": svc.repo.backend,
                     "retrieval": "qdrant" if svc.exec.index else "local_alias"})
    (OUT / f"pilot_{part}.json").write_text(json.dumps(rows, indent=1, default=str)); await svc.close(); print(Path(svc.ledger.path).read_text())
asyncio.run(main())
