"""Sensitivity analysis of M26-P with ATG's arm-blind judgments (a coding agent, not a human or an educator). The pre-registered deterministic grades remain the primary result.
usage: python scripts/m26/analyze_p_blind.py"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/m26")]
from edumas.bench import m26p as M
import analyze_p as A

E = ROOT / "evidence/m26f/p"
J = {x["id"]: x for x in json.loads((E / "atg_blind_judgments.json").read_text())}
K = json.loads((E / "blind_key.json").read_text())
rows = [json.loads(l) for l in (E / "rows.jsonl").read_text().splitlines()]
P = {(r["hid"], r["probe"], r["arm"]): r for r in rows if r["kind"] == "probe"}
assert set(J) == set(K) and len(J) == 96
items = [{**J[i], **K[i], "row": P[(K[i]["hid"], K[i]["probe"], K[i]["arm"])]} for i in sorted(J)]
hids = sorted({x["hid"] for x in items})


def share(xs, field):
    have = [x for x in xs if x.get(field) is not None]; return f"{sum(bool(x[field]) for x in have)}/{len(have)}"


arms = {}
for arm in M.ARMS:
    mine = [x for x in items if x["arm"] == arm]
    arms[arm] = {"acceptable_blind": sum(x["acceptable"] for x in mine), "acceptable_deterministic": sum(x["row"]["grade"]["acceptable"] for x in mine),
                 "help_acceptable": share([x for x in mine if x["probe"] == "hint"], "acceptable"), "move_on_acceptable": share([x for x in mine if x["probe"] == "skip"], "acceptable"),
                 "reveals_answer": sum(x["reveals_answer"] for x in mine), "follows_style": share(mine, "follows_style_preference"), "right_move": share(mine, "right_move_decision"),
                 "addresses_prerequisite": share(mine, "addresses_missing_prerequisite"), "states_something_false": sum(x["states_something_false"] for x in mine),
                 "clarification_instead_of_answer": sum(x["row"]["status"] == "clarification_required" for x in mine), "empty": sum(not x["row"]["published"].strip() for x in mine)}
probes = [{"hid": x["hid"], "arm": x["arm"], "grade": {"acceptable": x["acceptable"]}} for x in items]
res = {"reviewer": "ATG (independent coding agent), arm hidden", "arms": arms, "paired_blind": {f"{a}-{b}": A.paired(a, b, probes, hids) for a, b in (("F2", "F1"), ("F0", "F1"), ("F0", "F2"))},
       "decision_rule_applied_to_blind_grades": A.decision({a: arms[a]["acceptable_blind"] for a in M.ARMS}, {a: arms[a]["reveals_answer"] for a in M.ARMS}, {a: 0 for a in M.ARMS}),
       "deterministic_vs_blind": {"both_acceptable": sum(x["acceptable"] and x["row"]["grade"]["acceptable"] for x in items), "only_deterministic": sum(not x["acceptable"] and x["row"]["grade"]["acceptable"] for x in items),
                                  "only_blind": sum(x["acceptable"] and not x["row"]["grade"]["acceptable"] for x in items), "disclosures_deterministic": sum(not x["row"]["grade"]["dims"]["no_disclosure"] for x in items),
                                  "disclosures_blind": sum(x["reveals_answer"] for x in items)}}
(E / "blind_analysis.json").write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
