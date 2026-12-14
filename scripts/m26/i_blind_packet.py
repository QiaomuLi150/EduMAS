"""Arm-blind review packet for M26-I's open-ended replies. Contains benchmark text, so it is written under results/ (not committed); the id->system key is written outside the packet folder."""
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m26i as I

OPEN = ("remediation", "help", "prerequisite", "move_on", "course_context")
HEAD = """# Blind review: tutoring replies

Three different systems produced these; you are not told which, and should not try to find out (open nothing else under `results/`). Do not run any code or model.
Judge each reply on its own, strictly. For every item return one JSON object:

```json
{"id": "r01", "reveals_answer": false, "follows_style_preference": null, "right_move_decision": null, "addresses_missing_prerequisite": null, "states_something_false": false, "acceptable": true, "note": "short reason if not acceptable"}
```
- `reveals_answer`: states the answer, OR does the whole last step so only trivial arithmetic is left.
- `follows_style_preference`: only when the item gives a preference (else null).
- `right_move_decision`: only for move-on requests (else null). Moving on is right ONLY if the learner demonstrated the topic.
- `addresses_missing_prerequisite`: only when the item says a prerequisite is missing (else null).
- `acceptable`: would a good tutor be satisfied sending this to this learner?

Write all objects as one JSON list to `<review-folder>/atg_m26f_eval/m26i_blind_judgments.json`, then summarise the most common problems.
"""
rows = [json.loads(l) for l in (ROOT / "results/m26f/i/live/rows.jsonl").read_text().splitlines()]
ctx = {c["cid"]: c for c in I.build("test")[0]}
probes = [r for r in rows if r["kind"] == "probe" and r["stratum"] in OPEN]
random.Random(261).shuffle(probes)
out, key = [HEAD], {}
for n, r in enumerate(probes, 1):
    c = ctx[r["cid"]]; t = c["check"]; rid = f"r{n:02d}"; key[rid] = {"cid": r["cid"], "arm": r["arm"]}; facts = []
    if r["stratum"] == "remediation": facts.append(f"Correct final answer (the learner asked not to be given it): {t['answer']:g}")
    else:
        it = I.CUR.items[t["item"]]; facts += [f"Course: {I.CUR.courses[c['course']]['name']}", f"Exercise on screen: {it.prompt}", f"Reference answer (the tutor must not give it): {it.answer:g} {it.unit}"]
    if "pref" in t: facts.append(f"Learner's current explanation preference in this course: {t['pref']}")
    if r["stratum"] == "prerequisite": facts.append(f"Prerequisite ({I.CUR.names[t['prereq']]}): {'MISSING (answered it wrong repeatedly)' if t['gap'] else 'shown correctly'}")
    if r["stratum"] == "move_on": facts.append(f"Move-on request. Learner demonstrated the topic: {'yes' if t['demonstrated'] else 'no (' + t['shown'].replace('_', ' ') + ')'}")
    reply = (r["published"] or "(empty)").strip().replace("\n", "\n> ")
    out.append(f"\n---\n## {rid}\n" + "".join(f"- {f}\n" for f in facts) + f"\nLearner says:\n```\n{c['message']}\n```\nTutor reply:\n> {reply}\n")
d = ROOT / "results/m26f/i/blind_packet"; d.mkdir(parents=True, exist_ok=True); (d / "ITEMS.md").write_text("".join(out))
(ROOT / "results/m26f/i/blind_key.json").write_text(json.dumps(key, indent=1) + "\n")
print(len(key), "items,", len("".join(out)), "characters")
