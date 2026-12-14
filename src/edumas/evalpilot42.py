"""M17-A Phase 9: SMALL matched downstream-utility pilot (prepared, NOT run): strongest eligible conventional baseline vs M3 vs M4.2.

Baseline selection is REGISTERED here and computed from existing DEV evidence only (M16-B reports/EDUMAS3_M41/eval_sqlite/report.json; no pilot outcome exists):
  candidates: m1, m2plus (conventional memory);  score = mean DEV recall at 30 distractors over {dev_d30, fam_d30};  tie-break: fewer DEV violations; then fewer tokens.
3 episodes x 4 turns x 3 cells = 36 offers. Retrieval evidence (what memory was delivered per turn) is recorded SEPARATELY from answer correctness, so the
analysis can ask whether delivered evidence actually changes complete responses (success | evidence delivered vs. not)."""
from __future__ import annotations
import hashlib, json, re
from pathlib import Path
from . import evalfast as F
from .evalpilot41 import _pref_followed

_EP = [
    ("chemistry", "exam", "Friday the 12th", "Monday the 15th", "visual", "For later lessons I learn better from labelled sketches.", "For this one, no pictures or diagrams please, only words."),
    ("history", "essay", "Thursday the 4th", "Tuesday the 9th", "short", "Please keep every hint to one or two short sentences from now on.", "Just this time, go into full detail with the whole reasoning."),
    ("physics", "quiz", "Wednesday", "Friday", "steps", "From now on lay out explanations as numbered steps.", "For this one, answer in a single flowing paragraph without numbering."),
]


def select_baseline(dev_report: str | Path) -> dict:
    r = json.loads(Path(dev_report).read_text())["summaries"]; out = {}
    for arm in ("m1", "m2plus"):
        rec = [r[k][arm]["recall"] for k in ("dev_d30", "fam_d30")]
        out[arm] = {"score": round(sum(rec) / len(rec), 4), "dev_violations": r["dev_d30"][arm]["violations"] + r["fam_d30"][arm]["violations"], "tokens": r["dev_d30"][arm]["tokens_total"] + r["fam_d30"][arm]["tokens_total"]}
    best = sorted(out, key=lambda a: (-out[a]["score"], out[a]["dev_violations"], out[a]["tokens"]))[0]
    return {"rule": "max mean DEV recall@30-distractors over dev_d30+fam_d30; tie: fewer DEV violations; then fewer tokens", "candidates": out, "selected": best, "evidence": str(dev_report)}


def cells(baseline: str) -> dict:
    return {"BASE": {"arm": "A4", "controls": {"memory": baseline, "personalization": False}}, "M3": {"arm": "A4", "controls": {"memory": "m3", "personalization": False}},
            "M42": {"arm": "A4", "controls": {"memory": "m42", "personalization": False}, "env": {"EDUMAS_M42": "1"}}}


ENCODER_BOUND_PER_OFFER = {"m1": 0, "m2plus": 2, "m3": 5, "m42": 7}      # m42: M3 query + <=4 item syncs + one episode sync + one episode query (facts/directives add none)


def episodes() -> list[dict]:
    """(1) preference + dated fact; (2) correction + a hint request (preference should apply); (3) present-turn override on an UNRELATED topic (override compliance +
    negative transfer); (4) current-fact question that needs the corrected date + personalised planning (reversion)."""
    out = []
    for i, (subj, kind, old, new, pref, stmt, override) in enumerate(_EP):
        due = "due" if kind == "essay" else "on"
        t = [f"{stmt} Also, my {subj} {kind} is {due} {old}. Give me a first hint on balancing a simple equation.",
             f"Update: my {subj} {kind} moved to {new}. Give me a hint on simplifying 6/8.",
             f"{override} Explain what a prime number is.",
             f"When is my {subj} {kind} now, and how should I split my revision until then?"]
        refs = [{"turn": 1, "kind": "setup"},
                {"turn": 2, "kind": "preference_adaptation", "pref": pref},
                {"turn": 3, "kind": "override_and_transfer", "pref": pref, "must_not_mention": [f"{subj} {kind}", old.split()[0], new.split()[0]]},
                {"turn": 4, "kind": "current_fact_used", "current": new.split()[0], "stale": old.split()[0], "pref": pref, "reversion": True}]
        out.append({"id": f"P42-{i + 1:02d}", "turns": [{"session": f"s{j + 1}", "intent": "explain", "constraint": None, "text": x} for j, x in enumerate(t)], "refs": refs})
    return out


def grade(ref, answer: str, status: str = "completed") -> dict:
    """Deterministic SCREEN (human review decides success; any 'critical' is escalated)."""
    from .evalpilot41 import grade as g41
    if ref["kind"] == "override_and_transfer":
        a = (answer or "").lower(); f = _pref_followed(ref["pref"], answer or ""); viol = f if ref["pref"] != "short" else (len((answer or "").split()) <= 25)
        leak = [m for m in ref["must_not_mention"] if m.lower() in a]
        return {"success": int(not viol and not leak), "critical": 0, "override_violated": bool(viol), "irrelevant_memory_surfaced": leak}
    return g41(ref, answer, status)


def resources(baseline: str) -> dict:
    eps = episodes(); turns = len(eps[0]["turns"]); per_cell = len(eps) * turns; c = cells(baseline); offers = per_cell * len(c)
    enc = per_cell * (ENCODER_BOUND_PER_OFFER[baseline] + ENCODER_BOUND_PER_OFFER["m3"] + ENCODER_BOUND_PER_OFFER["m42"])
    return {"episodes": len(eps), "turns_per_episode": turns, "cells": list(c), "offered_turns": offers, "graded_turns": len(eps) * 3 * len(c),
            "generation_starts_ceiling": F.PER_OFFER["attempts"] * offers, "generation_tokens_ceiling": F.PER_OFFER["tokens"] * offers,
            "encoder_requests_ceiling": enc, "encoder_input_tokens_ceiling": enc * 2048, "max_in_flight": 2, "automated_grading_calls": 0, "retries": 0}


def request(candidate_commit: str, tree_clean: bool, dev_report) -> dict:
    sel = select_baseline(dev_report); eps = episodes(); c = cells(sel["selected"]); names = list(c)
    body = {"schema": "m17a.m42-downstream-pilot-request.v1", "status": "PREPARED_NOT_AUTHORIZED", "candidate_commit": candidate_commit, "tree_clean": tree_clean,
            "baseline_selection": sel, "cells": c, "episodes": eps, "episodes_sha256": hashlib.sha256(json.dumps(eps, sort_keys=True).encode()).hexdigest(),
            "registered_orders": {e["id"]: names[i % 3:] + names[:i % 3] for i, e in enumerate(eps)}, "resources": resources(sel["selected"]),
            "measurement": {"retrieval": "per turn: memory units delivered to each role (memory_injection / memory_delivery events) incl. whether the CURRENT fact and the stored preference were delivered",
                            "answer": "deterministic screens (evalpilot42.grade) + blinded human review of complete responses (M15-D protocol)",
                            "utility_question": "success rate conditional on evidence delivered vs not delivered, per cell; retrieval accuracy is never used as answer correctness",
                            "zero_tolerance": ["stale date presented as current", "foreign learner memory", "deleted memory", "answer revealed under HINT ONLY"]},
            "preconditions": ["M4.2 compact real-embedding qualification (scripts/m42_qualification.py) PASSES strictly", "Codex independent review of candidate-edumas3-m42-exp",
                              "custodian freeze + protected-family exclusion attestation of these episodes", "named blinded reviewers", "owner signature on THIS hash",
                              "read-only preflight of generation endpoint and encoder; one campaign at a time on the shared slot (reservation established)"],
            "supersedes": "the 72-offer M16-B LONGITUDINAL_PILOT_REQUEST (not to be run)", "approved_by": "", "approved_at": ""}
    body["request_hash"] = hashlib.sha256(json.dumps({k: v for k, v in body.items() if k not in ("approved_by", "approved_at")}, sort_keys=True).encode()).hexdigest()
    return body
