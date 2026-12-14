"""Seal the M9-B matched development dataset: codex_policy_opt-schema observations (pre-routing features only) + an extended sidecar (identities, skill/memory usage, verification, grading inputs, failures) + eligibility table."""
import hashlib, json, re, sqlite3, sys, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); B = ROOT / "reports/EDUMAS3_M9B"; D = B / "dataset"; D.mkdir(exist_ok=True)
from edumas.skills import Registry
tasks = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/m9b_tasks.jsonl")}; rows = [json.loads(l) for l in open(B / "rows.jsonl")]; sch = json.load(open(ROOT / "codex_memory_eval/execution_policy.schema.json"))
con = sqlite3.connect(ROOT / "data/edumas_m9b.sqlite"); H = lambda s: hashlib.sha256(s.encode()).hexdigest(); skills = sorted(Registry().specs)
elig = collections.defaultdict(dict)
for r in rows: elig[r["task_id"]][r["policy"]] = {"eligible": r["eligible"], "reason": r.get("ineligible_reason")}
obs, ext = [], []
for r in rows:
    if not r["eligible"]: continue
    t = tasks[r["task_id"]]; req = t["request"]; text = req["text"]; rc = con.execute("SELECT receipt_json FROM run_receipts WHERE run_id=?", (r["run_id"],)).fetchone(); rec = json.loads(rc[0]) if rc else {}
    feasible = [p for p, e in elig[r["task_id"]].items() if e["eligible"]]
    st = r["status"] if r["status"] in ("completed", "abstained", "failed", "timed_out", "clarification_required") else "failed"
    obs.append({"task_id": r["task_id"], "source_group": t["group"], "repeat": 0, "input_sha256": H(json.dumps(req, sort_keys=True)), "config_sha256": r["receipt_sha256"] or H("missing"),
                "features": {"task_family": t["family"], "request_tokens": max(1, len(text) // 4), "has_unit": bool(re.search(r"\b(km|m/s|kg|lb|mph|miles?|inch(?:es)?|feet|liters?|gallons?|hours?|seconds?|grams?|ounces?|kPa|atm)\b", text, re.I)),
                             "available_skills": skills, "session_turn_count": 1 if t.get("memory") else 0, "verification_requested": req.get("intent") == "check"},
                "declared_feasible_policies": feasible, "policy": r["policy"], "deterministic_policy": "skill_first", "status": st, "quality_grader_revision": r["grader_revision"], "objective_quality": r["objective_quality"],
                "attempts": r["attempts"], "input_tokens": r["prompt_tokens"], "output_tokens": r["completion_tokens"], "total_tokens": r["prompt_tokens"] + r["completion_tokens"], "wall_ms": round(r["wall_s"] * 1000, 1)})
    ext.append({"task_id": r["task_id"], "policy": r["policy"], "run_id": r["run_id"], "selected_policy": r["policy"], "selection_mode": "exhaustive_matched_exploration (not a learned or deterministic choice)",
                "identities": {"receipt_sha256": r["receipt_sha256"], "source_git_head": rec.get("source", {}).get("git_head"), "src_tree_sha256": rec.get("source", {}).get("src_tree_sha256"), "source_tag": rec.get("source", {}).get("tag"), "model_served": rec.get("model", {}).get("served_id"),
                                "tokenizer_probe": rec.get("model", {}).get("tokenizer", {}).get("probe_token_ids_sha256"), "routing": rec.get("config", {}).get("skill_routing"), "limits": rec.get("config", {}).get("limits"), "memory_mode": rec.get("config", {}).get("memory_mode")},
                "skills": r["skills"], "skill_route_path": r["skill_route_path"], "nodes": r["nodes"], "memory": {"items_used": r["memory_used"], "delivery": r["memory_delivery"], "validation_ok": r["memory_validation_ok"]},
                "verification": {"verdicts": r["verdicts"], "unresolved": r["unresolved"], "scope": r["verification_scope"], "recoveries": r["recoveries"]}, "abstention_or_failure": None if r["status"] == "completed" else {"status": r["status"], "detail": r["detail"]},
                "latency": {"wall_s": r["wall_s"], "service_s": r["service_s"], "note": "wall time includes queueing behind the 2-request cap; policies of one group ran concurrently in seeded random order"},
                "grading_inputs": {"request": req, "answer": r["answer"], "answer_sha256": H(r["answer"]), "family": t["family"], "developer_gold_number": t["gold"], "developer_gold_is_for_objective_proxy_only": True, "memory_seed": t.get("memory")}})
req_k, allowed = set(sch["required"]), set(sch["properties"]); bad = [o["task_id"] + "/" + o["policy"] for o in obs if not req_k <= set(o) or set(o) - allowed]
(D / "policy_observations.jsonl").write_text("\n".join(json.dumps(o) for o in obs) + "\n"); (D / "extended_observations.jsonl").write_text("\n".join(json.dumps(e, default=str) for e in ext) + "\n")
(D / "eligibility.json").write_text(json.dumps({t: elig[t] for t in elig}, indent=1)); (D / "tasks.jsonl").write_text(open(ROOT / "data/eval/m9b_tasks.jsonl").read())
print(len(obs), "observations,", len(ext), "extended; schema violations:", bad[:3])
# does the existing M7.1 export (144) qualify as matched POLICY observations?
old = [json.loads(l) for l in open(ROOT / "reports/EDUMAS3_M83/m9_policy_observations.jsonl")]; by = collections.defaultdict(list)
for o in old: by[o["task_id"].split("@")[0]].append(o)
q = {"observations": len(old), "tasks": len(by), "distinct_policy_values": sorted({o["policy"] for o in old}), "policies_per_task": sorted({len({o['policy'] for o in v}) for v in by.values()}), "routing_variants_per_task": sorted({len(v) for v in by.values()}),
     "distinct_config_digests_per_task": sorted({len({o['config_sha256'] for o in v}) for v in by.values()}), "declared_feasible_all_five_but_only_one_executed": all(len(o["declared_feasible_policies"]) == 5 for o in old),
     "verdict": "DO NOT QUALIFY as matched execution-policy observations: every row executed the same policy (skill_first); the 3 rows per task differ only in routing configuration (R1/R2/R3), so no cross-policy counterfactual exists. They remain valid as skill_first routing-configuration comparisons only."}
(B / "existing_144_qualification.json").write_text(json.dumps(q, indent=1)); print(json.dumps(q)[:600])
