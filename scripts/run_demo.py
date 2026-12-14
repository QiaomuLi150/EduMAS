"""Live demo scenarios. Usage: python scripts/run_demo.py [scenario ...]  (outputs reports/<run_id>/demo/)"""
import asyncio, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from edumas.service import Service
from edumas.config import ROOT

SC = {
 "direct": dict(mode="E2", turns=[{"text": "A ball is dropped from rest from a height of 45 m. How long does it take to reach the ground? Use g = 9.81 m/s^2."}]),
 "hint": dict(mode="E2", turns=[
    {"text": "Solve 3(x - 4) = 2x + 5 for x.", "student_attempt": "3x - 4 = 2x + 5, so x = 9", "constraint": "hint_only", "intent": "hint"},
    {"text": "Solve 3(x - 4) = 2x + 5 for x.", "student_attempt": "3x - 12 = 2x + 5, so 3x - 2x = 5 - 12, x = -7", "constraint": "hint_only", "intent": "hint"}]),
}

async def main(names):
    run_dir = ROOT / "reports" / ("demo_" + time.strftime("%Y%m%d_%H%M%S")) / "demo"
    run_dir.mkdir(parents=True, exist_ok=True)
    svc = Service(call_log=run_dir / "calls.jsonl")
    for n in names:
        sid = svc.repo.create_session()
        for i, req in enumerate(SC[n]["turns"]):
            r = await svc.turn(sid, req, SC[n]["mode"])
            rec = {"scenario": n, "turn": i, "request": req, **{k: v for k, v in r.__dict__.items() if k != "internal"}}
            rec["artifacts"] = svc.repo.artifacts(r.run_id)
            rec["events"] = svc.repo.events(r.run_id)
            (run_dir / f"{n}_{i}.json").write_text(json.dumps(rec, indent=1, default=str))
            print(f"[{n}#{i}] {r.route} {r.status} calls={r.calls} {r.latency_s:.1f}s\n  {r.answer[:300]}\n  scope: {r.verification_scope}\n  detail: {r.detail}")
    await svc.close()
    print("saved", run_dir)

asyncio.run(main(sys.argv[1:] or list(SC)))
