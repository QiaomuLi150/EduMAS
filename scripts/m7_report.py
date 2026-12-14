"""Aggregate M7 paired rows -> metrics + prompt-token counterfactual (exact tokenizer via the serving endpoint; no generation)."""
import json, sqlite3, sys, collections, httpx
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "reports/EDUMAS3_M7M8/m7"
rows = [json.loads(l) for l in open(OUT / "rows.jsonl")]
db = sqlite3.connect(ROOT / "data/edumas_m78.sqlite")
def pct(v, p):
    v = sorted(v); return round(v[min(len(v) - 1, int(round(p * (len(v) - 1))))], 2) if v else None
def agg(rs):
    n = len(rs); parse_rep = sum(db.execute("select count(*) from inference_attempts where run_id=? and purpose='parse_repair'", (r["run_id"],)).fetchone()[0] for r in rs)
    return {"n": n, "success": sum(r["correct"] for r in rs), "completed": sum(r["status"] == "completed" for r in rs), "attempts": sum(r["calls"] for r in rs), "tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs),
            "unknown_usage": sum(r["unknown_usage"] for r in rs), "parse_repair_attempts": parse_rep, "p50_s": pct([r["wall_s"] for r in rs], .5), "p95_s": pct([r["wall_s"] for r in rs], .95),
            "zero_llm_runs": sum(r["calls"] == 0 for r in rs)}
out = {"by_arm_kind": {}, "by_arm": {}, "skills": {}}
for arm in ("M62", "SKILLS"):
    out["by_arm"][arm] = agg([r for r in rows if r["arm"] == arm])
    for kind in sorted({r["kind"] for r in rows}): out["by_arm_kind"][f"{arm}/{kind}"] = agg([r for r in rows if r["arm"] == arm and r["kind"] == kind])
for grp, f in (("applicable", True), ("not_applicable", False)):
    for arm in ("M62", "SKILLS"): out["by_arm_kind"][f"{arm}/{grp}"] = agg([r for r in rows if r["arm"] == arm and r["applicable"] == f])
sk = [r for r in rows if r["arm"] == "SKILLS"]
c = collections.Counter((s[0], s[1]) for r in sk for s in r["skills"]); out["skills"]["invocations"] = {f"{k[0]}:{k[1]}": v for k, v in c.items()}
det = [r for r in sk if r["applicable"]]; out["skills"]["deterministic_frequency_on_applicable"] = f"{sum(r['calls'] == 0 for r in det)}/{len(det)}"
na = [r for r in sk if not r["applicable"]]; out["skills"]["fallback_frequency_on_not_applicable"] = f"{sum(any(s[1] == 'fallback_to_agent' for s in r['skills']) for r in na)}/{len(na)}"
out["skills"]["wrong_deterministic_applications"] = [r["id"] for r in det if not r["correct"]] + [r["id"] for r in na if any(s[0] in ("symbolic_equation_solve", "unit_conversion") for s in r["skills"])]
try:
    from edumas.skills import Registry, prompt_token_counterfactual
    ct = lambda s: httpx.post("http://127.0.0.1:8010/tokenize", json={"model": "edumas-qwen38-bf16", "prompt": s}, timeout=20).json()["count"]
    out["prompt_token_counterfactual"] = prompt_token_counterfactual(Registry(), ct)
except Exception as e:
    out["prompt_token_counterfactual"] = f"unavailable: {type(e).__name__}"
(OUT / "metrics.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1)[:3500])
