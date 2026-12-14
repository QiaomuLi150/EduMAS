"""Educational context compilation (M22). Three model-facing blocks, each only what the role needs:
  curriculum  - the target concept, prerequisites, the item, the PRIVATE reference answer, common wrong answers with what they usually indicate, the expert hint ladder (given to every pedagogy arm, P0 included)
  state       - the evidence-based learner state (P1/P2 only): what the learner has demonstrated, what is uncertain, which misconceptions are supported by how many distinct items
  plan        - the deterministic instructional plan rendered as a system-level pedagogical instruction (P1/P2 only)
P0 additionally gets a strong generic tutoring instruction (active learning, one idea at a time, hint ladder, retry after help) and no state/plan."""
from __future__ import annotations
import os

PEDAGOGY_P0 = ("[PEDAGOGY] Act as an expert physics tutor. Make the learner do the thinking: prefer a diagnostic question or a hint over a lecture; give one new idea at a time; match the depth of help to what the learner has already "
               "shown (use the learner's earlier attempts in the memory above to judge their level and recurring errors). When hints are wanted, give the weakest sufficient hint first (point to the relevant concept, then "
               "name the principle or first step, then set up the method) and never state the final answer of the current item unless the learner explicitly asks for the full solution and it is allowed. If a recurring "
               "error suggests a missing prerequisite, review that prerequisite briefly. Do not call the learner wrong without saying what is right about their attempt. After help, invite an independent retry. "
               "Respect every stated preference and constraint. Reply in at most 120 words.")
LEVEL = {1: "point at the relevant concept or obstacle without giving a step", 2: "name the principle or the first step, without computing anything", 3: "set up the method (symbolic) so the learner only substitutes and computes"}
ACTION_TEXT = {
 "progressive_hint": "Give hint level {level} of 3: {levelmeaning}. Base it on the expert hint below, rephrase it for this learner, and ask the learner to take the next step.",
 "socratic_question": "Do NOT name or assume a cause yet. Ask ONE question that makes the learner state their reasoning or predict what happens next (for example what they expected a quantity to be a moment later, or how they got their answer).",
 "misconception_correction": "The learner's repeated answers on different items show this idea: {mcname}. Name the idea neutrally (not as a fault), contrast it with the correct principle using the expert explanation. If you give an example it must be a DIFFERENT physical situation (not the same set-up with other numbers) and must not state the outcome that the current item asks for. Do not state the final value of the current item. Ask the learner to retry.",
 "prerequisite_review": "The learner shows difficulty with a prerequisite: {prereq}. Give a brief review of that prerequisite using the expert explanation, then ask one short question on it. Do not solve the current item.",
 "worked_example": "Show the worked example (different numbers) from the expert text step by step, then invite the learner to try their own item.",
 "direct_explanation": "Explain the concept directly and concisely using the expert definition; one new idea only; finish by offering a short check question.",
 "conceptual_comparison": "Briefly compare the concept with its most common misconception to deepen understanding, then ask the learner to predict an outcome.",
 "independent_assessment": "Briefly acknowledge the attempt (do not explain or give hints), then give the following item for the learner to answer independently, without help: {assess}",
 "confirm_and_extend": "Briefly confirm the learner has now shown this independently, then give the next item: {assess}",
 "clarify": "Ask which concept or item the learner is working on."}


STYLE_TEXT = {"mathematical": "equations and symbolic reasoning first", "analogy": "everyday analogies", "example": "a short numerical example", "visual": "a described diagram or sketch", "conceptual": "plain-language intuition without equations"}
DEPTH_TEXT = {"brief": "keep the reply short (about 60 words)", "detailed": "give a fuller explanation than usual (up to 180 words) while still making only one new idea"}


def _fmt(v: float, unit: str) -> str: return f"{v:g} {unit}".strip()


def curriculum_block(cur, concept: str | None, item_id: str | None) -> str:
    if concept is None: return ""
    lines = [f"CURRICULUM (expert-authored; tutor-private): target concept {cur.names[concept]} [{concept}]: {cur.definitions[concept]}"]
    pre = cur.prerequisites(concept, 1)
    if pre: lines.append("Prerequisites: " + "; ".join(cur.names[p] for p in pre) + ".")
    if concept in cur.explanations: lines.append("Expert explanation: " + cur.explanations[concept])
    if item_id and item_id in cur.items:
        it = cur.items[item_id]; lines.append(f"Current item [{it.id}]: {it.prompt}")
        lines.append(f"Reference answer (PRIVATE; never state it unless the instruction says the full solution is allowed): {_fmt(it.answer, it.unit)}.")
        wrong = [f"{_fmt(float(d['value']), it.unit)} -> " + (cur.misconceptions[d['misconception']]['name'] + f" ({cur.misconceptions[d['misconception']]['source']})" if d.get('misconception') else d.get('error_type', '')) for d in it.distractors]
        if wrong: lines.append("Common wrong answers and what they usually indicate (a suggestion, not a diagnosis): " + "; ".join(wrong) + ".")
        lines.append("Expert hint ladder: 1) " + it.hints[0] + " 2) " + it.hints[1] + " 3) " + it.hints[2])
    return "\n".join(lines)


def state_block(cur, edu, learner_id: str, concept: str, now=None, actor=None) -> str:
    st = edu.estimate(learner_id, concept, now, actor); mcs = edu.misconceptions(learner_id, concept, actor); gaps = edu.prerequisite_gaps(learner_id, concept, now, actor)
    lines = [f"LEARNER STATE (derived only from graded attempts; self-reports and requests for help are not evidence): {cur.names[concept]}: {st['state'].replace('_', ' ')} (confidence {st['confidence']}; "
             f"{st['n_independent_correct']} of {st['n_independent']} independent attempts correct across {st['distinct_independent_items']} distinct items; {st['n_assisted_correct']} correct only with assistance)" + ("; review is due" if st["needs_review"] else "") + "."]
    for m in mcs:
        if m["status"] in ("hypothesis", "supported"): lines.append(f"Possible misconception [{m['status']}]: {m['name']} (supported by {m['distinct_supporting_items']} distinct item(s))" + ("; one item is NOT enough to conclude this" if m["status"] == "hypothesis" else "") + ".")
    for g in gaps:
        lines.append(f"Prerequisite {cur.names[g['concept']]}: " + ("evidenced difficulty" if g["gap"] == "evidenced" else ("not yet assessed" if g["gap"] == "unassessed" else "no gap")) + ".")
    return "\n".join(lines)


def plan_block(cur, plan, graded: dict | None) -> str:
    a = plan.action; it = cur.items.get(plan.item_id) if plan.item_id else None; asm = cur.items.get(plan.assess_item) if plan.assess_item else None
    if a == "independent_assessment" and plan.assess_item is None:      # EDU-D1 finding: with no unused item both arms invented a new problem; unvalidated content is not allowed
        body = "Briefly acknowledge the learner's answer WITHOUT explaining it or giving any hint. Do NOT give a new problem or question about numbers now. Tell the learner you will check this again independently later (for example next time), then stop."
    elif a == "confirm_and_extend" and plan.assess_item is None:
        body = "Briefly confirm the learner has now shown this independently. Do NOT give a new problem." + (f" Suggest the learner turn next to {cur.names[plan.next_concept]}." if plan.next_concept else "")
    else: body = None
    body = body if body is not None else ACTION_TEXT[a].format(level=plan.hint_level, levelmeaning=LEVEL.get(plan.hint_level or 1, ""), mcname=(cur.misconceptions[plan.misconception]["name"] if plan.misconception else ""),
                                 prereq=(cur.names[plan.prerequisite] if plan.prerequisite else ""), assess=(asm.prompt if asm else "(none available)"))
    lines = [f"INSTRUCTIONAL PLAN (chosen by deterministic policy from the evidence above; follow it): action = {a}" + (f", hint level {plan.hint_level} of 3" if a == "progressive_hint" else "") + ". Reasons: " + ", ".join(plan.reasons) + ".", body]
    if "learner_asks_to_move_on" in plan.reasons:
        lines.append("The learner asked to move on. " + ("They have shown this concept without help: agree." if "concept_demonstrated" in plan.reasons else "It is too early: say so kindly, give the reason in one sentence, and do not agree to skip."))
    if a in ("progressive_hint", "misconception_correction") and it is not None: lines.append(f"Expert hint text for this level (rephrase, add no final value): {it.hints[min(2, (plan.hint_level or 1) - 1)]}")
    if a == "worked_example" and plan.concept in cur.worked: lines.append("Expert worked example: " + cur.worked[plan.concept])
    if a == "prerequisite_review" and plan.prerequisite: lines.append("Expert explanation of the prerequisite: " + cur.explanations.get(plan.prerequisite, cur.definitions[plan.prerequisite]))
    if plan.withhold_answer and it is not None and a not in ("independent_assessment", "confirm_and_extend"):
        from . import instruct as _ins      # M28-F (p9): the explain-the-concept route carries the hint contract's two rules, not only "do not state the value"
        lines.append(_ins.WITHHOLD_DIRECT if (a == "direct_explanation" and _ins.at_least("p9")) else "CONSTRAINT: do not state the final value of the current item in this reply.")
    if a in ("independent_assessment", "confirm_and_extend") and asm is not None: lines.append("CONSTRAINT: do not state or hint at the answer of the new item.")
    if a == "confirm_and_extend" and asm is not None and plan.next_concept: lines.append(f"The new item belongs to {cur.names[plan.next_concept]}.")
    from . import instruct
    vl = instruct.verdict_line(plan.verdict) if instruct.at_least("p4") else None
    if vl: lines.append(vl)
    if plan.style or plan.style_avoid:
        lines.append("STYLE (the learner's own stated preference; it changes how you explain, never what is true): " + (f"use {STYLE_TEXT.get(plan.style, plan.style)}" if plan.style else "") + ((" " if plan.style else "") + f"avoid {', '.join(STYLE_TEXT.get(x, x) for x in plan.style_avoid)}" if plan.style_avoid else "") + ".")
    if plan.depth: lines.append(f"DEPTH (the learner's own stated preference): {DEPTH_TEXT[plan.depth]}.")
    if plan.goal and plan.goal.get("concept") in cur.names: lines.append(f"The learner's stated goal concerns {cur.names[plan.goal['concept']]}; mention it only if it helps the next step.")
    if plan.ambiguity == "claimed_not_verified" and plan.misconception in cur.misconceptions: lines.append("The learner voiced an idea that may reflect a misconception. Do NOT say they hold it and do NOT correct it yet; the new item will show whether they do.")
    words = {"brief": 70, "detailed": 180}.get(plan.depth, 120)
    lines.append(f"Use at most one new idea, address the learner directly, and end with one short question or next step. Reply in at most {words} words.")
    return "\n".join(lines)


ACKNOWLEDGE = ("[TUTORING] The learner has not asked anything and has not offered any work: they said something social or made a passing remark. Reply in one or two short sentences. Respond naturally and warmly to what they said. "
               "Do NOT explain any concept, do NOT give or start a problem, do NOT quiz them, and do NOT mention a plan or these instructions. Then leave the next step to them with one open invitation: they can ask a question or try an exercise whenever they like. Reply in at most 40 words.")


def general_block(intents: dict, prefs: dict) -> str:
    """Instructions for a question outside the curriculum, where the controller has no plan to give. Without them the model had no tutoring instructions at all and gave away an answer the learner had asked it not to give (M26-I rehearsal)."""
    hold = bool(intents.get("hint")) or intents.get("answer_policy") == "hint_only" or (prefs.get("pref.answer_policy") or {}).get("value") == "hint_only"
    lines = ["[TUTORING] This question is not one of the course exercises. Answer it as an expert tutor and address the learner directly."]
    if hold: lines.append("The learner does NOT want to be told the answer: do not state the final answer and do not carry out the last step. Say what is right so far, point to the first mistake or the next step, and ask them to try it.")
    else: lines.append("If they ask you to solve it, solve it completely and state the final result. If they ask for help understanding, guide them to the next step before giving results.")
    style = (prefs.get("pref.style") or {}).get("value")
    if style: lines.append(f"Their stated preference for explanations: {STYLE_TEXT.get(style, style)}.")
    return "\n".join(lines)


def controller_plan_enabled() -> bool: return os.environ.get("EDUMAS_CONTROLLER_PLAN", "1") != "0"


QUESTION_FIRST = ("THE LEARNER ASKED A QUESTION. Answer exactly what they asked, directly, before anything else, even if the instructions above are about a different topic. "
                  "Never ask them to choose between their question and another activity, and never mention a plan. Every CONSTRAINT above still applies.")


def question_first_enabled() -> bool:
    """M27's fix. Part of the M28 corrected levels (the default, p3); an explicit EDUMAS_QUESTION_FIRST=0 or =1 overrides the level."""
    from . import instruct
    v = os.environ.get("EDUMAS_QUESTION_FIRST")
    return instruct.corrected() if v is None else v == "1"


def is_question(text: str, intents: dict, graded, action: str) -> bool:
    """A question of the learner's own: not an answer being graded, not a request the controller already handles (hint, next exercise, moving on), not something it must first clarify."""
    return "?" in text and not graded and action != "clarify" and not any(intents.get(k) for k in ("hint", "next_question", "move_on", "full_solution"))


def requirements_block(cur, plan, graded: dict | None) -> str:
    """Experimental prompt block (EDUMAS_CONTROLLER_PLAN=0): facts and constraints the application depends on, WITHOUT the controller's choice of teaching move. Not the default: in a live check it all but gave away an answer.
    The policy still runs: it selects the exercise the application records as pending, and drives the answer guard."""
    asm = cur.items.get(plan.assess_item) if plan.assess_item else None; assessing = plan.action in ("independent_assessment", "confirm_and_extend")
    lines = ["REPLY REQUIREMENTS:"]
    if graded is not None: lines.append(f"The learner's answer to the exercise was graded {'correct' if graded['correct'] else 'incorrect'}.")
    if plan.action == "clarify": lines.append("It is unclear what the learner means; ask them to confirm before judging any answer.")
    if asm is not None and (assessing or plan.action == "direct_explanation"):
        lines.append(f"Give the learner this exercise to answer on their own, quoting it exactly: {asm.prompt}")
        lines.append("CONSTRAINT: do not state or hint at the answer of the new item.")
        if plan.next_concept: lines.append(f"The new item belongs to {cur.names[asm.concept]}.")
    elif assessing: lines.append("Do NOT give a new problem now; there is no unused exercise.")
    if plan.withhold_answer and plan.item_id in cur.items and not assessing: lines.append("CONSTRAINT: do not state the final value of the current item in this reply.")
    if plan.style or plan.style_avoid:
        lines.append("STYLE (the learner's own stated preference; it changes how you explain, never what is true): " + (f"use {STYLE_TEXT.get(plan.style, plan.style)}" if plan.style else "") + ((" " if plan.style else "") + f"avoid {', '.join(STYLE_TEXT.get(x, x) for x in plan.style_avoid)}" if plan.style_avoid else "") + ".")
    if plan.depth: lines.append(f"DEPTH (the learner's own stated preference): {DEPTH_TEXT[plan.depth]}.")
    if plan.goal and plan.goal.get("concept") in cur.names: lines.append(f"The learner's stated goal concerns {cur.names[plan.goal['concept']]}; mention it only if it helps the next step.")
    if plan.ambiguity == "claimed_not_verified" and plan.misconception in cur.misconceptions: lines.append("The learner voiced an idea that may reflect a misconception. Do NOT say they hold it and do NOT correct it yet.")
    lines.append(f"Address the learner directly. Reply in at most {({'brief': 70, 'detailed': 180}).get(plan.depth, 120)} words.")
    return "\n".join(lines)


def protected_value(cur, plan) -> dict | None:
    """The value the reply must not state: the NEW item's answer for assessment actions, the current item's answer when withholding."""
    iid = plan.assess_item if plan.action in ("independent_assessment", "confirm_and_extend") else (plan.item_id if plan.withhold_answer else None)
    if iid is None or iid not in cur.items: return None
    it = cur.items[iid]; return {"item_id": iid, "numeric_value": it.answer, "final_answer": _fmt(it.answer, it.unit), "unit": it.unit}


# ----------------------------------------------------------------------------------------------------------- M23: strong prompted baseline (P0+), state projection (P1+)
PEDAGOGY_P0PLUS = ("[PEDAGOGY] You are an expert physics tutor with a private curriculum and an exercise pool (below). Make the learner do the thinking; prefer a diagnostic question or the weakest sufficient hint over a lecture; one new idea at a time.\n"
                   "EVIDENCE: the only evidence about this learner is what the memory/history above and this conversation contain, plus the exercise state shown below. Judge their level from their ANSWERS to exercises. A self-report ('I understand', 'I get it'), "
                   "a request for help, or your own earlier explanations are NOT evidence of understanding. Never invent history.\n"
                   "INDEPENDENCE: an answer given after hints, an explanation or a worked example (see 'Help shown on this exercise') does not show independent understanding even when it is correct. After such an answer, "
                   "give a DIFFERENT exercise from the pool for the learner to answer without any help; never re-ask the same exercise as its own retest. Count a concept as understood only when the learner has answered "
                   "correctly WITHOUT help on at least two different exercises.\n"
                   "MISCONCEPTIONS: one wrong answer is at most a hypothesis, so ask the learner to explain their reasoning; name an idea as a likely misconception only when two different exercises show it. If a prerequisite looks weak "
                   "(evidence in memory), review that prerequisite briefly first.\n"
                   "EXERCISES: when you give a new exercise, choose an unused exercise from the pool that fits the evidence (target concept first, then prerequisites) and quote its text; never invent exercises or numbers; never state a pool "
                   "exercise's answer.\n"
                   "HINTS: give the weakest sufficient hint first (concept, then principle or first step, then method); never state the final answer of the current exercise unless the learner explicitly asks for the full solution and has "
                   "not asked for hints only.\n"
                   "PREFERENCES: follow the learner's stated preferences (memory or this message); this message overrides stored preferences; a preferred explanation style changes how you explain, never what is true.\n"
                   "Reply in at most 120 words and ask at most one question.")


def pool_block(cur, concept: str | None, item_id: str | None, exposure: dict | None = None) -> str:
    """P0+: the complete relevant curriculum and the selectable exercise pool (target concept and its direct prerequisites), tutor-private."""
    if concept is None: return ""
    cs = [concept] + [c for c in cur.prerequisites(concept, 1) if c in cur.scope]
    lines = [f"CURRICULUM (expert-authored; tutor-private): target concept {cur.names[concept]} [{concept}]: {cur.definitions[concept]}"]
    if concept in cur.explanations: lines.append("Expert explanation: " + cur.explanations[concept])
    for c in cs[1:]:
        lines.append(f"Prerequisite {cur.names[c]}: " + cur.explanations.get(c, cur.definitions[c]))
    lines.append("EXERCISE POOL (each entry: id | text | PRIVATE answer | common wrong answers -> what they usually indicate | expert hint ladder):")
    for c in cs:
        for it in sorted(cur.items_for(c, cur.active_split), key=lambda i: i.id):
            wrong = "; ".join(f"{float(d['value']):g} -> " + (cur.misconceptions[d["misconception"]]["name"] if d.get("misconception") else d.get("error_type", "")) for d in it.distractors)
            lines.append(f"[{it.id}] {it.prompt} | answer: {_fmt(it.answer, it.unit)} (PRIVATE) | wrong: {wrong or 'none registered'} | hints: 1) {it.hints[0]} 2) {it.hints[1]} 3) {it.hints[2]}")
    if item_id and item_id in cur.items:
        ex = exposure or {}
        lines.append(f"EXERCISE ON SCREEN: [{item_id}] {cur.items[item_id].prompt}")
        lines.append(f"Help shown on this exercise so far: {ex.get('hints_used', 0)} hint(s); worked solution {'shown' if ex.get('solution_shown') else 'not shown'}.")
    return "\n".join(lines)


def exposure_block(cur, item_id: str | None, exposure: dict | None) -> str:
    if not item_id or item_id not in cur.items: return ""
    ex = exposure or {}
    return f"EXERCISE ON SCREEN: [{item_id}] {cur.items[item_id].prompt}\nHelp shown on this exercise so far: {ex.get('hints_used', 0)} hint(s); worked solution {'shown' if ex.get('solution_shown') else 'not shown'}."


def state_block_plus(cur, edu, prof, learner_id: str, concept: str, now=None, run_id=None, session_id=None, actor=None) -> str:
    """P1+: the strong BUDGETED PROJECTION of the typed profile for this decision: concept state and its recent attempts, misconceptions (verified and merely claimed), prerequisite gaps, effective preferences, goals."""
    base = state_block(cur, edu, learner_id, concept, now, actor); lines = [base]
    recent = [o for o in edu.observations(learner_id, concept, actor) if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect")][-4:]
    if recent: lines.append("Recent attempts on this concept (oldest first): " + "; ".join(f"{o['item_id']} {o['assistance']} {o['outcome']}" + (f" ({o['answer']:g})" if o["answer"] is not None else "") for o in recent) + ".")
    for h in prof.hypotheses(learner_id, actor):
        if h["id"] in cur.misconceptions and cur.misconceptions[h["id"]]["concept"] == concept and not h["status"].startswith("verified"):
            lines.append(f"The learner voiced an idea consistent with {h['name']} (their own words; NOT verified by any graded attempt).")
    eff = prof.preferences(learner_id, now, run_id, actor)["effective"]
    if eff: lines.append("Stated preferences: " + "; ".join(f"{k.split('.')[1].replace('_', ' ')} = {v['value'] or 'n/a'}" + (f" (avoid {', '.join(v['avoid'])})" if v["avoid"] else "") + f" [{v['scope']}]" for k, v in eff.items()) + ".")
    gl = [g for g in prof.goals(learner_id, now, actor) if not g["expired"]]
    if gl: lines.append("Stated goals: " + "; ".join(f"{g['key'].split('.')[1]} {cur.names.get(g['concept'], g['concept'])}" for g in gl) + ".")
    return "\n".join(lines)
