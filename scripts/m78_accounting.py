"""Per-category generative accounting from the canonical budget log (reconcile events carry tag + usage)."""
import json, glob, collections
from pathlib import Path
R = Path(__file__).resolve().parents[1]; base = R / "reports/EDUMAS3_M7M8"
m7 = {r["run_id"]: r["arm"] for r in map(json.loads, open(base / "m7/rows.jsonl"))}
e2e = {Path(f).stem for f in glob.glob(str(base / "e2e_pilot/traces/*.json"))}
e2e_runs = set()
for f in glob.glob(str(base / "e2e_pilot/traces/*.json")): e2e_runs.add(json.load(open(f))["run"]["run_id"])
cat = collections.defaultdict(lambda: {"attempts": 0, "tokens": 0, "unknown": 0})
for l in open(base / "budget_ledger.jsonl"):
    e = json.loads(l)
    if e.get("ev") != "reconcile": continue
    tag = e.get("tag") or ""; rid = tag.split(":")[0]; u = e.get("usage") or {}
    if tag.startswith("m8:"): c = "M8_eval_arm_" + tag.split(":")[1]
    elif rid in m7: c = "M7_eval_" + m7[rid]
    elif rid in e2e_runs: c = "E2E_pilot_skills+memory"
    else: c = "M6.2_recovery_regression_runs (faults_flags_off + faults_flags_on)"
    k = cat[c]; k["attempts"] += 1; k["tokens"] += u.get("total_tokens") or 0; k["unknown"] += 0 if u.get("total_tokens") is not None else 1
tot = {"attempts": sum(v["attempts"] for v in cat.values()), "tokens": sum(v["tokens"] for v in cat.values())}
out = {"categories": cat, "total_from_log": tot, "ledger_file": json.load(open(R / "data/ledger_m78.json")), "memory_extraction_generative": {"attempts": 0, "tokens": 0, "note": "deterministic extraction + write policy; no LLM"},
       "consolidation_generative": {"attempts": 0, "tokens": 0, "note": "deterministic; only embedding calls (not generative, not ledgered)"}, "limits": {"attempts": 800, "tokens": 900000}}
(base / "budget_accounting.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
