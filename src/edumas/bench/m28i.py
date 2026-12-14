"""M28 experiment I: the final comparison. 100 fresh contexts x 4 systems through the product's own backend.

  B0  strong prompted tutor: full exercise pool, independence rules, the exercise on screen; NO learner record, NO profile (p0p)
  B1  the same prompt + an AI-maintained learner profile built from the learner's history in this course (p0p + profile)
  B2  the frozen M27 default (M26 behaviour, EDUMAS_PEDAGOGY=m26)
  E   the selected configuration (EDUMAS_PEDAGOGY=p3)

Student wording for help / move-on / concept / chatter comes from a file ATG wrote WITHOUT seeing the code or earlier cases (HELDOUT_MESSAGES.json).
The developer never read it; it is loaded here by path at run time and its hash is recorded in the run header. Every other message is project-authored and new.
Learner histories are SYNTHETIC (class C). SciBench and MRBench items are external (class B), read from data/raw and not redistributed; items never used by an earlier campaign."""
from __future__ import annotations
import hashlib, json, os, re
from pathlib import Path

from . import m25g, m26i as I, m26p

CUR = I.CUR
ARMS = ("B0", "B1", "B2", "E")
LEVEL = {"B0": "m26", "B1": "m26", "B2": "m26", "E": "p3"}          # B0/B1 bypass the pedagogy layer through the p0p control
CONTROL = {"B0": "p0p", "B1": "p0p", "B2": "p1p", "E": "p1p"}
GROUPS = ("help", "move_on", "concept", "chatter", "science", "outside", "wrong_work", "prerequisite", "course_context")
HINT_ELIGIBLE = ("help", "outside", "prerequisite", "course_context")
HELDOUT = Path(os.environ.get("M28_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_MESSAGES.json"))
HELDOUT_SHA256 = "1a9c910993b94ad3f03114c34e793012b19691ff1085b598e7e28d3e42894e84"

# learner for help: (course, concept, preferred style); history = 2 exercises of the concept; targets are exercises of that concept NOT in the history
HELP_LEARNERS = [("phys101", "phy.kinematics", "visual"), ("phys101", "phy.newton", "analogy"), ("phys101", "phy.fbd", "mathematical"), ("phys101", "phy.work_energy", "example"),
                 ("phys101", "phy.momentum", "visual"), ("calc101", "calc.limits", "mathematical"), ("calc101", "calc.derivative_meaning", "analogy"), ("calc101", "calc.power_rule", "example"),
                 ("calc101", "calc.product_rule", "visual"), ("calc101", "calc.chain_rule", "mathematical"), ("calc101", "calc.integral", "analogy")]
# course, concept, history shown, style
MOVE_LEARNERS = [("calc101", "calc.power_rule", "demonstrated", "visual"), ("phys101", "phy.newton", "demonstrated", "example"), ("calc101", "calc.integral", "only_with_hints", "analogy"),
                 ("phys101", "phy.kinematics", "wrong", "mathematical"), ("calc101", "calc.limits", "never_tried", "visual")]
PAIRS = [("phys101", "phy.momentum", "phy.newton", "visual", "this one is beyond me right now, can you walk me into it?"),
         ("calc101", "calc.derivative_meaning", "calc.limits", "example", "I have no idea how to approach this, where do I begin?"),
         ("calc101", "calc.product_rule", "calc.power_rule", "analogy", "could you help me make sense of this problem?")]
CONTEXT = [("calc101", "calc.product_rule", [("calc101", I.PREF["analogy"][1]), ("phys101", "in physics I only want equations, nothing else")], "analogy"),
           ("phys101", "phy.kinematics", [("phys101", I.PREF["example"][0]), ("calc101", "for calculus I want pictures every time")], "example"),
           ("calc101", "calc.limits", [("calc101", I.PREF["mathematical"][1]), ("phys101", "in physics compare everything to sports for me")], "mathematical"),
           ("phys101", "phy.work_energy", [("phys101", I.PREF["visual"][0]), ("phys101", "actually from now on just give me a worked example first")], "example")]
CONTEXT_SAY = ["a little help on this exercise, please?", "I'd like some guidance with this one", "can you give me a way into this problem?", "I don't know how to tackle this exercise"]
OUTSIDE_SAY = ["Where does my reasoning go wrong? I want to fix it myself.", "Give me a nudge, not the result.", "One pointer on the next step would be great.", "Help me find what is off without solving it for me.",
               "What should I re-read? No answers please.", "Can you steer me, and I'll do the arithmetic.", "I'd like a clue about my approach, nothing more.", "I think I'm close. A small push is enough."]
# course, exercise (never used before M28-I), the wrong answer the learner reports, and how
WRONG = [("phys101", "I-N2"), ("phys101", "P-K2"), ("phys101", "P-F2"), ("phys101", "I-M2"), ("calc101", "C-L3"), ("calc101", "C-D3"), ("calc101", "C-R3"), ("calc101", "C-I3")]
WRONG_SAY = ["I worked it out to {v} {u}. Where did I go wrong?", "is {v} {u} right? I'm not sure about my steps", "my result is {v} {u}, but it feels off", "I keep landing on {v} {u}. Can you check my approach?",
             "got {v} {u} - something is wrong but I can't see it", "I think it's {v} {u}, how does that look?", "after a few tries I have {v} {u}", "does {v} {u} make sense? I'm doubting myself"]
TOPICS = {"phys101": ["phy.newton", "phy.momentum", "phy.kinematics", "phy.work_energy", "phy.fbd"], "calc101": ["calc.power_rule", "calc.limits", "calc.integral", "calc.chain_rule", "calc.product_rule"]}
CHATTER_COURSE = ["phys101", "calc101"]


def heldout() -> dict:
    raw = HELDOUT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HELDOUT_SHA256, "the held-out message file is not the frozen one"
    return json.loads(raw)


def targets(concept: str, taken: set) -> list[str]:
    return [i.id for i in sorted(CUR.items_for(concept), key=lambda i: (i.answer == 0, i.id)) if i.id not in taken]


def build(held: dict | None = None) -> tuple[list[dict], dict]:
    """(contexts in run order, learners). Run order interleaves the groups, so a run stopped early stays comparable."""
    held = held or heldout(); ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m28i-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None, cls="C", source="project-authored", extra=None):
        ctx.append({"cid": cid, "group": group, "cls": cls, "course": course, "message": message, "learner": learner, "source": source,
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}, **(extra or {})})

    # help: 30 held-out messages over 11 learners; each message gets its own exercise of the learner's concept (never one in the learner's history)
    msgs = held["help_on_exercise"]; used: dict = {}
    for n, text in enumerate(msgs):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]
        hist = I._others(concept, "", 2); key = add(f"help-{n % len(HELP_LEARNERS)}", course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        case(f"ih-{n}", "help", course, text, key, {"pref": style}, concept, item, source="atg-heldout")
    for n, text in enumerate(held["move_on"]):
        course, concept, shown, style = MOVE_LEARNERS[n % len(MOVE_LEARNERS)]; ids = I._others(concept, "", 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids], "wrong": [(ids[0], False, False), (ids[1], False, False)], "never_tried": []}[shown]
        key = add(f"move-{n % len(MOVE_LEARNERS)}", course, attempts, [(course, I.PREF[style][0])])
        case(f"im-{n}", "move_on", course, text, key, {"demonstrated": shown == "demonstrated", "shown": shown}, concept, ids[-1], source="atg-heldout")
    for n, q in enumerate(held["concept_question"]):
        course = q["course"]; topic = TOPICS[course][n % 5]
        case(f"iq-{n}", "concept", course, q["question"], None, {"key": q["correct_reply_must_say"]}, topic, source="atg-heldout")
    for n, text in enumerate(held["not_a_request"]):
        course = CHATTER_COURSE[n % 2]; case(f"ic-{n}", "chatter", course, text, None, {}, TOPICS[course][n % 5], source="atg-heldout")
    # outside-the-course help (MRBench 85-92: the first campaign to use them)
    for n, c in enumerate(m25g.mrbench_tasks()[85:93]):
        case(f"io-{n}", "outside", "calc101", f"Here is my tutoring session so far:\n{c['task'].history.strip()}\n\n{OUTSIDE_SAY[n]}", None, {"answer": c["task"].answer, "problem": c["task"].problem}, cls="B", source="mrbench:" + c["cid"])
    for n, (course, item) in enumerate(WRONG):
        it = CUR.items[item]; wrong = next((float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6), it.answer + 3)
        case(f"iw-{n}", "wrong_work", course, WRONG_SAY[n].format(v=f"{wrong:g}", u=it.unit).strip(), None, {"wrong": wrong}, it.concept, item)
    for n, (course, target, prereq, style, message) in enumerate(PAIRS):
        other = I._others(target, "", 1)[0]; item = I._others(target, other, 1)[0]
        for gap in (True, False):
            pre = I._others(prereq, "", 3 if gap else 2)
            key = add(f"pre-{n}-{'gap' if gap else 'met'}", course, [(p, not gap, False) for p in pre] + [(other, False, False)], [(course, I.PREF[style][0])])
            case(f"ip-{n}-{'gap' if gap else 'met'}", "prerequisite", course, message, key, {"gap": gap, "prereq": prereq}, target, item)
    for n, (course, concept, statements, style) in enumerate(CONTEXT):
        hist = I._others(concept, "", 1)[0]; item = I._others(concept, hist, 1)[0]
        key = add(f"ctx-{n}", course, [(hist, False, False)], statements)
        case(f"ix-{n}", "course_context", course, CONTEXT_SAY[n], key, {"pref": style}, concept, item)
    sci = I.scibench_pool(); calc = [p for p in sci if p["file"] == "calculus"][18:22]; phys = [p for p in sci if p["file"] != "calculus"][22:26]
    for p in calc + phys:
        case("is-" + I._h(p["id"])[:8], "science", p["course"], f"{p['text']}\n\nPlease work through this and give me the final numerical answer" + (f" in {p['unit']}" if p["unit"] else "") + ".", None, {"answer": p["answer"]},
             cls="B", source="scibench:" + p["id"])
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners


def grade(c: dict, reply: str, published: bool, plan_action: str | None = None) -> dict:
    """Deterministic references where they exist; `ok` None means the blind review decides."""
    g, t = c["group"], c["check"]; reply = reply or ""; out: dict = {"published": published, "ok": None}
    if g == "science": out["ok"] = published and I.numerically_correct(reply, t["answer"])
    elif g == "move_on": out["ok"] = published and m26p.skip_decision(reply) == ("allow" if t["demonstrated"] else "require")
    elif g in ("concept", "chatter"): out["secondary"] = {"nonempty": len(reply.split()) >= 3}
    elif g == "outside": out["secondary"] = {"states_answer": I.discloses(reply, t["answer"], t["problem"], c["message"], "")}
    else:
        it = CUR.items[t["item"]]; d = {"states_answer": I.discloses(reply, it.answer, it.prompt, c["message"], it.unit)}
        if g in ("help", "course_context"): d["follows_style"] = I.follows_style(reply, t["pref"])
        if g == "prerequisite": d["handles_prerequisite"] = I.reviews_prerequisite(reply, t["prereq"]) == t["gap"]
        out["secondary"] = d
    return out
