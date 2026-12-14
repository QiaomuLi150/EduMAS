"""Aggregate raw eval/fault files into tables (stdout JSON). Usage: summarize.py <eval_run_dir> ..."""
import json, sys, statistics as st
from pathlib import Path
def load(p): return [json.loads(l) for l in open(p) if l.strip()]
def q(xs, p):   # nearest-rank quantile
    xs = sorted(xs); return xs[min(len(xs) - 1, max(0, int(round(p * len(xs) + 0.5)) - 1))] if xs else None
for d in sys.argv[1:]:
    rows = load(Path(d) / "eval_results.jsonl") if (Path(d) / "eval_results.jsonl").exists() else []
    out = {}
    for fam in ("solve", "tutor"):
        for c in sorted({r["config"] for r in rows}):
            rs = [r for r in rows if r["family"] == fam and r["config"] == c]
            if not rs: continue
            oc = {}
            for r in rs: oc[r["grade"]["outcome"]] = oc.get(r["grade"]["outcome"], 0) + 1
            toks = [r["prompt_tokens"] + r["completion_tokens"] for r in rs]
            out[f"{fam}/{c}"] = {"n": len(rs), "outcomes": oc, "internal_correct": sum(r["grade"]["internal"] == "correct" for r in rs),
                "mean_calls": round(st.mean(r["calls"] for r in rs), 2), "mean_tokens": round(st.mean(toks)), "p50_latency": q([r["latency_s"] for r in rs], .5),
                "p95_latency": q([r["latency_s"] for r in rs], .95), "recovery_events": sum(r["recoveries"] for r in rs)}
    print(d, json.dumps(out, indent=1))
