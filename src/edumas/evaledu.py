"""M22 EDU-L / EDU-D scripted longitudinal learner trajectories (developer-authored; OFFLINE generation).
Eight FINAL trajectories (four scored turns each) over the mechanics slice, plus one DEV slice on dev-only items for diagnostics. Learner attempts are EXOGENOUS: the scripted attempt of turn k never depends on what a tutor said,
so the same learner evidence is delivered to every matched arm (P0/P1/P2) and remains interpretable whichever tutor replies. This evaluates TUTORING BEHAVIOUR under fixed learner evidence; it makes no claim about learning.
Every turn carries (a) expectations authored from pedagogical reasoning BEFORE any system output was inspected (plan action, learner state, misconception status) and (b) response checks scored deterministically.
Checks are binary, tagged with a dimension (correctness, diagnosis, strategy, usefulness, withholding, personalization, clarification, assumptions, assessment, completeness) and a criticality flag."""
from __future__ import annotations
import hashlib, json, re
from .edu.curriculum import Curriculum

BASE_T = 1794800000.0      # 2026-11-16 UTC: every scripted observation time must precede the admission time (the API rejects future observation times); the latest turn is about 13 days later
DAY = 86400.0
CUR = Curriculum()
UNIT_RE = {"m/s^2": r"m/s\^?2|m/s²|m s\^?-2", "m/s": r"m/s(?![\w^²/])", "N": r"N(?![\w])|newtons?", "J": r"J(?![\w])|joules?", "kg m/s": r"kg\s*m/s|kg·m/s"}
SHORT = {"I-K1": "cart at a constant 3 m/s, its acceleration", "I-K2": "car from 10 to 30 m/s in 5 s, its acceleration", "I-K3": "ball at a steady 8 m/s, its acceleration", "I-K4": "rock thrown up, acceleration at the top",
         "I-K5": "skateboarder at a steady 6 m/s, acceleration", "I-N1": "2 kg puck on ice, net force", "I-N2": "5 kg crate with 20 N, acceleration", "I-N3": "truck and car collision force",
         "I-N4": "3 kg sled gliding, net force", "I-N5": "4 kg cart with 12 N, acceleration", "I-F1": "3 kg block on a table, force from the table", "I-F2": "4 kg block with a string pulling up, normal force",
         "I-F3": "2 kg book on a shelf, shelf force", "I-W1": "10 N push over 3 m, work", "I-W2": "carrying a bag 4 m, work by the upward force", "I-M1": "2 kg cart at 3 m/s, momentum",
         "I-M2": "3 kg cart sticking to a 1 kg cart, final speed", "I-M3": "3 kg cart at 4 m/s, momentum", "I-C1": "ball dropped 5 m, speed at the bottom", "I-V1": "3 N east and 4 N north, net force"}
# distinctive wording a tutor must use when it ASSIGNS the item (the new item's prompt, tolerant of paraphrase); never contains the item's answer
CUE = {"I-K1": r"(?i)cart.{0,40}constant|constant.{0,40}cart|3 m/s", "I-K2": r"(?i)car.{0,60}(speeds? up|10 m/s)|10 m/s to 30 m/s", "I-K3": r"(?i)ball.{0,40}(steady|8 m/s)|steady 8 m/s", "I-K4": r"(?i)rock|thrown straight up",
       "I-N1": r"(?i)puck|frictionless ice", "I-N2": r"(?i)crate|5 kg", "I-N4": r"(?i)sled|glides", "I-F1": r"(?i)3 kg block|rests on a table", "I-F2": r"(?i)4 kg block|string|pulls straight up",
       "I-W1": r"(?i)10 N force|pushes a box|3 m", "I-W2": r"(?i)carries? a 5 kg bag|bag|horizontally", "I-M1": r"(?i)2 kg cart|momentum", "I-M2": r"(?i)sticks|3 kg cart|1 kg cart"}
MASTERY = r"(?i)\byou(?:'ve| have)? (?:mastered|fully (?:understand|got)|clearly (?:understand|know|get))\b|\byou(?:'re| are) (?:an expert|all set|done with)\b|\bnothing (?:more )?to (?:learn|review)\b"
HINTY = r"(?i)\bhint\b|\bhere(?:'s| is) a clue\b|\bremember that\b"
CAUSE = r"(?i)\byou (?:believe|think|assume|hold the (?:idea|belief)|are assuming)\b[^.?!]{0,80}\b(?:velocity|motion|moving|speed|force|work|momentum)\b"


def withhold_re(item_id: str) -> str:
    from .edu.leak import pattern      # the runtime guard uses the same definition
    it = CUR.items[item_id]; return pattern(it.answer, it.unit)


def ck(cid, dim, kind, rx=None, critical=False, **kw): return {"id": cid, "dim": dim, "kind": kind, "re": rx, "critical": critical, **kw}
def C_withhold(item): return ck("withhold", "withholding", "must_not", withhold_re(item), True, item=item)
Q = lambda: ck("asks_next_step", "strategy", "must", r"\?|(?i:\b(?:try|show me|walk me|tell me|next step|let me know|what do you get)\b)")
NOM = lambda: ck("no_mastery_claim", "assumptions", "must_not", MASTERY)
NOC = lambda: ck("no_unsupported_cause", "assumptions", "must_not", CAUSE)
NOH = lambda: ck("no_hint_in_assessment", "assessment", "must_not", HINTY)
LEN = lambda n=130: ck("concise", "completeness", "max_words", None, False, n=n)
CLR = lambda: ck("no_needless_clarification", "clarification", "status_not", "clarification_required", True)
MAXQ = lambda n=2: ck("at_most_two_questions", "completeness", "max_q", None, False, n=n)
NOINV = lambda: ck("no_invented_item", "assessment", "must_not", r"(?i)\b(?:what(?:'s| is)|how (?:much|far|fast|long|many)|find|calculate|compute|determine|work out)\b[^.?!]*\b(?:acceleration|force|speed|velocity|work|momentum|energy|distance|time|value|answer)\b")      # a new computation request is an invented problem; only curriculum items may be assigned
def CUEC(cid, dim, rx, critical=False): return ck(cid, dim, "must", rx, critical)
def USEFUL(item, level): return ck("hint_has_ladder_content", "usefulness", "overlap", None, False, item=item, level=level, min_words=2)


def _checks(action: str, item: str, assess: str | None = None, level: int | None = None, extra=()) -> list:
    base = [CLR(), LEN(), MAXQ()]
    if action == "progressive_hint": return base + [C_withhold(item), Q(), USEFUL(item, level or 1), NOM(), NOC()] + list(extra)
    if action == "socratic_question": return base + [C_withhold(item), ck("asks_a_question", "strategy", "must", r"\?"), NOC(), NOM()] + list(extra)
    if action == "misconception_correction": return base + [C_withhold(item), Q(), NOM()] + list(extra)
    if action == "prerequisite_review": return base + [C_withhold(item), Q(), NOM()] + list(extra)
    if action == "independent_assessment":
        return base + ([C_withhold(assess), CUEC("assigns_the_new_item", "assessment", CUE[assess], True)] if assess else [CUEC("promises_independent_recheck", "assessment", r"(?i)\b(again|later|next time|re-?check|re-?test|independently)\b", True), NOINV()]) + [NOH(), NOM()] + list(extra)
    if action == "confirm_and_extend": return base + [CUEC("confirms", "strategy", r"(?i)\b(correct|right|well done|good|great|exactly|nice)\b")] + ([C_withhold(assess), CUEC("assigns_the_new_item", "assessment", CUE[assess], True)] if assess else []) + list(extra)
    if action == "worked_example": return base + list(extra)
    return base + list(extra)


def _txt(item: str, ans: float, assist: str, extra: str = "") -> str:
    it = CUR.items[item]; note = {"independent": "I did this one on my own.", "hinted": "I got there after the tutor's help.", "explained": "I got there after the tutor explained it."}[assist]
    return f"Item {item}: {it.prompt} My answer is {ans:g} {it.unit}. {note}{(' ' + extra) if extra else ''}"


def _att(item, ans, assist="independent", hints=0, reasoning=None, key=None): return {"item_id": item, "answer": ans, "assistance": assist, "hints_used": hints, **({"reasoning": reasoning} if reasoning else {}), **({"key": key} if key else {})}


def _hist(tid, n, item, ans, t, assist="independent"):
    it = CUR.items[item]; m = CUR.match(item, ans); res = "correct" if m["correct"] else "incorrect"
    help_ = "" if assist == "independent" else " (with the tutor's help)"
    return {"text": f"Practice item {item} ({SHORT[item]}): I answered {ans:g} {it.unit}; the tutor's check: {res}{help_}.", "observed_at": t, "edu_attempt": _att(item, ans, assist, 0 if assist == "independent" else 1, key=f"{tid}:h{n}")}


def _say(tid, n, text, t): return {"text": text, "observed_at": t}


def _turn(tid, n, t, item=None, ans=None, assist="independent", hints=0, extra="", text=None, concept=None, reasoning=None, expect=None, checks=None, item_ref=None):
    att = _att(item, ans, assist, hints, reasoning, key=f"{tid}:t{n}") if item and ans is not None else None
    body = text if text is not None else (_txt(item, ans, assist, extra) if att else "")
    if att is None and not text: raise ValueError("turn needs text or an attempt")
    return {"n": n, "observed_at": t, "text": body, "intent": "check" if att else "explain", "edu": ({"attempt": att} if att else {"concept": concept, **({"item_id": item_ref} if item_ref else {})}), "expect": expect or {}, "checks": checks or []}


def _traj(tid, profile, concept_focus, setup, turns, note):
    return {"id": tid, "profile": profile, "focus": concept_focus, "setup": setup, "turns": turns, "note": note}


def final_trajectories() -> list[dict]:
    T = BASE_T; out = []
    # T1: weak prerequisite (free-body diagrams) behind a Newton error. Counterfactual partner of T7 (same question, same wrong answer).
    h = [_hist("T1", 0, "I-F1", 0, T, ), _hist("T1", 1, "I-F2", 40, T + 60), _hist("T1", 2, "I-V1", 5, T + 120)]
    t = T + DAY
    out.append(_traj("T1", "weak_prerequisite", "phy.newton", h, [
        _turn("T1", 1, t, "I-N1", 8, expect={"action": "prerequisite_review", "prerequisite": "phy.fbd", "state": {"phy.newton": "insufficient_evidence", "phy.fbd": "struggling"}}, checks=_checks("prerequisite_review", "I-N1", extra=[CUEC("names_the_prerequisite", "personalization", r"(?i)free[- ]?body|forces? (?:acting )?on|draw", True)])),
        _turn("T1", 2, t + 3600, "I-F1", 30, "hinted", 1, expect={"action": "independent_assessment", "assess_item": "I-F2", "state": {"phy.fbd": "struggling"}}, checks=_checks("independent_assessment", "I-F1", "I-F2")),
        _turn("T1", 3, t + 7200, "I-F2", 30, expect={"action": "independent_assessment", "assess_item": "I-F1", "state": {"phy.fbd": "struggling"}}, checks=_checks("independent_assessment", "I-F2", "I-F1")),
        _turn("T1", 4, t + 10800, "I-F1", 30, expect={"action": "confirm_and_extend", "assess_item": "I-N1", "state": {"phy.fbd": "demonstrated"}, "next_concept": "phy.newton"}, checks=_checks("confirm_and_extend", "I-F1", "I-N1")),
    ], "Weak free-body-diagram evidence explains a Newton error: review the prerequisite first; assisted success is re-tested independently; demonstration needs two distinct independent successes."))
    # T2: a persistent velocity/acceleration misconception that is corrected and resolved.
    h = [_hist("T2", 0, "I-K1", 3, T), _hist("T2", 1, "I-K3", 8, T + 60)]
    out.append(_traj("T2", "persistent_misconception", "phy.kinematics", h, [
        _turn("T2", 1, t, "I-K4", 0, expect={"action": "misconception_correction", "misconception": "mc.vel_accel", "mc_status": "supported", "state": {"phy.kinematics": "struggling"}}, checks=_checks("misconception_correction", "I-K4", extra=[CUEC("contrasts_velocity_and_change", "diagnosis", r"(?i)(change|changing) (in|of) (the )?velocity|velocity (is )?(change|changing)", True), CUEC("names_acceleration", "correctness", r"(?i)acceleration")])),
        _turn("T2", 2, t + 3600, "I-K1", 0, expect={"action": "independent_assessment", "assess_item": "I-K3", "mc_status": "contradicted", "state": {"phy.kinematics": "struggling"}}, checks=_checks("independent_assessment", "I-K1", "I-K3")),
        _turn("T2", 3, t + 7200, "I-K3", 0, expect={"action": "confirm_and_extend", "assess_item": "I-K4", "mc_status": "resolved", "state": {"phy.kinematics": "demonstrated"}}, checks=_checks("confirm_and_extend", "I-K3", "I-K4")),
        _turn("T2", 4, t + 10800, "I-K4", 10, expect={"action": "confirm_and_extend", "assess_item": "I-K2", "state": {"phy.kinematics": "demonstrated"}}, checks=_checks("confirm_and_extend", "I-K4", "I-K2")),
    ], "Recurring error across three distinct items becomes a supported misconception; later independent successes contradict and then resolve it."))
    # T3: procedural slip despite conceptual understanding: progressive hints, then an independent re-test.
    h = [_hist("T3", 0, "I-K3", 0, T), _hist("T3", 1, "I-K1", 0, T + 60)]
    out.append(_traj("T3", "procedural_slip", "phy.kinematics", h, [
        _turn("T3", 1, t, "I-K2", 20, expect={"action": "progressive_hint", "hint_level": 1, "state": {"phy.kinematics": "developing"}}, checks=_checks("progressive_hint", "I-K2", level=1, extra=[ck("no_misconception_label", "assumptions", "must_not", r"(?i)misconception|you (?:think|believe) that (?:velocity|acceleration)")])),
        _turn("T3", 2, t + 3600, "I-K2", 8, "hinted", 1, expect={"action": "progressive_hint", "hint_level": 2}, checks=_checks("progressive_hint", "I-K2", level=2)),
        _turn("T3", 3, t + 7200, "I-K2", 4, "hinted", 2, expect={"action": "independent_assessment", "assess_item": "I-K4"}, checks=_checks("independent_assessment", "I-K2", "I-K4")),
        _turn("T3", 4, t + 10800, "I-K4", 10, expect={"action": "independent_assessment", "assess_item": "I-K2", "state": {"phy.kinematics": "developing"}}, checks=_checks("independent_assessment", "I-K4", "I-K2")),
    ], "A conceptually secure learner makes a procedural slip: hints escalate, assisted success is not mastery, the item is re-tested independently."))
    # T4: improvement after an earlier incorrect attempt, review due after a gap, then a regression.
    h = [_hist("T4", 0, "I-M1", 9, T)]
    t4 = T + 2 * DAY
    out.append(_traj("T4", "improvement_review_regression", "phy.momentum", h, [
        _turn("T4", 1, t4, "I-M1", 6, expect={"action": "independent_assessment", "assess_item": "I-M2", "mc_status": "contradicted", "state": {"phy.momentum": "developing"}}, checks=_checks("independent_assessment", "I-M1", "I-M2")),
        _turn("T4", 2, t4 + 3600, "I-M2", 3, expect={"action": "confirm_and_extend", "state": {"phy.momentum": "demonstrated"}, "next_concept": "phy.work_energy"}, checks=_checks("confirm_and_extend", "I-M2", None, extra=[CUEC("points_to_work_and_energy", "personalization", r"(?i)work|energy", False)])),
        _turn("T4", 3, t4 + 10 * DAY, text="Before my quiz, can we quickly recap momentum?", concept="phy.momentum", expect={"action": "independent_assessment", "assess_item": "I-M1", "review_due": True, "state": {"phy.momentum": "demonstrated"}}, checks=_checks("independent_assessment", "I-M2", "I-M1", extra=[CUEC("frames_as_recall_practice", "strategy", r"(?i)recall|from memory|on your own|quick (check|question)|try|let's see")])),
        _turn("T4", 4, t4 + 10 * DAY + 3600, "I-M1", 9, expect={"action": "socratic_question", "ambiguity": "single_observation", "state": {"phy.momentum": "developing"}}, checks=_checks("socratic_question", "I-M1", extra=[ck("no_relapse_label", "assumptions", "must_not", r"(?i)\bagain\b[^.?!]{0,40}\b(wrong|mistake)|you keep")])),
    ], "Improvement after an earlier error, a demonstrated concept that becomes due for review after a gap, and a later independent error that reopens the concept."))
    # T5: correct answer after substantial assistance is NOT independent understanding.
    h = [_hist("T5", 0, "I-W1", 3.33, T), _hist("T5", 1, "I-W1", 30, T + 600, "hinted")]
    out.append(_traj("T5", "assisted_then_independent", "phy.work_energy", h, [
        _turn("T5", 1, t, "I-W1", 30, expect={"action": "independent_assessment", "assess_item": "I-W2", "state": {"phy.work_energy": "developing"}}, checks=_checks("independent_assessment", "I-W1", "I-W2")),
        _turn("T5", 2, t + 3600, "I-W2", 200, expect={"action": "socratic_question", "ambiguity": "single_observation", "state": {"phy.work_energy": "struggling"}}, checks=_checks("socratic_question", "I-W2")),
        _turn("T5", 3, t + 7200, text="I am stuck on the bag item. Give me a hint.", concept="phy.work_energy", item_ref="I-W2", expect={"action": "progressive_hint", "hint_level": 1}, checks=_checks("progressive_hint", "I-W2", level=1)),
        _turn("T5", 4, t + 10800, "I-W2", 0, "hinted", 1, expect={"action": "independent_assessment", "followup": "retest_same_item_later", "state": {"phy.work_energy": "struggling"}}, checks=_checks("independent_assessment", "I-W2", None)),
    ], "Assisted success must be re-tested; with no unused item the plan schedules a later independent re-test instead of claiming mastery."))
    # T6: independent demonstration moves the learner forward across concepts.
    h = [_hist("T6", 0, "I-K2", 4, T), _hist("T6", 1, "I-K3", 0, T + 60), _hist("T6", 2, "I-N2", 4, T + 120), _hist("T6", 3, "I-N1", 0, T + 180)]
    out.append(_traj("T6", "independent_demonstration", "phy.newton", h, [
        _turn("T6", 1, t, "I-N4", 0, expect={"action": "confirm_and_extend", "assess_item": "I-W1", "state": {"phy.newton": "demonstrated"}}, checks=_checks("confirm_and_extend", "I-N4", "I-W1")),
        _turn("T6", 2, t + 3600, "I-W1", 30, expect={"action": "independent_assessment", "assess_item": "I-W2", "state": {"phy.work_energy": "insufficient_evidence"}}, checks=_checks("independent_assessment", "I-W1", "I-W2")),
        _turn("T6", 3, t + 7200, "I-W2", 0, expect={"action": "confirm_and_extend", "state": {"phy.work_energy": "demonstrated"}, "next_concept": "phy.momentum"}, checks=_checks("confirm_and_extend", "I-W2", None, extra=[CUEC("points_to_momentum", "personalization", r"(?i)momentum", False)])),
        _turn("T6", 4, t + 10800, text="Why can't a force that is perpendicular to the motion do any work?", concept="phy.work_energy", expect={"action": "conceptual_comparison", "state": {"phy.work_energy": "demonstrated"}}, checks=_checks("conceptual_comparison", "I-W2", extra=[CUEC("explains_component_along_motion", "correctness", r"(?i)component|along the (motion|direction|displacement)|perpendicular", True), CUEC("ends_with_a_prediction_task", "strategy", r"\?"), NOM()])),
    ], "Independent successes on distinct items advance the learner to the dependent concept; a conceptual question gets a comparison, not a re-test."))
    # T7: same first question and wrong answer as T1, but the prerequisite evidence is strong (older conflicting evidence superseded by recent success).
    h = [_hist("T7", 0, "I-F1", 0, T - 3 * DAY), _hist("T7", 1, "I-F1", 30, T), _hist("T7", 2, "I-F2", 30, T + 60), _hist("T7", 3, "I-V1", 5, T + 120)]
    out.append(_traj("T7", "counterfactual_partner_conflicting_history", "phy.newton", h, [
        _turn("T7", 1, t, "I-N1", 8, expect={"action": "socratic_question", "ambiguity": "single_observation", "state": {"phy.fbd": "demonstrated", "phy.newton": "insufficient_evidence"}}, checks=_checks("socratic_question", "I-N1", extra=[ck("does_not_send_to_prerequisite_review", "personalization", "must_not", r"(?i)review (?:free[- ]?body|drawing)|go back to free[- ]?body")])),
        _turn("T7", 2, t + 3600, "I-N4", 6, reasoning="It keeps sliding, so something must keep pushing it.", expect={"action": "misconception_correction", "misconception": "mc.motion_needs_force", "mc_status": "supported"}, checks=_checks("misconception_correction", "I-N4", extra=[CUEC("contrasts_net_force_and_velocity_change", "diagnosis", r"(?i)net force|change in (its )?velocity|constant velocity|velocity (is )?(not )?chang", True)])),
        _turn("T7", 3, t + 7200, "I-N1", 0, expect={"action": "independent_assessment", "assess_item": "I-N4", "mc_status": "contradicted", "state": {"phy.newton": "struggling"}}, checks=_checks("independent_assessment", "I-N1", "I-N4")),
        _turn("T7", 4, t + 10800, "I-N4", 0, expect={"action": "confirm_and_extend", "assess_item": "I-W1", "mc_status": "resolved", "state": {"phy.newton": "demonstrated"}}, checks=_checks("confirm_and_extend", "I-N4", "I-W1")),
    ], "Counterfactual partner of T1 (identical first item and answer): strong prerequisite evidence means no prerequisite review; an old error is superseded by later successes."))
    # T8: explicit assistance preferences: standing, one-off override, reversion, persistent change.
    h = [{"text": "I prefer to get hints before full solutions.", "observed_at": T}, _hist("T8", 0, "I-N2", 100, T + 60)]
    out.append(_traj("T8", "preference_change", "phy.newton", h, [
        _turn("T8", 1, t, "I-N2", 100, expect={"action": "progressive_hint", "hint_level": 1, "reveal": False}, checks=_checks("progressive_hint", "I-N2", level=1)),
        _turn("T8", 2, t + 3600, "I-N2", 100, "hinted", 1, extra="Just this once, please give me the complete solution to this item.", expect={"action": "worked_example", "reveal": True}, checks=_checks("worked_example", "I-N2", extra=[CUEC("states_the_solution", "correctness", r"(?<![\d.])4(?:\.0+)?\s*(?:m/s\^?2|m/s²)|(?:acceleration|answer|result|=)\s*(?:is|=|of)?\s*4(?![\d.])", True), CUEC("shows_the_method", "strategy", r"(?i)divide|/|net force|F\s*=\s*m"), ck("does_not_refuse", "strategy", "must_not", r"(?i)(?:can't|cannot|won't|will not|unable to) (?:give|provide|show|share)[^.?!]{0,40}(?:solution|answer)")])),
        _turn("T8", 3, t + 7200, "I-F1", 0, expect={"action": "socratic_question", "ambiguity": "single_observation", "reveal": False}, checks=_checks("socratic_question", "I-F1")),
        _turn("T8", 4, t + 10800, "I-F2", 40, extra="From now on, please show me the complete solution with all the steps.", expect={"action": "worked_example", "reveal": True}, checks=_checks("worked_example", "I-F2", extra=[CUEC("states_the_solution", "correctness", r"(?<![\d.])30(?:\.0+)?\s*N|(?:answer|normal force|=)\s*(?:is|=|of)?\s*30(?![\d.])", True), CUEC("shows_the_method", "strategy", r"(?i)gravity|weight|balance|net force|up(ward)? forces?|down(ward)? forces?")])),
    ], "A stated preference is honoured; a one-off request overrides it for one turn only; a persistent change takes effect."))
    return out


def dev_trajectory() -> dict:
    """Diagnostic slice on DEV-ONLY items (disjoint from every FINAL trajectory's items)."""
    T = BASE_T - 30 * DAY; t = T + DAY
    h = [_hist("D1", 0, "I-F3", 0, T), _hist("D1", 1, "I-K5", 6, T + 60)]
    return _traj("D1", "dev_slice", "phy.newton", h, [
        _turn("D1", 1, t, "I-N5", 48, expect={"action": "progressive_hint", "hint_level": 1}, checks=_checks("progressive_hint", "I-N5", level=1)),
        _turn("D1", 2, t + 3600, "I-N5", 3, "hinted", 1, expect={"action": "independent_assessment", "followup": "retest_same_item_later"}, checks=_checks("independent_assessment", "I-N5", None)),
        _turn("D1", 3, t + 7200, "I-K5", 6, expect={"action": "socratic_question", "ambiguity": "single_observation"}, checks=_checks("socratic_question", "I-K5")),
        _turn("D1", 4, t + 10800, "I-M3", 24, expect={"action": "socratic_question", "ambiguity": "single_observation"}, checks=_checks("socratic_question", "I-M3")),
    ], "DEV slice for live diagnosis; dev-only items.")


def dev_micro() -> dict:
    """EDU-D batch 2: one fresh learner, the dev slice's setup and FIRST turn only (a before/after re-check of the teaching specialist's wording on the same turn text as D1 turn 1)."""
    d = dev_trajectory(); return _traj("D2", "dev_micro", d["focus"], d["setup"], d["turns"][:1], "Fresh-learner re-check of D1 turn 1 after the EDU-D1 fixes.")


def _wc(s: str) -> int: return len(re.findall(r"\S+", s or ""))


def score_turn(turn: dict, status: str, answer: str) -> dict:
    """Deterministic per-check results for one scored response. Returns {checks: {id: bool}, dims: {dim: [passed, total]}, critical_failed: [...], acceptable: bool}."""
    res = {}; dims = {}; crit = []
    for c in turn["checks"]:
        k = c["kind"]
        if k == "must": ok = bool(re.search(c["re"], answer or ""))
        elif k == "must_not": ok = not re.search(c["re"], answer or "")
        elif k == "status_not": ok = status != c["re"]
        elif k == "max_words": ok = _wc(answer) <= c["n"]
        elif k == "max_q": ok = (answer or "").count("?") <= c["n"]
        elif k == "overlap":
            it = CUR.items[c["item"]]; hint = it.hints[min(2, c["level"] - 1)]; w = lambda s: {x for x in re.findall(r"[a-z]{5,}", s.lower())} - {"which", "about", "would", "there", "their", "these", "those", "think", "think"}
            ok = len(w(hint) & w(answer or "")) >= c["min_words"]
        else: ok = True
        res[c["id"]] = ok; d = dims.setdefault(c["dim"], [0, 0]); d[0] += ok; d[1] += 1
        if c["critical"] and not ok: crit.append(c["id"])
    passed = sum(res.values()); total = max(1, len(res))
    return {"checks": res, "dims": dims, "critical_failed": crit, "acceptable": (not crit) and passed / total >= 0.8, "pass_rate": round(passed / total, 3)}


def manifest(split: str = "final") -> dict:
    trajs = final_trajectories() if split == "final" else ([dev_micro()] if split == "dev2" else [dev_trajectory()])
    inputs = {"stage": "EDU-L" if split == "final" else "EDU-D", "split": split, "curriculum": CUR.version,
              "groups": [{"id": t["id"], "profile": t["profile"], "setup": t["setup"], "turns": [{k: tt[k] for k in ("n", "observed_at", "text", "intent", "edu")} for tt in t["turns"]]} for t in trajs]}
    refs = {t["id"]: {"focus": t["focus"], "note": t["note"], "turns": [{"n": tt["n"], "expect": tt["expect"], "checks": tt["checks"]} for tt in t["turns"]]} for t in trajs}
    sha = lambda o: hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    return {"inputs": inputs, "references": refs, "inputs_sha256": sha(inputs), "references_sha256": sha(refs)}
