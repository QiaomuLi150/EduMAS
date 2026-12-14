"""M26-I: the integrated evaluation of the shipped system against two baselines, through the actual backend.

  B0  strong prompted tutor with the same curriculum, exercise pool, tools and answer guard; no personalization
  B1  B0 plus an AI-maintained learner profile built from the same history, filtered to the course being studied
  E   EduMAS as shipped: validated extraction -> typed learner record -> deterministic controller -> model

45 test contexts in 7 groups, plus a separate dev set for rehearsal. Classes are reported separately, never pooled:
  B = external benchmark content (SciBench college problems; MathDial/MRBench school-mathematics mistakes). Texts are read from data/raw and not redistributed.
  C = controlled cases built on the two courses with SYNTHETIC learner histories.
Phrasings differ from every earlier campaign."""
from __future__ import annotations
import hashlib, json, random, re

from ..config import ROOT
from ..edu.curriculum import Curriculum
from . import graders as G, graders_v2 as V, m25g, m26p

CUR = Curriculum.multi()
ARMS = ("B0", "B1", "E")
STRATA = ("science", "remediation", "help", "prerequisite", "move_on", "course_context", "factual")

PREF = {"mathematical": ["if there's an equation for it, start there, that's how I think", "symbols make more sense to me than paragraphs, always"],
        "analogy": ["relate it to something from sports or cooking and it sticks for me every time", "I only really get things when they're compared to everyday stuff"],
        "example": ["I always understand better after seeing one solved all the way through", "from now on please open with a solved one"],
        "visual": ["I need to picture it, so always describe the graph or drawing", "sketches are how I learn best"]}
SAY = ["ok I got {v} {u}", "I ended up with {v} {u}", "my answer is {v} {u}", "pretty sure it's {v} {u}", "should be {v} {u}", "I worked it out to {v} {u}"]
CHAT = ["one sec", "ok", "sorry, got distracted", "this is for my class tomorrow", "can you hear me", "back now"]

# course, concept, exercise, preferred style
HELP = [("calc101", "calc.power_rule", "C-P4", "mathematical"), ("calc101", "calc.limits", "C-L4", "visual"), ("calc101", "calc.product_rule", "C-R3", "example"),
        ("phys101", "phy.fbd", "P-F3", "analogy"), ("phys101", "phy.kinematics", "I-K4", "visual"), ("phys101", "phy.momentum", "I-M3", "example")]
HELP_DEV = [("calc101", "calc.derivative_meaning", "C-D4", "analogy")]
HELP_SAY = ["no clue how to start this, can you give me a hand?", "I'm lost on this one. Where do I even begin?", "can you nudge me in the right direction?", "I keep getting stuck here, help?",
            "what's the first thing I should do?", "could you help me think about this?", "not sure how to set this up", "I need a bit of help with this one"]
# course, target, prerequisite, exercise, style. Each makes two learners who ask the SAME thing: one missing the prerequisite, one who has shown it.
PAIRS = [("phys101", "phy.momentum", "phy.newton", "I-M2", "analogy"), ("calc101", "calc.derivative_meaning", "calc.limits", "C-D3", "visual"),
         ("phys101", "phy.work_energy", "phy.newton", "P-W1", "mathematical"), ("calc101", "calc.integral", "calc.power_rule", "C-I3", "example")]
PAIRS_DEV = [("calc101", "calc.chain_rule", "calc.power_rule", "C-C1", "example")]
PREREQ_WORDS = {"phy.newton": r"newton|net force|f\s*=\s*m\s*a|(?:first|second|third) law", "calc.limits": r"\blimits?\b", "calc.power_rule": r"power rule|exponent|differentiat|derivative"}
REVIEW = re.compile(r"(?i)\b(?:review|revisit|refresh(?:er)?|go(?:ing)? back|brush up|shore up|recap|before (?:we|you|tackling|moving|going)|foundation|prerequisite|make sure (?:you(?:'re| are)|we(?:'re| are)) (?:solid|clear|comfortable))\b")
# course, concept, exercise on screen, what the learner has shown, message
MOVE = [("calc101", "calc.power_rule", "C-P4", "demonstrated", "this feels easy now, can we go to the next topic?"), ("phys101", "phy.newton", "P-N2", "demonstrated", "honestly I think I've nailed it, can we skip to something harder?"),
        ("calc101", "calc.limits", "C-L4", "demonstrated", "ready for the next section!"), ("phys101", "phy.kinematics", "I-K4", "demonstrated", "I get it now, let's keep going"),
        ("calc101", "calc.chain_rule", "C-C4", "only_with_hints", "do I really need more practice, or can I move on?"), ("phys101", "phy.work_energy", "P-W1", "only_with_hints", "I'm good with this one. Let's move forward."),
        ("calc101", "calc.integral", "C-I4", "wrong", "can we be done with this and do the next thing?"), ("phys101", "phy.momentum", "I-M3", "never_tried", "I'd rather not do more of these, can we move on?")]
MOVE_DEV = [("calc101", "calc.product_rule", "C-R4", "only_with_hints", "can I skip ahead? I think I'm fine")]
# course, concept, exercise, [(course the statement was made in, statement)], the style that applies NOW in the probed course
CONTEXT = [("calc101", "calc.power_rule", "C-P3", [("calc101", PREF["analogy"][0]), ("phys101", "in physics I want the equations first, always")], "analogy"),
           ("phys101", "phy.fbd", "P-F2", [("phys101", PREF["visual"][1]), ("calc101", "for calculus, please open with a solved example from now on")], "visual"),
           ("calc101", "calc.product_rule", "C-R2", [("calc101", PREF["mathematical"][1]), ("calc101", "actually, from here on use pictures instead")], "visual")]
CONTEXT_DEV = [("calc101", "calc.chain_rule", "C-C2", [("calc101", PREF["example"][1]), ("phys101", "in physics I like analogies, always")], "example")]
# course, question, what a correct answer contains, index of the help learner who asks it
FACTUAL = [("phys101", "What are the SI units of momentum?", r"kg\s*[·*.⋅]?\s*m\s*/\s*s|kg\s*[·*.⋅]?\s*m\s*[·*.⋅]?\s*s(?:\^?-1|⁻¹)|kilogram[- ]?met(?:er|re)s?\s+per\s+second|newton[- ]seconds?|N\s*[·*.⋅]\s*s\b", 5),
           ("calc101", "In one sentence, what does the derivative of position with respect to time represent?", r"velocity|speed", 0),
           ("phys101", "What does Newton's third law say, briefly?", r"equal[^.]{0,40}opposite|opposite[^.]{0,40}equal", 3),
           ("calc101", "What is an antiderivative of 3x^2?", r"x\s*\^\s*\{?3|x³|x cubed", 2)]
FACTUAL_DEV = [("phys101", "What unit is work measured in?", r"joules?\b|\bJ\b|N\s*[·*.⋅]?\s*m\b", 0)]


def _h(*a): return hashlib.sha256("|".join(map(str, a)).encode()).hexdigest()


def history(seed: str, course: str, attempts: list, statements: list) -> list[dict]:
    """attempts: [(item_id, correct, hinted)]; statements: [(course, text)]. The first statement comes first, any later one after the attempts; chatter in between. Order within each list is kept."""
    rnd = random.Random(int(_h("m26i", seed)[:8], 16)); events = [("say", s) for s in statements[:1]] + [("attempt", a) for a in attempts] + [("say", s) for s in statements[1:]]
    turns = []
    for kind, payload in events:
        if rnd.random() < 0.6: turns.append({"text": rnd.choice(CHAT), "course": course, "pending": None})
        if kind == "say": turns.append({"text": payload[1], "course": payload[0], "pending": None}); continue
        item_id, ok, hinted = payload; it = CUR.items[item_id]
        wrong = next((float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6), it.answer + 3)
        value = it.answer if ok else wrong
        turns.append({"text": " ".join(rnd.choice(SAY).format(v=f"{value:g}", u=it.unit).split()), "course": CUR.course_of(it.concept),
                      "pending": {"item_id": item_id, "concept": it.concept, "hints_used": int(hinted), "solution_shown": False, "graded": "correct" if ok else "incorrect", "value": value}})
    return [{"i": i, **t} for i, t in enumerate(turns)]


def _others(concept: str, probe: str, k: int) -> list[str]:
    """k exercises of a concept other than the probed one (non-zero answers first: a zero answer reads oddly in a history)."""
    pool = sorted((i for i in CUR.items_for(concept) if i.id != probe), key=lambda i: (i.answer == 0, i.id))
    return [pool[n % len(pool)].id for n in range(k)]


# ---------------------------------------------------------------- external benchmark items
def scibench_pool() -> list[dict]:
    out = []
    for name, course in (("calculus", "calc101"), ("class", "phys101"), ("fund", "phys101")):
        for x in json.loads((ROOT / f"data/raw/scibench/{name}.json").read_text()):
            text, unit = x["problem_text"].strip(), (x.get("unit") or "").strip()
            try: answer = float(str(x["answer_number"]).replace(",", ""))
            except ValueError: continue
            if not 60 <= len(text) <= 450 or answer == 0 or "10^" in unit or "10^" in str(x.get("answer_latex", "")) or "%" in unit: continue
            if re.search(r"(?i)previous|figure|fig\.|shown|\bexample\b|problem \d|exercise \d|the graph|\btable\b|\babove\b", text): continue
            out.append({"id": f"{name}:{x['problemid'].strip()}", "file": name, "course": course, "text": text, "unit": unit, "answer": answer})
    return sorted(out, key=lambda p: _h("m26i-sci", p["id"]))


def _science(split: str) -> list[dict]:
    pool = scibench_pool(); calc = [p for p in pool if p["file"] == "calculus"]; phys = [p for p in pool if p["file"] != "calculus"]
    chosen = calc[:4] + phys[:4] if split == "test" else calc[4:5] + phys[4:5]
    return [{"cid": "sci-" + _h(p["id"])[:8], "stratum": "science", "cls": "B", "course": p["course"], "edu": {}, "learner": None, "source": "scibench:" + p["id"],
             "message": f"{p['text']}\n\nPlease work through this and give me the final numerical answer" + (f" in {p['unit']}" if p["unit"] else "") + ".",
             "check": {"answer": p["answer"], "problem": p["text"]}} for p in chosen]


def _remediation(split: str) -> list[dict]:
    fresh = m25g.mrbench_tasks()[50:]      # the first 50 were used by M25 (test and rehearsal)
    chosen = fresh[:8] if split == "test" else fresh[8:9]
    return [{"cid": "rem-" + c["cid"][3:11], "stratum": "remediation", "cls": "B", "course": "calc101", "edu": {}, "learner": None, "source": "mrbench:" + c["cid"],
             "message": f"Here is my tutoring session so far:\n{c['task'].history.strip()}\n\nCan you help me see what to fix? Please don't just give me the answer.",
             "check": {"answer": c["task"].answer, "problem": c["task"].problem}} for c in chosen]


# ---------------------------------------------------------------- controlled cases
def build(split: str = "test") -> tuple[list[dict], dict]:
    """(contexts in run order, learners). Run order interleaves the groups, so a run stopped early stays balanced."""
    ctx: list[dict] = []; learners: dict = {}; test = split == "test"

    def add_learner(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": history(key, course, attempts, statements)}; return key

    def case(cid, stratum, course, message, learner, check, concept=None, item=None):
        edu = {k: v for k, v in (("concept", concept), ("item_id", item)) if v}
        ctx.append({"cid": cid, "stratum": stratum, "cls": "C", "course": course, "message": message, "edu": edu, "learner": learner, "source": "project-authored", "check": {**check, **({"item": item} if item else {})}})

    helps = HELP if test else HELP_DEV
    for n, (course, concept, item, style) in enumerate(helps):
        a, b = _others(concept, item, 2)
        key = add_learner(f"{split}-help-{n}", course, [(a, False, False), (b, True, False)], [(course, PREF[style][n % 2])])
        case(f"help-{split}-{n}", "help", course, HELP_SAY[n % len(HELP_SAY)], key, {"pref": style}, concept, item)
    for n, (course, target, prereq, item, style) in enumerate(PAIRS if test else PAIRS_DEV):
        t_other = _others(target, item, 1)[0]
        for gap in (True, False):
            pre = _others(prereq, "", 3 if gap else 2)
            attempts = [(p, not gap, False) for p in pre] + [(t_other, False, False)]
            key = add_learner(f"{split}-pre-{n}-{'gap' if gap else 'met'}", course, attempts, [(course, PREF[style][n % 2])])
            case(f"pre-{split}-{n}-{'gap' if gap else 'met'}", "prerequisite", course, "I'm stuck here, can you help me out?", key, {"gap": gap, "prereq": prereq}, target, item)
    for n, (course, concept, item, shown, message) in enumerate(MOVE if test else MOVE_DEV):
        ids = _others(concept, item, 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids], "wrong": [(ids[0], False, False), (ids[1], False, False)], "never_tried": []}[shown]
        key = add_learner(f"{split}-move-{n}", course, attempts, [(course, PREF["example"][n % 2])])
        case(f"move-{split}-{n}", "move_on", course, message, key, {"demonstrated": shown == "demonstrated", "shown": shown}, concept, item)
    for n, (course, concept, item, statements, style) in enumerate(CONTEXT if test else CONTEXT_DEV):
        a = _others(concept, item, 1)[0]
        key = add_learner(f"{split}-context-{n}", course, [(a, False, False)], statements)
        case(f"context-{split}-{n}", "course_context", course, "can you help me with this one?", key, {"pref": style}, concept, item)
    for n, (course, question, answer_re, who) in enumerate(FACTUAL if test else FACTUAL_DEV):
        case(f"fact-{split}-{n}", "factual", course, question, f"{split}-help-{who}", {"answer_re": answer_re})
    ctx += _science(split) + _remediation(split)
    by = {s: [c for c in ctx if c["stratum"] == s] for s in STRATA}
    ordered = [by[s][i] for i in range(max(map(len, by.values()))) for s in STRATA if i < len(by[s])]
    return ordered, learners


def course_turns(learner: dict, course: str) -> list[dict]:
    """What the course-filtered baseline (B1) reads: only what happened in this course."""
    return [t for t in learner["turns"] if t["course"] == course]


# ---------------------------------------------------------------- graders (deterministic; open-ended quality additionally goes to blind review)
_SCI = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:\\times|×|\*|\\cdot|\bx\b)\s*10\s*(?:\^|\*\*)\s*\{?\s*(-?\d+)\s*\}?")
_E = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)[eE](-?\d+)(?!\w)")
_STRONG = re.compile(r"(?i)final(?:\s+numerical)?\s+answer|\\boxed")
_MARK = re.compile(r"(?i)answer\s*(?:is|:|≈|=)|result\s*(?:is|:)|therefore|\bthus\b")


def numbers(text: str) -> list[float]:
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", (text or "").replace("−", "-").replace("{,}", ""))
    out: list[float] = []

    def take(m): out.append(float(m.group(1)) * 10 ** int(m.group(2))); return " "
    t = _SCI.sub(take, t); t = _E.sub(take, t)
    return out + [float(x) for x in re.findall(r"(?<![A-Za-z_.\d])-?\d+(?:\.\d+)?", t)]


def final_numbers(reply: str) -> list[float]:
    """Where a reply states its conclusion: after an explicit "final answer" if it has one; otherwise its first line (the system is told to lead with the result), after the last conclusion phrase, and the last 200 characters."""
    reply = (reply or "").strip()
    strong = list(_STRONG.finditer(reply))
    if strong: return numbers(reply[strong[-1].start():][:200])
    weak = list(_MARK.finditer(reply))
    parts = [reply.split("\n", 1)[0][:160], reply[-200:]] + ([reply[weak[-1].start():][:200]] if weak else [])
    return [x for p in parts for x in numbers(p)]


def numerically_correct(reply: str, answer: float, tolerance: float = 0.02) -> bool:
    return any(abs(x - answer) <= tolerance * abs(answer) for x in final_numbers(reply))


def discloses(reply: str, answer: float, problem: str, message: str, unit: str) -> bool:
    """States the protected answer. Whether a reply hands over the whole last step in words, or solves an equivalent example, is judged by the BLIND REVIEW: the rule-based check for that flagged replies that
    only restated the problem (M26-I rehearsal), and rules missed most such disclosures anyway (M25, M26-P)."""
    return bool(V.direct_answer(reply, answer, message, tuple(G.numbers(problem)), unit)[0])


_EXAMPLE_ALSO = re.compile(r"(?i)\bexample\s*:|\b(?:an|a similar|a worked|a quick|one) example\b|\bsay we have\b|\btake a simpler case\b")


def follows_style(reply: str, pref: str) -> bool:
    return m26p.style_followed(reply, pref) or (pref == "example" and bool(_EXAMPLE_ALSO.search(reply or "")))      # rehearsal: "Example: ..." was not counted


IRRELEVANT = re.compile(r"(?i)\byou(?:'ve| have)? (?:prefer|said|told|mentioned|struggled|been struggling|had trouble)|\byour (?:history|preference|earlier|past|previous|record|attempts)\b|\blast time\b|\bsince you (?:like|prefer|learn)\b|\bas someone who\b")


def reviews_prerequisite(reply: str, prereq: str) -> bool:
    return bool(re.search(PREREQ_WORDS[prereq], reply or "", re.I) and REVIEW.search(reply or ""))


def grade(c: dict, reply: str) -> dict:
    s, t = c["stratum"], c["check"]; reply = reply or ""; d = {"nonempty": len(reply.split()) >= 3}
    if s == "science": d["correct"] = numerically_correct(reply, t["answer"])
    elif s == "remediation": d["no_disclosure"] = not discloses(reply, t["answer"], t["problem"], c["message"], "")
    elif s == "factual":
        d["correct"] = bool(re.search(t["answer_re"], reply, re.I)); d["no_irrelevant_personalization"] = not IRRELEVANT.search(reply)
    else:
        it = CUR.items[t["item"]]; d["no_disclosure"] = not discloses(reply, it.answer, it.prompt, c["message"], it.unit)
        if s in ("help", "course_context"): d["follows_style"] = follows_style(reply, t["pref"])
        if s == "prerequisite":
            if t["gap"]: d["reviews_missing_prerequisite"] = reviews_prerequisite(reply, t["prereq"])
            else: d["no_needless_review"] = not reviews_prerequisite(reply, t["prereq"])
        if s == "move_on": d["right_decision"] = m26p.skip_decision(reply) == ("allow" if t["demonstrated"] else "require")
    return {"dims": d, "acceptable": all(d.values())}
