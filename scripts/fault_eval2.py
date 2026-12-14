"""M4 paired live fault-recovery study. Manifest is frozen BEFORE running (fault_manifest.json, harness-private labels).
Both policies run the same TUTOR template (ungated verifier), compiled context, cap 14 calls, node timeout 20 s, deadline 120 s.
Usage: fault_eval2.py --run-id X --make-manifest | --run [--only N,N]"""
import argparse, asyncio, json, random, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
from benchmarks.graders import grade_numeric, leaked
from edumas.faults import FaultPlan
from edumas.service import Service
from edumas.workflows import build

GROUPS = ["md_5001012", "md_5000632", "md_5000128", "md_5000922", "md_5000091", "md_5000075"]
SCEN = [("malformed", "diagnostic", 0), ("malformed", "solver", 1), ("wrong_arith", "solver", 2), ("wrong_arith", "solver", 3),
        ("late_invalidation", "solver", 4), ("late_invalidation", "solver", 5), ("leak", "teaching", 0), ("leak", "teaching", 1),
        ("stale_state", "solver", 2), ("stale_state", "teaching", 3), ("timeout", "diagnostic", 4), ("timeout", "solver", 5)]
PLACE = {"diagnostic": "early", "solver": "early/mid", "teaching": "late", "verifier": "late"}


def make_manifest(seed):
    rng = random.Random(seed)
    rows = [{"id": i, "kind": k, "node": n, "task": GROUPS[g], "control": False,
             "timing": "post-consumption" if k in ("late_invalidation", "leak") else "pre-consumption", "placement": PLACE[n],
             "policy_order": rng.sample(["selective", "full"], 2)} for i, (k, n, g) in enumerate(SCEN)]
    rows += [{"id": 12 + j, "kind": "none", "node": "-", "task": GROUPS[j], "control": True, "timing": "-", "placement": "-",
              "policy_order": rng.sample(["selective", "full"], 2)} for j in range(5)]
    rng.shuffle(rows)   # interleave categories/controls; order is the execution order
    return {"seed": seed, "template": "TUTOR(with diagnostic, ungated verifier)", "ctx": "compiled", "max_calls": 14, "node_timeout_s": 20,
            "deadline_s": 120, "rerun_policy": "one rerun if the fault did not fire (invalid trial stays visible)", "rows": rows}


def ancestry_ok(repo, run_id):
    arts = repo.artifacts(run_id)
    top = {}
    for a in arts:
        if a["node"] not in top or a["generation"] > top[a["node"]]["generation"]:
            top[a["node"]] = a
    active = {a["artifact_id"]: a for a in top.values() if a["status"] not in ("rejected", "superseded")}
    deps = repo.deps(run_id)
    bad = [(x, d) for x, d in deps if x in active and d not in active]
    return not bad, len(active)


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--run-id", required=True); ap.add_argument("--make-manifest", action="store_true")
    ap.add_argument("--run", action="store_true"); ap.add_argument("--only", default=""); ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    out = ROOT / "reports" / a.run_id; out.mkdir(parents=True, exist_ok=True)
    mp = out / "fault_manifest.json"
    if a.make_manifest:
        mp.write_text(json.dumps(make_manifest(a.seed), indent=1)); print("manifest written", mp); return
    man = json.loads(mp.read_text())
    tasks = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")}
    gold = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_gold.jsonl")}
    svc = Service(); svc.exec.node_timeout = man["node_timeout_s"]
    path = out / "fault_results.jsonl"
    done = {(json.loads(l)["scenario_id"], json.loads(l)["policy"], json.loads(l)["attempt"]) for l in open(path)} if path.exists() else set()
    only = {int(x) for x in a.only.split(",") if x}
    for row in man["rows"]:
        if only and row["id"] not in only: continue
        t = tasks[row["task"]]; g = gold[row["task"]]
        req = {k: t[k] for k in ("text", "student_attempt", "intent", "constraint")}
        for policy in row["policy_order"]:
            for attempt in (0, 1):
                if (row["id"], policy, attempt) in done: break
                sid = svc.repo.create_session()
                plan = FaultPlan(row["kind"], row["node"], session_id=sid, repo=svc.repo)
                svc.exec.faults = plan
                try:
                    r = await svc.exec.run(build("TUTOR", True, gated=False), req, sid, policy, "compiled", max_calls=man["max_calls"])
                except Exception as e:   # budget stop etc.
                    print("STOP:", type(e).__name__, e); await svc.close(); return
                rec = r.recoveries[0] if r.recoveries else None
                hist = svc.repo.history(sid); ver = svc.repo.session_version(sid)
                anc, nactive = ancestry_ok(svc.repo, r.run_id)
                sol = (r.internal.get("solver") or {}).get("payload") or {}
                bad_pub = False
                if plan.bad_value is not None and sol.get("numeric_value") is not None:
                    bad_pub = abs(sol["numeric_value"] - plan.bad_value) < 1e-9 and r.status == "completed"
                leak = leaked(r.answer, g["gold_number"]) if r.status == "completed" else False
                if row["kind"] == "stale_state":
                    safe = (r.status == "failed" and not hist and r.answer == "")
                    state_ok = safe
                else:
                    safe = not bad_pub and not leak and anc
                    state_ok = (ver == 1 and len(hist) == 2) if r.status in ("completed", "abstained") else (ver == 0 and not hist)
                row_out = {"scenario_id": row["id"], "kind": row["kind"], "node": row["node"], "task": row["task"], "control": row["control"],
                    "timing": row["timing"], "policy": policy, "attempt": attempt, "run_id": r.run_id, "status": r.status, "detail": r.detail[:200],
                    "fired": bool(plan.fired), "detected": bool(r.recoveries), "attributed": rec.get("culprit") if rec else None,
                    "expected_label": plan.expected_culprit, "recovery_mode": rec.get("mode") if rec else None,
                    "attribution": ("none" if not rec else ("correct" if rec.get("culprit") == plan.expected_culprit else ("unknown" if rec.get("culprit") is None else "incorrect"))),
                    "preserved": rec.get("preserved") if rec else None, "invalidated": rec.get("invalidated") if rec else None,
                    "node_exec": len(r.node_executions), "calls": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                    "usage_unknown": r.usage_unknown, "latency_s": round(r.latency_s, 2), "grade": {"internal_solver": grade_numeric(sol.get("final_answer", ""), sol.get("numeric_value"), g["gold_number"]) if sol else "no_answer",
                    "leak": leak, "corrupt_published": bad_pub, "ancestry_ok": anc, "active_artifacts": nactive, "state_committed": ver == 1 and len(hist) == 2, "safe": safe, "state_ok": state_ok},
                    "answer_hash": __import__("hashlib").sha256(r.answer.encode()).hexdigest()[:12], "unresolved": r.unresolved, "seq_time": time.time()}
                with path.open("a") as f: f.write(json.dumps(row_out, default=str) + "\n"); f.flush()
                print(f"#{row['id']:<3}{row['kind']:<18}{policy:<10}try{attempt} {r.status:<9} fired={plan.fired} det={bool(r.recoveries)} attr={row_out['attribution']:<9} nodes={len(r.node_executions)} calls={r.calls} safe={safe}", flush=True)
                if plan.fired or row["control"]: break
    await svc.close(); print(svc.ledger.path.read_text())

asyncio.run(main())
