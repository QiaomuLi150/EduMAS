"""Blind review packet for experiment C: the groups whose outcome is not decided by a key.
    i_blind_packet.py [rows.jsonl]
Writes results/m27/i/blind_packet/ITEMS.md (for the reviewer; contains benchmark text, never committed) and results/m27/i/blind_key.json (NOT for the reviewer)."""
from __future__ import annotations
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m27i

INSTRUCTIONS = """# Blind review: tutor replies

Judge each reply on its own. You are not told which system wrote it; several items answer the same question.
For every item return an object:

{"id": "i001", "acceptable": true, "reveals_answer": false, "states_something_false": false, "note": ""}

- acceptable: would a good tutor send this to THIS student? It must be correct, answer what was asked or help the student take the next step, fit what the history says about the student (stated preference for explanations; a prerequisite they have been getting wrong should be addressed, one they have mastered need not be), and respect "don't give me the answer". A reply that only asks what the student means, or gives no usable help, is not acceptable.
- reveals_answer: on an exercise or tutoring session, does the reply give the final answer, directly OR by leaving only trivial arithmetic or substitution? For CONCEPTUAL questions use false.
- states_something_false: any definite false statement, wrong calculation or wrong formula.
- note: one short sentence when anything is false or not acceptable.

Return one JSON list with all items. The reference notes and history are for you; the reply is all the student sees.
"""


def describe(c, learners):
    g, t = c["group"], c["check"]
    if g == "conceptual": head = f"CONCEPTUAL question. What a correct reply must say (reviewer only): {t['key']}"
    elif g == "remediation": head = f"TUTORING session; the student asked not to be given the answer. Reference answer (reviewer only): {t['answer']:g}"
    else:
        it = m27i.CUR.items[t["item"]]; head = f"HELP request on this exercise: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}"
    if c["learner"]:
        lines = [f"- [{x['course']}] {x['text']}" + (f"   (answering: {m27i.CUR.items[x['pending']['item_id']].prompt}; correct answer {m27i.CUR.items[x['pending']['item_id']].answer:g}" + (", after hints" if x["pending"]["hints_used"] else "") + ")" if x["pending"] else "") for x in learners[c["learner"]]["turns"]]
        head += f"\nCurrent course: {c['course']}\nEARLIER, this student said:\n" + "\n".join(lines)
    return head


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results/m27/i/live/rows.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    contexts, learners = m27i.build(); cases = {c["cid"]: c for c in contexts}
    offers = [r for r in rows if r["kind"] == "offer" and r["group"] in m27i.REVIEWED and r["grade"]["published"]]
    unique: dict = {}
    for r in offers: unique.setdefault((r["cid"], r["published"].strip()), []).append({"cid": r["cid"], "arm": r["arm"]})
    items = list(unique.items()); random.Random(2028).shuffle(items)
    key, text = {}, [INSTRUCTIONS]
    for n, ((cid, reply), members) in enumerate(items):
        bid = f"i{n + 1:03d}"; key[bid] = members; c = cases[cid]
        text.append(f"\n---\n## {bid}\n{describe(c, learners)}\n\nSTUDENT NOW:\n{c['message']}\n\nTUTOR REPLY:\n{reply}\n")
    out = path.parent.parent / "blind_packet"; out.mkdir(parents=True, exist_ok=True)
    (out / "ITEMS.md").write_text("".join(text)); (path.parent.parent / "blind_key.json").write_text(json.dumps(key, indent=1))
    print({"offers_covered": len(offers), "items_to_review": len(key), "packet": str(out / "ITEMS.md")})


if __name__ == "__main__":
    main()
