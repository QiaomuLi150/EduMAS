#!/usr/bin/env python
"""M16-B attribution: M4.1 with ONE component removed at a time (EDUMAS_M41_ABLATE=facts | directives), same DEV + frozen control scenarios, lexical surrogate embeddings.
  m41_ablation.py --out DIR"""
import argparse, asyncio, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EDUMAS_M41"] = "1"
from m41_offline_eval import world, LexEmb, Tok, dev_family_scenarios
from edumas import memlab41 as L41
from edumas.memlab_control import CONTROL

def run(variant):
    if variant == "full": os.environ.pop("EDUMAS_M41_ABLATE", None)
    else: os.environ["EDUMAS_M41_ABLATE"] = variant
    out = {}
    for name, scs in (("dev", L41.DEV), ("fam", dev_family_scenarios()), ("control", CONTROL)):
        repo, st, raw, m3i, ep, ep41, _ = world("sqlite", LexEmb)
        s = asyncio.run(L41.run41(st, raw, Tok(), ("m41",), mem_index=m3i, episodic41=ep41, scenarios=scs, prefix="ab" + name))["summary"]["m41"]
        out[name] = {k: s[k] for k in ("recall", "precision", "current_state_accuracy", "historical_accuracy", "violations", "violation_list", "stale_presented_unmarked", "negative_transfer_lines", "duplicate_lines", "over_budget")}
    return out

ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); a = ap.parse_args()
res = {v: run(v) for v in ("full", "facts", "directives")}
Path(a.out).mkdir(parents=True, exist_ok=True); (Path(a.out) / "ablation.json").write_text(json.dumps(res, indent=1, sort_keys=True))
for v, r in res.items():
    for n, s in r.items(): print(f"{v:10s} {n:8s} recall={s['recall']} viol={s['violations']} staleU={s['stale_presented_unmarked']} cur={s['current_state_accuracy']} hist={s['historical_accuracy']} {s['violation_list']}")
