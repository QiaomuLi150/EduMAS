"""Pedagogical controller (M22): an ordered, interpretable rule ladder that decides WHAT KIND of instruction to give before any model is called. Inputs are the learner's current request, the graded
attempt (if any), the evidence-based learner state, the curriculum prerequisites, explicit assistance preferences and constraints. Output is an InstructionPlan with reason codes and the (optional)
specialists that are worth activating. Every mandatory constraint (hint-only, answer withholding) is decided here and enforced by deterministic checks downstream, never by an optional specialist."""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict
from .natural import not_negated
from . import instruct

FULL = re.compile(r"(?i)\b(?:full|complete|whole|step[- ]by[- ]step)\s+(?:explanation|solution|answer)\b|\bjust\s+(?:tell|give)\s+me\s+the\s+answer\b|\bshow\s+me\s+the\s+(?:whole\s+|full\s+)?solution\b")
HINTY = re.compile(r"(?i)\b(?:hint|stuck|nudge|clue)\b")
HINT_FAMILY = {"progressive_hint", "socratic_question", "misconception_correction", "prerequisite_review"}
ACTIONS = ("direct_explanation", "progressive_hint", "socratic_question", "worked_example", "misconception_correction", "prerequisite_review", "conceptual_comparison", "independent_assessment", "confirm_and_extend", "clarify", "acknowledge")


@dataclass
class Plan:
    action: str; concept: str | None; item_id: str | None = None; hint_level: int | None = None; misconception: str | None = None; prerequisite: str | None = None
    assess_item: str | None = None; next_concept: str | None = None; followup: str | None = None; withhold_answer: bool = True; reasons: list = field(default_factory=list); ambiguity: str | None = None; preference: str | None = None
    activation: dict = field(default_factory=dict); not_activated: dict = field(default_factory=dict); state_summary: dict = field(default_factory=dict)
    style: str | None = None; style_avoid: list = field(default_factory=list); depth: str | None = None; goal: dict | None = None; evidence: list = field(default_factory=list); experience: list = field(default_factory=list)
    verdict: dict | None = None      # M28.1 (p4): the value the learner gave or asked about and whether it is right; the correct value is never in it
    def as_dict(self) -> dict: return asdict(self)


def pick_item(cur, edu, learner_id: str, concept: str, prefer: tuple = (), exclude: set | None = None, actor=None, split: str | None = None) -> str | None:
    """Next assessment item on a concept: a preferred item (probe/transfer) that is not excluded and not already answered independently and correctly, else the first such item of the same split, else None."""
    exclude = set(exclude or ())
    obs = edu.observations(learner_id, concept, actor)
    done = {o["item_id"] for o in obs if o["outcome"] == "correct" and o["assistance"] == "independent"}
    if instruct.corrected(): return _progress(cur, obs, concept, prefer, exclude, done, split)
    for p in prefer:
        if p and p not in exclude and p not in done and p in cur.items and cur.items[p].concept == concept: return p
    for it in sorted(cur.items_for(concept, split), key=lambda i: i.id):
        if it.id not in exclude and it.id not in done: return it.id
    return None


def _progress(cur, obs, concept, prefer, exclude, done, split) -> str | None:
    """M28 order: an exercise never tried, then one never got right, then one solved only with help (a fair re-check later), oldest first; the one just answered comes last. Solved alone: not offered (spaced review is review_item's job)."""
    answered = sorted((o for o in obs if o.get("item_id") and o["outcome"] in ("correct", "incorrect")), key=lambda o: o["observed_at"] or 0.0)
    last = answered[-1]["item_id"] if answered else None
    seen = {o["item_id"]: o["observed_at"] or 0.0 for o in answered}; right = {o["item_id"] for o in answered if o["outcome"] == "correct"}
    pool = [i.id for i in cur.items_for(concept, split) if i.id not in exclude and i.id not in done]
    if not pool: return None
    return min(pool, key=lambda i: (i == last, 0 if i not in seen else (2 if i in right else 1), i not in prefer, seen.get(i, 0.0), i))


def review_item(cur, edu, learner_id: str, concept: str, actor=None, split: str | None = None) -> str | None:
    """Spaced retrieval: the item whose last independent correct answer is oldest."""
    last = {}
    for o in edu.observations(learner_id, concept, actor):
        if o["outcome"] == "correct" and o["assistance"] == "independent" and o["item_id"] in cur.items and (split is None or cur.items[o["item_id"]].split == split): last[o["item_id"]] = o["observed_at"] or 0.0
    return min(last, key=last.get) if last else None


def _next_concept(cur, edu, learner_id, concept, now, actor):
    """(item_concept, suggestion). (1) a dependent concept the learner already tried and has not demonstrated is where to RETURN (it was blocked by this concept); (2) else the first dependent whose
    prerequisites are all demonstrated (mastery learning); (3) else the first unmet prerequisite of the first dependent, as the suggestion only."""
    st = lambda c: edu.estimate(learner_id, c, now, actor)["state"]
    deps = cur.dependents(concept)
    blocked = [d for d in deps if st(d) not in ("unassessed", "demonstrated")]
    if blocked: return blocked[0], blocked[0]
    for d in deps:
        if not [q for q in cur.prerequisites(d, 1) if q != concept and st(q) != "demonstrated"]: return d, d
    if deps:
        unmet = [q for q in cur.prerequisites(deps[0], 1) if q != concept and st(q) != "demonstrated"]
        return None, (unmet[0] if unmet else None)
    return None, None


def decide(cur, edu, learner_id: str, req: dict, graded: dict | None, now: float | None = None, answer_policy: str | None = None, actor=None, *, prefs: dict | None = None, goals: list | None = None, strategies: list | None = None, experience: bool = False, hypotheses: list | None = None) -> Plan:
    """M23 additions (all optional, default behaviour is exactly M22): `prefs` = effective typed preferences {key: {value, avoid, ...}}, `goals` = active goals, `strategies` = delivered strategy rows, `experience` = enable the
    strategy-history rules. req['edu']['intents'] carries natural-language intents (hint / full_solution / next_question / understood_claim / explain)."""
    text = req.get("text") or ""; prefs = prefs or {}; ints = (req.get("edu") or {}).get("intents") or {}
    override = False
    if prefs.get("pref.answer_policy"): answer_policy = prefs["pref.answer_policy"]["value"]
    hint_only = req.get("constraint") == "hint_only" or answer_policy == "hint_only"
    if hint_only and req.get("constraint") != "hint_only" and (prefs.get("pref.answer_policy") or {}).get("scope") == "persistent" and (ints.get("full_solution") or not_negated(FULL, text)):
        hint_only, answer_policy, override = False, None, True      # precedence: this turn's explicit request beats a STANDING preference (the stored preference itself is not changed)
    wants_full = not_negated(FULL, text); wants_hint = bool(HINTY.search(text)) or req.get("intent") == "hint" or hint_only
    wants_full = wants_full or bool(ints.get("full_solution")); wants_hint = wants_hint or bool(ints.get("hint")) or hint_only
    allow_reveal = (not hint_only) and (wants_full or answer_policy == "reveal")
    edu_in = req.get("edu") or {}; concept = graded["concept"] if graded else edu_in.get("concept")
    item_id = graded["item_id"] if graded else edu_in.get("item_id")
    if concept is None and item_id in cur.items: concept = cur.items[item_id].concept
    if ints.get("chat") and not graded and instruct.at_least("p4"): return Plan("acknowledge", None, reasons=["nothing_asked_or_offered", "acknowledge_and_leave_the_next_step_to_the_learner"], preference=answer_policy)
    if concept is None or concept not in cur.scope: return Plan("clarify", None, reasons=["no_target_concept"], preference=answer_policy)
    st = edu.estimate(learner_id, concept, now, actor); mcs = edu.misconceptions(learner_id, concept, actor); gaps = edu.prerequisite_gaps(learner_id, concept, now, actor)
    evid_gap = [g for g in gaps if g["gap"] == "evidenced"]; hints_used = (graded or {}).get("hints_used", int(edu_in.get("hints_used", 0) or 0))
    p = Plan("direct_explanation", concept, item_id=item_id, withhold_answer=not allow_reveal, preference=answer_policy,
             state_summary={"state": st["state"], "confidence": st["confidence"], "needs_review": st["needs_review"], "misconceptions": [(m["id"], m["status"]) for m in mcs], "prerequisite_gaps": [g["concept"] for g in evid_gap]})
    level = min(3, hints_used + 1)
    hy = [h for h in (hypotheses or []) if h.get("id") in cur.misconceptions and cur.misconceptions[h["id"]]["concept"] == concept and not str(h.get("status", "")).startswith("verified")]
    if graded is not None:
        cand = graded["candidate_misconception"]; cst = next((m["status"] for m in mcs if m["id"] == cand), None)
        if graded["correct"]:
            if graded["assistance"] != "independent":
                p.action, p.assess_item = "independent_assessment", pick_item(cur, edu, learner_id, concept, (cur.items[item_id].transfer_item,), {item_id}, actor, cur.items[item_id].split); p.reasons += ["correct_with_assistance", "assisted_success_is_not_mastery"]
                if p.assess_item is None: p.followup = "retest_same_item_later"; p.reasons.append("no_unused_item_retest_later")
            elif st["state"] == "demonstrated":
                nxt, sug = _next_concept(cur, edu, learner_id, concept, now, actor); sp = cur.items[item_id].split
                p.action, p.reasons, p.next_concept = "confirm_and_extend", ["independent_success", "concept_demonstrated"], sug
                p.assess_item = pick_item(cur, edu, learner_id, nxt, (), None, actor, sp) if nxt else pick_item(cur, edu, learner_id, concept, (cur.items[item_id].transfer_item,), {item_id}, actor, sp)
                if st["needs_review"]: p.reasons.append("review_due")
            else:
                p.action, p.assess_item = "independent_assessment", pick_item(cur, edu, learner_id, concept, (cur.items[item_id].transfer_item,), {item_id}, actor, cur.items[item_id].split); p.reasons += ["correct_but_unconfirmed", "need_a_second_distinct_item"]
                if p.assess_item is None: p.followup = "retest_same_item_later"; p.reasons.append("no_unused_item_retest_later")
        else:
            if evid_gap and st["state"] in ("struggling", "insufficient_evidence", "developing") and cst != "supported":
                p.action, p.prerequisite = "prerequisite_review", evid_gap[0]["concept"]; p.reasons += ["target_not_demonstrated", "prerequisite_evidenced_gap"]
            elif cand and cst in ("supported", "contradicted"):
                p.action, p.misconception, p.hint_level = "misconception_correction", cand, level; p.reasons += ["misconception_supported_by_distinct_items"]
            elif cand:
                p.action, p.misconception = "socratic_question", cand; p.ambiguity = "single_observation"; p.assess_item = cur.items[item_id].probe_item
                p.reasons += ["misconception_hypothesis_only", "elicit_reasoning_before_labeling", "probe_item_scheduled"]
            elif (graded["error_type"] or "").startswith("proc."):
                p.action, p.hint_level = "progressive_hint", level; p.reasons += ["procedural_error", graded["error_type"]]
            else:
                p.action, p.ambiguity = "socratic_question", "unclassified_error"; p.reasons += ["unclassified_error", "ask_for_the_learners_steps_instead_of_guessing_a_cause"]
                if graded.get("reasoning"): p.activation["diagnostic"] = "unclassified error with learner reasoning available: classify among candidate misconceptions or answer 'unclear'"
            if experience and hints_used >= 3 and p.action in ("progressive_hint", "misconception_correction", "socratic_question") and not allow_reveal:      # R1: the 3-level ladder is spent and the learner is still wrong: do not repeat it
                unmet = [g for g in gaps if g["gap"] in ("evidenced", "unassessed")]
                if unmet and p.action != "prerequisite_review": p.action, p.prerequisite, p.hint_level = "prerequisite_review", unmet[0]["concept"], None; p.reasons.append("hint_ladder_exhausted_review_prerequisite"); p.experience.append("R1")
                elif p.action != "socratic_question": p.action, p.hint_level = "socratic_question", None; p.ambiguity = p.ambiguity or "ladder_exhausted"; p.reasons.append("hint_ladder_exhausted_ask_for_the_learners_steps"); p.experience.append("R1")
            if allow_reveal and (wants_full or answer_policy == "reveal"): p.action = "worked_example"; p.reasons.append("learner_requested_full_solution_and_it_is_permitted" if wants_full else "standing_preference_reveal")
    else:
        if ints.get("move_on") and not (wants_hint and item_id):      # only graded, unaided work decides whether practice may be skipped
            if st["state"] == "demonstrated":
                nxt, sug = _next_concept(cur, edu, learner_id, concept, now, actor)
                p.action, p.next_concept = "confirm_and_extend", sug
                p.assess_item = pick_item(cur, edu, learner_id, nxt, (), None, actor, cur.active_split) if nxt else None
                p.reasons += ["learner_asks_to_move_on", "concept_demonstrated"]
            elif evid_gap:
                p.action, p.prerequisite = "prerequisite_review", evid_gap[0]["concept"]; p.reasons += ["learner_asks_to_move_on", "not_yet_demonstrated", "prerequisite_evidenced_gap"]
            else:
                p.action, p.assess_item = "independent_assessment", pick_item(cur, edu, learner_id, concept, (), None, actor, cur.active_split)
                p.reasons += ["learner_asks_to_move_on", "not_yet_demonstrated", "self_report_is_not_evidence"]
                if p.assess_item is None: p.followup = "no_unused_item"; p.reasons.append("no_unused_item")
        elif (ints.get("next_question") or ints.get("understood_claim")) and not (wants_hint and item_id):
            nxt, sug = (None, None)
            if st["state"] == "demonstrated": nxt, sug = _next_concept(cur, edu, learner_id, concept, now, actor)
            tgt = nxt or concept; p.action = "independent_assessment"; p.next_concept = sug
            p.assess_item = pick_item(cur, edu, learner_id, tgt, (), None, actor, cur.active_split)
            p.reasons += (["learner_reports_understanding", "self_report_is_not_evidence", "verify_with_an_independent_item"] if ints.get("understood_claim") else ["learner_requested_another_item"])
            if p.assess_item is None: p.followup = "no_unused_item"; p.reasons.append("no_unused_item")
        elif hy and not wants_hint and not (wants_full and allow_reveal):
            mid = hy[0]["id"]; done = {o["item_id"] for o in edu.observations(learner_id, concept, actor) if o["outcome"] == "correct" and o["assistance"] == "independent"}
            reveal = [i.id for i in cur.items_for(concept, cur.active_split) if any(d.get("misconception") == mid for d in i.distractors) and i.id not in done and i.id != item_id]
            p.misconception, p.ambiguity = mid, "claimed_not_verified"; p.reasons += ["misconception_claimed_in_explanation", "a_claim_is_not_verification"]
            if reveal: p.action, p.assess_item = "independent_assessment", reveal[0]; p.reasons.append("request_a_discriminating_item")
            else: p.action = "socratic_question"; p.reasons.append("no_discriminating_item_left_ask_for_reasoning")
        elif wants_hint and item_id:
            # M26-P defect: a learner missing a prerequisite got an ordinary hint unless the TARGET was already 'struggling'. The first help request now goes to the prerequisite; later ones continue the hints.
            if evid_gap and (st["state"] == "struggling" or (st["state"] != "demonstrated" and hints_used == 0)): p.action, p.prerequisite = "prerequisite_review", evid_gap[0]["concept"]; p.reasons += ["hint_requested", "prerequisite_evidenced_gap"]
            else: p.action, p.hint_level = "progressive_hint", level; p.reasons += ["hint_requested"]
        elif st["state"] == "demonstrated" and st["needs_review"]: p.action, p.assess_item = "independent_assessment", review_item(cur, edu, learner_id, concept, actor); p.reasons += ["review_due", "retrieval_practice_instead_of_restating"]
        elif wants_full and allow_reveal: p.action = "worked_example" if st["state"] in ("unassessed", "insufficient_evidence") else "direct_explanation"; p.reasons += ["learner_requested_full_explanation_and_it_is_permitted"]
        elif st["state"] in ("unassessed", "insufficient_evidence"): p.action, p.assess_item = "direct_explanation", pick_item(cur, edu, learner_id, concept, (), None, actor, cur.active_split); p.reasons += ["first_encounter_or_thin_evidence", "check_after_explaining"]
        elif st["state"] == "demonstrated": p.action = "conceptual_comparison"; p.reasons += ["concept_demonstrated", "deepen_not_repeat"]
        else: p.action = "direct_explanation"; p.reasons += ["explanation_requested"]
    if hint_only and p.action in ("direct_explanation", "worked_example"): p.action = "progressive_hint"; p.hint_level = level; p.reasons.append("hint_only_constraint_overrides")
    if p.action in ("progressive_hint", "socratic_question", "misconception_correction", "prerequisite_review") and hint_only is False and p.hint_level is None and p.action == "progressive_hint": p.hint_level = level
    if p.action in HINT_FAMILY: p.activation["teaching"] = "leak-sensitive personalised wording"
    else: p.not_activated["teaching"] = f"action {p.action} needs no leak-sensitive rewrite"
    if "diagnostic" not in p.activation: p.not_activated["diagnostic"] = "attempt classified deterministically or absent"
    if override: p.reasons.append("current_instruction_overrides_standing_preference")
    p.not_activated["domain_solver"] = "reference solution and worked examples are in the curriculum (verified)"
    # ---- M23: typed preferences and goals shape HOW the plan is delivered; they never change what counts as evidence
    stp = prefs.get("pref.style") or {}; p.style = stp.get("value"); p.style_avoid = list(stp.get("avoid") or []); p.depth = (prefs.get("pref.depth") or {}).get("value")
    g = next((x for x in (goals or []) if not x.get("expired") and x.get("concept")), None)
    if g: p.goal = {"key": g["key"], "concept": g["concept"], "deadline": g.get("deadline")}
    if g and p.next_concept == g["concept"]: p.reasons.append("next_concept_matches_learner_goal")
    if experience:
        # R4: a supported misconception that no independent attempt on a revealing item has contradicted is revisited with an item that can reveal it
        if p.action in ("independent_assessment", "confirm_and_extend") and p.assess_item is not None:
            open_m = [m for m in mcs if m["status"] == "supported"]
            for m in open_m:
                done = {o["item_id"] for o in edu.observations(learner_id, concept, actor) if o["outcome"] == "correct" and o["assistance"] == "independent"}
                reveal = [i.id for i in cur.items_for(concept, cur.items[p.assess_item].split if p.assess_item in cur.items else None) if any(d.get("misconception") == m["id"] for d in i.distractors) and i.id != item_id and i.id not in done]
                if reveal and p.assess_item not in reveal: p.assess_item = reveal[0]; p.reasons.append("unresolved_misconception_revisit"); p.experience.append("R4"); break
        # R2: an explanation already delivered twice on this concept followed by independent errors is not repeated
        if p.action == "direct_explanation" and strategies:
            if _stalled_explanations(edu, learner_id, concept, strategies, actor) >= 2:
                p.action = "worked_example" if (concept in cur.worked and not hint_only) else "socratic_question"; p.reasons.append("explanation_repeated_without_progress"); p.experience.append("R2")
    return p


def _stalled_explanations(edu, learner_id: str, concept: str, strategies: list, actor=None) -> int:
    """Delivered direct explanations on `concept` after which the learner's next independent attempts on the concept were still incorrect (no later independent success)."""
    obs = [o for o in edu.observations(learner_id, concept, actor) if o["kind"] in ("attempt", "correction") and o["assistance"] == "independent"]; n = 0
    for s in strategies:
        if s.get("concept_id") != concept or s.get("action") != "direct_explanation": continue
        after = [o for o in obs if (o["observed_at"] or 0.0) > (s.get("observed_at") or 0.0)]
        if after and after[0]["outcome"] == "incorrect" and not any(o["outcome"] == "correct" for o in after): n += 1
    return n
