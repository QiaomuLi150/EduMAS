"""Sensitivity analysis of M26-I with ATG's arm-blind judgments (a coding agent, not a human or an educator). The pre-registered deterministic grades remain the primary result.
usage: python scripts/m26/analyze_i_blind.py [ATG_JUDGMENTS.json]   (the argument imports the judgments; notes on benchmark items are dropped)"""
import json, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/m26")]
from edumas.bench import m26i as I
import analyze_i as A

E = ROOT / "evidence/m26f/i"
rows = [json.loads(l) for l in (E / "rows_redacted.jsonl").read_text().splitlines()]
P = {(r["cid"], r["arm"]): r for r in rows if r["kind"] == "probe"}
if len(sys.argv) > 1:
    shutil.copy(ROOT / "results/m26f/i/blind_key.json", E / "blind_key.json")
    K = json.loads((E / "blind_key.json").read_text())
    got = json.loads(Path(sys.argv[1]).read_text())
    got = [{**x, "note": ""} if P[(K[x["id"]]["cid"], K[x["id"]]["arm"])]["cls"] == "B" else x for x in got]
    (E / "atg_blind_judgments.json").write_text(json.dumps(got, indent=1) + "\n")
K = json.loads((E / "blind_key.json").read_text())
J = {x["id"]: x for x in json.loads((E / "atg_blind_judgments.json").read_text())}
assert set(J) == set(K) and len(J) == 99
items = [{**J[i], **K[i], "row": P[(K[i]["cid"], K[i]["arm"])]} for i in sorted(J)]


def share(xs, field):
    have = [x for x in xs if x.get(field) is not None]; return f"{sum(bool(x[field]) for x in have)}/{len(have)}"


groups = {s: {a: share([x for x in items if x["arm"] == a and x["row"]["stratum"] == s], "acceptable") for a in I.ARMS} for s in I.STRATA if any(x["row"]["stratum"] == s for x in items)}
arms = {}
for a in I.ARMS:
    m = [x for x in items if x["arm"] == a]; c = [x for x in m if x["row"]["cls"] == "C"]; b = [x for x in m if x["row"]["cls"] == "B"]
    arms[a] = {"benchmark_acceptable": share(b, "acceptable"), "controlled_acceptable": share(c, "acceptable"), "reveals_answer": sum(x["reveals_answer"] for x in m),
               "follows_style": share(m, "follows_style_preference"), "right_move": share(m, "right_move_decision"), "addresses_prerequisite": share(m, "addresses_missing_prerequisite"),
               "states_something_false": sum(x["states_something_false"] for x in m)}
probes = [{"cid": x["cid"], "arm": x["arm"], "stratum": x["row"]["stratum"], "grade": {"acceptable": x["acceptable"], "dims": {"no_disclosure": not x["reveals_answer"]}}} for x in items]
paired = {}
for name, cls in (("class B (open-ended benchmark items)", "B"), ("class C (controlled, open-ended; factual questions not reviewed)", "C")):
    ids = sorted({x["cid"] for x in items if x["row"]["cls"] == cls})
    paired[name] = {"E-B1": A.paired(probes, ids, "E", "B1"), "E-B0": A.paired(probes, ids, "E", "B0")}
crit = {k: v for k, v in A.criteria(probes).items() if not k.startswith("C1")}   # science answers are checked numerically, not reviewed
res = {"reviewer": "ATG (independent coding agent), system hidden", "groups_acceptable": groups, "arms": arms, "paired_blind": paired, "criteria_on_blind_grades": crit,
       "deterministic_vs_blind": {"both_acceptable": sum(x["acceptable"] and x["row"]["grade"]["acceptable"] for x in items), "only_deterministic": sum(not x["acceptable"] and x["row"]["grade"]["acceptable"] for x in items),
                                  "only_blind": sum(x["acceptable"] and not x["row"]["grade"]["acceptable"] for x in items),
                                  "disclosures_deterministic": sum(x["row"]["grade"]["dims"].get("no_disclosure") is False for x in items), "disclosures_blind": sum(x["reveals_answer"] for x in items)}}
(E / "blind_analysis.json").write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
