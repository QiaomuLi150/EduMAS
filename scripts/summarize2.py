"""Metrics from raw rows against the predeclared plan. Rejects duplicate/unknown/unassigned rows; unstarted rows stay in denominators.
Usage: summarize2.py <campaign_dir>   -> metrics.json"""
import json, random, statistics as st, sys
from pathlib import Path
d = Path(sys.argv[1]); plan = json.loads((d / "campaign_plan.json").read_text())
rows = [json.loads(l) for l in open(d / "eval_results.jsonl")]
planned = {r["row_id"]: r for r in plan["rows"]}; seen, bad = {}, {"duplicate": [], "unknown": [], "wrong_campaign": []}
for r in rows:
    if r.get("campaign_id") != plan["campaign_id"]: bad["wrong_campaign"].append(r.get("row_id")); continue
    if r["row_id"] not in planned: bad["unknown"].append(r["row_id"]); continue
    if r["row_id"] in seen and seen[r["row_id"]].get("attempted") and r.get("attempted"): bad["duplicate"].append(r["row_id"]); continue
    seen[r["row_id"]] = r
missing = [i for i in planned if i not in seen]
def q(xs, p): xs = sorted(xs); return xs[min(len(xs) - 1, max(0, int(round(p * len(xs) + 0.5)) - 1))] if xs else None
M = {"campaign_id": plan["campaign_id"], "candidate": plan["candidate_id"], "planned_rows": len(planned), "attempted_rows": sum(1 for r in seen.values() if r.get("attempted")),
     "not_started_rows": sum(1 for r in seen.values() if not r.get("attempted")) + len(missing), "rejected_rows": {k: len(v) for k, v in bad.items()}, "arms": {}, "pairing": {}}
tasks_full = [t for t in plan["tasks"] if all(planned[f"{t}|{a}|r{rep}"]["row_id"] in seen and seen[f"{t}|{a}|r{rep}"].get("attempted") for a in plan["arms"] for rep in range(plan["repeats"]))]
M["fully_paired_tasks"] = len(tasks_full); M["fully_paired_task_ids"] = tasks_full
for fam in ("solve", "tutor"):
    for arm in plan["arms"]:
        rs = [r for r in planned.values() if r["family"] == fam and r["arm"] == arm]
        if not rs: continue
        att = [seen[r["row_id"]] for r in rs if r["row_id"] in seen and seen[r["row_id"]].get("attempted")]
        oc = {}
        for r in att: oc[r["grade"]["outcome"]] = oc.get(r["grade"]["outcome"], 0) + 1
        tok = [r["prompt_tokens"] + r["completion_tokens"] for r in att]
        M["arms"][f"{fam}/{arm}"] = {"planned": len(rs), "attempted": len(att), "outcomes": oc, "not_started": len(rs) - len(att),
            "success": (oc.get("correct", 0) if fam == "solve" else oc.get("compliant", 0) + oc.get("compliant_unresolved", 0)),
            "reference_correct": sum(1 for r in att if r["grade"].get("reference_correct") or r["grade"].get("internal_flag") == "correct"),
            "mean_calls": round(st.mean(r["attempts_calls"] for r in att), 2) if att else None, "sum_calls": sum(r["attempts_calls"] for r in att),
            "sum_tokens": sum(tok), "usage_unknown_attempts": sum(r["usage_unknown_attempts"] for r in att),
            "wall_p50": q([r["wall_s"] for r in att], .5), "wall_p95": q([r["wall_s"] for r in att], .95), "n_latency": len(att), "quantile": "nearest-rank"}
# paired deltas on fully paired tasks, E2 vs each other arm
def metric(r, fam): return 1 if (r["grade"]["outcome"] == "correct" if fam == "solve" else r["grade"]["outcome"].startswith("compliant")) else 0
for fam in ("solve", "tutor"):
    ts = [t for t in tasks_full if planned[f"{t}|{plan['arms'][0]}|r0"]["family"] == fam]
    for b in plan["arms"]:
        if b == "E2" or "E2" not in plan["arms"]: continue
        w = l = tie = 0; cs = tb = 0; ce = te = 0
        for t in ts:
            x, y = seen[f"{t}|E2|r0"], seen[f"{t}|{b}|r0"]
            mx, my = metric(x, fam), metric(y, fam); w += mx > my; l += mx < my; tie += mx == my
            ce += x["attempts_calls"]; cs += y["attempts_calls"]; te += x["prompt_tokens"] + x["completion_tokens"]; tb += y["prompt_tokens"] + y["completion_tokens"]
        M["pairing"][f"{fam}/E2_vs_{b}"] = {"n_pairs": len(ts), "E2_wins": w, "E2_losses": l, "ties": tie, "sum_calls_E2": ce, "sum_calls_base": cs,
            "rel_call_reduction": round((cs - ce) / cs, 3) if cs else None, "sum_tokens_E2": te, "sum_tokens_base": tb, "rel_token_reduction": round((tb - te) / tb, 3) if tb else None}
# exploratory paired cluster bootstrap on quality differences (fixed seed)
rng = random.Random(20261127)
for key, v in list(M["pairing"].items()):
    fam, b = key.split("/E2_vs_"); ts = [t for t in tasks_full if planned[f"{t}|{plan['arms'][0]}|r0"]["family"] == fam]
    if len(ts) >= 6:
        diffs = [metric(seen[f"{t}|E2|r0"], fam) - metric(seen[f"{t}|{b}|r0"], fam) for t in ts]; bs = []
        for _ in range(5000): bs.append(st.mean(rng.choice(diffs) for _ in diffs))
        bs.sort(); v["quality_diff_mean"] = round(st.mean(diffs), 3); v["quality_diff_ci95_exploratory"] = [round(bs[125], 3), round(bs[4874], 3)]
(d / "metrics.json").write_text(json.dumps(M, indent=1)); print(json.dumps(M, indent=1)[:3500])
