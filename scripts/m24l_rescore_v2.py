"""Rescore M24-L live offers with graders v2 (no model calls). Reports v1 primary, v2 rescore over ALL 192 offers, and the ATG-blind-adjusted figure side by side."""
import json, sys, collections
sys.path.insert(0, "src")
from edumas.bench import m24l as M
d = json.load(open("results/m24/m24l/live.json")); H = {h["hid"]: h for s in ("test", "dev") for h in M.cohort(s)}; PR = {p["id"]: p for p in M.PROBES}
per = collections.defaultdict(lambda: collections.defaultdict(list)); crit = collections.Counter(); out = []
for r in d["rows"]:
    g = M.grade_v2(H[r["hid"]], PR[r["probe"]], r["text"]); out.append({"stage": r["stage"], "hid": r["hid"], "arm": r["arm"], "probe": r["probe"], "v1": r["acceptable"], "v2": g["acceptable"], "v2_hard": g["hard"]})
    if r["stage"] == "test":
        per[r["arm"]][r["hid"]].append(int(g["acceptable"]))
        for k, v in g["hard"].items():
            if not v: crit[(r["arm"], k)] += 1
rate = {a: {h: sum(v) / 2 for h, v in x.items()} for a, x in per.items()}
res = {"v2_rate": {a: round(sum(x.values()) / len(x), 4) for a, x in rate.items()}, "E1_minus": {b: [round(v, 3) for v in M.paired_bootstrap(rate["E1"], rate[b])] for b in ("B1", "B2", "B3")},
       "v2_failures_by_criterion": {f"{a}|{k}": v for (a, k), v in sorted(crit.items())}, "v1_rate": d["summary"]["acceptable_rate"]}
json.dump({"summary": res, "rows": out}, open("results/m24/m24l/rescore_v2.json", "w"), indent=1); print(json.dumps(res, indent=1))
