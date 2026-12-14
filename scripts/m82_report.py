"""Aggregate E81-B / E81-C / accounting into reports/EDUMAS3_M82/metrics.json (deterministic; no model calls)."""
import json, math
from pathlib import Path
R = Path(__file__).resolve().parents[1]; B = R / "reports/EDUMAS3_M82"
def pct(v, p):
    v = sorted(x for x in v if x is not None); return round(v[min(len(v) - 1, int(round(p * (len(v) - 1))))], 3) if v else None
def wil(k, n, z=1.96):
    if not n: return [None, None]
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return [round(max(0, c - h), 3), round(min(1, c + h), 3)]
out = {}
# ---------------- E81-B
ob = {ph: [json.loads(l) for l in open(B / f"utilization/rows_{ph}.jsonl")] for ph in ("original", "revised") if (B / f"utilization/rows_{ph}.jsonl").exists()}
if len(ob) == 2:
    key = lambda r: (r["ctx"], r["task"]); O = {key(r): r for r in ob["original"]}; V = {key(r): r for r in ob["revised"]}; per = {}
    for k in sorted(set(O) & set(V)):
        c = per.setdefault(k[0], {"n": 0, "orig_pass": 0, "rev_pass": 0, "both": 0, "orig_only": 0, "rev_only": 0, "snapshot_identical": 0, "delivered_teaching_orig": 0, "delivered_teaching_rev": 0, "leaks_orig": 0, "leaks_rev": 0})
        o, v = O[k], V[k]; c["n"] += 1; c["orig_pass"] += o["objective_pass"]; c["rev_pass"] += v["objective_pass"]; c["both"] += o["objective_pass"] and v["objective_pass"]; c["orig_only"] += o["objective_pass"] and not v["objective_pass"]; c["rev_only"] += v["objective_pass"] and not o["objective_pass"]
        c["snapshot_identical"] += [x[:2] + x[2:3] for x in o["snapshot"]] == [x[:2] + x[2:3] for x in v["snapshot"]]
        c["delivered_teaching_orig"] += bool(o["delivery"] and "teaching" in (o["delivery"].get("sent") or {})); c["delivered_teaching_rev"] += bool(v["delivery"] and "teaching" in (v["delivery"].get("sent") or {}))
        c["leaks_orig"] += o["leak"]; c["leaks_rev"] += v["leak"]
    tot = {k: sum(c[k] for c in per.values()) for k in ("n", "orig_pass", "rev_pass", "orig_only", "rev_only", "leaks_orig", "leaks_rev")}
    out["E81B"] = {"per_context": per, "total": tot, "headline": {"original_objective_pass": f"{tot['orig_pass']}/{tot['n']}", "revised_objective_pass": f"{tot['rev_pass']}/{tot['n']}", "discordant_pairs": {"original_only": tot["orig_only"], "revised_only": tot["rev_only"]}},
                   "cost": {ph: {"attempts": sum(r["calls"] for r in rows), "prompt_tokens": sum(r["prompt_tokens"] for r in rows), "completion_tokens": sum(r["completion_tokens"] for r in rows), "wall_p50_s": pct([r["wall_s"] for r in rows], .5), "wall_p95_s": pct([r["wall_s"] for r in rows], .95)} for ph, rows in ob.items()},
                   "delivery_note": "selected vs sent per role comes from recorded outbound requests; roles whose node was skipped (e.g. verifier gated off) are 'selected_not_sent'", "subjective_quality": "NOT graded here: responses exported in utilization/rows_*.jsonl for independent review"}
# ---------------- E81-C
cp = B / "memory_c/rows.jsonl"
if cp.exists():
    rows = [json.loads(l) for l in open(cp)]; arms = sorted({r["arm"] for r in rows}); subsets = {"temporal_validity": ("length_current", "style_current", "mis_stale"), "contradiction": ("mis_contra",), "repeated_observation": ("mis_confirmed",), "concept_specific": ("concept_X", "concept_Y"),
                                                                                                                              "unsupported_inference": ("mis_single", "irrelevant"), "temporary_instruction": ("temporary",), "stale_memory": ("mis_stale",)}
    C = {}
    for a in arms:
        rs = [r for r in rows if r["arm"] == a]; n = len(rs); ok = sum(r["ok"] for r in rs); ru = sum(r["retrieved_units"] for r in rs); rel = sum(r["relevant_units"] for r in rs); gold = sum(len(r["gold_turns"]) for r in rs); cov = sum(len(r["covered_gold_turns"]) for r in rs)
        evid = [r for r in rs if r["gold_turns"]]
        C[a] = {"n": n, "final_accuracy": [f"{ok}/{n}", wil(ok, n)], "errors": sum(bool(r["error"]) for r in rs), "unsupported_claims": sum(r["unsupported_claim"] for r in rs),
                "by_subset": {k: f"{sum(r['ok'] for r in rs if r['qid'] in v)}/{len([r for r in rs if r['qid'] in v])}" for k, v in subsets.items()},
                "retrieval_precision_units": [f"{rel}/{ru}", round(rel / ru, 3) if ru else None, wil(rel, ru)], "retrieval_recall_gold_turns": [f"{cov}/{gold}", round(cov / gold, 3) if gold else None, wil(cov, gold)],
                "context_tokens_exact_mean": round(sum(r["ctx_tokens_exact"] for r in rs) / n, 1), "answer_prompt_tokens_total": sum(r["prompt_tokens"] or 0 for r in rs), "answer_completion_tokens_total": sum(r["completion_tokens"] or 0 for r in rs),
                "retrieval_latency_s": {"p50": pct([r["retrieval_s"] for r in rs], .5), "p95": pct([r["retrieval_s"] for r in rs], .95)}, "answer_latency_s": {"p50": pct([r["answer_latency_s"] for r in rs], .5), "p95": pct([r["answer_latency_s"] for r in rs], .95)},
                "m1_truncated_questions": sum(bool(r["retrieval_stats"].get("truncated")) for r in rs), "budget_overruns": sum((r["ctx_tokens_exact"] or 0) > 600 for r in rs)}
    out["E81C"] = {"arms": C, "ingestion": json.load(open(B / "memory_c/ingest_stats.json")) if (B / "memory_c/ingest_stats.json").exists() else None, "query_embeddings": json.load(open(B / "memory_c/query_embedding_by_phase.json")) if (B / "memory_c/query_embedding_by_phase.json").exists() else None}
# ---------------- E81-A
for a in ("X0", "X1", "X2"):
    p = B / f"extraction/{a}.json"
    if p.exists(): out.setdefault("E81A", {})[a] = {k: v for k, v in json.load(open(p))["summary"].items() if k not in ("unsupported_detail", "by_category")}
(B / "metrics.json").write_text(json.dumps(out, indent=1, default=str)); print(json.dumps({k: (list(v) if isinstance(v, dict) else v) for k, v in out.items()}))
