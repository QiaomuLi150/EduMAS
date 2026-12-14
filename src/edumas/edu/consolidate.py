"""Deterministic consolidation PROPOSALS (M23 Phase III, experimental). Derived at READ time from the active evidence rows, so every proposal carries its source ids, follows corrections and deletions by construction
(delete a source and the proposal disappears) and never writes anything: a proposal is a suggestion for the controller or the learner, not state. No model. Compared with the existing read-time derivation it adds
cross-cutting summaries (recurring errors, assistance dependence, flip-flopping preferences, expired goals) but no new decision-relevant fact, which is why it is NOT an asynchronous job."""
from __future__ import annotations
from collections import defaultdict


def proposals(cur, edu, prof, learner: str, now: float | None, actor=None) -> list[dict]:
    out = []
    obs = [o for o in edu.observations(learner, None, actor) if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect")]
    by_err = defaultdict(list)
    for o in obs:
        if o["outcome"] == "incorrect" and o["error_type"] and o["error_type"] != "unclassified": by_err[o["error_type"]].append(o)
    for et, rows in sorted(by_err.items()):
        if len({r["item_id"] for r in rows}) >= 2: out.append({"type": "recurring_error", "concept": rows[0]["concept_id"], "detail": et, "sources": [r["obs_id"] for r in rows], "proposal": f"The same kind of slip ({et}) appeared on {len({r['item_id'] for r in rows})} different items: review the procedure once, then re-test."})
    for m in edu.misconceptions(learner, None, actor):
        if m["status"] == "supported": out.append({"type": "unresolved_misconception", "concept": m["concept"], "detail": m["id"], "sources": list(m["supporting"]), "proposal": f"'{m['name']}' is supported by {m['distinct_supporting_items']} distinct items and not yet contradicted: schedule an item that can reveal it."})
    for c in cur.scope:
        st = edu.estimate(learner, c, now, actor)
        if st["needs_review"]: out.append({"type": "stale_evidence", "concept": c, "detail": st["state"], "sources": st["evidence"], "proposal": f"{cur.names[c]} was demonstrated but not re-checked within the review window: one retrieval-practice item."})
        if st["n_independent"] == 0 and st["n_assisted_correct"] >= 1: out.append({"type": "assistance_dependence", "concept": c, "detail": "assisted_only", "sources": st["evidence"], "proposal": f"Every success on {cur.names[c]} so far had help: assess independently before treating it as understood."})
    hist = [h for h in prof.preferences(learner, now, None, actor)["history"] if h["scope"] == "persistent" and h["key"] == "pref.style"]
    if len(hist) >= 3: out.append({"type": "conflicting_preferences", "concept": None, "detail": "pref.style", "sources": [h["obs_id"] for h in hist], "proposal": "The stated explanation style changed several times: confirm the current preference with the learner."})
    for g in prof.goals(learner, now, actor):
        if g["expired"]: out.append({"type": "goal_expired", "concept": g["concept"], "detail": g["key"], "sources": [g["obs_id"]], "proposal": "A stated goal's deadline has passed: ask whether it still applies."})
    return out
