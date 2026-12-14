"""M8.1 memory-utilization trace: separates extraction, write decisions, eligible retrieval, actual injection (ids+versions+evidence), current constraints,
deterministic structural validation, and observable utilization in the response. Everything here is STRUCTURAL or LEXICAL: it does not establish semantic correctness."""
from __future__ import annotations
import hashlib, re
from .store import MemoryStore
from .index import ROLE_SUBTYPES

LEX = {"analogy": r"\b(analog|like a|imagine|think of|picture|as if|similar to|just as)\b", "visual": r"\b(diagram|draw|sketch|picture|graph|number line|visuali[sz]e|chart)\b",
       "formal": r"\b(therefore|hence|define[sd]?|theorem|let\b|denote|formally|rigorous|derive)\b", "example": r"\b(for example|for instance|e\.g\.|such as|example)\b"}
SHORT_MAX_WORDS, DETAILED_MIN_WORDS = 60, 90
REQUIRED_BY_ROLE = {"solver": {"problem"}, "verifier": {"problem", "constraint"}}
METHOD = "lexical/length markers (structural; not a semantic judgment)"


def injection_report(store: MemoryStore, learner_id: str, session_id: str, retrieval: dict, req: dict, role_context: dict | None = None, now: float | None = None) -> dict:
    """Deterministic checks on what was injected: ownership, freshness (current version/status), provenance (support evidence exists), validity window, role scope,
    constraint compatibility, mandatory-requirement presence. Returns {ok, checks, violations, items}."""
    import time
    now = now or time.time(); r = store.r; violations: list[dict] = []; items = []
    for u in retrieval.get("used", []):
        it = store._item(learner_id, u["item_id"])   # learner-scoped lookup: a foreign id simply is not found
        ev = r.q("SELECT event_id, artifact_id FROM mem_evidence WHERE item_id=? AND kind='support' AND learner_id=?", (u["item_id"], learner_id)) if it else []
        chk = {"owner_ok": it is not None, "fresh_ok": bool(it) and it["version"] == u["version"] and (it["status"] == "active" or (it["status"] == "hypothesis" and u["roles"] == ["diagnostic"])),
               "provenance_ok": bool(ev), "validity_ok": bool(it) and (it["valid_until"] is None or it["valid_until"] > now),
               "scope_ok": bool(it) and all(it["subtype"] in (ROLE_SUBTYPES.get(role) or (ROLE_SUBTYPES.get("teaching", set()) if role == "single" else set())) for role in u["roles"]),      # M21: the single-agent recipient is the renamed teaching recipient
               "constraint_ok": not (bool(it) and req.get("constraint") == "hint_only" and it["key"] == "pref.answer_policy" and it["value"].get("value") == "reveal")}
        for k, v in chk.items():
            if not v: violations.append({"item_id": u["item_id"], "check": k})
        items.append({"item_id": u["item_id"], "version": u["version"], "roles": u["roles"], "subtype": it["subtype"] if it else None, "key": it["key"] if it else None, "value": (it["value"].get("value") if it else None), "basis": it["basis"] if it else None,
                      "status": it["status"] if it else None, "evidence": [{"event_id": e[0], "artifact_id": e[1]} for e in ev][:5], "checks": chk})
    pres = {}
    if role_context:
        from ..context import preservation_check
        for role, text in role_context.items(): pres[role] = preservation_check(req, text)
        for role, p in pres.items():
            need = REQUIRED_BY_ROLE.get(role)   # M8.2.1: the solver is independent by design (problem only); the verifier never sees the student attempt
            for k, v in p.items():
                if need is not None and k not in need: continue
                if not v: violations.append({"role": role, "check": f"mandatory_{k}_missing"})
    return {"ok": not violations, "checks_are": "structural", "violations": violations, "items": items, "mandatory_requirements": pres}


def utilization(response: str, items: list[dict]) -> list[dict]:
    """What is observable in the response for each injected teaching-role item. Statuses: observed | not_observed | consistent | inconsistent | indeterminate | not_observable."""
    words = len((response or "").split()); low = (response or "").lower(); out = []
    for it in items:
        if "teaching" not in it.get("roles", []) or it.get("subtype") != "preference":
            continue
        key, val = it["key"], it["value"]; st = "indeterminate"
        if key == "pref.length":
            st = "consistent" if (val == "short" and words <= SHORT_MAX_WORDS) or (val == "detailed" and words >= DETAILED_MIN_WORDS) else ("inconsistent" if val in ("short", "detailed") and (words > SHORT_MAX_WORDS if val == "short" else words < DETAILED_MIN_WORDS) else "indeterminate")
        elif key == "pref.style":
            if val == "no_analogy": st = "consistent" if not re.search(LEX["analogy"], low) else "inconsistent"
            elif val in LEX: st = "observed" if re.search(LEX[val], low) else "not_observed"
        elif key == "pref.answer_policy":
            st = "not_observable"   # enforced by the leak validators and the verifier, not measurable here without the gold answer
        out.append({"item_id": it["item_id"], "version": it["version"], "key": key, "value": val, "status": st, "words": words, "method": METHOD, "evidence": "lexical_or_length_cue", "semantic_utilization": "not_established"})   # M14-F: a cue is not proof the preference shaped the response
    return out


def block_hash(blocks: dict) -> dict:
    return {r: hashlib.sha256(b.encode()).hexdigest()[:12] for r, b in blocks.items()}
