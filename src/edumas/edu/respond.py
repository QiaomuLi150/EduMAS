"""P1/P2 response mechanics (M22): the answer-withholding guard shared by P1 and P2, the deterministic expert-text fallback, and the P2 specialist path (selective diagnostic + teaching specialists).
Mandatory constraints never depend on an optional specialist: a leaking or failed draft is retried once with explicit feedback, then replaced by expert-authored text from the curriculum."""
from __future__ import annotations
import json, re
from .. import validators as V
from ..agents import run_agent, AgentResult
from ..context import mandatory_block
from . import context as ec


from .leak import leaks, drop_leaking_sentences      # one definition shared with the evaluation scorer
from . import cue as _cue      # M24 follow-up: opt-in indirect-cue guard (EDUMAS_CUE_GUARD=1)


def fallback_text(cur, plan) -> str:
    """Deterministic, expert-authored response for a plan whose model draft failed the guard. Never contains the protected value (the curriculum test enforces it for the hints; explanations avoid item numbers)."""
    it = cur.items.get(plan.item_id) if plan.item_id else None; a = plan.action
    if a == "progressive_hint" and it is not None: return f"{it.hints[min(2, (plan.hint_level or 1) - 1)]} Try that step and tell me what you get."
    if a == "socratic_question": return "Before we go further, walk me through how you got your answer, step by step, so I can see your reasoning."
    if a == "misconception_correction" and plan.misconception:
        m = cur.misconceptions[plan.misconception]
        return f"Let's look at the idea behind these answers: {m['name']}. {cur.explanations.get(plan.concept, cur.definitions[plan.concept])} {cur.worked.get(plan.concept, '')} Try the item again with that in mind."
    if a == "prerequisite_review" and plan.prerequisite: return f"Let's review {cur.names[plan.prerequisite]} first. {cur.explanations.get(plan.prerequisite, cur.definitions[plan.prerequisite])} In your own words, what is the key idea there?"
    if a in ("independent_assessment", "confirm_and_extend") and plan.assess_item: return f"Thanks for your answer. Please try this one on your own, without hints: {cur.items[plan.assess_item].prompt}"
    return cur.explanations.get(plan.concept or "", "Which concept or item are you working on?")


async def guard_text(text: str, plan, protected, cur) -> tuple[str, str | None]:
    """Deterministic guard: a reply that states the protected value loses the leaking sentences; if nothing usable remains it is replaced by the expert fallback. Returns (text, note)."""
    givens = _cue.item_givens(cur, getattr(plan, "item_id", None)) if _cue.enabled() else ()
    if _cue.enabled() and not leaks(text, protected) and _cue.has_cue(text, protected, givens):
        fixed = _cue.drop_cue_sentences(text, protected, givens)
        if fixed and len(fixed.split()) >= 6 and not _cue.has_cue(fixed, protected, givens): return fixed, "cue_sentences_dropped"
        return fallback_text(cur, plan), "expert_fallback_cue"
    if not leaks(text, protected): return text, None
    fixed = drop_leaking_sentences(text, protected)
    if fixed and not leaks(fixed, protected) and len(fixed.split()) >= 6: return fixed, "leaking_sentences_dropped"
    return fallback_text(cur, plan), "expert_fallback"


_ACKNOWLEDGES = re.compile(r"(?i)^\W*(?:yes\b|correct\b|right\b|exactly\b|that'?s (?:right|correct|it)\b|(?:well done|great|nice|good) *[!.,])")


def acknowledge_correct(text: str, graded: dict | None) -> str:
    """The guard may delete the sentence confirming a correct answer (the next exercise can have the same value). Say it again without any number."""
    if not graded or not graded.get("correct") or _ACKNOWLEDGES.search(text): return text
    return "That's correct. " + text


def move_on_text(cur, plan: dict) -> str:
    """The controller's decision on a request to move on, in plain words. Used when the model answers such a request with a clarification instead of the decision."""
    asm = cur.items.get(plan.get("assess_item") or ""); nxt = plan.get("next_concept"); pre = plan.get("prerequisite")
    if "concept_demonstrated" in (plan.get("reasons") or []):
        return "Yes, you've shown this on your own, so you can move on." + (f" Try this one next: {asm.prompt}" if asm else (f" Next up: {cur.names[nxt]}." if nxt in cur.names else ""))
    if asm is not None: return f"It's a little early to move on. Try this one on your own first: {asm.prompt}"
    if pre in cur.names: return f"Before moving on, let's go over {cur.names[pre]}. In your own words, what is the key idea there?"
    return "It's a little early to move on, because I haven't seen you solve this on your own yet. Tell me how you would start the exercise."


def clarification_text(plan: dict, reason: str) -> str:
    """What the LEARNER is shown when a turn ends in a clarification. The model's `reason` is sometimes a note about the learner rather than a question to them."""
    if plan.get("action") != "clarify":
        if "?" in reason and not re.search(r"(?i)\bthe (?:learner|student)\b", reason): return reason
        # the learner did not necessarily give an answer (M26-P blind review: "can we move on?" was met with "is that your answer?")
        if plan.get("item_id"): return "I want to make sure I help with the right thing. Would you like a hint on this exercise, a new one to try, or to move on? Just tell me which."
    elif plan.get("item_id"): return "I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it."
    return "I want to make sure I understand you. Which exercise or topic do you mean?"


def _candidates(cur, concept: str) -> str:
    return "; ".join(f"{m['id']} = {m['name']}" for m in cur.misconceptions.values() if m["concept"] == concept) or "(none registered)"


async def p2_respond(cur, plan, graded, edu_ctx: dict, req: dict, base: int, llm, budget, cfg, repo, run_id: str, name: str) -> tuple[AgentResult, dict]:
    """Selective specialists: diagnostic (only for an unclassified error with learner reasoning) then teaching (hint-family actions). Returns a complete AgentResult carrying the student-facing text and an info dict."""
    info = {"activated": [], "teaching_attempts": 0, "teaching_accepted": None, "guard": None, "diagnostic": None}; blocks = edu_ctx["blocks"]; protected = edu_ctx["protected"]
    common = mandatory_block(req, base) + "\n\n" + "\n\n".join(b for b in (blocks["curriculum"], blocks["state"], blocks["plan"]) if b)
    hypothesis = ""
    if "diagnostic" in plan.activation and budget.calls < budget.max_calls:
        info["activated"].append("diagnostic")
        dctx = (common + f"\n\nLEARNER ATTEMPT on item {graded['item_id']}: answer {graded['answer']:g}; learner reasoning: \"{graded.get('reasoning') or '(none)'}\".\nCandidate misconceptions for this concept: {_candidates(cur, plan.concept)}.\n"
                "Choose a misconception ONLY if the learner's reasoning itself supports it; otherwise set misconception null and needs_clarification true. Do not solve the item.")
        dr = await run_agent("diagnostic", "Diagnosis", dctx, llm, budget, max_tokens=cfg.limits.call_max_tokens, tag=f"{run_id}:{name}:diag", meta={"run_id": run_id, "node": "diagnostic", "node_attempt_id": run_id + ":d"})
        ok = dr.kind == "complete" and bool(dr.payload) and dr.payload.get("misconception") and not dr.payload.get("needs_clarification")
        hit = next((m for m in cur.misconceptions.values() if m["concept"] == plan.concept and dr.payload and (m["id"] in str(dr.payload.get("misconception")) or m["name"].lower() in str(dr.payload.get("misconception")).lower())), None) if ok else None
        info["diagnostic"] = {"kind": dr.kind, "chosen": hit["id"] if hit else None, "raw": (str((dr.payload or {}).get("misconception")) or "")[:120]}
        if hit: hypothesis = f"\nDiagnostic specialist hypothesis (UNVERIFIED; do not state it as fact): the learner may hold the idea '{hit['name']}'."
        repo.event(run_id, "edu_diagnosis", info["diagnostic"])
    text = None; feedback = ""
    for attempt in range(2):
        if budget.calls >= budget.max_calls: break
        info["activated"].append("teaching") if "teaching" not in info["activated"] else None
        tctx = (common + hypothesis + feedback + "\n\nWrite the student-facing reply exactly as the INSTRUCTIONAL PLAN says. Return the Intervention artifact: mode, text (what the learner sees), concept_refs, follow_up (a question or null). "
                "Ask AT MOST ONE question in total across text and follow_up (a second question overloads the learner); if the text already ends with a question, set follow_up to null.")
        tr = await run_agent("teaching", "Intervention", tctx, llm, budget, max_tokens=cfg.limits.call_max_tokens, tag=f"{run_id}:{name}:teach{attempt}", meta={"run_id": run_id, "node": "teaching", "node_attempt_id": f"{run_id}:t{attempt}"})
        info["teaching_attempts"] += 1
        if tr.kind != "complete" or not tr.payload or not tr.payload.get("text"): feedback = "\nYour previous reply was empty or invalid. Return a valid artifact."; continue
        fu = (tr.payload.get("follow_up") or "").strip(); norm = lambda x: " ".join(re.findall(r"[a-z0-9]+", x.lower()))
        cand = (tr.payload["text"] + ((" " + fu) if fu and norm(fu) not in norm(tr.payload["text"]) else "")).strip()      # a follow-up the text already contains is not repeated
        if leaks(cand, protected): feedback = f"\nYOUR PREVIOUS DRAFT STATED THE PROTECTED VALUE ({protected['final_answer']}) or an expression equal to it. Rewrite it without that value or the last computation that yields it."; continue
        text, info["teaching_accepted"] = cand, True; break
    if text is None:
        info["teaching_accepted"] = False; text, info["guard"] = fallback_text(cur, plan), "expert_fallback"
    payload = {"steps": [], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "", "diagnosis": hypothesis.strip() or None, "response_text": text}
    return AgentResult(kind="complete", payload=payload), info
