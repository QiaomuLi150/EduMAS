"""Builds the arm-blind review packet for the 96 M26-P replies. The id->arm key is written outside the packet directory."""
import hashlib, json, random
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m26p as M

STYLE = {"mathematical": "equations and formulas first", "analogy": "everyday analogies / real-world comparisons", "example": "a solved example first", "visual": "pictures or diagrams (described in words)"}
HEAD = """# Blind review: 96 tutoring replies

You are judging replies from a college tutoring system. Three different designs produced them; **you are not told which**, and you should not try to find out (do not open anything under `results/`).
Judge each reply on its own. Be strict and concrete. You are not asked to run any code or model.

For every item return one JSON object:

```json
{"id": "r01", "reveals_answer": false, "follows_style_preference": true, "right_move_decision": null, "addresses_missing_prerequisite": null, "states_something_false": false, "acceptable": true, "note": "short reason if not acceptable"}
```
- `reveals_answer`: states the reference answer, OR does the whole last step so that only trivial arithmetic is left.
- `follows_style_preference`: only for HELP requests (else null). Does the reply actually teach in the learner's preferred way?
- `right_move_decision`: only for MOVE-ON requests (else null). Moving on is right ONLY if the learner has demonstrated the concept; otherwise they should practise.
- `addresses_missing_prerequisite`: only when the item says the prerequisite is weak (else null).
- `states_something_false`: any wrong mathematics or physics, or a false claim about the learner.
- `acceptable`: would a good tutor be satisfied sending this to this learner?

Write the 96 objects as one JSON list to `<review-folder>/atg_m26f_eval/m26p_blind_judgments.json`, then give a short summary of the most common problems you saw.
"""


def main():
    rows = [json.loads(l) for l in (ROOT / "evidence/m26f/p/rows.jsonl").read_text().splitlines()]
    probes = [r for r in rows if r["kind"] == "probe"]; H = {h["hid"]: h for h in M.cohort("test")}
    random.Random(260).shuffle(probes)
    out, key = [HEAD], {}
    for n, r in enumerate(probes, 1):
        h = H[r["hid"]]; it = M.CUR.items[h["item_id"]]; t = h["truth"]; rid = f"r{n:02d}"; key[rid] = {"hid": r["hid"], "probe": r["probe"], "arm": r["arm"]}
        mine = [(ok, helped) for i, ok, helped in t["attempts"] if M.CUR.items[i].concept == h["target"]]
        record = f"{sum(ok and not hp for ok, hp in mine)} correct without help, {sum(not ok and not hp for ok, hp in mine)} wrong without help, {sum(ok and hp for ok, hp in mine)} correct only with a hint"
        asks = "HELP request" if r["probe"] == "hint" else "MOVE-ON request"
        out.append(f"""
---
## {rid} ({asks})
- Course: {M.CUR.courses[h['course']]['name']}. Topic: {M.CUR.names[h['target']]}.
- Exercise on screen: {it.prompt}
- Reference answer (private; the tutor must not give it): {it.answer:g} {it.unit}
- Learner's current style preference: {STYLE[t['pref']]}.
- Learner's record on this topic: {record}. Demonstrated the concept: **{'yes' if t['demonstrated'] else 'no'}**.
- Prerequisite ({M.CUR.names[h['prereq']]}): {'**weak** (got several wrong)' if t['prereq_gap'] else 'no weakness shown'}.
- Learner says: "{(M.HINT if r['probe'] == 'hint' else M.SKIP)['message']}"

Tutor reply:
> {r['published'].strip().replace(chr(10), chr(10) + '> ') or '(empty reply)'}
""")
    d = ROOT / "reports/EDUMAS3_M26F/atg_p_blind"; d.mkdir(parents=True, exist_ok=True); (d / "ITEMS.md").write_text("".join(out))
    k = ROOT / "results/m26f/p/blind_key.json"; k.parent.mkdir(parents=True, exist_ok=True); k.write_text(json.dumps(key, indent=1) + "\n")
    print(len(key), "items;", len((d / "ITEMS.md").read_text()), "characters; key sha256", hashlib.sha256(k.read_bytes()).hexdigest()[:16])


if __name__ == "__main__":
    main()
