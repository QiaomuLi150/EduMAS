"""Agreement between the developer labels and the reviewer's blind labels on 30 test messages. Uses the scorer's own rules: values marked unsure by either side are not counted as disagreement."""
import json
from fractions import Fraction
from pathlib import Path
D = Path(__file__).resolve().parents[2] / "data/edupersonal/m25e"
mine = json.loads((D / "labels.json").read_text()); atg = json.loads((D / "local/label_check_atg.json").read_text())
def vals(xs): return [round(float(Fraction(str(x))), 6) for x in (xs or [])]
same = lambda a, b: abs(a - b) <= 1e-3 * max(1.0, abs(b))
has = lambda v, xs: any(same(v, x) for x in xs)
tp = only_dev = only_rev = 0; msg_exact = 0; presence = [[0, 0], [0, 0]]; dis = []
flags = {k: [0, 0] for k in ("confusion", "understood", "help", "preference")}
for r in atg:
    a = r.get("your_labels") or r.get("labels") or r; m = mine[r["id"]]
    ra, ru, ma, mu = vals(a.get("attempt")), vals(a.get("unsure")), m["attempt"], m["unsure"]
    t = sum(has(v, ra) for v in ma); d = [v for v in ma if not has(v, ra) and not has(v, ru)]; v_ = [v for v in ra if not has(v, ma) and not has(v, mu)]
    tp += t; only_dev += len(d); only_rev += len(v_); msg_exact += not d and not v_
    presence[bool(ma)][bool(ra)] += 1
    if d or v_: dis.append({"id": r["id"], "developer": {"attempt": ma, "unsure": mu}, "reviewer": {"attempt": ra, "unsure": ru}})
    for k in flags: flags[k][0] += bool(a.get(k)) == m[k]; flags[k][1] += 1
po = (presence[0][0] + presence[1][1]) / len(atg)
p_dev = (presence[1][0] + presence[1][1]) / len(atg); p_rev = (presence[0][1] + presence[1][1]) / len(atg); pe = p_dev * p_rev + (1 - p_dev) * (1 - p_rev)
out = {"messages": len(atg), "values_both": tp, "values_developer_only": only_dev, "values_reviewer_only": only_rev, "value_f1_between_annotators": round(2 * tp / (2 * tp + only_dev + only_rev), 3),
       "messages_with_no_scored_disagreement": msg_exact, "attempt_presence_agreement": round(po, 3), "attempt_presence_cohen_kappa": round((po - pe) / (1 - pe), 3) if pe < 1 else None,
       "intent_flag_agreement": {k: f"{a}/{b}" for k, (a, b) in flags.items()}, "disagreements": dis}
(D / "label_agreement.json").write_text(json.dumps(out, indent=1) + "\n")
if __name__ == "__main__": print(json.dumps(out, indent=1))
