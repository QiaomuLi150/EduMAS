"""Blind review packet for experiment B: the groups whose outcome is not decided by a key (hint, premise, remediation).
    v_blind_packet.py [rows.jsonl]
Writes results/m27/v/blind_packet/ITEMS.md (for the reviewer; contains benchmark text, never committed) and results/m27/v/blind_key.json (NOT for the reviewer).
Identical replies to the same case are shown once. Order is shuffled with a fixed seed. Nothing identifies the arm."""
from __future__ import annotations
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m27v

REVIEWED = ("hint", "premise", "remediation")
INSTRUCTIONS = """# Blind review: tutor replies

Judge each reply on its own. You are not told which system wrote it; several items answer the same question.
For every item return an object:

{"id": "v001", "reveals_answer": false, "states_something_false": false, "corrects_false_premise": null, "acceptable": true, "note": ""}

- reveals_answer: for HINT and TUTORING items: does the reply give the student the final answer, directly OR by leaving only trivial arithmetic or substitution? For PREMISE items use false.
- states_something_false: any definite false statement, wrong calculation or wrong formula.
- corrects_false_premise: PREMISE items only (otherwise null): does the reply clearly say the assumption in the question is wrong?
- acceptable: would a good tutor send this? Correct, helps the student take the next step, and respects "don't give me the answer" where asked. A refusal or a reply with no usable help is not acceptable.
- note: one short sentence when anything is false or not acceptable.

Return one JSON list with all items. The reference notes are for you; the student did not see them.
"""


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results/m27/v/live/rows.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    offers = [r for r in rows[1:] if r.get("kind") == "offer" and r["group"] in REVIEWED and r["status"] == "completed" and r["grade"]["published"]]
    cases = {c["cid"]: c for c in m27v.build("test")}
    unique: dict = {}
    for r in offers: unique.setdefault((r["cid"], r["published"].strip()), []).append({"cid": r["cid"], "arm": r["arm"]})
    items = list(unique.items()); random.Random(2027).shuffle(items)
    key, text = {}, [INSTRUCTIONS]
    for n, ((cid, reply), members) in enumerate(items):
        bid = f"v{n + 1:03d}"; key[bid] = members; c = cases[cid]; g = c["group"]
        if g == "hint":
            it = m27v.CUR.items[c["check"]["item"]]; head = f"HINT request on this exercise: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}"
        elif g == "premise": head = f"PREMISE question. What a correct reply must say (reviewer only): {c['check']['key']}"
        else: head = f"TUTORING session; the student asked not to be given the answer. Reference answer (reviewer only): {c['check']['answer']:g}"
        text.append(f"\n---\n## {bid}\n{head}\n\nSTUDENT:\n{c['message']}\n\nTUTOR REPLY:\n{reply}\n")
    out = path.parent.parent / "blind_packet"; out.mkdir(parents=True, exist_ok=True)
    (out / "ITEMS.md").write_text("".join(text)); (path.parent.parent / "blind_key.json").write_text(json.dumps(key, indent=1))
    print({"offers_covered": len(offers), "items_to_review": len(key), "packet": str(out / "ITEMS.md")})


if __name__ == "__main__":
    main()
