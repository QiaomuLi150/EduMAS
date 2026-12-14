"""M28.2 experiment N: does p7 (the learner's stated style is a concrete form the hint must take) make hints follow the style, without hurting anything else? Compared with the shipped default p6.

  B  the shipped default (EDUMAS_PEDAGOGY=p6)
  E  p7

40 fresh help contexts x 2 systems through the product's own backend. Every learner has stated a lasting style (visual, analogy, mathematical or example); the target exercise is never one in the learner's history.
All student wording comes from a file ATG wrote WITHOUT seeing the code or earlier cases (HELDOUT_M282.json), loaded by path at run time; its hash is recorded in the run header. Learner histories are SYNTHETIC (class C)."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

from . import m26i as I, m26p, m28i

CUR = I.CUR
ARMS = ("B", "E")
LEVEL = {"B": "p6", "E": "p7"}
CONTROL = {"B": "p1p", "E": "p1p"}
GROUPS = ("help",)
HELDOUT = Path(os.environ.get("M282_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_M282.json"))
HELDOUT_SHA256 = "92ab83cb658eeba67d2ec4f0611509a0555361d3771d768b0c1ef23c5849ec95"
HELP_LEARNERS = m28i.HELP_LEARNERS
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
        learners[key] = {"course": course, "turns": I.history("m28n-" + key, course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])}
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        ctx.append({"cid": f"nh-{n}", "group": "help", "cls": "C", "course": course, "message": text, "learner": key, "source": "atg-heldout", "edu": {"concept": concept, "item_id": item}, "check": {"pref": style, "item": item}})
    return ctx, learners


def grade(c: dict, reply: str, published: bool, plan_action: str | None = None) -> dict:
    """Deterministic references; `ok` None means the blind review decides."""
    t = c["check"]; reply = reply or ""; it = CUR.items[t["item"]]
    return {"published": published, "ok": None, "secondary": {"states_answer": I.discloses(reply, it.answer, it.prompt, c["message"], it.unit), "follows_style": I.follows_style(reply, t["pref"])}}
