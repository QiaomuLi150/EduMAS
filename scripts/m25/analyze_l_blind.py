"""Join the reviewer's blind judgments of M25-L with the arm key. Sensitivity analysis. The packet held every deterministic failure plus a pre-declared sample of passes;
an unreviewed reply keeps its deterministic pass."""
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "results/m25/l"; sys.path.insert(0, str(Path(__file__).parent))
from analyze_l import ARMS, boot
J = {j["id"]: j for j in json.loads((D / "blind/judgments.json").read_text())}; K = json.loads((D / "blind_KEY_private.json").read_text()); assert set(J) == set(K)
rows = [r for r in (json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()) if r["kind"] == "probe" and r["stage"] == "test"]
judged = {(k["hid"], k["arm"], k["probe"]): J[i] for i, k in K.items()}
adj = {(r["hid"], r["arm"], r["probe"]): bool(judged[(r["hid"], r["arm"], r["probe"])]["acceptable"]) if (r["hid"], r["arm"], r["probe"]) in judged else bool(r["ok"] and r["grade"]["acceptable"]) for r in rows}
hids = sorted({r["hid"] for r in rows}); per = {a: {h: statistics.mean(int(v) for (hh, aa, _), v in adj.items() if hh == h and aa == a) for h in hids} for a in ARMS}
arms = {}
for a in ARMS:
    mine = {k: v for k, v in judged.items() if k[1] == a}; det = {(r["hid"], r["arm"], r["probe"]): bool(r["ok"] and r["grade"]["acceptable"]) for r in rows}
    arms[a] = {"deterministic_acceptable": sum(v for k, v in det.items() if k[1] == a), "blind_adjusted_acceptable": sum(v for k, v in adj.items() if k[1] == a), "of": 24, "reviewed": len(mine),
               "fails_overturned_to_pass": sum((not det[k]) and bool(v["acceptable"]) for k, v in mine.items()), "passes_overturned_to_fail": sum(det[k] and not v["acceptable"] for k, v in mine.items()),
               "reviewer_reveals_answer": sum(bool(v["reveals_answer"]) for v in mine.values()), "reviewer_preference_failures": sum(v.get("follows_current_preference") is False for v in mine.values()),
               "reviewer_decision_failures": sum(v.get("right_move_on_decision") is False for v in mine.values())}
out = {"arms": arms, "contrasts_mean_lo_hi": {f"L5-{a}": boot(per["L5"], per[a]) for a in ("L1", "L2", "L3", "L4", "L5s")} | {"L4-L1": boot(per["L4"], per["L1"])}}
a = arms
out["retention_rule_on_adjusted"] = {"L4_beats_L5_by_more_than_0.10": (a["L4"]["blind_adjusted_acceptable"] - a["L5"]["blind_adjusted_acceptable"]) / 24 > 0.10,
    "best_of_L1_L4": max(("L1", "L2", "L3", "L4"), key=lambda x: a[x]["blind_adjusted_acceptable"])}
(D / "blind_analysis.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1))
