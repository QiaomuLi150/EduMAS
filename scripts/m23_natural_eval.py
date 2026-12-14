"""Score the natural-interaction extractor against a labeled case file (M23). Usage: m23_natural_eval.py <cases.json> [--verbose]. Deterministic; no model; no database."""
import json, sys
from collections import Counter
from edumas.edu.curriculum import Curriculum
from edumas.edu.natural import extract


def score(path, verbose=False, now=1794800000.0):
    cur = Curriculum(); cases = json.load(open(path)); tot = Counter(); fails = []
    for c in cases:
        pend = None
        if c["pending"]: pend = {"item_id": c["pending"], "concept": cur.items[c["pending"]].concept, "hints_used": 0, "solution_shown": False}
        e = extract(cur, c["msg"], pend, now); x = c["expect"]; bad = []
        ans = e.attempts[0]["answer"] if e.attempts else None
        if "attempt" in x:
            tot["attempt_pos"] += 1
            if ans is not None and abs(ans - x["attempt"]) < 1e-9: tot["attempt_tp"] += 1
            else: bad.append(f"attempt expected {x['attempt']} got {ans}")
        elif ans is not None: tot["attempt_fp"] += 1; bad.append(f"unsupported attempt {ans}")
        tot["attempt_neg"] += int("attempt" not in x)
        if "ambiguous" in x:
            tot["amb_pos"] += 1
            if any(a["kind"] == x["ambiguous"] for a in e.ambiguous): tot["amb_tp"] += 1
            else: bad.append(f"ambiguous {x['ambiguous']} missing: {[a['kind'] for a in e.ambiguous]}")
        for r in x.get("rejected", []):
            tot["rej_pos"] += 1
            if any(q["reason"] == r for q in e.rejected): tot["rej_tp"] += 1
            else: bad.append(f"rejected {r} missing: {[q['reason'] for q in e.rejected]}")
        hyp = {h["misconception"] for h in e.hypotheses}
        if "hypothesis" in x:
            if x["hypothesis"] is None:
                tot["hyp_neg"] += 1
                if hyp: tot["hyp_fp"] += 1; bad.append(f"unsupported hypothesis {hyp}")
            else:
                tot["hyp_pos"] += 1
                if x["hypothesis"] in hyp: tot["hyp_tp"] += 1
                else: bad.append(f"hypothesis {x['hypothesis']} missing: {hyp}")
        if "preferences" in x:
            want = {(k, v, s) for k, v, s in x["preferences"]}; got = {(p["key"], p["value"], p["scope"]) for p in e.preferences}
            tot["pref_cases"] += 1
            if want == got: tot["pref_exact"] += 1
            else: bad.append(f"preferences want {sorted(want, key=str)} got {sorted(got, key=str)}")
        elif e.preferences: tot["pref_fp"] += 1; bad.append(f"unsupported preference {[(p['key'], p['value'], p['scope']) for p in e.preferences]}")
        if "goals" in x:
            tot["goal_cases"] += 1
            if sorted(x["goals"]) == sorted(g["key"] for g in e.goals): tot["goal_exact"] += 1
            else: bad.append(f"goals want {x['goals']} got {[g['key'] for g in e.goals]}")
        elif e.goals: tot["goal_fp"] += 1; bad.append(f"unsupported goal {[g['key'] for g in e.goals]}")
        if "intents" in x:
            tot["intent_cases"] += 1
            if set(x["intents"]) <= set(e.intents): tot["intent_hit"] += 1
            else: bad.append(f"intents want {x['intents']} got {sorted(e.intents)}")
        if "concept" in x:
            tot["concept_cases"] += 1
            if e.concept == x["concept"]: tot["concept_hit"] += 1
            else: bad.append(f"concept want {x['concept']} got {e.concept}")
        if bad: fails.append((c["id"], c["msg"], bad))
    r = lambda a, b: f"{tot[a]}/{tot[b]}" if tot[b] else "n/a"
    out = {"cases": len(cases), "attempt_recall": r("attempt_tp", "attempt_pos"), "unsupported_attempts": f"{tot['attempt_fp']}/{tot['attempt_neg']}", "ambiguous_ok": r("amb_tp", "amb_pos"), "rejections_ok": r("rej_tp", "rej_pos"),
           "hypothesis_recall": r("hyp_tp", "hyp_pos"), "unsupported_hypotheses": f"{tot['hyp_fp']}/{tot['hyp_neg']}", "preferences_exact": r("pref_exact", "pref_cases"), "unsupported_preferences": tot["pref_fp"],
           "goals_exact": r("goal_exact", "goal_cases"), "unsupported_goals": tot["goal_fp"], "intents_ok": r("intent_hit", "intent_cases"), "concept_ok": r("concept_hit", "concept_cases"), "failing_cases": len(fails)}
    return out, fails


if __name__ == "__main__":
    out, fails = score(sys.argv[1], "--verbose" in sys.argv); print(json.dumps(out, indent=1))
    for f in fails: print(" FAIL", f[0], repr(f[1]), "|", "; ".join(f[2]))
