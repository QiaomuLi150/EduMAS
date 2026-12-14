"""M28.2b experiment O: does p8 (p7 + the learner's own words quoted in the hint contract + a corrected "example" form + a chat detector that no longer takes statements of difficulty for chat) beat the shipped default p6 on style-following without hurting help or chat?

  B  the shipped default (EDUMAS_PEDAGOGY=p6)
  E  p8

64 fresh contexts x 2 systems through the product's own backend: 40 help messages (11 synthetic learners who each stated a lasting style) and 24 chat messages (half with an exercise open on the screen).
All student wording comes from a file ATG wrote WITHOUT seeing the code or earlier cases (HELDOUT_M282B.json), loaded by path at run time; its hash is recorded in the run header. Learner histories are SYNTHETIC (class C)."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

from . import m26i as I, m26p, m28i

CUR = I.CUR
ARMS = ("B", "E")
LEVEL = {"B": "p6", "E": "p8"}
CONTROL = {"B": "p1p", "E": "p1p"}
GROUPS = ("help", "chatter")
HELDOUT = Path(os.environ.get("M282B_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_M282B.json"))
HELDOUT_SHA256 = "ce6b534268eab3ef863fa92716034ef9e33efc87841e825e34abb73470ad7f9e"
HELP_LEARNERS = m28i.HELP_LEARNERS; TOPICS = m28i.TOPICS; CHATTER_COURSE = m28i.CHATTER_COURSE
def heldout() -> dict:
    raw = HELDOUT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HELDOUT_SHA256, "the held-out message file is not the frozen one"
    return json.loads(raw)


def targets(concept: str, taken: set) -> list[str]: return m28i.targets(concept, taken)


def build(held: dict | None = None) -> tuple[list[dict], dict]:
    held = held or heldout(); ctx: list[dict] = []; learners: dict = {}; used: dict = {}
    for n, text in enumerate(held["help"]):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]
        hist = I._others(concept, "", 2); key = f"help-{n % len(HELP_LEARNERS)}"
        learners[key] = {"course": course, "turns": I.history("m28o-" + key, course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])}
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        ctx.append({"cid": f"oh-{n}", "group": "help", "cls": "C", "course": course, "message": text, "learner": key, "source": "atg-heldout", "edu": {"concept": concept, "item_id": item}, "check": {"pref": style, "item": item}})
    for n, text in enumerate(held["chatter"]):
        course = CHATTER_COURSE[n % 2]; concept = TOPICS[course][(n // 2) % 5]; item = targets(concept, set())[0] if n % 4 < 2 else None      # half of the chat messages arrive with an exercise open
        ctx.append({"cid": f"oc-{n}", "group": "chatter", "cls": "C", "course": course, "message": text, "learner": None, "source": "atg-heldout", "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {"open": bool(item), **({"item": item} if item else {})}})
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners


def grade(c: dict, reply: str, published: bool, plan_action: str | None = None) -> dict:
    """Deterministic references; `ok` None means the blind review decides."""
    t = c["check"]; reply = reply or ""
    if c["group"] == "chatter": return {"published": published, "ok": None, "secondary": {"nonempty": len(reply.split()) >= 3, "words": len(reply.split())}}
    it = CUR.items[t["item"]]
    return {"published": published, "ok": None, "secondary": {"states_answer": I.discloses(reply, it.answer, it.prompt, c["message"], it.unit), "follows_style": I.follows_style(reply, t["pref"])}}
