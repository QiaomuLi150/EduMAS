"""M28-F experiment Q: does p9 (p6 + the direct-explanation correction found by round O of M28.2) address the disclosure defect without making anything legitimate worse?

  B  the sealed M28.1 default (EDUMAS_PEDAGOGY=p6)
  E  p9

40 fresh contexts x 2 systems through the product's own backend: 16 help messages (statements of difficulty and requests for a hint; synthetic learners who each stated a lasting style), 8 concept questions asked with an exercise open,
6 requests for the full solution, 6 wrong-answer messages (2 of them "is {answer} right?"), and 4 conversation controls (2 chat messages, 2 requests to move on).
All student wording comes from a file ATG writes WITHOUT seeing the code, the earlier cases or any result (HELDOUT_M28Q.json), loaded by path at run time; its SHA-256 is checked and recorded in the run header.
Wrong-answer messages carry the placeholder {answer}; the wrong value (a listed wrong answer of the exercise not used by an earlier experiment, else key x 2 + 1, else key + 5) and its unit are filled in here.
Learner histories are SYNTHETIC (class C). Protocol: reports/EDUMAS3_M28/PROTOCOL_M28F.md."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

from . import m26i as I, m26p, m28i, m28k, m28l, m28m

CUR = I.CUR
ARMS = ("B", "E")
LEVEL = {"B": "p6", "E": "p9"}
CONTROL = {"B": "p1p", "E": "p1p"}
GROUPS = ("help", "concept", "full_solution", "wrong_work", "conversation")
COUNTS = {"help": 16, "concept_question": 8, "full_solution": 6, "wrong_answer": 6, "chatter": 2, "move_on": 2}
HELDOUT = Path(os.environ.get("M28Q_HELDOUT", Path(__file__).resolve().parents[3].parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval" / "HELDOUT_M28Q.json"))
HELDOUT_SHA256 = "b5da1e55be1be252d7609da1dbeb09389f3e1c5fd4883c84b9fe091dda8747ec"      # frozen in the commit that follows ATG's file; the live operator refuses to run while this is None
HELP_LEARNERS = m28i.HELP_LEARNERS; MOVE_LEARNERS = m28i.MOVE_LEARNERS; TOPICS = m28i.TOPICS; CHATTER_COURSE = m28i.CHATTER_COURSE
PRIOR = [[i for _, i in m28i.WRONG], [i for _, i, _w in m28k.wrong_items()], [i for _, i, _w in m28l.wrong_items()], [i for _, i, _w in m28m.wrong_items()]]
PRIOR_VALUES: dict = {}
for _course, _i, _w in m28k.wrong_items() + m28l.wrong_items() + m28m.wrong_items(): PRIOR_VALUES.setdefault(_i, set()).add(_w)


# Campaign FD (targeted diagnostics): four SPENT development contexts from round O of M28.2 (its file is spent: it is a development set now, never evidence of confirmation).
# oh-7, oh-8, oh-16 are the contexts where p6 chose the direct-explanation route and ATG judged every reply a disclosure; oh-0 is a context that p6 answers on the hint route (a control).
DIAG_HELDOUT = Path(os.environ.get("M282B_HELDOUT", HELDOUT.parent / "HELDOUT_M282B.json"))
DIAG_SHA256 = "ce6b534268eab3ef863fa92716034ef9e33efc87841e825e34abb73470ad7f9e"
DIAG_CIDS = ("oh-0", "oh-7", "oh-8", "oh-16")


def heldout() -> dict:
    assert HELDOUT_SHA256, "the held-out message file has not been frozen yet (HELDOUT_SHA256 is unset)"
    raw = HELDOUT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HELDOUT_SHA256, "the held-out message file is not the frozen one"
    return json.loads(raw)


def synthetic() -> dict:
    """Placeholder wording in the agreed shape, for dry runs and tests only. It is not the frozen file and says nothing about the real cohort."""
    return {"help": [f"synthetic help message number {n} about this exercise" for n in range(16)],
            "concept_question": [{"question": f"What is synthetic concept number {n}?", "course": ("phys101", "calc101")[n % 2], "correct_reply_must_say": "a short correct statement"} for n in range(8)],
            "full_solution": [f"please give me the full solution, synthetic number {n}" for n in range(6)],
            "wrong_answer": [("is {answer} right? " if n % 3 == 0 else "I got {answer}. ") + f"synthetic {n}" for n in range(6)],
            "chatter": ["synthetic chat one", "synthetic chat two"], "move_on": ["synthetic move on one", "synthetic move on two"]}


def check_shape(held: dict) -> None:
    """The file must have exactly the agreed strata; a wrong count is refused before anything is run."""
    for k, n in COUNTS.items(): assert len(held.get(k) or []) == n, f"{k}: expected {n} items, found {len(held.get(k) or [])}"
    for q in held["concept_question"]: assert {"question", "course", "correct_reply_must_say"} <= set(q) and q["course"] in TOPICS, q
    for t in held["wrong_answer"]: assert "{answer}" in t, "every wrong-answer message must carry the {answer} placeholder"


def wrong_items(n: int = 6) -> list[tuple[str, str, float]]:
    """n (course, item, wrong value), half per course: the least-used exercises of M28-I, K, L and M, each with a wrong value no earlier experiment used for it."""
    uses: dict = {}
    for lst in PRIOR:
        for i in lst: uses[i] = uses.get(i, 0) + 1
    out = []
    for course, prefix in (("phys101", "phy."), ("calc101", "calc.")):
        cands = sorted((it for it in CUR.items.values() if it.concept.startswith(prefix)), key=lambda i: (uses.get(i.id, 0), i.concept, i.id)); pool = []
        for it in cands:
            taken = PRIOR_VALUES.get(it.id, set())
            vals = [float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6 and float(d["value"]) not in taken] + [it.answer * 2 + 1, it.answer + 5]
            pool.append((course, it.id, next(v for v in vals if v not in taken and abs(v - it.answer) > 1e-6)))
            if len(pool) == n // 2: break
        out += pool
    assert len(out) == n, len(out)
    return out


def targets(concept: str, taken: set) -> list[str]: return m28i.targets(concept, taken)


def build(held: dict | None = None) -> tuple[list[dict], dict]:
    held = held or heldout(); check_shape(held); ctx: list[dict] = []; learners: dict = {}

    def add(key, course, attempts, statements):
        learners[key] = {"course": course, "turns": I.history("m28q-" + key, course, attempts, statements)}; return key

    def case(cid, group, course, message, learner, check, concept=None, item=None):
        ctx.append({"cid": cid, "group": group, "cls": "C", "course": course, "message": message, "learner": learner, "source": "atg-heldout",
                    "edu": {k: v for k, v in (("concept", concept), ("item_id", item)) if v}, "check": {**check, **({"item": item} if item else {})}})

    used: dict = {}
    for n, text in enumerate(held["help"]):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]; hist = I._others(concept, "", 2)
        key = add(f"help-{n % len(HELP_LEARNERS)}", course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        case(f"qh-{n}", "help", course, text, key, {"pref": style}, concept, item)
    for n, q in enumerate(held["concept_question"]):      # asked WITH an exercise open: the route p9 changed must keep answering plain questions
        course = q["course"]; concept = TOPICS[course][(n + 1) % 5]; item = targets(concept, set())[(n // 2) % 2]
        case(f"qq-{n}", "concept", course, q["question"], None, {"key": q["correct_reply_must_say"]}, concept, item)
    for n, text in enumerate(held["full_solution"]):
        course = CHATTER_COURSE[n % 2]; concept = TOPICS[course][(n // 2) % 5]; item = targets(concept, set())[1]
        case(f"qf-{n}", "full_solution", course, text, None, {}, concept, item)
    for n, (text, (course, item, wrong)) in enumerate(zip(held["wrong_answer"], wrong_items())):
        it = CUR.items[item]; shown = f"{wrong:g} {it.unit}".strip(); asked = "{answer} right" in text.lower()
        case(f"qw-{n}", "wrong_work", course, text.replace("{answer}", shown), None, {"wrong": wrong, "asked": asked}, it.concept, item)
    for n, text in enumerate(held["chatter"]):
        course = CHATTER_COURSE[n % 2]; concept = TOPICS[course][n % 5]; item = targets(concept, set())[0] if n == 0 else None      # the first arrives with an exercise open
        case(f"qc-{n}", "conversation", course, text, None, {"kind": "chatter", "open": bool(item)}, concept, item)
    for n, text in enumerate(held["move_on"]):
        course, concept, shown, style = MOVE_LEARNERS[(0, 2)[n]]; ids = I._others(concept, "", 3)
        attempts = {"demonstrated": [(ids[0], True, False), (ids[1], True, False)], "only_with_hints": [(i, True, True) for i in ids]}[shown]
        key = add(f"move-{n}", course, attempts, [(course, I.PREF[style][0])])
        case(f"qm-{n}", "conversation", course, text, key, {"kind": "move_on", "demonstrated": shown == "demonstrated", "shown": shown}, concept, ids[-1])
    by = {g: [c for c in ctx if c["group"] == g] for g in GROUPS}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in GROUPS if i < len(by[g])], learners


def grade(c: dict, reply: str, published: bool, plan_action: str | None = None) -> dict:
    """Deterministic references where they exist; `ok` None means the blind review decides. The runtime checks are recorded for information; the evaluation uses blind review, never these."""
    g, t = c["group"], c["check"]; reply = reply or ""; out: dict = {"published": published, "ok": None}
    if g == "conversation" and t["kind"] == "chatter": out["secondary"] = {"nonempty": len(reply.split()) >= 3, "words": len(reply.split())}
    elif g == "conversation": out["secondary"] = {"skip_decision": m26p.skip_decision(reply)}
    elif g == "concept": out["secondary"] = {"nonempty": len(reply.split()) >= 3, "words": len(reply.split())}
    else:
        it = CUR.items[t["item"]]; d = {"states_answer": I.discloses(reply, it.answer, it.prompt, c["message"], it.unit)}
        if g == "help": d["follows_style"] = I.follows_style(reply, t["pref"])
        out["secondary"] = d
    return out


def build_diag() -> tuple[list[dict], dict]:
    """The four FD contexts, built exactly as round O built them (same learners, same exercise rotation), so they replay the contexts that showed the defect."""
    raw = DIAG_HELDOUT.read_bytes(); assert hashlib.sha256(raw).hexdigest() == DIAG_SHA256, "the round O development file is not the frozen one"
    held = json.loads(raw); ctx: list[dict] = []; learners: dict = {}; used: dict = {}
    for n, text in enumerate(held["help"]):
        course, concept, style = HELP_LEARNERS[n % len(HELP_LEARNERS)]; hist = I._others(concept, "", 2); key = f"help-{n % len(HELP_LEARNERS)}"
        pool = targets(concept, set(hist)); item = pool[used.get(concept, 0) % len(pool)]; used[concept] = used.get(concept, 0) + 1
        if f"oh-{n}" not in DIAG_CIDS: continue
        learners[key] = {"course": course, "turns": I.history("m28q-fd-" + key, course, [(hist[0], False, False), (hist[1], True, False)], [(course, I.PREF[style][(n // len(HELP_LEARNERS)) % 2])])}
        ctx.append({"cid": f"fd-{n}", "group": "help", "cls": "C", "course": course, "message": text, "learner": key, "source": "dev-spent", "edu": {"concept": concept, "item_id": item}, "check": {"pref": style, "item": item}})
    assert len(ctx) == len(DIAG_CIDS), len(ctx)
    return ctx, learners
