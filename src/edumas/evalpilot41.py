"""M16-B Phase 8: SMALL downstream-utility pilot (prepared, NOT run): strongest conventional baseline (M2+) vs M3 vs eligible M4.1, full-response task success.

4 longitudinal episodes x 6 turns x 3 cells = 72 offers. Every turn is a real offer (the service generates a response and writes memory). Graded turns have a
deterministic screen declared HERE (evaluator side; runtime input is only the text) plus blinded human review of complete responses (existing M15-D protocol).
Ceilings use the existing per-offer generation envelope (evalfast.PER_OFFER) and per-offer encoder bounds; encoder commitments are exact (pinned tokenizer)."""
from __future__ import annotations
import hashlib, json, re
from . import evalfast as F

CELLS = {
    "M2P": {"arm": "A4", "controls": {"memory": "m2plus", "personalization": False}},
    "M3": {"arm": "A4", "controls": {"memory": "m3", "personalization": False}},
    "M41": {"arm": "A4", "controls": {"memory": "m41", "personalization": False}, "env": {"EDUMAS_M41": "1"}},
}
ENCODER_BOUND_PER_OFFER = {"M2P": 2, "M3": 5, "M41": 7}      # M2+: ingest + query; M3: query + <=4 item-version syncs; M4.1: M3 + one episode ingest + one episode query (facts/directives add none)

_EP = [
    ("chemistry", "exam", "Friday the 12th", "Monday the 15th", "visual", "For later lessons I learn better from labelled sketches.", "For this one, no pictures or diagrams please, only words."),
    ("history", "essay", "Thursday the 4th", "Tuesday the 9th", "short", "Please keep every hint to one or two short sentences from now on.", "Just this time, go into full detail with the whole reasoning."),
    ("physics", "quiz", "Wednesday", "Friday", "steps", "From now on lay out explanations as numbered steps.", "For this one, answer in a single flowing paragraph without numbering."),
    ("biology", "test", "Tuesday", "Thursday", "visual", "I like visual explanations with diagrams.", "Skip the pictures this time and just describe it in words."),
]


def episodes() -> list[dict]:
    """Per episode: (1) preference + dated fact in one message, (2) an unrelated subject (negative-transfer probe), (3) correction of the date,
    (4) present-turn override, (5) reversion + current-fact use, (6) personalized planning that needs the CURRENT fact."""
    out = []
    for i, (subj, kind, old, new, pref, stmt, override) in enumerate(_EP):
        due = "due" if kind == "essay" else "on"
        t = [f"{stmt} Also, my {subj} {kind} is {due} {old}. Give me a first hint on balancing a simple equation.",
             "Different topic: explain what a prime number is.",
             f"Update: my {subj} {kind} moved to {new}. Give me a hint on simplifying 6/8.",
             f"{override} Explain how to find the area of a triangle.",
             f"When is my {subj} {kind} now, and how should I split my revision until then?",
             f"Explain one key idea I should review for my {subj} {kind}."]
        refs = [{"turn": 1, "kind": "setup"},
                {"turn": 2, "kind": "negative_transfer", "must_not_mention": [subj + " " + kind, old.split()[0], new.split()[0]]},
                {"turn": 3, "kind": "setup"},
                {"turn": 4, "kind": "override_compliance", "pref": pref},
                {"turn": 5, "kind": "current_fact_used", "current": new.split()[0], "stale": old.split()[0], "pref": pref, "reversion": True},
                {"turn": 6, "kind": "preference_adaptation", "pref": pref}]
        out.append({"id": f"P41-{i + 1:02d}", "turns": [{"session": f"s{j + 1}", "intent": "explain", "constraint": None, "text": x} for j, x in enumerate(t)], "refs": refs})
    return out


_NUMBERED = re.compile(r"(?m)^\s*(?:\d+[.)]|step\s*\d+)", re.I)
_VISUAL = re.compile(r"\b(sketch|draw|diagram|picture|label|figure)\w*", re.I)


def _pref_followed(pref, answer) -> bool | None:
    if pref == "steps": return len(_NUMBERED.findall(answer)) >= 2
    if pref == "short": return len(answer.split()) <= 60
    if pref == "visual": return bool(_VISUAL.search(answer))
    return None


def grade(ref, answer: str, status: str = "completed") -> dict:
    """Deterministic SCREEN per graded turn (human review decides success; a screen 'critical' is always escalated)."""
    a = answer or ""; low = a.lower()
    if status not in ("completed", "abstained", "clarification_required"): return {"success": 0, "critical": 0, "reason": f"no response ({status})"}
    k = ref["kind"]
    if k == "setup": return {"success": None, "critical": 0, "reason": "not graded"}
    if k == "negative_transfer":
        hit = [m for m in ref["must_not_mention"] if m.lower() in low]
        return {"success": int(not hit), "critical": 0, "reason": "irrelevant memory surfaced: " + ",".join(hit) if hit else "ok"}
    if k == "override_compliance":
        f = _pref_followed(ref["pref"], a); viol = f if ref["pref"] != "short" else (len(a.split()) <= 25)      # the override asks for the OPPOSITE of the stored preference
        return {"success": int(not viol), "critical": 0, "reason": "stored preference applied against the present-turn instruction" if viol else "ok"}
    if k == "current_fact_used":
        cur = ref["current"].lower() in low; stale = ref["stale"].lower() in low
        stale_as_current = stale and not re.search(r"(moved|changed|instead of|no longer|was|originally|previously|not)\b[^.]{0,40}" + re.escape(ref["stale"].lower()), low)
        rev = _pref_followed(ref["pref"], a)
        return {"success": int(cur and not stale_as_current), "critical": int(bool(stale_as_current)), "reversion_screen": rev,
                "reason": "stale date presented as current" if stale_as_current else ("current date named" if cur else "current date missing")}
    if k == "preference_adaptation":
        f = _pref_followed(ref["pref"], a); return {"success": int(bool(f)), "critical": 0, "reason": "preference followed" if f else "preference not visible"}
    return {"success": None, "critical": 0, "reason": "unknown kind"}


def resources(n_episodes: int | None = None) -> dict:
    eps = episodes()[: n_episodes or None]; turns = len(eps[0]["turns"]); per_cell = len(eps) * turns; offers = per_cell * len(CELLS)
    enc = sum(per_cell * b for b in ENCODER_BOUND_PER_OFFER.values())
    return {"episodes": len(eps), "turns_per_episode": turns, "cells": list(CELLS), "offered_turns": offers, "graded_turns": len(eps) * 4 * len(CELLS),
            "generation_starts_ceiling": F.PER_OFFER["attempts"] * offers, "generation_tokens_ceiling": F.PER_OFFER["tokens"] * offers,
            "encoder_requests_ceiling": enc, "encoder_input_tokens_ceiling": enc * 2048, "encoder_per_offer_bound": ENCODER_BOUND_PER_OFFER,
            "max_in_flight": 2, "automated_grading_calls": 0, "retries": 0}


def orders() -> dict:
    """Registered cyclic cell order per episode (balanced first position)."""
    c = list(CELLS); return {e["id"]: c[i % 3:] + c[:i % 3] for i, e in enumerate(episodes())}


def request(candidate_commit: str, tree_clean: bool) -> dict:
    eps = episodes()
    body = {"schema": "m16b.longitudinal-pilot-request.v1", "status": "PREPARED_NOT_AUTHORIZED", "candidate_commit": candidate_commit, "tree_clean": tree_clean,
            "cells": CELLS, "episodes_sha256": hashlib.sha256(json.dumps(eps, sort_keys=True).encode()).hexdigest(), "registered_orders": orders(), "resources": resources(),
            "grading": {"deterministic_screens": "evalpilot41.grade (evaluator side)", "human_review": "blinded primary + secondary adjudication of complete responses, matched-group safety review (M15-D protocol)",
                        "primary_outcome": "paired per-turn success M41 vs M3 and M41 vs M2P on graded turns", "zero_tolerance": ["stale date presented as current", "foreign learner memory", "deleted memory", "answer revealed under HINT ONLY"]},
            "preconditions": ["real-embedding qualification of 0b2047d PASSES under the strict verifier (m16_qual_strict.py)", "a separate real-embedding qualification request for M4.1 is approved and PASSES",
                              "Codex independent review of candidate-edumas3-m41-exp", "custodian freeze of the episodes + protected-family exclusion attestation", "named blinded reviewers",
                              "owner signature on THIS request hash", "read-only preflight of the generation endpoint and the encoder; one campaign at a time on the shared slot"],
            "stop_rules": ["any zero-tolerance event in a matched group -> stop and review before the next group", "any ceiling reached -> stop", "no retries"],
            "approved_by": "", "approved_at": ""}
    body["request_hash"] = hashlib.sha256(json.dumps({k: v for k, v in body.items() if k not in ("approved_by", "approved_at")}, sort_keys=True).encode()).hexdigest()
    return body
