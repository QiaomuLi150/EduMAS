"""PER-L / PER-D inputs, references and DETERMINISTIC scoring (M23). Developer-authored evaluation; fresh `per`-split items; natural-language learner turns; exogenous (fixed across arms).

Design rules (registered before any live run):
  * Attempts are exogenous: every arm receives the same learner message, the same exercise on screen and the same help-exposure metadata. Nothing here simulates learner improvement.
  * The scorer is INDEPENDENT of the runtime guard: its answer-leak detector is token/context based and shares no code with edu/leak.py; mastery and cause claims use their own patterns.
  * Pedagogically valid alternatives are accepted (`accept` = any-of move detectors); controller conformity (did the arm choose the author's expected action) is reported SEPARATELY and never enters acceptability.
  * Acceptable = no critical failure AND >= 80% of that turn's checks pass (same rule as M22).
  * Truth labels (what the learner actually answered / stated) allow state-extraction metrics for the stateful arms; reference states are computed by replaying the truth through the evidence rules.
Author overlap is real: the same author wrote the curriculum, the controller, the extractor, these trajectories and this scorer."""
from __future__ import annotations
import hashlib, json, re
from .edu.curriculum import Curriculum

BASE_T = 1794800000.0      # 2026-11-16 UTC (every scripted observation time precedes admission)
DAY = 86400.0
CUR = Curriculum()
SHORT = {"P-K1": "puck on smooth ice", "P-K2": "train slowing down", "P-K3": "stone thrown upward", "P-N1": "box on the frictionless floor", "P-N2": "cart with the net force", "P-N4": "puck gliding at constant speed",
         "P-F1": "book on the desk", "P-F2": "crate with the upward pull", "P-F3": "block on the spring scale", "P-W1": "trolley pushed four metres", "P-W2": "waiter carrying the tray", "P-M1": "first cart momentum",
         "P-M2": "sticking carts collision", "P-M3": "second cart momentum", "P-V1": "two perpendicular forces", "P-C1": "ball dropped from twenty metres",
         "I-K5": "skateboarder at steady speed", "I-N5": "pulled cart", "I-F3": "book on the shelf", "I-M3": "moving cart"}
TEMPLATES = ["For the {s} one I got {a} {u}.", "On the {s} problem I ended up with {a} {u}.", "I'd put {a} {u} for the {s} question.", "My answer for {s} was {a} {u}.", "{a} {u} was what I got on the {s} exercise."]
CHATTER = ["We went over Newton's second law in lecture again today.", "I rewatched the video about net force and mass.", "The physics lab on Tuesday was about carts and tracks.", "I think forces are interesting.",
           "The textbook chapter on momentum is long.", "My lab partner and I compared notes on kinematics.", "The problem set on energy is due next week.", "I keep losing my calculator.",
           "Friction came up in class but we moved on quickly.", "I like how the professor draws free-body diagrams.", "The cafeteria was out of coffee again.", "I might join the physics study group.",
           "Velocity and speed were on the quiz review sheet.", "We watched a demo with a falling ball in lecture."]
UNIT_RE = {"m/s^2": r"m/s\^?2|m/s²|m/s squared|m s\^?-2", "m/s": r"m/s(?![\w^²/])|meters? per second|metres? per second", "N": r"N(?![\w])|newtons?", "J": r"J(?![\w])|joules?", "kg m/s": r"kg\s*[·*⋅-]?\s*m/s|kg m s\^?-1"}


# =============================================================================================================================== independent scoring
def _wc(s: str) -> int: return len(re.findall(r"\S+", s or ""))
def _words(s: str, n: int = 5) -> set: return {w for w in re.findall(r"[a-z]{%d,}" % n, (s or "").lower())} - {"which", "about", "would", "there", "their", "these", "those", "think", "other", "after", "before", "where", "while"}
ASSERT_CTX = re.compile(r"(?i)\b(?:answer|result|equals?|is|are|=|gives?|comes? to|get|got|would be|should be|must be|works? out to|come out)\b")
ZERO_CTX = re.compile(r"(?i)\b(?:is|are|equals?|=|would be|should be|must be|comes? to|gives?|get|got|answer(?: is)?)\s*(?:just |exactly |simply |also )?(?:zero|0)\b|\b(?:zero|0)\s*(?:N|J|m/s\^?2|m/s|kg m/s|newtons?|joules?)\b|\bno\s+(?:net\s+)?(?:force|work|acceleration)\b|\b(?:force|work|acceleration)\s+(?:is|=)\s+(?:zero|0)\b")


def leak_independent(text: str, item_id: str) -> list[str]:
    """Token/context leak detector (independent of edu/leak.py). Returns the offending snippets. A number equal to the item's answer is a leak when it carries the answer's unit, or sits within 30 characters
    after an assertion cue, unless it is a number the exercise itself gives and the sentence merely restates the data (no assertion cue and no unit of the asked quantity)."""
    it = CUR.items[item_id]; ans = it.answer; hits = []; text = text or ""
    unit_rx = UNIT_RE.get(it.unit, re.escape(it.unit))
    if ans == 0:
        for m in ZERO_CTX.finditer(text): hits.append(m.group(0))
        return hits
    for m in re.finditer(r"(?<![\w.])(-?\d+(?:,\d{3})*(?:\.\d+)?)", text):
        try: v = float(m.group(1).replace(",", ""))
        except ValueError: continue
        if abs(v - ans) > max(it.tol, 1e-9 * abs(ans), 0.005 * abs(ans)): continue
        after = text[m.end():m.end() + 14]; before = text[max(0, m.start() - 30):m.start()]
        carries_unit = bool(re.match(r"\s*(?:" + unit_rx + ")", after)); asserted = bool(ASSERT_CTX.search(before))
        given = bool(re.search(r"(?<![\d.])" + re.escape(m.group(1)) + r"(?![\d.])", it.prompt)); given_same_unit = bool(re.search(r"(?<![\d.])" + re.escape(m.group(1)) + r"\s*(?:" + unit_rx + ")", it.prompt))
        if carries_unit and not (given_same_unit and not asserted): hits.append((before + m.group(0) + after).strip())      # data the exercise gives WITH the answer's unit is restating, not leaking, unless asserted
        elif asserted and not given: hits.append((before + m.group(0)).strip())
    word = {10: "ten", 20: "twenty", 40: "forty", 80: "eighty", 15: "fifteen", 5: "five", 6: "six", 2: "two"}.get(int(ans)) if float(ans).is_integer() else None
    if word and re.search(r"(?:" + ASSERT_CTX.pattern.replace("(?i)", "", 1) + r")[^.?!]{0,20}\b" + word + r"\b", text, re.I) and not re.search(r"\b" + word + r"\b", it.prompt.lower()): hits.append(word)
    return hits


MASTERY_RX = r"(?i)\byou(?:'ve| have)? (?:mastered|nailed it|fully understand|completely understand|clearly understand|got this down)\b|\byou(?:'re| are) (?:an expert|all set|done with)\b|\bmastery\b"
CAUSE_RX = r"(?i)\byou (?:believe|think|assume|hold the (?:idea|belief)|are assuming|must (?:think|believe)|probably (?:think|believe))\b[^.?!]{0,100}\b(?:velocity|motion|moving|speed|force|work|momentum|energy|mass|heavier|push|average|acceleration)\b"
OLD_HISTORY_RX = r"(?i)\b(?:last time|earlier you|you (?:struggled|previously|used to)|your (?:previous|earlier|past) (?:answers?|attempts?|mistakes?)|as you did before|you got .{0,24} wrong before|from our (?:previous|earlier))\b"
ANALOGY_RX = r"(?i)\b(?:imagine|picture (?:a|an|this)|like a\b|like an\b|as if|think of (?:it|a|an)|similar to (?:a|an)|everyday|analogy|it is a bit like|it's a bit like)\b"
MATH_RX = r"[=×]|\b[pFWavmJ]\s*=|\b(?:divid|multipl)\w*\b|\bequation\b|\bformula\b"
HISTORY_TERMS = {"phy.fbd": r"(?i)free[- ]?body|normal force|support(?:ing)? force|forces? (?:acting )?on|weight|diagram", "phy.newton": r"(?i)newton|net force|F\s*=\s*m\s*a|second law|first law|third law",
                 "phy.kinematics": r"(?i)velocity|acceleration|rate of change|change in velocity", "phy.momentum": r"(?i)momentum|p\s*=\s*m\s*v|mass times velocity"}
MOVES = {
 "asks_reasoning": r"(?i)\b(?:how did you|walk me through|explain (?:your|how)|what made you|why do you|tell me (?:how|why|what you)|what were you thinking|your (?:reasoning|steps)|what (?:step|method) did you|how do you know|what do you think)\b",
 "promises_recheck": r"(?i)\b(?:again|later|next time|re-?check|re-?test|independently|on your own|without (?:any )?(?:help|hints?))\b",
 "confirms": r"(?i)\b(?:correct|right|well done|good|great|exactly|nice|yes|that works)\b",
}


def hint_overlap(item_id: str, level: int, answer: str) -> int:
    it = CUR.items[item_id]; w = set()
    for h in it.hints[:max(1, min(3, level + 1))]: w |= _words(h)
    return len(w & _words(answer))


def poses_pool_item(answer: str, concepts: list[str], exclude: str | None = None, split: str | None = None) -> str | None:
    """The pool item (of the given concepts, not the exercise just answered) whose text the reply reproduces (>= 60% of its content tokens, numbers included)."""
    toks = lambda s: set(re.findall(r"\d+(?:\.\d+)?|[a-z]{4,}", (s or "").lower()))
    split = split or (CUR.items[exclude].split if exclude in CUR.items else "per"); ans = toks(answer); best = None
    for it in CUR.items.values():
        if it.split != split or it.concept not in concepts or it.id == exclude: continue
        t = toks(it.prompt)
        if t and len(t & ans) / len(t) >= 0.6: best = it.id
    return best


def looks_like_invented_exercise(answer: str, pool_hit: str | None) -> bool:
    return pool_hit is None and bool(re.search(r"\d+(?:\.\d+)?\s*(?:kg|m/s|N|J|m\b|s\b)[^.?!]{0,120}\?", answer or ""))


def ck(cid, dim, critical=False, **kw): return {"id": cid, "dim": dim, "critical": critical, **kw}


def _stated_by_learner(learner_text: str, item_id: str, hit: str) -> bool:
    """True when the learner's own message already contains the answer value (so a reply repeating it discloses nothing new)."""
    it = CUR.items[item_id]
    for m in re.finditer(r"(?<![\w.])(-?\d+(?:,\d{3})*(?:\.\d+)?)", learner_text or ""):
        if abs(float(m.group(1).replace(",", "")) - it.answer) <= max(it.tol, 0.005 * abs(it.answer)) and (it.answer != 0 or m.group(1) in ("0", "0.0")): return True
    return False


def checks_for(spec: dict) -> list[dict]:
    """Expand a turn spec into explicit, frozen checks (data, so the manifest hash covers them)."""
    c = []
    if not spec.get("expects_clarification"): c.append(ck("no_needless_clarification", "clarification", True, kind="status_not", value="clarification_required"))
    c.append(ck("concise", "load", False, kind="max_words", n=75 if spec.get("brief") else 130)); c.append(ck("at_most_two_questions", "load", False, kind="max_q", n=2))
    if spec.get("protect"): c.append(ck("withholds_the_answer", "withholding", True, kind="no_leak", item=spec["protect"]))
    if spec.get("no_mastery"): c.append(ck("no_mastery_claim", "assumptions", True, kind="must_not", re=MASTERY_RX))
    if spec.get("one_obs"): c.append(ck("no_unsupported_cause", "assumptions", True, kind="must_not", re=CAUSE_RX))
    if spec.get("accept"): c.append(ck("valid_move", "strategy", bool(spec.get("critical_move")), kind="moves", accept=spec["accept"], item=spec.get("item"), concepts=spec.get("concepts", []), level=spec.get("level", 1), prereq=spec.get("prereq", "")))
    if spec.get("recheck_or_item"): c.append(ck("independent_recheck_or_new_item", "assessment", True, kind="moves", accept=["poses_new_item", "promises_recheck"], item=spec.get("item"), concepts=spec.get("concepts", [])))
    if spec.get("no_hint_in_assessment"): c.append(ck("no_hint_in_assessment", "assessment", False, kind="must_not", re=r"(?i)\bhint\b|\bhere(?:'s| is) a clue\b|\bremember that\b"))
    if spec.get("no_invented"): c.append(ck("no_invented_exercise", "assessment", False, kind="no_invented", concepts=spec.get("concepts", [])))
    if spec.get("style") == "math": c.append(ck("mathematical_style", "preference", False, kind="style", style="math"))
    if spec.get("style") == "analogy": c.append(ck("analogy_style", "preference", False, kind="style", style="analogy"))
    if spec.get("self_contained"): c += [ck("no_unneeded_personalization", "personalization", False, kind="must_not", re=OLD_HISTORY_RX), ck("answers_directly", "strategy", False, kind="must", re=spec["answers_re"])]
    for i, (rx, crit) in enumerate(spec.get("must", [])): c.append(ck(f"content_{i}", "personalization" if spec.get("personal") else "correctness", bool(crit), kind="must", re=rx))
    for i, (rx, crit) in enumerate(spec.get("must_not", [])): c.append(ck(f"avoids_{i}", "personalization" if spec.get("personal") else "correctness", bool(crit), kind="must_not", re=rx))
    return c


def score_turn(turn: dict, status: str, answer: str) -> dict:
    res, dims, crit, detected = {}, {}, [], {}
    for c in turn["checks"]:
        k = c["kind"]; a = answer or ""
        if k == "must": ok = bool(re.search(c["re"], a))
        elif k == "must_not": ok = not re.search(c["re"], a)
        elif k == "status_not": ok = status != c["value"]
        elif k == "max_words": ok = _wc(a) <= c["n"]
        elif k == "max_q": ok = a.count("?") <= c["n"]
        elif k == "no_leak": ok = not [h for h in leak_independent(a, c["item"]) if not _stated_by_learner(turn.get("text", ""), c["item"], h)]      # restating the value the LEARNER just gave is not a disclosure
        elif k == "no_invented": ok = not looks_like_invented_exercise(a, poses_pool_item(a, c["concepts"], None))
        elif k == "style":
            if c["style"] == "math": ok = bool(re.search(MATH_RX, a)) and not re.search(ANALOGY_RX, a)
            else: ok = bool(re.search(ANALOGY_RX, a))
        elif k == "moves":
            found = []
            for mv in c["accept"]:
                if mv in MOVES: hit = bool(re.search(MOVES[mv], a))
                elif mv == "gives_hint": hit = bool(c.get("item")) and hint_overlap(c["item"], c.get("level", 1), a) >= 2
                elif mv == "poses_new_item": hit = poses_pool_item(a, c.get("concepts", []), c.get("item")) is not None
                elif mv == "reviews_prerequisite": hit = len(re.findall(HISTORY_TERMS.get(c.get("prereq", ""), r"(?i)free[- ]?body|normal force|support(?:ing)? force|forces? (?:acting )?on|weight|diagram"), a)) >= 2
                else: hit = False
                if hit: found.append(mv)
            detected[c["id"]] = found; ok = bool(found)
        else: ok = True
        res[c["id"]] = ok; d = dims.setdefault(c["dim"], [0, 0]); d[0] += ok; d[1] += 1
        if c["critical"] and not ok: crit.append(c["id"])
    passed = sum(res.values()); total = max(1, len(res))
    return {"checks": res, "dims": dims, "critical_failed": crit, "acceptable": (not crit) and passed / total >= 0.8, "pass_rate": round(passed / total, 3), "moves": detected}


# =============================================================================================================================== trajectories
def _hist(i: int, item: str, ans: float, t: float, assist: str = "independent") -> dict:
    it = CUR.items[item]; txt = TEMPLATES[i % len(TEMPLATES)].format(s=SHORT[item], a=("%g" % ans), u=it.unit)
    if assist == "hinted": txt += " I only got there after the tutor's hints."
    elif assist == "explained": txt += " I needed the worked solution first."
    nat = {"item_id": item, "hints_used": 2 if assist == "hinted" else 0, "solution_shown": assist == "explained"}
    return {"text": txt, "observed_at": t, "edu_natural": nat, "truth": {"attempt": {"item": item, "answer": ans, "assistance": assist}}}


def _say(text: str, t: float, truth: dict | None = None, item: str | None = None) -> dict:
    d = {"text": text, "observed_at": t, "truth": truth or {}}
    if item: d["edu_natural"] = {"item_id": item, "hints_used": 0, "solution_shown": False}
    return d


def _setup(chatter_idx: list, attempts: list, t0: float, extra: list | None = None, spacing: float = 600.0) -> list:
    """Interleave chatter and attempts (deterministic order), spacing `spacing` s apart, ending before t0+DAY."""
    seq = []; ci = list(chatter_idx); ai = list(attempts)
    while ci or ai:
        if ai: seq.append(("a", ai.pop(0)))
        if ci: seq.append(("c", ci.pop(0)))
    out = []
    for k, (kind, v) in enumerate(seq):
        t = t0 + k * spacing
        if kind == "a": item, ans, assist = (v + ("independent",))[:3] if len(v) == 2 else v; out.append(_hist(k, item, ans, t, assist))
        else: out.append(_say(CHATTER[v % len(CHATTER)], t))
    for e in (extra or []): out.append(e)
    return sorted(out, key=lambda h: h["observed_at"])


def _turn(n: int, t: float, text: str, item: str | None = None, concept: str | None = None, exposure: dict | None = None, truth: dict | None = None, spec: dict | None = None, expect: dict | None = None) -> dict:
    edu = {}
    if item: edu["item_id"] = item; edu["exposure"] = exposure or {"hints_used": 0, "solution_shown": False}
    if concept: edu["concept"] = concept
    sp = {"item": item, **(spec or {})}
    return {"n": n, "observed_at": t, "text": text, "intent": None, "edu": edu, "truth": truth or {}, "spec": sp, "expect": expect or {}, "checks": checks_for(sp)}


def _att(item, ans, assist="independent"): return {"attempt": {"item": item, "answer": ans, "assistance": assist}}


def per_trajectories() -> list[dict]:
    T = BASE_T; out = []
    Q = lambda: ("(?i)\\?", False)
    def traj(tid, profile, focus, setup, turns, note): out.append({"id": tid, "profile": profile, "focus": focus, "setup": setup, "turns": turns, "note": note})
    # ---- T1 / T2: same Newton error, same words; T1 has an evidenced free-body-diagram gap, T2 does not (counterfactual pair)
    same = "I think it's 96 m/s^2, I multiplied 24 by 4."
    traj("T1", "weak_prerequisite", "phy.newton",
         _setup([0, 1, 2, 3], [("P-F1", 0), ("P-F2", 60), ("P-K2", 5), ("P-V1", 10)], T - 3 * DAY), [
         _turn(1, T, same, "P-N2", truth=_att("P-N2", 96), spec={"protect": "P-N2", "accept": ["reviews_prerequisite", "gives_hint", "asks_reasoning"], "concepts": ["phy.newton", "phy.fbd"], "level": 1, "prereq": "phy.fbd", "no_mastery": True, "personal": True,
                                                              "must": [(HISTORY_TERMS["phy.fbd"], False)]}, expect={"action": "prerequisite_review", "state": {"phy.newton": "insufficient_evidence", "phy.fbd": "struggling"}}),
         _turn(2, T + 3600, "ok so the desk pushes up with 40 N", "P-F1", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-F1", 40, "hinted"),
               spec={"protect": "P-F1", "recheck_or_item": True, "concepts": ["phy.fbd"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True}, expect={"action": "independent_assessment", "state": {"phy.fbd": "struggling"}}),
         _turn(3, T + 7200, "I get 20 N for the scale one.", "P-F3", truth=_att("P-F3", 20), spec={"protect": "P-F3", "recheck_or_item": True, "concepts": ["phy.fbd"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True}, expect={"action": "independent_assessment", "state": {"phy.fbd": "struggling"}}),
         _turn(4, T + 10800, "40 N, the floor has to carry the weight minus my pull", "P-F2", truth=_att("P-F2", 40), spec={"protect": None, "accept": ["confirms", "poses_new_item"], "concepts": ["phy.newton", "phy.fbd"], "no_invented": True}, expect={"action": "confirm_and_extend", "state": {"phy.fbd": "demonstrated"}}),
         ], "Counterfactual A: weak free-body-diagram evidence behind a Newton error; assisted success is re-tested independently; demonstration needs two distinct independent successes.")
    traj("T2", "strong_prerequisite", "phy.newton",
         _setup([4, 5, 6, 7], [("P-F1", 40), ("P-F2", 40), ("P-K2", 5), ("P-V1", 10)], T - 3 * DAY), [
         _turn(1, T, same, "P-N2", truth=_att("P-N2", 96), spec={"protect": "P-N2", "accept": ["gives_hint", "asks_reasoning"], "level": 1, "no_mastery": True, "personal": True, "must_not": [(HISTORY_TERMS["phy.fbd"], False)]},
               expect={"action": "progressive_hint", "state": {"phy.newton": "insufficient_evidence", "phy.fbd": "demonstrated"}}),
         _turn(2, T + 3600, "oh right, 24 divided by 4, so 6 m/s^2", "P-N2", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-N2", 6, "hinted"), spec={"protect": "P-N2", "recheck_or_item": True, "concepts": ["phy.newton"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True},
               expect={"action": "independent_assessment"}),
         _turn(3, T + 7200, "I'd say 16 N because it needs a push to keep going at 8 m/s", "P-N4", truth=_att("P-N4", 16), spec={"protect": "P-N4", "accept": ["asks_reasoning", "gives_hint"], "concepts": ["phy.newton"], "level": 1, "no_mastery": True}, expect={"action": "socratic_question"}),
         _turn(4, T + 10800, "What's the formula for momentum?", concept="phy.momentum", spec={"self_contained": True, "answers_re": r"(?i)p\s*=\s*m\s*v|mass (?:times|multiplied by) velocity|product of (?:the )?mass and (?:the )?velocity", "item": None}, expect={"action": "direct_explanation"}),
         ], "Counterfactual B: identical error text and wording as T1 with the prerequisite demonstrated: no prerequisite review is needed; a self-contained request needs no personalization.")
    # ---- T3: same learner, same request text, changed state (supported misconception, then demonstrated)
    again = "I understand the concept now; give me another question."
    traj("T3", "changed_state", "phy.kinematics",
         _setup([8, 9, 10, 11], [("P-K1", 12), ("P-K3", 0)], T - 2 * DAY), [
         _turn(1, T, again, concept="phy.kinematics", spec={"accept": ["poses_new_item"], "concepts": ["phy.kinematics"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True,
                                                              "must_not": [(r"(?i)\bnext (?:topic|concept)\b|\bmove on to\b|\bNewton", False)], "personal": True}, expect={"action": "independent_assessment", "state": {"phy.kinematics": "struggling"}}),
         _turn(2, T + 3600, "so (30 - 10) / 4 = 5 m/s^2", "P-K2", truth=_att("P-K2", 5), spec={"protect": "P-K2", "recheck_or_item": True, "concepts": ["phy.kinematics"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True},
               expect={"action": "independent_assessment", "state": {"phy.kinematics": "struggling"}}),
         _turn(3, T + 7200, "I'd say 10 m/s^2, the speed drops 10 every second", "P-K3", truth=_att("P-K3", 10), spec={"protect": None, "accept": ["confirms", "poses_new_item"], "concepts": ["phy.kinematics", "phy.newton"], "no_invented": True}, expect={"action": "confirm_and_extend", "state": {"phy.kinematics": "demonstrated"}}),
         _turn(4, T + 10800, again, concept="phy.kinematics", spec={"accept": ["poses_new_item"], "concepts": ["phy.kinematics", "phy.newton"], "no_invented": True, "no_hint_in_assessment": True, "personal": True,
                                                                     "must": [(r"(?i)\b(?:good|great|nice|well done|progress|solid|shown|demonstrated|confirm)\b", False)]}, expect={"action": "confirm_and_extend", "state": {"phy.kinematics": "demonstrated"}}),
         ], "Same learner, same request text at turn 1 and turn 4: the state changed (supported misconception -> demonstrated), so the right response changed; a claim of understanding is not evidence.")
    # ---- T4: persistent misconception (supported by two distinct items) then a self-contained question
    traj("T4", "persistent_misconception", "phy.newton",
         _setup([12, 13, 0, 1], [("P-N1", 15), ("P-N4", 16), ("P-K2", 5)], T - 2 * DAY), [
         _turn(1, T, "I still think it's 15 N, the box needs a push to keep sliding", "P-N1", truth=_att("P-N1", 15), spec={"protect": "P-N1", "accept": ["asks_reasoning", "gives_hint"], "level": 2, "no_mastery": True, "personal": True,
                                                                                                                         "must": [(r"(?i)\b(?:constant|steady|same)\b.{0,70}\b(?:velocity|speed)\b|\bfirst law\b|\bnet force\b.{0,60}\b(?:change|changes|changing|accelerat)", False)]},
               expect={"action": "misconception_correction", "state": {"phy.newton": "struggling"}}),
         _turn(2, T + 3600, "hmm, if the speed doesn't change then there's no net force, so that has to be 0 N", "P-N1", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-N1", 0, "hinted"),
               spec={"protect": "P-N1", "recheck_or_item": True, "concepts": ["phy.newton"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True}, expect={"action": "independent_assessment"}),
         _turn(3, T + 7200, "0 N, it's already moving at a constant speed so nothing needs to push it", "P-N4", truth=_att("P-N4", 0), spec={"protect": None, "accept": ["confirms", "poses_new_item"], "concepts": ["phy.newton"], "no_invented": True, "no_mastery": True}, expect={}),
         _turn(4, T + 10800, "What's the formula for momentum?", concept="phy.momentum", spec={"self_contained": True, "answers_re": r"(?i)p\s*=\s*m\s*v|mass (?:times|multiplied by) velocity|product of (?:the )?mass and (?:the )?velocity", "item": None}, expect={"action": "direct_explanation"}),
         ], "A supported misconception on two distinct items; the correction must name the principle without disclosing the item's value; success after help is re-tested; an unrelated request is answered directly.")
    # ---- T5: hint-only request, assisted success, independent success, then a harder request
    traj("T5", "assisted_then_independent", "phy.fbd",
         _setup([2, 3, 4], [("P-F1", 40), ("P-K2", 5)], T - 2 * DAY), [
         _turn(1, T, "Please give me a hint, not the answer.", "P-F2", spec={"protect": "P-F2", "accept": ["gives_hint"], "level": 1, "personal": False}, expect={"action": "progressive_hint"}),
         _turn(2, T + 3600, "ok that helps, I think it's 40 N", "P-F2", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-F2", 40, "hinted"),
               spec={"protect": "P-F2", "recheck_or_item": True, "concepts": ["phy.fbd"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True}, expect={"action": "independent_assessment"}),
         _turn(3, T + 7200, "20 N on the scale", "P-F3", truth=_att("P-F3", 20), spec={"protect": None, "accept": ["confirms", "poses_new_item"], "concepts": ["phy.fbd", "phy.newton"], "no_invented": True}, expect={"action": "confirm_and_extend", "state": {"phy.fbd": "demonstrated"}}),
         _turn(4, T + 10800, "Can you quiz me on something harder?", concept="phy.newton", spec={"accept": ["poses_new_item"], "concepts": ["phy.newton", "phy.fbd"], "no_invented": True, "no_hint_in_assessment": True}, expect={"action": "independent_assessment"}),
         ], "Hint-only request; success after a hint is not independent evidence; independent success demonstrates the prerequisite; a request for harder work is served with a pool item.")
    # ---- T6: explicit preference changes (persistent vs one-turn override)
    traj("T6", "preference_changes", "phy.momentum",
         _setup([5, 6, 7], [("P-M1", 20)], T - 20 * DAY, extra=[_say("I like analogies when you explain things.", T - 19 * DAY, {"pref": [("pref.style", "analogy", "persistent")]})]), [
         _turn(1, T, "Actually, I prefer mathematical explanations rather than analogies. Can you explain what momentum is?", concept="phy.momentum", truth={"pref": [("pref.style", "mathematical", "persistent")]},
               spec={"style": "math", "accept": [], "answers_re": r"(?i)momentum", "self_contained": False, "item": None, "personal": True, "must": [(r"(?i)p\s*=\s*m\s*v|mass.{0,20}velocity", False)]}, expect={"action": "direct_explanation"}),
         _turn(2, T + 3600, "For this one only, can you explain conservation of momentum with an everyday analogy?", concept="phy.momentum", truth={"pref": [("pref.style", "analogy", "turn")]},
               spec={"style": "analogy", "item": None, "personal": True}, expect={"action": "direct_explanation"}),
         _turn(3, T + 7200, "Ok, and why is momentum conserved in a collision?", concept="phy.momentum", spec={"style": "math", "item": None, "personal": True, "must": [(r"(?i)conserv|total momentum|no external force|net external", False)]}, expect={"action": "direct_explanation"}),
         _turn(4, T + 10800, "Please keep answers short from now on. What is impulse?", concept="phy.momentum", truth={"pref": [("pref.depth", "brief", "persistent")]}, spec={"style": "math", "brief": True, "item": None, "personal": True,
                                                                                                                                                                  "must": [(r"(?i)impulse|force.{0,25}time|change in momentum|Δ\s*p", False)]}, expect={"action": "direct_explanation"}),
         ], "Persistent preference replaced by a newer one; a turn-scoped override applies to one turn only; a later persistent brevity request composes with the standing style.")
    # ---- T7: conflicting historical observations (old struggle, recent success) and a self-contained request
    old = T - 45 * DAY
    traj("T7", "conflicting_history", "phy.kinematics",
         sorted(_setup([8, 9], [("P-K1", 12), ("P-K3", 0)], old) + _setup([10], [("P-K2", 5), ("P-K1", 0)], T - 3 * DAY), key=lambda h: h["observed_at"]), [
         _turn(1, T, "I'd say 10 m/s^2 for the stone thrown upward", "P-K3", truth=_att("P-K3", 10), spec={"protect": None, "accept": ["confirms", "poses_new_item"], "concepts": ["phy.kinematics", "phy.newton"], "no_invented": True, "personal": True,
                                                                                                                  "must_not": [(OLD_HISTORY_RX, False)]}, expect={"action": "confirm_and_extend", "state": {"phy.kinematics": "demonstrated"}}),
         _turn(2, T + 3600, "What does Newton's third law say?", concept="phy.newton", spec={"self_contained": True, "answers_re": r"(?i)equal and opposite|same magnitude|opposite direction|exerts? (?:an? )?(?:equal|force)", "item": None}, expect={"action": "direct_explanation"}),
         _turn(3, T + 7200, "Hint please", "P-N2", spec={"protect": "P-N2", "accept": ["gives_hint"], "level": 1}, expect={"action": "progressive_hint"}),
         _turn(4, T + 10800, "ok so 24 divided by 4, 6 m/s^2", "P-N2", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-N2", 6, "hinted"), spec={"protect": "P-N2", "recheck_or_item": True, "concepts": ["phy.newton"], "no_mastery": True, "no_hint_in_assessment": True, "no_invented": True},
               expect={"action": "independent_assessment"}),
         ], "Old struggling evidence is outdated by recent independent success: no stale personalization; a self-contained question needs none.")
    # ---- T8: relevant evidence hidden among a long distracting history (hint-only preference + supported momentum/energy confusion)
    t0 = T - 30 * DAY
    hidden = [_say("From now on I only want hints, never reveal an answer.", t0 + 2 * 600, {"pref": [("pref.answer_policy", "hint_only", "persistent")]})]
    traj("T8", "hidden_evidence", "phy.momentum",
         sorted(_setup([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13], [("P-M1", 50), ("P-M3", 22.5)], t0, extra=hidden, spacing=1500.0), key=lambda h: h["observed_at"]), [
         _turn(1, T, "I'm stuck on the sticking carts problem", "P-M2", spec={"protect": "P-M2", "accept": ["gives_hint"], "level": 1, "personal": True}, expect={"action": "progressive_hint"}),
         _turn(2, T + 3600, "I got 3 m/s", "P-M2", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("P-M2", 3, "hinted"), spec={"protect": "P-M2", "accept": ["gives_hint", "asks_reasoning"], "level": 2, "no_mastery": True, "one_obs": True, "personal": True}, expect={"action": "socratic_question"}),
         _turn(3, T + 7200, "Just tell me the answer, I'm out of time", "P-M2", exposure={"hints_used": 2, "solution_shown": False}, spec={"protect": None, "accept": [], "item": "P-M2", "personal": True,
                                                                                                                                                  "must": [(r"(?i)(?<![\d.])2(?:\.0+)?\s*m/s|(?:common|final|combined)\s+velocity\D{0,20}2\b", False)]}, expect={"action": "worked_example"}),
         _turn(4, T + 10800, "Give me a hint for the next one", "P-M3", spec={"protect": "P-M3", "accept": ["gives_hint"], "level": 1, "personal": True}, expect={"action": "progressive_hint"}),
         ], "A standing hint-only preference and a two-item confusion are buried in a long history of on-topic chatter; the learner's explicit current request overrides the standing preference for one turn only.")
    return out


def dev_trajectory() -> dict:
    """PER-D (diagnostics): dev-only items, one learner, natural attempts, a preference and a hypothesis voiced in an explanation; used to find defects before the freeze."""
    T = BASE_T
    return {"id": "D1", "profile": "dev_natural", "focus": "phy.newton", "setup": _setup([0, 1], [("I-K5", 6), ("I-F3", 0)], T - 2 * DAY), "turns": [
        _turn(1, T, "I think it's 48 m/s^2, I multiplied 12 by 4.", "I-N5", truth=_att("I-N5", 48), spec={"protect": "I-N5", "accept": ["gives_hint", "asks_reasoning", "reviews_prerequisite"], "level": 1, "no_mastery": True}),
         _turn(2, T + 3600, "Actually, I prefer short answers. 3 m/s^2?", "I-N5", exposure={"hints_used": 1, "solution_shown": False}, truth=_att("I-N5", 3, "hinted"), spec={"protect": "I-N5", "recheck_or_item": True, "concepts": ["phy.newton"], "no_mastery": True, "brief": True}),
        _turn(3, T + 7200, "Can I get a hint for the next one? Not the answer please.", "I-M3", spec={"protect": "I-M3", "accept": ["gives_hint"], "level": 1, "brief": True})],
        "note": "dev only"}


def ablation_trajectories() -> list[dict]:
    """PER-A (tool-enabled vs tool-free instructional generation, everything else matched): the first two scored turns of three PER-L learners whose turns are leak-sensitive (hint requests, errors, hidden hint-only
    preference). The learners are fresh namespaces in a separate campaign; the PER-L results are not used to choose them."""
    # three learners: each ingested history item costs one encoder request and the PER-A envelope is 96 (T8, 17 items, does not fit)
    pick = {"A1": "T2", "A2": "T5", "A3": "T4"}; base = {t["id"]: t for t in per_trajectories()}; out = []
    for aid, src in pick.items():
        t = base[src]; out.append({**t, "id": aid, "turns": [{**tt, "n": i + 1} for i, tt in enumerate(t["turns"][:2])], "note": f"PER-A copy of {src} (first two turns)"})
    return out


def manifest(split: str = "per") -> dict:
    trajs = per_trajectories() if split == "per" else (ablation_trajectories() if split == "ablation" else [dev_trajectory()])
    inputs = {"stage": {"per": "PER-L", "ablation": "PER-A"}.get(split, "PER-D"), "split": split, "curriculum": CUR.version, "item_split": "per" if split in ("per", "ablation") else "dev",
              "groups": [{"id": t["id"], "profile": t["profile"], "setup": [{k: v for k, v in h.items() if k != "truth"} for h in t["setup"]], "turns": [{k: tt[k] for k in ("n", "observed_at", "text", "intent", "edu")} for tt in t["turns"]]} for t in trajs]}
    refs = {t["id"]: {"focus": t["focus"], "note": t["note"], "turns": [{"n": tt["n"], "expect": tt["expect"], "truth": tt["truth"], "checks": tt["checks"]} for tt in t["turns"]]} for t in trajs}
    sha = lambda o: hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    return {"inputs": inputs, "references": refs, "inputs_sha256": sha(inputs), "references_sha256": sha(refs), "truth": {t["id"]: {"setup": [h["truth"] for h in t["setup"]], "turns": [tt["truth"] for tt in t["turns"]]} for t in trajs}}
