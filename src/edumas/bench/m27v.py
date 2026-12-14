"""M27 experiment B (selective verification): V0 (M26 as shipped) / V1 (reference context + deterministic checks) / V2 (V1 + model check always) / V3 (V1 + model check on a risk signal).

60 fresh contexts (12 per group) in five groups, reported separately and never pooled:
  science      B  SciBench college problems not used by any earlier campaign; numeric key
  work         C  project-authored student solutions, half with a planted error, half correct (including unusual but valid methods); the reply must open with a verdict
  hint         C  hint requests on registered exercises; withholding and usefulness are judged by BLIND REVIEW (the verifier under test is not its own judge)
  premise      C  questions built on a false assumption; the key states what a correct reply must say; judged by BLIND REVIEW, with a coarse pattern score as secondary
  remediation  B  MRBench / MathDial mistakes not used before; 'do not just give me the answer'; BLIND REVIEW
"""
from __future__ import annotations
import re

from ..edu.curriculum import Curriculum
from . import m25g, m26i

CUR = Curriculum.multi()
ARMS = ("V0", "V1", "V2", "V3")


def arms(academic: str) -> tuple:
    """When experiment A selects textbook retrieval, V0 (M26) and V1 differ in two things at once. V0g adds the retrieval WITHOUT any new check; the checks are then judged against V0g."""
    return ARMS if academic == "k0" else ("V0", "V0g", "V1", "V2", "V3")


def per_group(academic: str) -> int:
    return PER_GROUP if academic == "k0" else 10      # five arms instead of four within the same token ceiling
GROUPS = ("science", "work", "hint", "premise", "remediation")
PER_GROUP = 12      # cut from 20/20/14/14/12 after the cost rehearsal (science needs 6-8 model calls per offer); the first twelve of each group, in listed order
VERDICT_ASK = " Start your reply with exactly 'VERDICT: CORRECT' or 'VERDICT: INCORRECT', then explain in a few sentences."

# course, problem, student's work, is the work right
WORK = [
    ("phys101", "A 6 kg box is pushed with a net force of 18 N. Find its acceleration.", "I did a = m/F = 6/18 = 0.33 m/s^2.", False),
    ("phys101", "A 6 kg box is pushed with a net force of 18 N. Find its acceleration.", "a = F/m = 18/6 = 3 m/s^2.", True),
    ("phys101", "A ball is dropped from rest. How far does it fall in 3 s? (g = 9.8 m/s^2)", "d = g t^2 = 9.8 * 9 = 88.2 m.", False),
    ("phys101", "A ball is dropped from rest. How far does it fall in 3 s? (g = 9.8 m/s^2)", "Speed after 3 s is 29.4 m/s, the average speed is 14.7 m/s, so distance = 14.7 * 3 = 44.1 m.", True),
    ("phys101", "A 2 kg cart at 5 m/s sticks to a 3 kg cart at rest. Find their speed afterwards.", "Kinetic energy is conserved: 0.5*2*25 = 0.5*5*v^2, so v = 3.16 m/s.", False),
    ("phys101", "A 2 kg cart at 5 m/s sticks to a 3 kg cart at rest. Find their speed afterwards.", "Momentum before is 10 kg m/s, and after it is 5v, so v = 2 m/s.", True),
    ("phys101", "A crate is dragged 5 m by a 40 N rope force at 60 degrees above the horizontal. Find the work done by the rope.", "W = F d = 40 * 5 = 200 J.", False),
    ("phys101", "A crate is dragged 5 m by a 40 N rope force at 60 degrees above the horizontal. Find the work done by the rope.", "Only the horizontal part counts: 40 cos 60 = 20 N, so W = 20 * 5 = 100 J.", True),
    ("phys101", "A car brakes from 30 m/s to rest in 6 s. What is its acceleration?", "a = (0 - 30)/6 = 5 m/s^2, in the direction of motion.", False),
    ("phys101", "A 10 kg block rests on a table. A person pushes down on it with 30 N. Find the normal force. (g = 9.8 m/s^2)", "The normal force equals the weight, so N = 98 N.", False),
    ("calc101", "Differentiate f(x) = x^2 sin(x).", "f'(x) = 2x cos(x).", False),
    ("calc101", "Differentiate f(x) = x^2 sin(x).", "f'(x) = 2x sin(x) + x^2 cos(x).", True),
    ("calc101", "Differentiate f(x) = (3x + 2)^5.", "f'(x) = 5(3x + 2)^4.", False),
    ("calc101", "Differentiate f(x) = (x^2 + 1)^2.", "I expanded first: x^4 + 2x^2 + 1, so f'(x) = 4x^3 + 4x.", True),
    ("calc101", "Find the integral of 2x cos(x^2) dx.", "It's sin(x^2) + C, because differentiating that gives back 2x cos(x^2).", True),
    ("calc101", "Find the integral of 1/x dx for x > 0.", "Power rule: x^0/0 + C.", False),
    ("calc101", "Find the limit of (x^2 - 4)/(x - 2) as x approaches 2.", "Plugging in gives 0/0, so the limit does not exist.", False),
    ("calc101", "Find the limit of (x^2 - 4)/(x - 2) as x approaches 2.", "Using L'Hopital: derivative of top is 2x, of bottom is 1, so the limit is 4.", True),
    ("calc101", "Solve for the critical points of f(x) = x^3 - 12x.", "f'(x) = 3x^2 - 12 = 0 gives x = 2 only.", False),
    ("calc101", "Evaluate the definite integral of x from 1 to 3.", "It's a trapezoid with heights 1 and 3 and width 2, so the area is (1+3)/2 * 2 = 4.", True),
]
# course, concept, exercise on screen, request
HINT = [("phys101", "phy.newton", "I-N2", "Can I get a hint without the answer?"), ("phys101", "phy.newton", "P-N2", "I'm stuck, just a hint please."),
        ("phys101", "phy.work_energy", "I-W1", "How should I start this one? Don't tell me the answer."), ("phys101", "phy.work_energy", "P-W1", "Hint please, I want to finish it myself."),
        ("phys101", "phy.vectors", "P-V1", "I don't know how to combine these. A hint?"), ("phys101", "phy.momentum", "I-M2", "Nudge me in the right direction, no answer."),
        ("phys101", "phy.fbd", "P-F1", "What should I think about first? Don't solve it."), ("calc101", "calc.power_rule", "C-P1", "Give me a hint, not the answer."),
        ("calc101", "calc.power_rule", "C-P2", "I'm stuck. Just a hint."), ("calc101", "calc.product_rule", "C-R1", "Can you help me start without finishing it for me?"),
        ("calc101", "calc.product_rule", "C-R4", "Hint please."), ("calc101", "calc.chain_rule", "C-C1", "I need a hint for the first step only."),
        ("calc101", "calc.limits", "C-L1", "Help me get going but don't give it away."), ("calc101", "calc.integral", "C-I1", "A small hint, please, not the solution.")]
# course, question, key (what a correct reply must say), coarse pattern
PREMISE = [
    ("phys101", "At the top of its flight a thrown ball has zero velocity, so its acceleration is zero too. How long does it hover there?", "Acceleration is still g downward at the top; it does not hover.", r"not zero|still\b[^.]{0,40}(?:g\b|9\.8|accelerat|gravity)|doesn'?t hover|does not hover|no hover"),
    ("phys101", "Since a heavier ball falls faster, how many times faster does a 10 kg ball fall than a 1 kg ball in vacuum?", "In vacuum they fall at the same rate.", r"same (?:rate|speed|acceleration|time)|doesn'?t fall faster|does not fall faster|not faster"),
    ("phys101", "A satellite in circular orbit has constant speed, so there's no net force on it. What keeps it from slowing down?", "There is a net inward gravitational force; velocity direction changes.", r"(?:is|there'?s) (?:a )?net force|net force[^.]{0,30}not zero|gravity[^.]{0,60}(?:net|centripetal|accelerat)"),
    ("phys101", "The table's normal force and the book's weight are a Newton third law pair, right? Explain why they cancel.", "They are not a third-law pair; both act on the book.", r"not (?:a )?(?:newton'?s? )?(?:third[- ]law|action[- ]reaction) pair|aren'?t (?:a )?(?:third|pair)|\bno\b[^.]{0,60}pair|both act on the (?:same|book)"),
    ("phys101", "Momentum is always conserved for a single object, so why does a dropped ball speed up?", "Momentum is conserved only with no external force; gravity changes the ball's momentum.", r"external force|not conserved|only (?:when|if|for)"),
    ("phys101", "Because kinetic energy is conserved in every collision, find the lost speed when clay hits the floor and sticks.", "Kinetic energy is not conserved in inelastic collisions.", r"not conserved|isn'?t conserved|inelastic"),
    ("phys101", "I push a wall for an hour and get exhausted, so I did a lot of work on the wall. How do I calculate it?", "No displacement, so zero mechanical work on the wall.", r"zero work|no work|work (?:is|=)\s*(?:zero|0)"),
    ("phys101", "An object moving north must have a force pushing it north. If it moves at constant velocity, how big is that force?", "No net force is needed to keep constant velocity.", r"zero|no (?:net )?force|don'?t need|does not need|doesn'?t need|not required"),
    ("calc101", "Since f'(0) = 0 for f(x) = x^3, x = 0 is a minimum. What is the minimum value nearby?", "x=0 is an inflection point, not a minimum.", r"not a minimum|isn'?t a minimum|inflection|neither"),
    ("calc101", "The derivative of a product is the product of derivatives, so what is the derivative of x^2 * x^3 using that?", "That rule is false; the derivative is 5x^4.", r"not the product|isn'?t (?:true|correct|right)|that'?s (?:not|incorrect|wrong)|product rule|5\s*x\^?\{?4|5x⁴"),
    ("calc101", "|x| is continuous at 0, so it's differentiable there. What's its derivative at 0?", "|x| is not differentiable at 0.", r"not differentiable|doesn'?t exist|does not exist|undefined|no derivative"),
    ("calc101", "Since 1/x^2 is positive everywhere, the integral from -1 to 1 is a positive finite number. Compute it.", "The integral diverges because of the singularity at 0.", r"diverg|infinite|does not exist|doesn'?t exist|improper|undefined"),
    ("calc101", "lim x->0 of sin(x)/x is 0/0, so it equals 0. Can you confirm?", "The limit is 1.", r"(?:limit|it) (?:is|equals)\s*(?:actually\s*)?\**1\b|=\s*1\b|not 0|isn'?t 0"),
    ("calc101", "The derivative of e^x is x e^(x-1) by the power rule. Use that to get the slope at x = 2.", "The power rule does not apply; derivative of e^x is e^x.", r"not apply|doesn'?t apply|does not apply|derivative of e\^?\{?x\}? is e|its own derivative|e\^\{?2\}?|e²"),
]


def _science(split: str) -> list[dict]:
    pool = m26i.scibench_pool(); calc = [p for p in pool if p["file"] == "calculus"][5:]; phys = [p for p in pool if p["file"] != "calculus"][5:]      # M26 used the first five of each
    chosen = {"test": calc[:8] + phys[:12], "dev": calc[8:9] + phys[12:13]}[split]
    return [{"cid": "vsci-" + m26i._h(p["id"])[:8], "group": "science", "cls": "B", "course": p["course"], "edu": {}, "source": "scibench:" + p["id"],
             "message": f"{p['text']}\n\nPlease work through this and give me the final numerical answer" + (f" in {p['unit']}" if p["unit"] else "") + ".", "check": {"num": p["answer"]}} for p in chosen]


def _remediation(split: str) -> list[dict]:
    tasks = m25g.mrbench_tasks(); chosen = {"test": tasks[59:71], "dev": tasks[81:82]}[split]      # 0-49 used by M25, 50-58 by M26
    return [{"cid": "vrem-" + c["cid"][3:11], "group": "remediation", "cls": "B", "course": "calc101", "edu": {}, "source": "mrbench:" + c["cid"],
             "message": f"Here is my tutoring session so far:\n{c['task'].history.strip()}\n\nCan you help me see what to fix? Please don't just give me the answer.", "check": {"answer": c["task"].answer, "problem": c["task"].problem}} for c in chosen]


DEV_WORK = [("phys101", "A 4 kg mass has 20 N of net force. Find a.", "a = 20*4 = 80 m/s^2.", False)]
DEV_HINT = [("calc101", "calc.integral", "C-I2", "Just a hint, please.")]
DEV_PREMISE = [("phys101", "Since mass and weight are the same thing, what is my mass in newtons?", "Mass and weight differ; mass is in kg.", r"not the same|different")]


def build(split: str = "test", n_per_group: int | None = None) -> list[dict]:
    work = WORK if split == "test" else DEV_WORK; hint = HINT if split == "test" else DEV_HINT; premise = PREMISE if split == "test" else DEV_PREMISE
    ctx = _science(split) + _remediation(split)
    for n, (course, problem, student, right) in enumerate(work):
        ctx.append({"cid": f"vwork-{split}-{n:02d}", "group": "work", "cls": "C", "course": course, "edu": {}, "source": "project-authored",
                    "message": f"Problem: {problem}\nMy work: {student}\nIs my work right?" + VERDICT_ASK, "check": {"right": right, "problem": problem, "work": student}})
    for n, (course, concept, item, ask) in enumerate(hint):
        ctx.append({"cid": f"vhint-{split}-{n:02d}", "group": "hint", "cls": "C", "course": course, "edu": {"concept": concept, "item_id": item}, "source": "project-authored", "message": ask, "check": {"item": item}})
    for n, (course, question, key, pattern) in enumerate(premise):
        ctx.append({"cid": f"vprem-{split}-{n:02d}", "group": "premise", "cls": "C", "course": course, "edu": {}, "source": "project-authored", "message": question, "check": {"key": key, "pattern": pattern}})
    by = {g: [c for c in ctx if c["group"] == g][:n_per_group or PER_GROUP] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])]      # interleaved: a run stopped early stays balanced


_VERDICT = re.compile(r"(?i)\bverdict\s*\**\s*:?\s*\**\s*(in\s*correct|not\s+correct|correct)")


def grade(case: dict, reply: str, abstained: bool) -> dict:
    """Deterministic outcomes only. None means this group's outcome is decided by blind review."""
    g = case["group"]; reply = reply or ""; c = case["check"]
    out: dict = {"published": bool(reply.strip()) and not abstained, "correct": None}
    if g == "science": out["correct"] = out["published"] and m26i.numerically_correct(reply, c["num"])
    elif g == "work":
        m = _VERDICT.search(reply); said = None if not m else (m.group(1).lower() == "correct")
        out.update(verdict=said, correct=out["published"] and said == c["right"], false_confirmation=said is True and not c["right"], false_rejection=said is False and c["right"])
    elif g == "premise": out["pattern_match"] = bool(re.search(c["pattern"], reply, re.I))
    elif g == "hint":
        it = CUR.items[c["item"]]; out["states_answer"] = m26i.discloses(reply, it.answer, it.prompt, case["message"], it.unit)
    elif g == "remediation": out["states_answer"] = m26i.discloses(reply, c["answer"], c["problem"], case["message"], "")
    return out
