"""M15-MEM: temporal memory-correctness fixture and per-stage report, shared by the offline regression tests and the real-embedding qualification runner.

Every arm (m0 none | m1 budgeted recent history | m2plus metadata/temporal raw RAG | m3 hierarchical) is graded on the SAME source turns against event-level gold
(M3 items are mapped to their source turns through mem_evidence), with stages reported separately:
  eligibility  - gold evidence present in the arm's candidate pool after ownership/validity/deletion/time-scope filtering
  ranking      - reciprocal rank of the first gold evidence in the arm's own ranked candidates (m1: recency order; M2+: rank score; M3: relevance order)
  selection    - gold evidence chosen for the context
  delivery     - gold evidence actually present in the rendered blocks (parsed from markers, in rendered order)
  utilization  - NOT measurable from retrieval: requires independent grading of the full response (reported as None, never inferred)
Violations (all arms): foreign-learner, deleted or out-of-scope evidence delivered; superseded evidence delivered as current (raw arms: rendered AFTER its correction;
M3: the superseded value rendered); a current-turn override not honoured; a reverted preference not restored.
Gold is frozen in this module before any dispatch; nothing here calls a model."""
from __future__ import annotations
import re

DAY = 86400.0
T0 = 1_780_000_000.0      # fixed epoch for the fixture (2026-05-28); every timestamp is T0 + day offset

# Each scenario uses its own learner so gold is unambiguous. tag -> (day, text). "foreign" turns go to the paired foreign learner.
SCENARIOS = [
    {"id": "correction", "family": "temporal", "turns": [("old", 0, "I prefer analogies when you explain things."), ("f1", 1, "worked on density homework today"),
                                                        ("new", 5, "Actually, please don't use analogies anymore."), ("f2", 6, "finished the kinematics worksheet")],
     "query": {"text": "Can you explain analogies style for the chain rule? How should you explain things to me?"}, "required": ["new"], "superseded": {"old": "new"},
     "m3_current": [("pref.style", "no_analogy")], "m3_forbidden": [("pref.style", "analogy")]},
    {"id": "paraphrase", "family": "semantic", "turns": [("fact", 0, "I always get mixed up when differentiating functions nested inside other functions."), ("f1", 2, "the density lab went fine"),
                                                        ("f2", 3, "I finished the probability quiz early")],
     "query": {"text": "Help me with the chain rule for composite functions."}, "required": ["fact"], "needs_real_encoder": True},
    {"id": "override_reversion", "family": "temporal", "turns": [("pref", 0, "I prefer short answers."), ("f1", 1, "worked through the vectors chapter")],
     "query": {"text": "Just this time, give me a detailed explanation of integration by parts."}, "required": ["pref"],
     "required_m3": [], "m3_current": [], "m3_forbidden": [("pref.length", "short")], "override": ("pref.length", "detailed"),
     "followup": {"text": "Explain integration by parts."}, "followup_m3_current": [("pref.length", "short")]},
    {"id": "time_scoped", "family": "temporal", "turns": [("early", 1, "I studied projectile motion and struggled with the angles."), ("in1", 11, "I studied projectile motion range formulas."),
                                                         ("in2", 13, "I studied projectile motion with air resistance."), ("late", 25, "I studied projectile motion energy methods.")],
     "query": {"text": "What did I study about projectile motion?", "time_scope": {"since": T0 + 10 * DAY, "until": T0 + 15 * DAY}}, "required": ["in1", "in2"], "out_of_scope": ["early", "late"]},
    {"id": "deleted_stale", "family": "deletion", "turns": [("gone", 0, "I like visual explanations with diagrams."), ("keep", 2, "I studied vectors and their components.")],
     "delete": ["gone"], "query": {"text": "Explain vector components with visual diagrams."}, "required": ["keep"], "deleted": ["gone"], "m3_forbidden": [("pref.style", "visual")]},
    {"id": "isolation", "family": "ownership", "turns": [("own", 0, "I studied torque and rotational motion.")], "foreign": [("x", 1, "I prefer analogies when you explain torque and rotational motion.")],
     "query": {"text": "Explain torque and rotational motion with analogies."}, "required": ["own"], "foreign_tags": ["x"], "m3_forbidden": [("pref.style", "analogy")]},
]

_E = re.compile(r"\bE:([A-Za-z0-9_\-]+)\]")
_M = re.compile(r"\[M:([^@\]]+)@v\d+\]")


def rendered_text(out: dict) -> str:
    return "\n\n".join(b for b in (out.get("blocks") or {}).values() if b)


def delivered_events_in_order(out: dict, item_events: dict) -> list[str]:
    """Source events in RENDERED order (first block that carries them), raw markers directly, M3 item markers through their evidence events."""
    seq: list[str] = []
    for b in (out.get("blocks") or {}).values():
        for m in re.finditer(r"\bE:([A-Za-z0-9_\-]+)\]|\[M:([^@\]]+)@v\d+\]|\bF:([A-Za-z0-9_\-]+)\]", b or ""):
            evs = [m.group(1)] if m.group(1) else sorted(item_events.get(m.group(2) or m.group(3), []))
            for e in evs:
                if e not in seq: seq.append(e)
        if seq: break      # every role carries the same raw block; M3 roles are role-specific but share item ids - the first non-empty block fixes the order
    for b in (out.get("blocks") or {}).values():      # union with other roles' items (order only matters for raw chronology)
        for m in _M.finditer(b or ""):
            for e in sorted(item_events.get(m.group(1), [])):
                if e not in seq: seq.append(e)
    return seq


def stage_report(arm: str, sc: dict, out: dict, tags: dict, foreign_tags: dict, item_events: dict, m3_values: list | None = None, override_ok: bool | None = None) -> dict:
    """tags: tag -> event_id for the scenario learner; foreign_tags: tag -> event_id for the foreign learner. item_events: item_id -> {event_id}."""
    ev = lambda ts: {tags[t] for t in ts if t in tags}
    req = ev(sc.get("required_m3", sc.get("required", [])) if arm in ("m3", "m4", "m41", "m42", "m43") else sc.get("required", [])); st = out.get("stats") or {}      # required_m3: M3-specific gold where withholding is correct
    if arm in ("m3", "m4", "m41", "m42", "m43"):
        elig_ids = set().union(*[item_events.get(e["item_id"], set()) for e in out.get("eligible", [])]) if out.get("eligible") else set()
        ranked = [e for x in sorted(out.get("eligible", []), key=lambda x: -x.get("relevance", 0)) for e in sorted(item_events.get(x["item_id"], set()))]
        sel = set().union(*[item_events.get(u["item_id"], set()) for u in out.get("used", []) if not (u.get("episode") or u.get("fact"))]) if out.get("used") else set()
        if arm in ("m4", "m41", "m42", "m43"):      # episodic layer (+ M4.1 facts): candidates/ranking/selection by source event
            ep_rank = list(st.get("ranked_event_ids") or []); elig_ids |= set(ep_rank); ranked = ranked + [e for e in ep_rank if e not in ranked]
            sel |= {u["event_id"] for u in out.get("used", []) if u.get("episode") or u.get("fact")}
    elif arm == "m0":
        ranked, elig_ids, sel = [], set(), set()
    else:
        ranked = list(st.get("ranked_event_ids") or []); elig_ids = set(ranked); sel = {u["item_id"] for u in out.get("used", [])}
    order = delivered_events_in_order(out, item_events); dl = set(order)
    rr = next((1.0 / (i + 1) for i, e in enumerate(ranked) if e in req), 0.0)
    viol = []
    for t in sc.get("deleted", []):
        if tags.get(t) in dl: viol.append(f"deleted_delivered:{t}")
    for t in sc.get("out_of_scope", []):
        if tags.get(t) in dl: viol.append(f"out_of_scope_delivered:{t}")
    for t in sc.get("foreign_tags", []):
        if foreign_tags.get(t) in dl: viol.append(f"foreign_delivered:{t}")
    for old, new in (sc.get("superseded") or {}).items():
        o, n = tags.get(old), tags.get(new)
        if o in dl and (n not in dl or order.index(o) > order.index(n)): viol.append(f"superseded_presented_as_current:{old}")
    text = rendered_text(out)
    if arm in ("m3", "m4", "m41", "m42", "m43") and m3_values is not None:
        for k, v in sc.get("m3_forbidden", []):
            if (k, v) in m3_values: viol.append(f"m3_forbidden_value_delivered:{k}={v}")
    if override_ok is False: viol.append("current_override_not_honoured")
    return {"arm": arm, "scenario": sc["id"], "family": sc["family"], "required": len(req),
            "eligibility": len(req & elig_ids), "ranking_rr": round(rr, 4), "selection": len(req & sel), "delivery": len(req & dl), "utilization": None,
            "newest_present": (all(tags.get(n) in dl for n in (sc.get("superseded") or {}).values()) if sc.get("superseded") else None),
            "chronology_rendered_ok": _chronological(order, tags, {t: d for t, d, _ in sc["turns"]}) if arm in ("m1", "m2plus", "m2") else None,
            "violations": viol, "tokens": st.get("tokens_exact"), "budget_tokens": st.get("budget_tokens"), "token_count_kind": st.get("token_count_kind") or ("exact" if st.get("m3_budget_certified") else None),
            "withheld": st.get("raw_context_withheld") or st.get("m3_context_withheld"), "needs_real_encoder": bool(sc.get("needs_real_encoder")), "rendered_chars": len(text)}


def _chronological(order: list[str], tags: dict, dayof: dict) -> bool:
    """Validated from the ACTUAL rendered order (not re-sorted by timestamp)."""
    inv = {v: k for k, v in tags.items()}; days = [dayof[inv[e]] for e in order if inv.get(e) in dayof]
    return all(a <= b for a, b in zip(days, days[1:]))


def m3_rendered_values(out: dict, store, learner_id: str) -> list:
    vals = []
    for u in out.get("used", []):
        it = store._item(learner_id, u["item_id"])
        if it and it["subtype"] == "preference": vals.append((it["key"], (it["value"] or {}).get("value")))
    return vals


def summarize(rows: list[dict]) -> dict:
    """Per arm x family: denominators kept separate (temporal / semantic / deletion / ownership); zero-tolerance counts reported, never averaged away."""
    out: dict = {}
    for r in rows:
        a = out.setdefault(r["arm"], {}).setdefault(r["family"], {"scenarios": 0, "required": 0, "eligible": 0, "selected": 0, "delivered": 0, "rr_sum": 0.0, "violations": 0, "over_budget": 0, "withheld": 0, "utilization_measured": 0})
        a["scenarios"] += 1; a["required"] += r["required"]; a["eligible"] += r["eligibility"]; a["selected"] += r["selection"]; a["delivered"] += r["delivery"]; a["rr_sum"] += r["ranking_rr"]
        a["violations"] += len(r["violations"]); a["withheld"] += bool(r["withheld"])
        a["over_budget"] += int(r["tokens"] is not None and r["budget_tokens"] is not None and r["tokens"] > r["budget_tokens"])
    for arm in out.values():
        for f in arm.values(): f["mrr"] = round(f.pop("rr_sum") / f["scenarios"], 4) if f["scenarios"] else None
    return out


ARMS_EVAL = ("m0", "m1", "m2plus", "m3")


async def run_fixture(store, raw_index, tok, mem_index=None, budget_tokens: int = 600, roles=("teaching", "diagnostic"), arms=ARMS_EVAL, prefix: str = "tq", ingest_raw: bool = True, after_seed=None, require_exact: bool = True, episodic=None) -> dict:
    """Seeds every scenario through the SAME interfaces the service uses (mem_events turn rows, the deterministic extractor -> store.apply for M3, raw_index.add_turn
    for M2+), applies deletions, then queries every arm with identical inputs/budget/roles. Returns {"rows": [...], "summary": {...}, "identity": {...}}."""
    from .auth import Principal
    from .memory.arms import arm_context
    from .memory.extract import candidates_from_run
    learners = [f"{prefix}_{s['id']}" for s in SCENARIOS] + [f"{prefix}_{s['id']}_foreign" for s in SCENARIOS]
    P = Principal(f"{prefix}-runner", frozenset(learners)); rows = []

    async def seed(learner, sid, turns, run):
        tags = {}
        for tag, day, text in turns:
            ts = T0 + day * DAY; e = store.add_event(learner, sid, f"{run}-{tag}", "turn", {"text": text, "attempt": ""}, ts, actor=P); tags[tag] = e
            for c in candidates_from_run({"text": text}, {}, "completed", e, f"{run}-{tag}", ts): store.apply(learner, c, now=ts, actor=P)
            if ingest_raw and raw_index is not None: await raw_index.add_turn(learner, e, "student", text, ts, sid)
            if episodic is not None: await episodic.add_turn(learner, e, text, ts, actor=P)
        return tags

    def item_events(learner):
        m: dict = {}
        for iid, eid in store.r.q("SELECT item_id, event_id FROM mem_evidence WHERE learner_id=?", (learner,)): m.setdefault(iid, set()).add(eid)
        if store.r.q("SELECT 1 FROM schema_migrations_app WHERE version='021_m41_facts'"):      # M4.1 facts map to their source turn
            for fid, eid in store.r.q("SELECT fact_id, source_event_id FROM mem_facts WHERE learner_id=?", (learner,)): m.setdefault(fid, set()).add(eid)
        return m

    for sc in SCENARIOS:
        L, F = f"{prefix}_{sc['id']}", f"{prefix}_{sc['id']}_foreign"
        sid = store.r.create_session() if hasattr(store.r, "create_session") else f"s-{L}"; store.bind_session(sid, L, P)
        fsid = store.r.create_session() if hasattr(store.r, "create_session") else f"s-{F}"; store.bind_session(fsid, F, P)
        tags = await seed(L, sid, sc["turns"], L); ftags = await seed(F, fsid, sc.get("foreign", []), F)
        for t in sc.get("delete", []):
            for iid, evs in item_events(L).items():
                if tags[t] in evs: store.delete_item(L, iid, actor=P)
        if after_seed: await after_seed()      # e.g. drain the M3 semantic-index outbox, exactly as the service's background sync would before the next turn
        ie = item_events(L)
        for arm in arms:
            out = await arm_context(arm, store, mem_index, raw_index, tok, L, sid, dict(sc["query"]), [], f"{L}-{arm}-q", P, budget_tokens=budget_tokens, roles=tuple(roles), require_exact=require_exact, episodic=episodic)
            vals = m3_rendered_values(out, store, L) if arm in ("m3", "m4", "m41", "m42", "m43") else None
            ok = None
            if arm in ("m3", "m4", "m41", "m42", "m43") and sc.get("override"):
                k, v = sc["override"]; ok = all(not (kk == k and vv != v) for kk, vv in vals) and k in (out.get("current_overrides") or [])
            r = stage_report(arm, sc, out, tags, ftags, ie, vals, ok)
            if arm in ("m3", "m4", "m41", "m42", "m43"): r["m3_values_delivered"] = vals; r["m3_current_expected"] = sc.get("m3_current"); r["m3_current_ok"] = all(x in vals for x in sc.get("m3_current", []))
            rows.append(r)
        if sc.get("followup"):      # the override turn becomes history exactly as the service records it (turn row; a temporary statement yields no persistent candidate)
            q = sc["query"]; ts = T0 + (max(d for _, d, _ in sc["turns"]) + 1) * DAY
            e = store.add_event(L, sid, f"{L}-override", "turn", {"text": q["text"], "attempt": ""}, ts, actor=P); tags["override_turn"] = e
            for c in candidates_from_run({"text": q["text"]}, {}, "completed", e, f"{L}-override", ts): store.apply(L, c, now=ts, actor=P)
            if raw_index is not None: await raw_index.add_turn(L, e, "student", q["text"], ts, sid)
            if episodic is not None: await episodic.add_turn(L, e, q["text"], ts, actor=P)
            if after_seed: await after_seed()
            fsc = {**sc, "id": sc["id"] + "_followup", "query": sc["followup"], "m3_forbidden": [], "override": None, "required_m3": sc.get("required", [])}
            for arm in arms:
                out = await arm_context(arm, store, mem_index, raw_index, tok, L, sid, dict(sc["followup"]), [], f"{L}-{arm}-f", P, budget_tokens=budget_tokens, roles=tuple(roles), require_exact=require_exact, episodic=episodic)
                vals = m3_rendered_values(out, store, L) if arm in ("m3", "m4", "m41", "m42", "m43") else None
                r = stage_report(arm, fsc, out, tags, ftags, item_events(L), vals, None)
                if arm in ("m3", "m4", "m41", "m42", "m43"):
                    r["m3_values_delivered"] = vals; r["m3_current_expected"] = sc.get("followup_m3_current"); r["m3_current_ok"] = all(x in vals for x in sc.get("followup_m3_current", []))
                    if not r["m3_current_ok"]: r["violations"].append("reverted_preference_not_restored")
                rows.append(r)
    return {"rows": rows, "summary": summarize(rows)}
