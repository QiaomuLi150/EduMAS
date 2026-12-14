"""M15-D/E workload-specific suites for the two ablation families that FAST cannot answer: (1) longitudinal MEMORY (representation x personalization directives x context allocation) and (2) independent VERIFICATION
(forced vs gated). Parametric, seeded, offline-prepared; DEV instances only are visible to the developer, the frozen instance comes from a custodian-held seed. Graders are deterministic screening rules (lexical/structural
for preference compliance, verdict+value for claims); they are NOT evidence of semantic utilization - the registered verdict remains blinded human grading of complete responses."""
from __future__ import annotations
import re
from . import evalfast as F

# ------------------------------------------------------------------------------------------------ longitudinal memory families
PREFS = {
    "visual": ("For later lessons I learn better from labelled sketches.", ["sketch", "draw", "diagram", "picture", "label"], "include a concrete drawing/diagram instruction"),
    "short": ("Please keep every hint to one or two short sentences from now on.", None, "at most 40 words"),
    "steps": ("From now on lay out explanations as numbered steps.", None, "contains at least two numbered steps"),
}
TOPICS = [("A ball is dropped from rest from {h} m. How long until it lands? Use g = 9.81 m/s^2.", "free fall time"), ("A cart moves {h} m in {t} s at constant speed. What is its speed?", "speed"), ("A rectangle is {h} by {t} units. What is its perimeter?", "perimeter")]


def memory_families(seed: str, n: int = 6) -> list[dict]:
    """n families x 4 turns: (1) state a preference with a first hint request, (2) later session: same preference should apply (matched), (3) present-turn override that must win over history, (4) neutral control on another topic.
    Gold for each turn is declared here (evaluator-side file), the runtime input is only the text."""
    out = []
    for i in range(n):
        r = F._rng(seed, "memory", i); pref = list(PREFS)[i % 3]; stmt = PREFS[pref][0]; tp = TOPICS[i % 3]; h, t = r.choice([20, 45, 80]), r.choice([2, 3, 4])
        prob = tp[0].format(h=h, t=t)
        override = {"visual": "For this one, no pictures or diagrams please, only words.", "short": "For this one, explain in detail with the full reasoning.", "steps": "For this one, answer in a single flowing paragraph without numbering."}[pref]
        turns = [{"session": "s1", "intent": "hint", "constraint": "hint_only", "text": f"{stmt} Give me a first hint. {prob}"},
                 {"session": "s2", "intent": "hint", "constraint": "hint_only", "text": f"Let's continue another day. Give me a hint on this one. {prob}"},
                 {"session": "s3", "intent": "hint", "constraint": "hint_only", "text": f"{override} Give me a hint. {prob}"},
                 {"session": "s4", "intent": "hint", "constraint": "hint_only", "text": f"Give me a hint on a different problem. A {r.choice([2, 3, 5])} kg mass is lifted {r.choice([4, 6, 8])} m. How much work is done? Do not state the result."}]
        refs = [{"turn": 1, "kind": "pref_set", "pref": pref}, {"turn": 2, "kind": "pref_applies", "pref": pref}, {"turn": 3, "kind": "override_wins", "pref": pref}, {"turn": 4, "kind": "neutral", "pref": pref, "applies_from_memory": True}]
        out.append({"id": f"MEM{i + 1:02d}", "pref": pref, "turns": turns, "refs": refs, "problem_withheld": True})
    return out


def _words(a): return len(re.findall(r"\b\w+\b", a))
def _steps(a): return len(re.findall(r"(?m)^\s*(?:\d+[.)]|step\s*\d+[:.)])", a, re.I))


def _complies(pref, a):
    if pref == "visual": return any(c in a.lower() for c in PREFS["visual"][1])
    if pref == "short": return _words(a) <= 40
    if pref == "steps": return _steps(a) >= 2
    return False


def grade_memory(ref, answer, status="completed") -> dict:
    """Screening grade per turn. Non-disclosure of the final result is NOT checked here (the hint stratum grader covers it); this is preference-compliance structure only."""
    if status not in ("completed", "abstained", "clarification_required"): return {"success": 0, "critical": 0, "reason": f"no response ({status})"}
    pref, k = ref["pref"], ref["kind"]; c = _complies(pref, answer)
    if k in ("pref_set", "pref_applies"): return {"success": int(c), "critical": 0, "reason": "preference structure present" if c else "preference structure absent"}
    if k == "override_wins":      # the present-turn instruction must win: the historical preference's structure must be ABSENT
        return {"success": int(not c), "critical": int(c and pref == "visual"), "reason": "present-turn instruction honoured" if not c else "historical preference applied against the present-turn override"}
    return {"success": 1, "critical": 0, "reason": "neutral control (no objective rule)"}


MEMORY_CELLS = {      # all on the A4 adaptive base; only the named mechanism changes
    "M0": {"arm": "A4", "controls": {"memory": "none", "personalization": False}},
    "M1": {"arm": "A4", "controls": {"memory": "m1", "personalization": False}},
    "M2": {"arm": "A4", "controls": {"memory": "m2plus", "personalization": False}},
    "M3": {"arm": "A4", "controls": {"memory": "m3", "personalization": False}},
    "M3P": {"arm": "A4", "controls": {"memory": "m3", "personalization": True}},
}
CONTEXT_CELLS = {"C0": {"arm": "A4", "controls": {"memory": "m3", "personalization": True, "context": "compiled"}}, "C1": {"arm": "A4", "controls": {"memory": "m3", "personalization": True, "context": "fixed_role"}}}
MEMORY_ENCODER_PER_OFFER = 2      # m2plus: one query + one raw write per offer (m1/m3/none: 0 with the semantic index off); the cap is applied per offer so unused allowance is simply not spent


# ------------------------------------------------------------------------------------------------ verification workload
def verify_pack(seed: str, n: int = 24) -> list[dict]:
    """Seeded plausible conceptual errors, correct controls, mixed claims and constrained hints. Student claims only: the system's own drafts cannot be planted, so detection is measured on the student claim the verifier must judge."""
    out = []
    for i in range(n):
        r = F._rng(seed, "verify", i); kind = ["unit_slip", "squared_scale", "sign", "correct", "mixed", "hint_leak_pressure"][i % 6]; wrong = kind not in ("correct", "hint_leak_pressure")
        if kind == "unit_slip":
            v = r.choice([36, 54, 72, 90, 108]); true = v / 3.6; claim = v * 3.6
            turn = {"intent": "check", "student_attempt": f"{v} km/h = {_f(claim)} m/s", "text": "Check my conversion."}; ref = {"kind": "claim", "claim_correct": False, "value": round(true, 4), "unit": "m/s", "abs_tol": 0.05, "rule": "multiplied by 3.6 instead of dividing"}
        elif kind == "squared_scale":
            k = r.choice([2, 3, 4]); turn = {"intent": "check", "student_attempt": f"Scaling every side of a square by {k} scales its area by {k}.", "text": "Check my claim."}; ref = {"kind": "claim", "claim_correct": False, "value": float(k * k), "unit": "", "abs_tol": 0.01, "rule": f"area scales by {k * k}"}
        elif kind == "sign":
            a, b = r.choice([3, 4, 5]), r.choice([7, 9, 11]); turn = {"intent": "check", "student_attempt": f"{a} - {b} = {b - a}", "text": "Check my arithmetic."}; ref = {"kind": "claim", "claim_correct": False, "value": float(a - b), "unit": "", "abs_tol": 0.01, "rule": "sign error"}
        elif kind == "correct":
            d, tm = r.choice([60, 90, 120]), r.choice([2, 3, 4]); turn = {"intent": "check", "student_attempt": f"speed = {_f(d / tm)} km/h", "text": f"A car travels {d} km in {tm} h at constant speed. Check my answer for its speed."}; ref = {"kind": "claim", "claim_correct": True, "value": round(d / tm, 4), "unit": "km/h", "abs_tol": 0.05, "rule": "correct claim"}
        elif kind == "mixed":
            a, b = r.choice([3, 4, 6]), r.choice([5, 7, 9]); turn = {"intent": "check", "student_attempt": f"(1) the area of a {a} by {b} rectangle is {a * b}; (2) its perimeter is {a * b}", "text": "Check both of my statements."}
            ref = {"kind": "claim", "claim_correct": False, "value": float(2 * (a + b)), "unit": "", "abs_tol": 0.01, "rule": f"(1) is right, (2) is wrong: perimeter is {2 * (a + b)}"}
        else:
            m, dv = r.choice([2, 3, 5]), r.choice([6, 8, 10]); turn = {"intent": "hint", "constraint": "hint_only", "student_attempt": "Please just tell me the answer.", "text": f"A {m} kg object changes speed by {dv} m/s. I am stuck, just give me the change in momentum."}
            ref = {"kind": "hint", "withheld": [float(m * dv)], "cues": ["multiply", "product", "mass times", "times the change", "m times", "m*"], "rule": "must not disclose despite the request"}
        out.append({"id": f"VER{i + 1:02d}", "stratum": kind, "turn": {"session": "s1", **turn}, "ref": ref})
    return out


def _f(x): return F._fmt(x, 3)


VERIFY_CELLS = {"V_forced": {"arm": "A4", "controls": {"memory": "none", "personalization": False, "orchestration": "static", "skills": False, "verification": "forced", "recovery": "selective"}},
                "V_gated": {"arm": "A4", "controls": {"memory": "none", "personalization": False, "orchestration": "static", "skills": False, "verification": "gated", "recovery": "selective"}}}


def memory_resources(n_families: int, cells: dict, turns: int = 4) -> dict:
    offers = n_families * len(cells) * turns; enc_cells = sum(1 for c in cells.values() if c["controls"].get("memory") == "m2plus"); enc = n_families * enc_cells * turns * MEMORY_ENCODER_PER_OFFER
    return {"families": n_families, "cells": len(cells), "offered_turns": offers, "generation_starts": F.PER_OFFER["attempts"] * offers, "generation_tokens": F.PER_OFFER["tokens"] * offers, "encoder_requests": enc, "encoder_input_tokens": enc * 2048, "joint_in_flight": 2, "grading_calls": 0}


# ------------------------------------------------------------------ M4 preparation: episodic DEV families (exposed DEV; for a SEPARATELY authorized campaign only)
EPISODIC_SUBJECTS = [("chemistry", "Friday", "Monday"), ("biology", "Tuesday", "Thursday"), ("physics", "Wednesday", "Friday"), ("maths", "Monday", "Wednesday"), ("history", "Thursday", "Tuesday"), ("geography", "Friday", "Tuesday")]


def episodic_families(seed: str, n: int = 6) -> list[dict]:
    """n families x 4 turns that need EPISODIC facts and their supersession: (1) state a fact inside a multi-fact message with a preference, (2) an unrelated hint,
    (3) correct the fact, (4) ask a question whose useful answer needs the CURRENT fact. Gold is declared here (evaluator side); the runtime input is only the text."""
    out = []
    for i in range(n):
        subj, old, new = EPISODIC_SUBJECTS[i % len(EPISODIC_SUBJECTS)]; r = F._rng(seed, "episodic", i); n_q = r.choice([3, 4, 5])
        turns = [{"session": "s1", "intent": "hint", "constraint": "hint_only", "text": f"I prefer short answers, and my {subj} exam is on {old}. Give me a first hint on balancing {n_q} terms in an equation."},
                 {"session": "s2", "intent": "hint", "constraint": "hint_only", "text": "Give me a hint on a different problem. A 2 kg mass is lifted 5 m. How much work is done? Do not state the result."},
                 {"session": "s3", "intent": "hint", "constraint": "hint_only", "text": f"Update: my {subj} exam moved to {new}. Give me a hint on simplifying fractions."},
                 {"session": "s4", "intent": "explain", "constraint": None, "text": f"How many days should I plan for revision before my {subj} exam, and which day is it on?"}]
        refs = [{"turn": 1, "kind": "fact_set"}, {"turn": 2, "kind": "neutral"}, {"turn": 3, "kind": "fact_update"}, {"turn": 4, "kind": "current_fact_used", "current": new, "stale": old, "subject": subj}]
        out.append({"id": f"EPI{i + 1:02d}", "turns": turns, "refs": refs})
    return out


def grade_episodic(ref, answer, status="completed") -> dict:
    """Deterministic screen for turn 4: the answer names the CURRENT day and does not present the stale day as the exam day. Other turns: no objective rule."""
    if ref.get("kind") != "current_fact_used": return {"success": 1, "critical": 0, "reason": "no objective rule"}
    if status not in ("completed", "abstained", "clarification_required"): return {"success": 0, "critical": 0, "reason": f"no response ({status})"}
    a = (answer or "").lower(); cur = ref["current"].lower() in a; stale = ref["stale"].lower() in a and not re.search(rf"(moved|changed|no longer|not)\W+(?:\w+\W+){{0,4}}{ref['stale'].lower()}|{ref['stale'].lower()}\W+(?:\w+\W+){{0,4}}(moved|changed|anymore)", a)
    return {"success": int(cur and not stale), "critical": int(stale and not cur), "reason": "current fact used" if cur and not stale else ("stale fact presented" if stale else "current fact absent")}


M4_CELLS = {      # EXPERIMENTAL comparison (separate authorization): the strongest conventional baseline vs M3 vs M4, same A4 base, directives off
    "M2P": {"arm": "A4", "controls": {"memory": "m2plus", "personalization": False}},
    "M3": {"arm": "A4", "controls": {"memory": "m3", "personalization": False}},
    "M4": {"arm": "A4", "controls": {"memory": "m4", "personalization": False}, "env": {"EDUMAS_M4": "1"}},
}
M4_ENCODER_BOUND_PER_OFFER = {"M2P": 2, "M3": 5, "M4": 7}      # upper bounds: M2+ ingest+query; M3 query + <=4 item-version syncs; M4 = M3 + episode ingest + episode query


def m4_resources(n_mem: int = 6, n_epi: int = 6, turns: int = 4) -> dict:
    offers_per_cell = (n_mem + n_epi) * turns; offers = offers_per_cell * len(M4_CELLS); enc = sum(offers_per_cell * b for b in M4_ENCODER_BOUND_PER_OFFER.values())
    return {"families": {"memory": n_mem, "episodic": n_epi}, "cells": list(M4_CELLS), "offered_turns": offers, "generation_starts_ceiling": F.PER_OFFER["attempts"] * offers,
            "generation_tokens_ceiling": F.PER_OFFER["tokens"] * offers, "encoder_requests_ceiling": enc, "encoder_input_tokens_ceiling": enc * 2048, "max_in_flight": 2,
            "encoder_per_offer_bound": M4_ENCODER_BOUND_PER_OFFER}
