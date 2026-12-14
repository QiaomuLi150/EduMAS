"""Descriptive M9-B tables from the matched rows (no model, no learning). Headroom here is an IN-SAMPLE oracle bound on graded tasks only, reported for sizing the next step; Codex estimates headroom independently."""
import json, collections, statistics as st
from pathlib import Path
B = Path(__file__).resolve().parents[1] / "reports/EDUMAS3_M9B"; rows = [json.loads(l) for l in open(B / "rows.jsonl")]; run = [r for r in rows if r["eligible"]]; P = ["skill_first", "single_specialist", "independent_verification", "collaborative", "escalation"]
pct = lambda v, p: sorted(v)[min(len(v) - 1, int(round(p * (len(v) - 1))))] if v else None
tasks = sorted({r["task_id"] for r in rows}, key=lambda x: (x[0], int(x[1:]))); fam = {r["task_id"]: r["family"] for r in rows}
by = collections.defaultdict(dict)
for r in run: by[r["task_id"]][r["policy"]] = r
out = {"tasks": len(tasks), "runs": len(run), "ineligible_records": [(r["task_id"], r["policy"], r["ineligible_reason"]) for r in rows if not r["eligible"]][:40], "per_policy": {}, "per_family": {}, "graded_tasks": 0, "headroom": {}}
for p in P:
    R = [r for r in run if r["policy"] == p]
    if not R: continue
    g = [r for r in R if r["objective_quality"] is not None]
    out["per_policy"][p] = {"runs": len(R), "graded": len(g), "objective_quality_mean": round(sum(r["objective_quality"] for r in g) / len(g), 3) if g else None, "attempts_mean": round(sum(r["attempts"] for r in R) / len(R), 2), "tokens_mean": round(sum(r["prompt_tokens"] + r["completion_tokens"] for r in R) / len(R)),
                            "wall_p50_s": round(pct([r["wall_s"] for r in R], .5), 2), "wall_p95_s": round(pct([r["wall_s"] for r in R], .95), 2), "completed": sum(r["status"] == "completed" for r in R), "abstained_or_clarified": sum(r["status"] in ("abstained", "clarification_required") for r in R), "failed": sum(r["status"] == "failed" for r in R)}
for f in sorted(set(fam.values())):
    out["per_family"][f] = {}
    for p in P:
        R = [r for r in run if r["policy"] == p and r["family"] == f]
        if R: g = [r for r in R if r["objective_quality"] is not None]; out["per_family"][f][p] = {"n": len(R), "quality": f"{sum(r['objective_quality'] for r in g)}/{len(g)}" if g else "ungraded", "attempts_mean": round(sum(r["attempts"] for r in R) / len(R), 2), "tokens_mean": round(sum(r["prompt_tokens"] + r["completion_tokens"] for r in R) / len(R))}
# complete matched groups: tasks where every eligible policy has a run
complete = [t for t in tasks if all((r["status"] != "not_run") or (not r["eligible"]) for r in rows if r["task_id"] == t) and by[t]]
graded = [t for t in complete if all(r["objective_quality"] is not None for r in by[t].values())]; out["complete_groups"] = len(complete); out["graded_tasks"] = len(graded)
dis = [t for t in graded if len({r["objective_quality"] for r in by[t].values()}) > 1]; best_fixed = {p: sum(by[t][p]["objective_quality"] for t in graded if p in by[t]) / max(1, len([t for t in graded if p in by[t]])) for p in P}
oracle = sum(max(r["objective_quality"] for r in by[t].values()) for t in graded) / max(1, len(graded)); base = sum(by[t]["skill_first"]["objective_quality"] for t in graded) / max(1, len(graded))
cheap_ok = [t for t in graded if min((r for r in by[t].values() if r["objective_quality"] == max(x["objective_quality"] for x in by[t].values())), key=lambda r: r["attempts"])["attempts"] < by[t]["skill_first"]["attempts"] and by[t]["skill_first"]["objective_quality"] == max(x["objective_quality"] for x in by[t].values())]
out["headroom"] = {"graded_complete_tasks": len(graded), "tasks_where_policies_disagree_on_quality": dis, "quality_skill_first": round(base, 3), "quality_oracle_best_policy_per_task_in_sample": round(oracle, 3), "mean_quality_by_fixed_policy": {p: round(v, 3) for p, v in best_fixed.items()},
                   "tasks_where_skill_first_is_best_quality_but_another_policy_is_cheaper": cheap_ok, "note": "in-sample oracle on a pilot; not evidence that a learned router would capture it"}
(B / "descriptive_analysis.json").write_text(json.dumps(out, indent=1)); print(json.dumps({k: out[k] for k in ("tasks", "runs", "complete_groups", "graded_tasks")}), json.dumps(out["per_policy"])[:900], json.dumps(out["headroom"])[:900])
