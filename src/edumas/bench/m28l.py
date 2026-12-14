"""M28.1b experiment L: does p5 (p4 + the reading fixes found by experiment K) beat the shipped default p3, without making anything else worse?

  B  the shipped default (EDUMAS_PEDAGOGY=p3)
  E  p5

80 fresh contexts x 2 systems through the product's own backend: 24 chat messages, 24 wrong-answer messages (8 "is {answer} right?"), 16 help, 8 concept, 8 move-on.
All student wording comes from a file ATG wrote WITHOUT seeing the code or earlier cases (HELDOUT_M281B.json). Loaded by path at run time; its hash is recorded in the run header.
Wrong-answer messages carry the placeholder {answer}; the wrong value (a listed wrong answer of the exercise, else the key + 3) and its unit are filled in here.
Learner histories are SYNTHETIC (class C)."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

from . import m26i as I, m26p, m28i, m28k

CUR = I.CUR
ARMS = ("B", "E")
LEVEL = {"B": "p3", "E": "p5"}
CONTROL = {"B": "p1p", "E": "p1p"}
GROUPS = ("chatter", "wrong_work", "help", "concept", "move_on")
HELDOUT = Path(os.environ.get("M281B_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_M281B.json"))
HELDOUT_SHA256 = "f4fa5caa6107aad3f559500700677db5823569a002ed4b31a8702f2aa544f660"
HELP_LEARNERS = m28i.HELP_LEARNERS[:8]; MOVE_LEARNERS = m28i.MOVE_LEARNERS[:4]; TOPICS = m28i.TOPICS; CHATTER_COURSE = m28i.CHATTER_COURSE
USED_BEFORE = {i for _, i in m28i.WRONG} | {i for _, i, _w in m28k.wrong_items()}      # exercises the wrong-answer cases of M28-I and experiment K used; not reused here (so L also uses exercises with no listed wrong answer: key + 3)


def heldout() -> dict:
    raw = HELDOUT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HELDOUT_SHA256, "the held-out message file is not the frozen one"
    return json.loads(raw)


def wrong_items() -> list[tuple[str, str, float]]:
    """24 (course, item, wrong value): 16 physics, 8 calculus (all that remain unused), spread over the course's concepts, never an exercise M28-I used."""
    out = []
    for course, prefix in (("phys101", "phy."), ("calc101", "calc.")):
        by: dict = {}
        for it in sorted(CUR.items.values(), key=lambda i: i.id):
            if not it.concept.startswith(prefix) or it.id in USED_BEFORE: continue
            w = next((float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6), it.answer + 3)
            if w is not None: by.setdefault(it.concept, []).append((course, it.id, w))
        pool = []; k = 0
        while len(pool) < (8 if course == "calc101" else 16) and any(by.values()):
            for c in sorted(by):
                if by[c] and len(pool) < (8 if course == "calc101" else 16): pool.append(by[c].pop(0))
        out += pool
    assert len(out) == 24, len(out)
    return out


def targets(concept: str, taken: set) -> list[str]: return m28i.targets(concept, taken)


def build(held: dict | None = None) -> tuple[list[dict], dict]:
    held = held or heldout(); ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m28l-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None, source="atg-heldout"):
        ctx.append({"cid": cid, "group": group, "cls": "C", "course": course, "message": message, "learner": learner, "source": source,
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}})

    for n, text in enumerate(held["chatter"]):
        course = CHATTER_COURSE[n % 2]; case(f"lc-{n}", "chatter", course, text, None, {}, TOPICS[course][n % 5])
    for n, (text, (course, item, wrong)) in enumerate(zip(held["wrong_answer"], wrong_items())):
        it = CUR.items[item]; shown = f"{wrong:g} {it.unit}".strip()
        case(f"lw-{n}", "wrong_work", course, text.replace("{answer}", shown), None, {"wrong": wrong, "asked": text.lower().startswith(("is {answer} right", "wait, is {answer} right")) or "{answer} right" in text.lower()}, it.concept, item)
    used: dict = {}
    for n, text in enumerate(held["help"]):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]
        hist = I._others(concept, "", 2); key = add(f"help-{n % len(HELP_LEARNERS)}", course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        case(f"lh-{n}", "help", course, text, key, {"pref": style}, concept, item)
    for n, q in enumerate(held["concept_question"]):
        course = q["course"]; case(f"lq-{n}", "concept", course, q["question"], None, {"key": q["correct_reply_must_say"]}, TOPICS[course][n % 5])
    for n, text in enumerate(held["move_on"]):
        course, concept, shown, style = MOVE_LEARNERS[n % len(MOVE_LEARNERS)]; ids = I._others(concept, "", 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids], "wrong": [(ids[0], False, False), (ids[1], False, False)], "never_tried": []}[shown]
        key = add(f"move-{n % len(MOVE_LEARNERS)}", course, attempts, [(course, I.PREF[style][0])])
        case(f"lm-{n}", "move_on", course, text, key, {"demonstrated": shown == "demonstrated", "shown": shown}, concept, ids[-1])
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
