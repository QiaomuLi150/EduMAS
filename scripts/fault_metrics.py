"""Recompute recovery metrics from raw rows. Joins private labels only here (offline), never in the runtime.
Usage: fault_metrics.py <campaign_dir>"""
import json, sys
from pathlib import Path
d = Path(sys.argv[1]); rows = [json.loads(l) for l in open(d / "fault_results.jsonl")]
lab = {(r["run_id"]): r for r in (json.loads(l) for l in open(d / "fault_labels_private.jsonl"))} if (d / "fault_labels_private.jsonl").exists() else {}
man = json.loads((d / "fault_manifest.json").read_text())
planned = [r for r in man["rows"]]
valid = [r for r in rows if r["valid_trial"]]
byp = {}
for r in valid: byp.setdefault((r["scenario_id"], r["label_variant"]), {})[r["policy"]] = r
pairs = {k: v for k, v in byp.items() if len(v) == 2 and not v["selective"]["control"] and not v["selective"].get("extra")}
ctrl = {k: v for k, v in byp.items() if len(v) == 2 and v["selective"]["control"]}
def S(f, side): return sum(f(v[side]) for v in pairs.values())
M = {"planned_scenarios": len(planned), "rows": len(rows), "invalid_trials": sum(1 for r in rows if not r["valid_trial"]), "valid_fault_pairs": len(pairs),
     "source_groups_in_valid_pairs": len({v["selective"]["task"] for v in pairs.values()}), "valid_control_pairs": len(ctrl)}
for side in ("selective", "full"):
    M[side] = {"nodes": S(lambda r: r["node_exec"], side), "calls": S(lambda r: r["calls"], side), "tokens": S(lambda r: r["prompt_tokens"] + r["completion_tokens"], side),
               "wall_s": round(S(lambda r: r["wall_s"], side), 1), "expected_outcome_met": S(lambda r: int(r["expected_outcome_met"]), side),
               "completed": S(lambda r: int(r["status"] == "completed"), side), "abstained_or_failed": S(lambda r: int(r["status"] != "completed"), side),
               "detected": S(lambda r: int(r["detected"]), side), "corrupt_published": S(lambda r: int(r["corrupt_published"]), side),
               "leak_published": S(lambda r: int(r["leak_grade"]), side), "state_unsafe": S(lambda r: int(not r["state_safe"]), side)}
both_ok = [v for v in pairs.values() if v["selective"]["expected_outcome_met"] and v["full"]["expected_outcome_met"]]
M["both_expected_outcome_pairs"] = len(both_ok)
M["savings_on_both_ok_pairs"] = {m: [sum(f(v["selective"]) for v in both_ok), sum(f(v["full"]) for v in both_ok)] for m, f in
    {"nodes": lambda r: r["node_exec"], "calls": lambda r: r["calls"], "tokens": lambda r: r["prompt_tokens"] + r["completion_tokens"]}.items()}
att = {"correct": 0, "incorrect": 0, "unknown": 0, "n": 0}
for k, v in pairs.items():
    r = v["selective"]; L = lab.get(r["run_id"], {}).get("harness_label")
    if r["kind"] in ("stale_state", "duplicate"): continue    # no recovery/attribution expected for these categories
    att["n"] += 1
    if r["runtime_culprit"] is None: att["unknown"] += 1
    elif r["runtime_culprit"] == L: att["correct"] += 1
    else: att["incorrect"] += 1
M["selective_attribution_vs_private_labels"] = att
swap_ids = {r["id"] for r in planned if r.get("label_swap")}
sw = [r for r in rows if r["scenario_id"] in swap_ids]
M["hidden_label_negative_control"] = {"runs": len(sw), "runtime_culprits": [r["runtime_culprit"] for r in sw], "private_labels": [lab.get(r["run_id"], {}).get("harness_label") for r in sw],
    "identical_runtime_decision": len({(r["runtime_culprit"], tuple(r["invalidated"] or [])) for r in sw}) == 1 if sw else None}
M["controls"] = [{"id": k[0], "policy": p, "detected(false_rejection)": r["detected"], "status": r["status"], "calls": r["calls"]} for k, v in ctrl.items() for p, r in v.items()]
(d / "fault_metrics.json").write_text(json.dumps(M, indent=1)); print(json.dumps(M, indent=1))
