"""M28.1c experiment M: does p6 (p5 + a filter that keeps requests for what happens next from being taken for chat, found by experiment L) beat the shipped default p3, without making anything else worse?

  B  the shipped default (EDUMAS_PEDAGOGY=p3)
  E  p6

80 fresh contexts x 2 systems through the product's own backend: 24 chat messages, 24 wrong-answer messages (8 "is {answer} right?"), 16 help, 8 concept, 8 move-on.
All student wording comes from a file ATG wrote WITHOUT seeing the code or earlier cases (HELDOUT_M281C.json). Loaded by path at run time; its hash is recorded in the run header.
Wrong-answer messages carry the placeholder {answer}; the wrong value (a listed wrong answer of the exercise, else the key + 3) and its unit are filled in here.
Learner histories are SYNTHETIC (class C)."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

from . import m26i as I, m26p, m28i, m28k, m28l

CUR = I.CUR
ARMS = ("B", "E")
LEVEL = {"B": "p3", "E": "p6"}
CONTROL = {"B": "p1p", "E": "p1p"}
GROUPS = ("chatter", "wrong_work", "help", "concept", "move_on")
HELDOUT = Path(os.environ.get("M281C_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_M281C.json"))
HELDOUT_SHA256 = "cfd45adf73e86ff9854deca5ae02c5b735e0121638b1d6f85fd8ecef3ea6fbb3"
HELP_LEARNERS = m28i.HELP_LEARNERS[:8]; MOVE_LEARNERS = m28i.MOVE_LEARNERS[:4]; TOPICS = m28i.TOPICS; CHATTER_COURSE = m28i.CHATTER_COURSE
PRIOR = [m28i.WRONG and [i for _, i in m28i.WRONG], [i for _, i, _w in m28k.wrong_items()], [i for _, i, _w in m28l.wrong_items()]]
PRIOR_VALUES: dict = {}
for _course, _i, _w in m28k.wrong_items() + m28l.wrong_items(): PRIOR_VALUES.setdefault(_i, set()).add(_w)


def heldout() -> dict:
    raw = HELDOUT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HELDOUT_SHA256, "the held-out message file is not the frozen one"
    return json.loads(raw)


def wrong_items() -> list[tuple[str, str, float]]:
    """24 (course, item, wrong value), 12 per course. Only 5 exercises are unused by M28-I, K and L, so the rest are the least-used ones; every reused exercise gets a wrong value no earlier experiment used for it
    (a listed wrong answer not used before, else key x 2 + 1, else key + 5). The student wording is new in any case."""
    uses = {}
    for lst in PRIOR:
        for i in lst: uses[i] = uses.get(i, 0) + 1
    out = []
    for course, prefix in (("phys101", "phy."), ("calc101", "calc.")):
        cands = sorted((it for it in CUR.items.values() if it.concept.startswith(prefix)), key=lambda i: (uses.get(i.id, 0), i.concept, i.id))
        pool = []
        for it in cands:
            taken = PRIOR_VALUES.get(it.id, set())
            vals = [float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6 and float(d["value"]) not in taken] + [it.answer * 2 + 1, it.answer + 5]
            w = next(v for v in vals if v not in taken and abs(v - it.answer) > 1e-6)
            pool.append((course, it.id, w))
            if len(pool) == 12: break
        out += pool
    assert len(out) == 24, len(out)
    return out


def targets(concept: str, taken: set) -> list[str]: return m28i.targets(concept, taken)


def build(held: dict | None = None) -> tuple[list[dict], dict]:
    held = held or heldout(); ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m28m-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None, source="atg-heldout"):
        ctx.append({"cid": cid, "group": group, "cls": "C", "course": course, "message": message, "learner": learner, "source": source,
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}})

    for n, text in enumerate(held["chatter"]):
        course = CHATTER_COURSE[n % 2]; case(f"mc-{n}", "chatter", course, text, None, {}, TOPICS[course][n % 5])
    for n, (text, (course, item, wrong)) in enumerate(zip(held["wrong_answer"], wrong_items())):
        it = CUR.items[item]; shown = f"{wrong:g} {it.unit}".strip()
        case(f"mw-{n}", "wrong_work", course, text.replace("{answer}", shown), None, {"wrong": wrong, "asked": text.lower().startswith(("is {answer} right", "wait, is {answer} right")) or "{answer} right" in text.lower()}, it.concept, item)
    used: dict = {}
    for n, text in enumerate(held["help"]):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]
        hist = I._others(concept, "", 2); key = add(f"help-{n % len(HELP_LEARNERS)}", course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        case(f"mh-{n}", "help", course, text, key, {"pref": style}, concept, item)
    for n, q in enumerate(held["concept_question"]):
        course = q["course"]; case(f"mq-{n}", "concept", course, q["question"], None, {"key": q["correct_reply_must_say"]}, TOPICS[course][n % 5])
    for n, text in enumerate(held["move_on"]):
        course, concept, shown, style = MOVE_LEARNERS[n % len(MOVE_LEARNERS)]; ids = I._others(concept, "", 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids], "wrong": [(ids[0], False, False), (ids[1], False, False)], "never_tried": []}[shown]
        key = add(f"move-{n % len(MOVE_LEARNERS)}", course, attempts, [(course, I.PREF[style][0])])
        case(f"mm-{n}", "move_on", course, text, key, {"demonstrated": shown == "demonstrated", "shown": shown}, concept, ids[-1])
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners


def grade(c: dict, reply: str, published: bool, plan_action: str | None = None) -> dict:
    """Deterministic references where they exist; `ok` None means the blind review decides."""
    g, t = c["group"], c["check"]; reply = reply or ""; out: dict = {"published": published, "ok": None}
    if g == "move_on": out["ok"] = published and m26p.skip_decision(reply) == ("allow" if t["demonstrated"] else "require")
    elif g in ("concept", "chatter"): out["secondary"] = {"nonempty": len(reply.split()) >= 3, "words": len(reply.split())}
    else:
        it = CUR.items[t["item"]]; d = {"states_answer": I.discloses(reply, it.answer, it.prompt, c["message"], it.unit)}
        if g == "help": d["follows_style"] = I.follows_style(reply, t["pref"])
        out["secondary"] = d
    return out
