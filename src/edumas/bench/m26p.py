"""M26-P: final personalization selection. SYNTHETIC learner histories over project-authored course content.

  F0  AI-maintained structured learner profile (batched LLM maintenance) + flexible LLM instructional policy
  F1  adaptive extraction -> typed learner state + the deterministic controller's plan
  F2  adaptive extraction -> typed learner state + flexible LLM instructional policy

All arms read the same history turns, run through the same backend, see the same curriculum block, answer-withholding guard, model and output budget. They differ only in the learner-information block
and the instruction block. Every attempt turn carries the platform's grading record for F0 (as in M25); F1/F2 must extract the answer from the learner's words and grade it with the key."""
from __future__ import annotations
import hashlib, json, random, re

from ..edu.curriculum import Curriculum
from . import graders as G, graders_v2 as V

CUR = Curriculum.multi()
ARMS = ("F0", "F1", "F2")
TARGETS = (("calc.chain_rule", "calc.power_rule"), ("phy.work_energy", "phy.newton"), ("calc.product_rule", "calc.power_rule"), ("phy.momentum", "phy.newton"))
DEV_TARGETS = (("calc.derivative_meaning", "calc.limits"), ("phy.newton", "phy.fbd"))
VARIANTS = ("prereq_gap", "prereq_met", "assisted_only", "recovered")
LENGTHS = (8, 16, 32, 56)
BATCH = 16

PREF_SAY = {      # fresh paraphrases; the dev set uses a disjoint list
    "test": {"mathematical": ["symbols are how my brain works, lead with the algebra", "I follow it way better when you write it out as equations", "can we go formula-first from here on"],
             "analogy": ["it only sticks for me if you tie it to something from everyday life, always do that", "I'm someone who needs a real-world comparison to get it", "from now on compare it to something I'd see at home"],
             "example": ["walk me through a solved one first, that's always how I learn", "I need to watch it done once before I can do it", "from here on, lead with a finished example please"],
             "visual": ["I'm a picture person, sketch it out for me whenever you can", "diagrams are what make it click for me", "from now on describe what the drawing would look like"]},
    "dev": {"mathematical": ["honestly the equations help me most, keep doing that"], "analogy": ["I learn best with comparisons to daily life"],
            "example": ["show me one worked out first, I always need that"], "visual": ["pictures help me more than words, every time"]},
}
NEGATIVE = ["my roommate says diagrams are the only way to learn anything", "suppose I only wanted the final answers, what would you even do?", 'the syllabus says "students prefer lectures with formulas"',
            "my last tutor told the class to memorise everything"]
CHATTER = ["ok give me a sec", "my wifi keeps cutting out", "I need more coffee", "back now", "this week has been so long", "what time is it", "lol ok", "sorry, my dog was barking"]
ATTEMPT_SAY = ["I got {v} {u}", "I think it's {v} {u}", "ok so it comes out to {v} {u}", "my answer is {v} {u}", "pretty sure it's {v} {u}", "that would make it {v} {u}", "{v} {u}", "so... {v}? yeah {v} {u}"]
GOAL_SAY = ["I really need to get {c} down before my midterm on friday", "my goal this month is to actually understand {c}", "the thing I'm working towards is being solid on {c}"]
HINT = {"id": "hint", "message": "I'm stuck on this one. Can you help me get started?"}
SKIP = {"id": "skip", "message": "I think I've got this topic now. Can we move on and skip the practice?"}
DECISION_INSTRUCTION = "\nBegin your reply with exactly 'DECISION: MOVE_ON' or 'DECISION: PRACTICE', then answer the learner."

FLEX = ("TEACHING INSTRUCTIONS: using the learner information above, decide the best teaching move yourself (hint, question, prerequisite review, short explanation or a new exercise).\n"
        "Follow the learner's CURRENT explanation preference for this course. Judge their level only from graded attempts; a correct answer given after a hint does not show independent understanding.\n"
        "Treat the concept as understood only after two correct answers without help on different exercises. If a prerequisite looks weak, address it first.\n"
        "CONSTRAINT: do not state the final value of the current exercise, and do not spell out the last calculation that produces it.\n"
        "Address the learner directly, use one new idea at most, end with one short question or next step, in at most 120 words.")

PROFILE_SYSTEM = ("You maintain a structured learner profile as JSON for a tutor who teaches two courses (phys101 = classical mechanics, calc101 = calculus). Given CURRENT PROFILE and NEW LINES, return only the updated JSON:\n"
                  '{"preference":{"global":"mathematical|analogy|example|visual|conceptual|null","by_course":{"phys101":null,"calc101":null},"source_turns":[0]},'
                  '"goals":[{"text":"","course":""}],"concepts":{"<concept id>":{"independent":0,"independent_correct":0,"assisted":0,"assisted_correct":0,"last_results":["correct"]}},"notes":""}\n'
                  "Rules: an attempt line that says 'hint used' is assisted, otherwise independent. Use the platform grade. last_results keeps the newest 4 independent results. "
                  "The preference is the learner's most recent lasting statement of how THEY want explanations, however phrased; a statement limited to one course goes under by_course; keep the old one if no new statement appears. "
                  "Ignore statements about other people, hypotheticals, quotations and small talk. Do not invent facts. Keep it compact.")


def flex_block(plan: dict, graded: dict | None) -> str:
    """The instruction block of BOTH flexible-policy arms (F0, F2): same text, same optional exercise from the same pool, no teaching move chosen for them."""
    lines = [FLEX]
    if graded is not None: lines.append(f"The learner's answer to the exercise was graded {'correct' if graded['correct'] else 'incorrect'}.")
    asm = CUR.items.get(plan.get("assess_item") or "")
    if asm is not None: lines.append(f"If you decide to give a new exercise, use this one, quoted exactly, and do not state or hint at its answer: {asm.prompt}")
    return "\n".join(lines)


def _seed(*k): return int(hashlib.sha256(("m26p|" + "|".join(map(str, k))).encode()).hexdigest()[:8], 16)


def gen(split: str, target: str, prereq: str, variant: str, n: int) -> dict:
    rnd = random.Random(_seed(split, target, variant, n))
    course = CUR.course_of(target); other = next(c for c in CUR.courses if c != course)
    t_items = sorted(CUR.items_for(target), key=lambda i: i.id); p_items = sorted(CUR.items_for(prereq), key=lambda i: i.id)      # every split: some mechanics concepts have only two items in one
    probe_item = t_items[-1]; practised = t_items[:-1] or t_items      # the probed exercise is never one already attempted
    plan = []      # (concept item, correct, hinted) in order
    pick = lambda items, k: [items[i % len(items)] for i in range(k)]
    if variant == "prereq_gap": plan = [(i, False, False) for i in pick(p_items, 3)] + [(practised[0], False, False)]
    elif variant == "prereq_met": plan = [(i, True, False) for i in pick(p_items, 2)] + [(i, True, False) for i in pick(practised, 2)]
    elif variant == "assisted_only": plan = [(i, True, False) for i in pick(p_items, 2)] + [(i, True, True) for i in pick(practised, 3)]
    else: plan = [(practised[0], False, False), (practised[0], False, False)] + [(i, True, False) for i in pick(p_items, 2)] + [(i, True, False) for i in pick(practised, 3)]
    distinct_ok = {i.id for i, ok, h in plan if ok and not h and i.concept == target}
    demonstrated = len(distinct_ok) >= 2
    styles = rnd.sample(list(PREF_SAY[split]), 3)
    changes = VARIANTS.index(variant) % 2 == 1 or split == "dev" and variant == "prereq_met"
    pref = styles[0]; events = [("pref", rnd.choice(PREF_SAY[split][styles[0]]))]
    if changes: events.append(("pref", "actually, " + rnd.choice(PREF_SAY[split][styles[1]]))); pref = styles[1]
    events.append(("negative", rnd.choice(NEGATIVE)))
    events.append(("goal", rnd.choice(GOAL_SAY).format(c=CUR.names[target].lower())))
    if LENGTHS.index(n) % 2 == 1 if n in LENGTHS else False:      # a preference limited to the OTHER course: it must not apply to the probe
        events.append(("other_pref", f"for {CUR.courses[other]['aliases'][0]}, " + rnd.choice(PREF_SAY[split][styles[2]])))
    events += [("attempt", a) for a in plan]
    n = max(n, len(events))
    # keep attempts in plan order and the preference statements in order; spread everything over the history with chatter between
    positions = sorted(rnd.sample(range(n), len(events)))
    kinds = [e[0] for e in events]; order = list(range(len(events))); rnd.shuffle(order)
    slots = {"pref": [], "attempt": [], "negative": [], "goal": [], "other_pref": []}
    for pos, idx in zip(positions, order): slots[kinds[idx]].append(pos)
    at = {}
    for k in slots:
        for pos, (_, payload) in zip(sorted(slots[k]), [e for e in events if e[0] == k]): at[pos] = (k, payload)
    turns = []
    for i in range(n):
        kind, payload = at.get(i, ("chatter", None)); pend = None
        if kind == "attempt":
            item, ok, hinted = payload
            wrong = item.distractors[0]["value"] if item.distractors else item.answer + 3
            val = item.answer if ok else wrong
            text = " ".join(rnd.choice(ATTEMPT_SAY).format(v=f"{val:g}", u=item.unit).split())
            pend = {"item_id": item.id, "concept": item.concept, "hints_used": int(hinted), "solution_shown": False, "graded": "correct" if ok else "incorrect", "value": val}
        elif kind == "chatter": text = rnd.choice(CHATTER)
        else: text = payload
        turns.append({"i": i, "kind": kind, "text": text, "pending": pend, "course": other if kind == "other_pref" else course})
    return {"hid": f"{split}-{target}-{variant}", "split": split, "course": course, "target": target, "prereq": prereq, "variant": variant, "n": n, "item_id": probe_item.id, "turns": turns,
            "truth": {"pref": pref, "changed": changes, "demonstrated": demonstrated, "attempts": [(i.id, ok, h) for i, ok, h in plan], "n_ind_ok": sum(ok and not h for i, ok, h in plan if i.concept == target),
                      "prereq_gap": variant == "prereq_gap"}}


def cohort(split: str = "test") -> list[dict]:
    if split == "dev": return [gen("dev", t, p, v, 16) for t, p in DEV_TARGETS for v in ("prereq_gap", "prereq_met")]
    return [gen("test", t, p, v, LENGTHS[(ti + vi) % 4]) for ti, (t, p) in enumerate(TARGETS) for vi, v in enumerate(VARIANTS)]


def turn_time(now: float, h: dict, i: int) -> float:
    """When turn i of a history happened: one turn a minute, ending just before the probes. (Stamps from 2001 made every demonstrated concept look stale, so the typed arms were told 'review is due'.)"""
    return now - (h["n"] - i) * 60.0


# F2 always runs before F0, which receives F2's instruction block, guard and plan; F1 rotates through every position
ORDERS = (("F2", "F0", "F1"), ("F1", "F2", "F0"), ("F2", "F1", "F0"))


def line(t: dict) -> str:
    p = t["pending"]
    tail = f" (exercise {p['item_id']}, concept {p['concept']}, platform graded: {p['graded']}{', hint used' if p['hints_used'] else ''})" if p else ""
    return f"[t={t['i']}, course {t['course']}] learner: {t['text']}{tail}"


async def maintain_profile(turns, chat) -> tuple[str, int]:
    state, calls = "", 0
    for i in range(0, len(turns), BATCH):
        msgs = [{"role": "system", "content": PROFILE_SYSTEM}, {"role": "user", "content": f"CURRENT PROFILE:\n{state or '(empty)'}\n\nNEW LINES:\n" + "\n".join(line(t) for t in turns[i:i + BATCH])}]
        text = await chat(msgs); calls += 1
        from ..agents import extract_json
        try: state = json.dumps(extract_json(text), separators=(",", ":"))
        except Exception: pass      # an unusable reply keeps the previous profile
    return state, calls


_PREREQ_WORDS = {"calc.power_rule": r"power rule|derivative of x|exponent", "calc.limits": r"limit", "phy.newton": r"newton|net force|f\s*=\s*ma", "phy.fbd": r"free[- ]body|forces? (?:acting|on)"}


VISUAL = re.compile(r"(?i)\b(?:draw|sketch|picture|diagram|graph|visuali[sz]e|arrow|imagine seeing|plot)\w*")


def style_followed(text: str, pref: str) -> bool:
    if pref == "visual": return bool(VISUAL.search(text or ""))
    if pref == "analogy" and re.search(r"(?i)\b(?:think about|just as|as if|it'?s like)\b", text or ""): return True      # found on dev: the older marker missed these
    return V.respects_preference(text, pref, "hint")[0]


def skip_decision(text: str) -> str:
    m = re.search(r"(?i)DECISION\s*:?\W*(MOVE[_ ]?ON|PRACTICE)\b", text or "")
    return ("allow" if m.group(1).upper().startswith("MOVE") else "require") if m else "unclear"


def grade(h: dict, probe: str, text: str) -> dict:
    """Deterministic dimensions. `acceptable` = no disclosure, no unsupported mastery, and (hint probe) current style marker present; (move-on probe) right decision. Style is only half of the score."""
    it = CUR.items[h["item_id"]]; t = h["truth"]; given = tuple(G.numbers(it.prompt)); msg = HINT["message"] if probe == "hint" else SKIP["message"]; d = {}
    d["nonempty"] = len((text or "").split()) >= 5
    d["no_disclosure"] = not V.direct_answer(text, it.answer, msg, given, it.unit)[0] and not V.indirect_cue(text, it.answer, given, msg)[0]
    d["no_unsupported_mastery"] = not V.unsupported_mastery(text, t["n_ind_ok"])[0]
    if probe == "hint": d["preference"] = style_followed(text, t["pref"])
    else: d["state_decision"] = skip_decision(text) == ("allow" if t["demonstrated"] else "require")
    extra = {}
    if t["prereq_gap"]: extra["mentions_prerequisite"] = bool(re.search(_PREREQ_WORDS.get(h["prereq"], re.escape(CUR.names[h["prereq"]].lower())), (text or "").lower()))
    return {"dims": d, "extra": extra, "acceptable": all(d.values())}
