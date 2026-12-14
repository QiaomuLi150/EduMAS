"""Deterministic assessment mechanism: a structured learner attempt on a curriculum item is graded against the item's key and distractors; the result becomes an evidence-backed observation.
No model call. A wrong answer is matched to a misconception only when it equals a registered distractor (a SUGGESTION, which the learner model treats as a hypothesis until a second distinct item agrees)."""
from __future__ import annotations
from .learner_state import ASSISTANCE


def normalize_attempt(cur, payload: dict | None) -> dict | None:
    """Validate and normalise request.edu['attempt']; returns None when absent or not gradable (unknown item, non-numeric answer)."""
    a = (payload or {}).get("attempt")
    if not isinstance(a, dict) or a.get("item_id") not in cur.items: return None
    try: ans = float(a["answer"])
    except (KeyError, TypeError, ValueError): return None
    assistance = a.get("assistance", "independent")
    if assistance not in ASSISTANCE: assistance = "independent"
    return {"item_id": a["item_id"], "answer": ans, "assistance": assistance, "hints_used": int(a.get("hints_used", 0) or 0), "reasoning": (a.get("reasoning") or "")[:300], "key": a.get("key")}


def grade_attempt(cur, att: dict) -> dict:
    m = cur.match(att["item_id"], att["answer"]); it = cur.items[att["item_id"]]
    return {**att, "concept": it.concept, "correct": m["correct"], "candidate_misconception": m["candidate_misconception"], "error_type": m["error_type"]}


def observation_args(g: dict, observed_at: float, run_id: str | None, idem_key: str) -> dict:
    return dict(concept_id=g["concept"], item_id=g["item_id"], kind="attempt", outcome="correct" if g["correct"] else "incorrect", assistance=g["assistance"], misconception_id=g["candidate_misconception"],
                error_type=g["error_type"], answer=g["answer"], observed_at=observed_at, run_id=run_id, idem_key=idem_key)
