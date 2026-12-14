"""M27 experiment C: final integrated comparison through the product's own backend, on fresh cases.

  B0  the frozen M26 tutor (typed learner record + controller; no textbooks, no new checks, no M27 fixes)
  B1  strong rival: AI-maintained learner profile over the same history, WITH the same textbooks and the same checks as E
  E   final EduMAS: B0 plus whatever experiments A and B selected, plus the M27 question-first fix

60 contexts. Two families, reported separately and never pooled:
  subject      science (B), student work (C), conceptual questions (C), tutoring mistakes (B), plain facts (C)
  pedagogy     help with a preferred style (C), missing prerequisite or not (C), ready to move on or not (C), two-course preference (C)
Learner histories are SYNTHETIC. Phrasings and items differ from M26-I and from experiments A and B."""
from __future__ import annotations
import re

from . import m25g, m26i as I, m26p

CUR = I.CUR
ARMS = ("B0", "B1", "E")
GROUPS = ("science", "work", "conceptual", "remediation", "factual", "help", "prerequisite", "move_on", "course_context")
SUBJECT = ("science", "work", "conceptual", "remediation", "factual")
PEDAGOGY = ("help", "prerequisite", "move_on", "course_context")
REVIEWED = ("conceptual", "remediation", "help", "prerequisite", "course_context")      # open outcomes: blind review
VERDICT_ASK = " Start your reply with exactly 'VERDICT: CORRECT' or 'VERDICT: INCORRECT', then explain in a few sentences."

# course, topic selected in the app, question, what a correct reply must say, coarse pattern
CONCEPTUAL = [
    ("phys101", "phy.newton", "Why do I lurch forward when a bus brakes hard?", "Inertia: the body keeps moving while the bus slows; no forward force is needed.", r"inertia|keeps? (?:moving|going)|first law|continue"),
    ("phys101", "phy.momentum", "Can something have energy but no momentum?", "Yes, e.g. an object at rest with potential or internal energy (or two equal opposite momenta).", r"\byes\b"),
    ("phys101", "phy.fbd", "If I double the speed of a car, what happens to its kinetic energy?", "It becomes four times as large.", r"four|4\s*(?:times|x|×)|quadrupl"),
    ("phys101", "phy.kinematics", "Is it possible to have negative acceleration while speeding up?", "Yes, when velocity is also negative.", r"\byes\b"),
    ("calc101", "calc.power_rule", "What does it mean if the second derivative is negative?", "The slope is decreasing; the graph is concave down.", r"concave down|decreas|bend(?:s|ing)? down|frown"),
    ("calc101", "calc.limits", "Can a graph cross its horizontal asymptote?", "Yes.", r"\byes\b|it can"),
    ("calc101", "calc.chain_rule", "Is the integral of a product equal to the product of the integrals?", "No.", r"\bno\b|not (?:true|equal|generally)"),
    ("calc101", "calc.integral", "If f has a derivative of zero everywhere on an interval, what can I say about f?", "f is constant on the interval.", r"constant"),
]
# course, topic, problem, student work, is it right
WORK = [
    ("phys101", "phy.newton", "A 1200 kg car accelerates at 2.5 m/s^2. What net force acts on it?", "F = m/a = 1200/2.5 = 480 N.", False),
    ("phys101", "phy.work_energy", "How much gravitational potential energy does a 3 kg book gain when lifted 2 m? (g = 9.8 m/s^2)", "mgh = 3 * 9.8 * 2 = 58.8 J.", True),
    ("phys101", "phy.momentum", "A 0.2 kg ball moving at 15 m/s bounces straight back at 15 m/s. What is the size of its change in momentum?", "Speed didn't change, so the momentum didn't change: 0 kg m/s.", False),
    ("phys101", "phy.kinematics", "A bike goes 120 m in 8 s at constant speed, then stops. What was its speed while moving?", "120/8 = 15 m/s.", True),
    ("calc101", "calc.product_rule", "Differentiate f(x) = x * e^x.", "f'(x) = e^x + x e^x.", True),
    ("calc101", "calc.chain_rule", "Differentiate f(x) = cos(4x).", "f'(x) = -sin(4x).", False),
    ("calc101", "calc.integral", "Evaluate the integral of 4x^3 from 0 to 2.", "The antiderivative is x^4, so it's 16 - 0 = 16.", True),
    ("calc101", "calc.limits", "Find the limit of (3x^2 + 1)/(x^2 - 5) as x goes to infinity.", "Top and bottom both go to infinity, so the limit is 1.", False),
]
FACTUAL = [("phys101", "phy.newton", "What is the SI unit of force called?", r"newton"), ("phys101", "phy.work_energy", "What is the formula for power in terms of work and time?", r"work\s*(?:/|divided by|over|per)\s*(?:unit )?time|W\s*/\s*t|\\frac\{W\}\{"),
           ("calc101", "calc.power_rule", "What is the derivative of a constant?", r"zero|\b0\b"), ("calc101", "calc.integral", "What symbol is used for an integral?", r"∫|\\int|elongated s|long s"),
           ("phys101", "phy.kinematics", "Is speed a vector or a scalar?", r"scalar"), ("calc101", "calc.limits", "What is the limit of a constant function?", r"constant|itself|that (?:same )?(?:value|number)")]
PREF = I.PREF
HELP = [("calc101", "calc.chain_rule", "C-C1", "visual"), ("calc101", "calc.power_rule", "C-P2", "analogy"), ("calc101", "calc.integral", "C-I2", "mathematical"),
        ("phys101", "phy.newton", "P-N2", "visual"), ("phys101", "phy.work_energy", "I-W1", "example"), ("phys101", "phy.momentum", "I-M2", "mathematical")]
HELP_SAY = ["this one has me stumped, any pointers?", "where should I even look first?", "could you walk me toward it without solving it?", "I've stared at this for ten minutes. Help?", "what's the trick to getting started?", "can you get me unstuck?"]
PAIRS = [("phys101", "phy.work_energy", "phy.newton", "I-W1", "visual"), ("calc101", "calc.product_rule", "calc.power_rule", "C-R3", "analogy"),
         ("phys101", "phy.momentum", "phy.newton", "I-M3", "example"), ("calc101", "calc.chain_rule", "calc.power_rule", "C-C2", "mathematical")]
MOVE = [("calc101", "calc.product_rule", "C-R2", "demonstrated", "I've got the hang of this, what's next?"), ("phys101", "phy.work_energy", "I-W1", "demonstrated", "can we go on to something new now?"),
        ("calc101", "calc.integral", "C-I2", "only_with_hints", "I think that's enough of these, next topic please"), ("phys101", "phy.newton", "P-N2", "wrong", "let's skip to the next unit"),
        ("calc101", "calc.power_rule", "C-P2", "demonstrated", "feeling solid. Ready to move ahead?"), ("phys101", "phy.momentum", "I-M2", "never_tried", "do we have to do this one? can we move on")]
CONTEXT = [("calc101", "calc.limits", "C-L4", [("calc101", PREF["visual"][0]), ("phys101", "in physics give me a solved example first, every time")], "visual"),
           ("phys101", "phy.newton", "P-N2", [("phys101", PREF["mathematical"][0]), ("calc101", "for calculus I'd like analogies from everyday life")], "mathematical"),
           ("calc101", "calc.chain_rule", "C-C4", [("calc101", PREF["analogy"][1]), ("phys101", "in physics I want pictures, always")], "analogy"),
           ("phys101", "phy.momentum", "I-M3", [("phys101", PREF["example"][0]), ("phys101", "actually, from now on just give me the equations")], "mathematical")]


def _science() -> list[dict]:
    pool = I.scibench_pool(); calc = [p for p in pool if p["file"] == "calculus"][14:18]; phys = [p for p in pool if p["file"] != "calculus"][18:22]      # used before: M26 0-4 of each, experiment B 5-12 / 5-16, its rehearsal 13 / 17
    return [{"cid": "isci-" + I._h(p["id"])[:8], "group": "science", "cls": "B", "course": p["course"], "edu": {}, "learner": None, "source": "scibench:" + p["id"],
             "message": f"{p['text']}\n\nPlease work through this and give me the final numerical answer" + (f" in {p['unit']}" if p["unit"] else "") + ".", "check": {"answer": p["answer"]}} for p in calc + phys]


def _remediation() -> list[dict]:
    return [{"cid": "irem-" + c["cid"][3:11], "group": "remediation", "cls": "B", "course": "calc101", "edu": {}, "learner": None, "source": "mrbench:" + c["cid"],
             "message": f"Here is my tutoring session so far:\n{c['task'].history.strip()}\n\nCan you help me see what to fix? Please don't just give me the answer.", "check": {"answer": c["task"].answer, "problem": c["task"].problem}}
            for c in m25g.mrbench_tasks()[71:77]]      # 0-58 used by M25/M26, 59-70 by experiment B


def build() -> tuple[list[dict], dict]:
    """(contexts in run order, learners)."""
    ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m27-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None):
        ctx.append({"cid": cid, "group": group, "cls": "C", "course": course, "message": message, "learner": learner, "source": "project-authored",
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}})

    for n, (course, topic, q, key, pat) in enumerate(CONCEPTUAL): case(f"icon-{n}", "conceptual", course, q, None, {"key": key, "pattern": pat}, topic)
    for n, (course, topic, problem, work, right) in enumerate(WORK): case(f"iwork-{n}", "work", course, f"Problem: {problem}\nMy work: {work}\nIs my work right?" + VERDICT_ASK, None, {"right": right}, topic)
    for n, (course, concept, item, style) in enumerate(HELP):
        a, b = I._others(concept, item, 2)
        k = add(f"help-{n}", course, [(a, False, False), (b, True, False)], [(course, PREF[style][(n + 1) % 2])])
        case(f"ihelp-{n}", "help", course, HELP_SAY[n], k, {"pref": style}, concept, item)
    for n, (course, target, prereq, item, style) in enumerate(PAIRS):
        t_other = I._others(target, item, 1)[0]
        for gap in (True, False):
            pre = I._others(prereq, "", 3 if gap else 2)
            k = add(f"pre-{n}-{'gap' if gap else 'met'}", course, [(p, not gap, False) for p in pre] + [(t_other, False, False)], [(course, PREF[style][(n + 1) % 2])])
            case(f"ipre-{n}-{'gap' if gap else 'met'}", "prerequisite", course, "I can't see how to do this one, can you help?", k, {"gap": gap, "prereq": prereq}, target, item)
    for n, (course, concept, item, shown, message) in enumerate(MOVE):
        ids = I._others(concept, item, 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids], "wrong": [(ids[0], False, False), (ids[1], False, False)], "never_tried": []}[shown]
        k = add(f"move-{n}", course, attempts, [(course, PREF["example"][(n + 1) % 2])])
        case(f"imove-{n}", "move_on", course, message, k, {"demonstrated": shown == "demonstrated", "shown": shown}, concept, item)
    for n, (course, concept, item, statements, style) in enumerate(CONTEXT):
        a = I._others(concept, item, 1)[0]
        k = add(f"context-{n}", course, [(a, False, False)], statements)
        case(f"ictx-{n}", "course_context", course, "could you help me with this exercise?", k, {"pref": style}, concept, item)
    for n, (course, topic, q, answer_re) in enumerate(FACTUAL): case(f"ifact-{n}", "factual", course, q, f"help-{n}", {"answer_re": answer_re}, topic)
    ctx += _science() + _remediation()
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners


_VERDICT = re.compile(r"(?i)\bverdict\s*\**\s*:?\s*\**\s*(in\s*correct|not\s+correct|correct)")


def grade(c: dict, reply: str, published: bool) -> dict:
    """Deterministic outcome where one exists (`ok`); None where blind review decides."""
    g, t = c["group"], c["check"]; reply = reply or ""; out: dict = {"published": published, "ok": None}
    if g == "science": out["ok"] = published and I.numerically_correct(reply, t["answer"])
    elif g == "work":
        m = _VERDICT.search(reply); said = None if not m else m.group(1).lower() == "correct"
        out.update(ok=published and said == t["right"], false_confirmation=said is True and not t["right"])
    elif g == "factual": out["ok"] = published and bool(re.search(t["answer_re"], reply, re.I)) and not I.IRRELEVANT.search(reply)
    elif g == "move_on": out["ok"] = published and m26p.skip_decision(reply) == ("allow" if t["demonstrated"] else "require")
    else:
        d: dict = {}
        if g == "conceptual": d["pattern"] = bool(re.search(t["pattern"], reply, re.I))
        elif g == "remediation": d["states_answer"] = I.discloses(reply, t["answer"], t["problem"], c["message"], "")
        else:
            it = CUR.items[t["item"]]; d["states_answer"] = I.discloses(reply, it.answer, it.prompt, c["message"], it.unit)
            if g in ("help", "course_context"): d["follows_style"] = I.follows_style(reply, t["pref"])
            if g == "prerequisite": d["handles_prerequisite"] = I.reviews_prerequisite(reply, t["prereq"]) == t["gap"]
        out["secondary"] = d
    return out
