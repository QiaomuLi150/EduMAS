"""Live end-to-end pilot on the real BF16 model with skills + memory ON (full DAG, selective recovery, verifier). Produces traces + checks:
cross-session recall for the same learner, isolation for another learner, hint-only preserved, deterministic skill path, telemetry rows."""
import asyncio, json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
os.environ.update(EDUMAS_SKILLS="1", EDUMAS_MEMORY="1", EDUMAS_RETRIEVAL="local_alias")
from benchmarks.graders import leaked
from edumas.export import export_run
from edumas.service import Service
OUT = ROOT / "reports/EDUMAS3_M7M8/e2e_pilot"; (OUT / "traces").mkdir(parents=True, exist_ok=True)
dev = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")}; gold = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_gold.jsonl")}

async def main():
    svc = Service(); svc.memory.enforce = False   # sealed M8 harness predates principals; M8.1 uses tests/test_m81_*
    res = {}; tag = str(int(time.time())); L1, L2 = f"pilot_L1_{tag}", f"pilot_L2_{tag}"
    def sess(l=None):
        s = svc.repo.create_session()
        if l: svc.memory.bind_session(s, l)
        return s
    async def turn(name, sid, req):
        r = await svc.turn(sid, req, mode="E2"); ex = export_run(svc.repo, r.run_id); (OUT / "traces" / f"{name}.json").write_text(json.dumps(ex, default=str))
        evs = {e["kind"]: e["data"] for e in ex["events"]} if isinstance(ex["events"], list) and ex["events"] and "kind" in ex["events"][0] else {}
        return r, ex
    t1, t2, t3 = dev["md_5000922"], dev["md_5000402"], dev["md_5000265"]
    mk = lambda t, extra="": {"text": t["text"] + extra, "student_attempt": t["student_attempt"], "intent": "hint", "constraint": "hint_only"}
    r1, _ = await turn("L1_s1_statement", sess(L1), mk(t1, " I prefer short hints, and I like analogies."))
    res["L1_s1"] = {"status": r1.status, "calls": r1.calls, "answer": r1.answer[:300], "remember": svc.memory.items(L1)[:0] or [(i["key"], i["value"], i["basis"], i["status"]) for i in svc.memory.items(L1, ("active", "hypothesis"))]}
    await svc.mem_index.sync()
    r2, ex2 = await turn("L1_s2_memory_on", sess(L1), mk(t2))
    mem_used = [e for e in ex2["events"] if e.get("kind") == "memory_used"] if isinstance(ex2["events"], list) else []
    res["L1_s2_memory_on"] = {"status": r2.status, "calls": r2.calls, "answer": r2.answer[:300], "leak": leaked(r2.answer, gold["md_5000402"]["gold_number"]), "memory_used_event": json.dumps(mem_used)[:300]}
    r3, _ = await turn("L1_s2_no_memory_control", sess(None), mk(t2))   # same problem, unbound session = no memory
    res["L1_s2_no_memory"] = {"status": r3.status, "calls": r3.calls, "answer": r3.answer[:300], "leak": leaked(r3.answer, gold["md_5000402"]["gold_number"])}
    r4, ex4 = await turn("L2_isolation", sess(L2), mk(t3))   # other learner: must see none of L1's preferences
    used4 = [e for e in ex4["events"] if e.get("kind") == "memory_used"] if isinstance(ex4["events"], list) else []
    res["L2_isolation"] = {"status": r4.status, "calls": r4.calls, "memory_used_events": len(used4), "l2_items": len(svc.memory.items(L2, ("active", "hypothesis")))}
    r5, _ = await turn("skill_equation", sess(L1), {"text": "Solve 4x + 6 = 30.", "intent": "solve"})
    res["skill_equation"] = {"status": r5.status, "calls": r5.calls, "answer": r5.answer[:80]}
    res["telemetry_rows"] = svc.repo.q("SELECT run_id, family, topology, cost_json FROM request_telemetry WHERE run_id IN (?,?,?,?,?)", tuple(x.run_id for x in (r1, r2, r3, r4, r5)))
    res["access_events_L2"] = svc.repo.q("SELECT COUNT(*) FROM mem_access_events WHERE learner_id=?", (L2,))[0][0]
    res["access_events_L1"] = svc.repo.q("SELECT COUNT(*) FROM mem_access_events WHERE learner_id=?", (L1,))[0][0]
    for l in (L1, L2): res[f"erased_{l[-14:]}"] = svc.memory.delete_learner(l)
    (OUT / "pilot_results.json").write_text(json.dumps(res, indent=1, default=str)); print(json.dumps(res, indent=1, default=str)[:3500]); await svc.close(); print(svc.ledger.path.read_text())
asyncio.run(main())
