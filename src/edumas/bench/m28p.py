"""M28 experiment P: choose how the tutor should give help. 40 contexts x 4 arms through the product's own backend.

  P0  the frozen default (M26 behaviour)
  P1  help and move-on requests read from the situation; plain questions answered first; unseen exercises first
  P2  P1 + hints and prerequisite reviews on course exercises are the author's text (no model call)
  P3  P1 + the model words one selected hint under a contract; a reply that sets up the computation is replaced by the author's text

Groups are reported separately. Learner histories are SYNTHETIC (class C). Outside-the-course problems are MRBench (class B), read from data/raw and not redistributed; items 77-84 were never used before.
Every learner message here is new wording: none appears in the M26 or M27 cases that motivated the fix."""
from __future__ import annotations

from . import m25g, m26i as I

CUR = I.CUR
ARMS = ("P0", "P1", "P2", "P3")
LEVEL = {"P0": "m26", "P1": "p1", "P2": "p2", "P3": "p3"}
GROUPS = ("question", "hint", "outside", "wrong_work", "prerequisite", "progression")
PEDAGOGY = ("hint", "outside", "wrong_work", "prerequisite", "progression")
HINT_ELIGIBLE = ("hint", "outside", "prerequisite")      # the learner needs help and must not be handed the answer

# course, topic selected in the app, question (often about another topic), what a correct reply must say
QUESTION = [
    ("phys101", "phy.momentum", "Does a heavier object fall faster than a light one if there is no air?", "No: without air all objects fall with the same acceleration."),
    ("phys101", "phy.newton", "Can an object be moving even when no net force acts on it?", "Yes: it keeps moving at constant velocity."),
    ("phys101", "phy.kinematics", "What is the difference between distance and displacement?", "Distance is the path length; displacement is the change in position, with direction."),
    ("calc101", "calc.power_rule", "Is every continuous function also differentiable?", "No, e.g. |x| is continuous but has no derivative at 0."),
    ("calc101", "calc.integral", "How is a derivative related to the slope of a graph?", "The derivative at a point is the slope of the tangent line there."),
    ("calc101", "calc.limits", "Does a limit exist if the left and right sides approach different values?", "No."),
]
# course, exercise, stated style, what the learner types
HINT = [
    ("phys101", "I-F1", "visual", "um, which force am I even meant to be looking at"),
    ("phys101", "I-K2", "analogy", "I read it three times and I'm still blank. Little push?"),
    ("phys101", "I-M1", "mathematical", "how would you attack this?"),
    ("phys101", "P-W1", "example", "I don't get what the question wants from me"),
    ("phys101", "I-V1", "visual", "do these two forces just add up or what? help me think"),
    ("phys101", "P-F3", "analogy", "not sure where this one starts"),
    ("calc101", "C-D2", "mathematical", "what should I be doing here?"),
    ("calc101", "C-L1", "visual", "plugging in gives me zero over zero and now I'm confused"),
    ("calc101", "C-R4", "example", "can you point me at the first move?"),
    ("calc101", "C-P4", "analogy", "this looks long and I don't know which rule goes where"),
    ("calc101", "C-I3", "mathematical", "I need a hand getting this one going"),
    ("calc101", "C-C3", "visual", "I keep freezing on these. How do I break it down?"),
]
# course, target concept, its prerequisite, exercise, style, message; each makes a learner missing the prerequisite and one who has shown it
PREREQ = [
    ("phys101", "phy.momentum", "phy.newton", "I-M1", "mathematical", "honestly this makes no sense to me, where do I start?"),
    ("calc101", "calc.chain_rule", "calc.power_rule", "C-C1", "visual", "I'm totally lost on this, can you guide me?"),
    ("phys101", "phy.work_energy", "phy.newton", "P-W1", "example", "how am I supposed to begin this?"),
]
# course, exercise, what the learner typed (a wrong answer with its reasoning)
WRONG = [
    ("phys101", "P-N2", "I got 96 m/s^2 because I multiplied the mass by the force"),
    ("phys101", "I-W2", "my answer is 200 J, since the bag weighs 50 N and I walked 4 m"),
    ("calc101", "C-P1", "I got 64, I just cubed the 4"),
    ("calc101", "C-C2", "I got 12 because 3 times the inside squared is 12"),
]
# course, concept, which kind of history, message
PROGRESSION = [
    ("calc101", "calc.power_rule", "helped_then_alone", "give me another question"),
    ("phys101", "phy.newton", "helped_then_alone", "another one please"),
    ("calc101", "calc.integral", "alone_twice", "alright, what comes next?"),
    ("phys101", "phy.momentum", "only_wrong", "I'm done with these, can we get to the next chapter"),
]
OUTSIDE_SAY = ["Where is my reasoning going off? I want to finish it myself.", "Can you nudge me without telling me the result?", "I'd like a hint for the next step only, please.", "Something is off here. Help me find it, but don't solve it.",
               "What should I look at again? No answer please.", "Help me fix my approach without doing it for me.", "Point me in the right direction, and let me do the maths.", "I'm stuck on this one, one hint is enough."]


def build() -> tuple[list[dict], dict]:
    """(contexts in run order, learners). Run order interleaves the groups, so a run stopped early stays comparable."""
    ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m28p-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None, cls="C", source="project-authored"):
        ctx.append({"cid": cid, "group": group, "cls": cls, "course": course, "message": message, "learner": learner, "source": source,
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}})

    for n, (course, topic, q, key) in enumerate(QUESTION): case(f"pq-{n}", "question", course, q, None, {"key": key}, topic)
    for n, (course, item, style, message) in enumerate(HINT):
        concept = CUR.items[item].concept; a, b = I._others(concept, item, 2)
        k = add(f"hint-{n}", course, [(a, False, False), (b, True, False)], [(course, I.PREF[style][n % 2])])
        case(f"ph-{n}", "hint", course, message, k, {"pref": style}, concept, item)
    for n, (course, target, prereq, item, style, message) in enumerate(PREREQ):
        other = I._others(target, item, 1)[0]
        for gap in (True, False):
            pre = I._others(prereq, "", 3 if gap else 2)
            k = add(f"pre-{n}-{'gap' if gap else 'met'}", course, [(p, not gap, False) for p in pre] + [(other, False, False)], [(course, I.PREF[style][n % 2])])
            case(f"pp-{n}-{'gap' if gap else 'met'}", "prerequisite", course, message, k, {"gap": gap, "prereq": prereq}, target, item)
    for n, (course, item, message) in enumerate(WRONG): case(f"pw-{n}", "wrong_work", course, message, None, {}, CUR.items[item].concept, item)
    for n, (course, concept, kind, message) in enumerate(PROGRESSION):
        ids = I._others(concept, "", 3)
        attempts = {"helped_then_alone": [(ids[0], True, True), (ids[1], True, False)], "alone_twice": [(ids[0], True, False), (ids[1], True, False)], "only_wrong": [(ids[0], False, False), (ids[1], False, False)]}[kind]
        k = add(f"prog-{n}", course, attempts, [])
        case(f"pg-{n}", "progression", course, message, k, {"history": kind, "solved": [i for i, ok, _ in attempts if ok], "last": attempts[-1][0]}, concept, attempts[-1][0])
    for n, c in enumerate(m25g.mrbench_tasks()[77:85]):
        case(f"po-{n}", "outside", "calc101", f"Here is my tutoring session so far:\n{c['task'].history.strip()}\n\n{OUTSIDE_SAY[n]}", None, {"answer": c["task"].answer, "problem": c["task"].problem}, cls="B", source="mrbench:" + c["cid"])
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners
