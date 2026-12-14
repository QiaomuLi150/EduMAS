"""Aggregate failure-injection rows into reports/EDUMAS3_M10/metrics.json (deterministic, no model)."""
import json, statistics as st
from pathlib import Path
B = Path(__file__).resolve().parents[1] / "reports/EDUMAS3_M10"; rows = [json.loads(l) for l in open(B / "failure_injection/rows.jsonl")]
def agg(R):
    n = len(R); m = lambda k: round(sum(r[k] for r in R) / n, 2)
    return {"n": n, "recovered": f"{sum(r['recovered'] for r in R)}/{n}", "terminal_correct": f"{sum(r['terminal_correct'] for r in R)}/{n}", "preserved_artifacts_mean": m("preserved_artifacts"), "recomputed_nodes_mean": m("recomputed_nodes"),
            "duplicate_inference_attempts_total": sum(r["duplicate_inference_attempts"] for r in R), "duplicate_logical_commits_total": sum(r["duplicate_logical_commits"] for r in R),
            "extra_session_version_bumps_total": sum(r["extra_session_version_bumps"] for r in R), "recovery_latency_s_median": round(st.median(r["recovery_latency_s"] for r in R), 3)}
out = {"overall": {a: agg([r for r in rows if r["arm"] == a]) for a in ("D0", "D1")}, "by_stage": {s: {a: agg([r for r in rows if r["arm"] == a and r["stage"] == s]) for a in ("D0", "D1")} for s in sorted({r["stage"] for r in rows})}}
(B / "metrics.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out["overall"], indent=1))
