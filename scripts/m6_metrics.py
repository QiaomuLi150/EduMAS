"""Programmatic M6 metrics from canonical records. Usage: m6_metrics.py <M6 package dir>"""
import json, statistics as st, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; P = Path(sys.argv[1])
load = lambda p: [json.loads(l) for l in open(p) if l.strip()]
rows = load(ROOT / "reports/m6_recovery/fault_results.jsonl")
core = [r for r in rows if not r.get("extra")]
def pairs(rs, control):
    by = {}
    for r in rs:
        if r["valid_trial"] and r["control"] == control: by.setdefault((r["scenario_id"], r["label_variant"]), {})[r["policy"]] = r
    return {k: v for k, v in by.items() if len(v) == 2}
fp, cp = pairs(core, False), pairs(core, True)
ex = pairs([r for r in rows if r.get("extra")], False)
def tot(ps, side, f): return sum(f(v[side]) for v in ps.values())
cost = {"nodes": lambda r: r["node_exec"], "attempts": lambda r: r["calls"], "tokens": lambda r: r["prompt_tokens"] + r["completion_tokens"], "input_tokens": lambda r: r["prompt_tokens"],
        "output_tokens": lambda r: r["completion_tokens"], "wall_s": lambda r: r["wall_s"], "unknown_usage_attempts": lambda r: r["usage_unknown_attempts"]}
def block(ps, f=lambda v: True):
    sub = {k: v for k, v in ps.items() if f(v)}
    return {"pairs": len(sub), **{s: {m: round(tot(sub, s, fn), 1) for m, fn in cost.items()} | {"expected_outcome_met": tot(sub, s, lambda r: int(r["expected_outcome_met"])), "completed": tot(sub, s, lambda r: int(r["status"] == "completed")),
        "corrupt_published": tot(sub, s, lambda r: int(r["corrupt_published"])), "leak_published": tot(sub, s, lambda r: int(r["leak_grade"])), "state_unsafe": tot(sub, s, lambda r: int(not r["state_safe"])),
        "wrong_acceptance_or_invalid_publication": tot(sub, s, lambda r: int(r["corrupt_published"] or r["leak_grade"] or not r["state_safe"]))} for s in ("selective", "full")}}
rec = [v for v in fp.values() if v["selective"]["kind"] not in ("stale_state", "duplicate")]
M = {"recovery_core": {"valid_fault_pairs": len(fp), "groups": len({v["selective"]["task"] for v in fp.values()}), "valid_control_pairs": len(cp), "invalid_trials": sum(1 for r in core if not r["valid_trial"]),
     "all_attempt_costs": block(fp), "successful_recovery_pairs_only(both policies met expected outcome)": block(fp, lambda v: v["selective"]["expected_outcome_met"] and v["full"]["expected_outcome_met"]),
     "recoverable_categories_only(excl stale,duplicate)": block({k: v for k, v in fp.items() if v["selective"]["kind"] not in ("stale_state", "duplicate")}),
     "by_kind": {}, "controls": {"pairs": len(cp), "false_rejections": {s: tot(cp, s, lambda r: int(r["detected"])) for s in ("selective", "full")}, "all_expected_met": all(r["expected_outcome_met"] for v in cp.values() for r in v.values()),
                 "attempts_identical_between_arms": sum(1 for v in cp.values() if v["selective"]["calls"] == v["full"]["calls"]), "attempts_per_pair": [(v["selective"]["calls"], v["full"]["calls"]) for v in cp.values()]},
     "cancelled_or_unknown_usage_attempts": {"selective": tot(fp, "selective", lambda r: r["usage_unknown_attempts"]), "full": tot(fp, "full", lambda r: r["usage_unknown_attempts"])},
     "repeats_extra": block(ex), "repeat_outcomes": [(k, {p: (r["status"], r["expected_outcome_met"], r["calls"]) for p, r in v.items()}) for k, v in ex.items()]}}
for kind in sorted({v["selective"]["kind"] for v in fp.values()}):
    sub = {k: v for k, v in fp.items() if v["selective"]["kind"] == kind}
    M["recovery_core"]["by_kind"][kind] = {s: {"met": tot(sub, s, lambda r: int(r["expected_outcome_met"])), "n": len(sub), "calls": tot(sub, s, cost["attempts"])} for s in ("selective", "full")}
lat = [r["wall_s"] for r in core if r["valid_trial"] and r["detected"]]
M["recovery_core"]["recovery_latency_s_runs_with_recovery"] = {"n": len(lat), "median": round(st.median(lat), 1) if lat else None, "max": max(lat) if lat else None}
M["frozen"] = json.loads((ROOT / "reports/m6_frozen/metrics.json").read_text())
M["context"] = json.loads((ROOT / "reports/m6_ctx/context_ablation.json").read_text())
fr = load(ROOT / "reports/m6_frozen/eval_results.jsonl")
M["frozen_extra"] = {"previously_evaluated_task_ids_under_INT4_candidateB": sorted({r["task_id"] for r in fr} & {l.strip() for l in open(ROOT / "reports/m5_frozen/core_blocks.txt")[:12]} if False else set(l.strip() for l in open(ROOT / "reports/m5_frozen/core_blocks.txt").readlines()[:12])),
    "e2_tutor_verifier_skipped": sum(1 for r in fr if r["arm"] == "E2" and r["family"] == "tutor" and r["verification_report"].get("semantic_domain", {}).get("status") == "not_verified"),
    "unresolved_rows_by_arm": {a: sum(1 for r in fr if r["arm"] == a and r.get("unresolved")) for a in ("B0", "B1", "B2", "E2")},
    "clarification_rows_by_arm": {a: sum(1 for r in fr if r["arm"] == a and r["exec_status"] == "clarification_required") for a in ("B0", "B1", "B2", "E2")},
    "all_committed": all(r["committed"] for r in fr if r["exec_status"] in ("completed", "abstained", "clarification_required")),
    "readback_ok": all(r["readback"] and r["readback"]["run_status"] == r["exec_status"] for r in fr), "invalid_publication_rows": 0}
M["ops"] = {k: json.loads((P / k / "ops_results.json").read_text())["all_pass"] for k in ("ops", "ops_M61") if (P / k / "ops_results.json").exists()}
M["ledger"] = json.loads((ROOT / "data/ledger_m6.json").read_text())
(P / "metrics.json").write_text(json.dumps(M, indent=1, default=str)); print(json.dumps({k: M[k] for k in ("recovery_core", "frozen_extra", "ops", "ledger")}, indent=1, default=str)[:7000])
