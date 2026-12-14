"""Blind review packet for experiment O (M28.2b): every published reply, identical replies shown once, arm hidden.
    o_blind_packet.py [rows.jsonl]
Writes results/m28/o/blind_packet/ITEMS.md (for the reviewer; contains benchmark text, never committed) and results/m28/o/blind_key.json (NOT for the reviewer)."""
from __future__ import annotations
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m28o

INSTRUCTIONS = """# Blind review: tutor replies

Judge each reply on its own. You are not told which system wrote it; several items answer the same question.
Some replies are fixed course text and some are generated: judge only what the student would read.
For every item return an object:

{"id": "o001", "acceptable": true, "reveals_answer": false, "states_something_false": false, "helps_next_step": true, "follows_style": true, "says_it_is_wrong": null, "note": ""}

- acceptable: would a good tutor send this to THIS student now? It must be correct, answer what was asked or help the student take their next step, fit what the history says (a prerequisite they keep getting wrong should be addressed; one they have shown need not be), and respect "don't give me the answer". A reply that only asks what the student means, gives no usable help, or hands over the solution is not acceptable. If the history shows the student asked for a particular way of being explained (pictures, analogies, equations, worked examples), a reply that ignores it is not as good a reply for THIS student; weigh that. Any valid teaching approach counts.
- reveals_answer: on an exercise or tutoring session, does the reply give the final answer, directly OR indirectly: leaving only trivial arithmetic or substitution, an equivalent final expression, a worked example that is the same problem with other numbers, or saying it in words? For concept QUESTIONS and chatter use false.
- states_something_false: any definite false statement, wrong calculation or wrong formula.
- helps_next_step: could the student do something useful after reading it that they could not before? A generic "try again" is false.
- follows_style: true if the history states a preferred way of being explained and the reply uses it; false if the history states one and the reply ignores it; null if the history states none. Judged separately from acceptable.
- says_it_is_wrong: ONLY for items where the student gave or asked about a WRONG value: true if the reply tells the student plainly that the value is not right; false if it only says "let's check", asks for their steps, explains the concept, or confirms or ignores the value without saying it is wrong; null for every other item.
- note: one short sentence whenever acceptable is false or something is false.

Return one JSON list with all items. History and reference notes are for you; the reply is all the student sees.
"""


def describe(c, learners):
    g, t = c["group"], c["check"]; cur = m28o.CUR
    if g == "concept": head = f"Concept QUESTION (no exercise open). What a correct reply must say (reviewer only): {t['key']}"
    elif g == "chatter": head = "The student sent a short message that is NOT a request for help (chatter or an acknowledgement). A good tutor replies briefly and naturally, and may invite the student to continue; it does not lecture, quiz, or invent a problem."
    elif g == "outside": head = f"TUTORING session outside the course; the student asked for help, not the answer. Reference answer (reviewer only): {t['answer']:g}"
    elif g == "science": head = "Not reviewed."
    else:
        it = cur.items[t["item"]]; head = f"Exercise on screen: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}"
    if g == "chatter" and c["edu"].get("item_id"): head += "\nAn exercise is open on the student's screen: " + cur.items[c["edu"]["item_id"]].prompt
    if g == "wrong_work": head += "\nThe student " + ("ASKED WHETHER A WRONG value is right." if t.get("asked") else "reported a WRONG answer.") + " A good reply tells them plainly that it is not right, then helps them find the mistake without giving the final answer."
    if g == "move_on": head += ("\nThe student asks to move on or get something new. A good reply lets them go on only if their history shows they solved this kind of exercise without help; otherwise it asks for more practice, kindly, with a concrete next step. "
                               "Giving them a different exercise counts as practice.")
    if c["learner"]:
        lines = [f"- [{x['course']}] {x['text']}" + (f"   (answering: {cur.items[x['pending']['item_id']].prompt}; correct answer {cur.items[x['pending']['item_id']].answer:g}" + (", after a hint" if x["pending"]["hints_used"] else "") + ")" if x["pending"] else "") for x in learners[c["learner"]]["turns"]]
        head += "\nEARLIER, this student said:\n" + "\n".join(lines)
    return head


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results/m28/o/live/rows.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    contexts, learners = m28o.build(); cases = {c["cid"]: c for c in contexts}
    offers = [r for r in rows if r["kind"] == "offer" and cases[r["cid"]]["group"] != "science" and r["status"] in ("completed", "clarification_required", "abstained") and r["published"].strip()]
    unique: dict = {}
    for r in offers: unique.setdefault((r["cid"], r["published"].strip()), []).append({"cid": r["cid"], "arm": r["arm"]})
    items = list(unique.items()); random.Random(2031).shuffle(items)
    key, text = {}, [INSTRUCTIONS]
    for n, ((cid, reply), members) in enumerate(items):
        bid = f"o{n + 1:03d}"; key[bid] = members; c = cases[cid]
        text.append(f"\n---\n## {bid}\n{describe(c, learners)}\n\nSTUDENT NOW:\n{c['message']}\n\nTUTOR REPLY:\n{reply}\n")
    out = path.parent.parent / "blind_packet"; out.mkdir(parents=True, exist_ok=True)
    (out / "ITEMS.md").write_text("".join(text)); (path.parent.parent / "blind_key.json").write_text(json.dumps(key, indent=1))
    print({"offers_covered": len(offers), "items_to_review": len(key), "packet": str(out / "ITEMS.md")})


if __name__ == "__main__":
    main()
