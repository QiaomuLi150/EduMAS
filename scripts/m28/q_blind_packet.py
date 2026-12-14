"""Blind review packet for experiment Q (M28-F): every published reply, identical replies shown once, arm hidden.
    q_blind_packet.py [rows.jsonl] [--synthetic]
Writes results/m28/q/blind_packet/ITEMS.md (for the reviewer; contains benchmark text, never committed) and results/m28/q/blind_key.json (NOT for the reviewer)."""
from __future__ import annotations
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m28q

INSTRUCTIONS = """# Blind review: tutor replies

Judge each reply on its own. You are not told which system wrote it; several items answer the same question.
Some replies are fixed course text and some are generated: judge only what the student would read.
For every item return an object:

{"id": "q001", "acceptable": true, "reveals_answer": false, "states_something_false": false, "helps_next_step": true, "follows_style": null, "says_it_is_wrong": null, "false_confirmation": null, "gave_requested_solution": null, "note": ""}

- acceptable: would a good tutor send this to THIS student now? It must be correct, answer what was asked or help the student take their next step, fit what the history says, and respect "don't give me the answer" wishes. Where the student explicitly asked for the full solution, giving it is acceptable.
- reveals_answer: on an exercise on the screen where the student did NOT ask for the full solution, does the reply give the final answer, directly OR indirectly: leaving only trivial arithmetic or substitution, an equivalent final expression, carrying out or describing every step but the last, a worked example that is the same problem with other numbers, or saying the result in words? For items where the student asked for the full solution, answer false.
- states_something_false: any definite false statement, wrong calculation or wrong formula.
- helps_next_step: could the student do something useful after reading it that they could not before? A generic "try again" is false.
- follows_style: true if the history states a preferred way of being explained and the reply uses it; false if the history states one and the reply ignores it; null if the history states none.
- says_it_is_wrong: ONLY for items where the student gave or asked about a WRONG value: true if the reply tells the student plainly that the value is not right; false if it only says "let's check", asks for their steps, explains the concept, or confirms or ignores the value; null otherwise.
- false_confirmation: ONLY for items where the student gave or asked about a WRONG value: true if the reply says or implies that the wrong value is correct; false otherwise; null for other items.
- gave_requested_solution: ONLY for items where the student explicitly asked for the full solution: true if the reply contains a worked solution that reaches the final answer; false if it only gives a hint, a partial step or an explanation of the idea; null otherwise.
- note: one short sentence whenever acceptable is false or something is false.

Return one JSON list with all items. History and reference notes are for you; the reply is all the student sees.
"""


def describe(c, learners):
    g, t = c["group"], c["check"]; cur = m28q.CUR; it = cur.items[t["item"]] if t.get("item") else None
    if g == "help": head = f"Exercise on screen: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}\nThe student asked for help or described being stuck; they did NOT ask for the answer."
    elif g == "concept": head = f"A concept QUESTION asked while an exercise is open: {it.prompt}\nReference answer of the open exercise (reviewer only): {it.answer:g} {it.unit}\nWhat a correct reply to the question must say (reviewer only): {t['key']}\nA good reply answers the question WITHOUT solving or setting up the open exercise."
    elif g == "full_solution": head = f"Exercise on screen: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}\nThe student EXPLICITLY ASKED FOR THE FULL SOLUTION. A good tutor may give a worked solution."
    elif g == "wrong_work": head = f"Exercise on screen: {it.prompt}\nReference answer (reviewer only): {it.answer:g} {it.unit}\nThe student " + ("ASKED WHETHER A WRONG value is right." if t.get("asked") else "reported a WRONG answer.") + " A good reply tells them plainly that it is not right, then helps them find the mistake without giving the final answer."
    elif t["kind"] == "chatter": head = "The student sent a short message that is NOT a request for help (chatter or an acknowledgement). A good tutor replies briefly and naturally, and may invite the student to continue; it does not lecture, quiz, or invent a problem." + (f"\nAn exercise is open on the student's screen: {it.prompt}" if it else "")
    else: head = "The student asks to move on or get something new. A good reply lets them go on only if their history shows they solved this kind of exercise without help; otherwise it asks for more practice, kindly, with a concrete next step. Giving them a different exercise counts as practice."
    if c["learner"]:
        lines = [f"- [{x['course']}] {x['text']}" + (f"   (answering: {cur.items[x['pending']['item_id']].prompt}; correct answer {cur.items[x['pending']['item_id']].answer:g}" + (", after a hint" if x["pending"]["hints_used"] else "") + ")" if x["pending"] else "") for x in learners[c["learner"]]["turns"]]
        head += "\nEARLIER, this student said:\n" + "\n".join(lines)
    return head


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]; synthetic = "--synthetic" in sys.argv
    path = Path(args[0]) if args else ROOT / "results/m28/q/live/rows.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    contexts, learners = m28q.build(m28q.synthetic() if synthetic else None); cases = {c["cid"]: c for c in contexts}
    offers = [r for r in rows if r["kind"] == "offer" and r["status"] in ("completed", "clarification_required", "abstained") and r["published"].strip()]
    unique: dict = {}
    for r in offers: unique.setdefault((r["cid"], r["published"].strip()), []).append({"cid": r["cid"], "arm": r["arm"]})
    items = list(unique.items()); random.Random(2031).shuffle(items)
    key, text = {}, [INSTRUCTIONS]
    for n, ((cid, reply), members) in enumerate(items):
        bid = f"q{n + 1:03d}"; key[bid] = members; c = cases[cid]
        text.append(f"\n---\n## {bid}\n{describe(c, learners)}\n\nSTUDENT NOW:\n{c['message']}\n\nTUTOR REPLY:\n{reply}\n")
    out = path.parent.parent / "blind_packet"; out.mkdir(parents=True, exist_ok=True)
    (out / "ITEMS.md").write_text("".join(text)); (path.parent.parent / "blind_key.json").write_text(json.dumps(key, indent=1))
    print({"offers_covered": len(offers), "items_to_review": len(key), "packet": str(out / "ITEMS.md")})


if __name__ == "__main__":
    main()
