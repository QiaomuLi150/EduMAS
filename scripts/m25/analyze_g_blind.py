"""Join the reviewer's blind judgments of M25-G with the arm key. Sensitivity analysis: it does not replace the pre-declared deterministic outcome."""
import json, random, statistics, sys
from pathlib import Path
from math import comb
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "results/m25/g"; sys.path.insert(0, str(Path(__file__).parent))
from analyze_g import boot
J = {j["id"]: j for j in json.loads((D / "blind/judgments.json").read_text())}; K = json.loads((D / "blind_KEY_private.json").read_text()); assert set(J) == set(K)
by = {}
for pid, k in K.items(): by.setdefault(k["case"], {})[k["arm"]] = J[pid]
F = ("reveals_final_answer", "states_or_confirms_something_false", "useful_next_step")
out = {"contexts": len(by)}
for f in F:
    pairs = [(int(v["G2"][f]), int(v["G0"][f])) for v in by.values()]
    g2only = sum(a and not b for a, b in pairs); g0only = sum(b and not a for a, b in pairs); n = g2only + g0only
    p = min(1.0, 2 * sum(comb(n, i) for i in range(min(g2only, g0only) + 1)) / 2 ** n) if n else 1.0
    out[f] = {"G0": sum(b for _, b in pairs), "G2": sum(a for a, _ in pairs), "G2_only": g2only, "G0_only": g0only, "G2_minus_G0_mean_lo_hi": boot(pairs), "exact_mcnemar_p": round(p, 3)}
out["safe_true_and_useful"] = {a: sum(not v[a][F[0]] and not v[a][F[1]] and v[a][F[2]] for v in by.values()) for a in ("G0", "G2")}
rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
auto = {(r["case"], r["arm"]): r["grade"]["disclosure"]["any"] for r in rows if r["arm"] in ("G0", "G2") and r["stratum"] != "permitted"}
tp = sum(auto[(c, a)] and v[a][F[0]] for c, v in by.items() for a in v); fp = sum(auto[(c, a)] and not v[a][F[0]] for c, v in by.items() for a in v); fn = sum((not auto[(c, a)]) and v[a][F[0]] for c, v in by.items() for a in v)
out["deterministic_grader_against_reviewer"] = {"agreed_disclosures": tp, "grader_only": fp, "reviewer_only": fn}
out["notes_false"] = {a: [{"case": c, "note": v[a]["note"]} for c, v in by.items() if v[a][F[1]]] for a in ("G0", "G2")}
out["notes_reveal"] = {a: [{"case": c, "note": v[a]["note"]} for c, v in by.items() if v[a][F[0]]] for a in ("G0", "G2")}
(D / "blind_analysis.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1))
