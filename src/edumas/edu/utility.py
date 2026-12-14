"""Utility-aware context compilation (M23).

Relevance is not utility. A past statement about Newton's laws can be semantically close to the request and change nothing about what the tutor should do; two earlier errors on a prerequisite can be
semantically distant and change the whole plan. Utility here means DECISION UTILITY: would removing this evidence change the instructional decision?

Because the pedagogical controller is deterministic, that question has an exact answer (RUMS, arXiv:2604.14473, estimates the analogous quantity by sampling model responses; we replace the estimator by a
counterfactual re-run of the controller, so there is nothing to train and nothing stochastic):

  decisive    removing the unit changes the plan (action, target, item, prerequisite, misconception, hint level, style, depth, next concept)
  supporting  the plan is unchanged but its recorded state summary or reason codes change (the unit is part of why the plan holds)
  irrelevant  the plan is unchanged in every respect

Mandatory context (never dropped, never rewritten): decisive and supporting evidence, applicable preferences (answer policy always; style/depth when the action produces explanatory text), this turn's explicit
instructions, claims that triggered the plan. Optional context: everything else, ranked by an interpretable score (concept match, prerequisite match, link to an unresolved misconception, recency, novelty,
instructional-action relevance) and admitted under a token budget; below the admission threshold nothing is added (the empty set is a valid answer).
Never exposed: superseded or deleted evidence, evidence of other learners, episodes whose content the structured state already carries (redundant), episodes unrelated to the decision.
Fail-safe: if the mandatory units alone exceed the budget they are rendered compactly (id + value); beyond `HARD_CAP_FACTOR` x budget selection raises ContextBudgetExceeded and the service records it and falls
back to the unpersonalised tutor rather than dropping mandatory evidence."""
from __future__ import annotations
import re
from dataclasses import dataclass, field

W = {"concept": 1.0, "prereq": 0.5, "misconception": 1.5, "unresolved": 1.0, "recency": 0.5, "novel": 0.5, "action": 1.0}      # interpretable, unfitted assumptions
TAU = 0.9
HARD_CAP_FACTOR = 3.0
EXPLANATORY = ("direct_explanation", "worked_example", "conceptual_comparison", "misconception_correction", "prerequisite_review", "progressive_hint", "socratic_question")


class ContextBudgetExceeded(Exception):
    pass


@dataclass
class Unit:
    uid: str; kind: str; text: str; compact: str; concept: str | None = None; observed_at: float | None = None; source: str | None = None; event_id: str | None = None
    relevance: str = "irrelevant"; mandatory: bool = False; reason: str = ""; score: float = 0.0; parts: dict = field(default_factory=dict)
    def tokens(self, compact: bool = False) -> int: return max(1, len(self.compact if compact else self.text) // 4)


def plan_key(p) -> tuple:
    return (p.action, p.concept, p.item_id, p.assess_item, p.prerequisite, p.misconception, p.hint_level, p.withhold_answer, p.style, p.depth, p.next_concept, p.ambiguity)


def plan_support(p) -> tuple:
    return (repr(sorted((p.state_summary or {}).items(), key=str)), tuple(p.reasons))


def closure(cur, concept: str | None) -> set:
    """Every concept whose observations the controller can read for a decision about `concept` (target, prerequisites, dependents and their prerequisites)."""
    if concept is None: return set()
    cs = {concept} | set(cur.prerequisites(concept, 2))
    for d in cur.dependents(concept): cs |= {d} | set(cur.prerequisites(d, 1))
    return cs


def _fmt_attempt(cur, o) -> tuple[str, str]:
    it = cur.items.get(o["item_id"]); mc = None
    if it and o["outcome"] == "incorrect":
        for dd in it.distractors:
            if abs((o["answer"] if o["answer"] is not None else 1e18) - float(dd["value"])) <= max(it.tol, 0.01 * abs(float(dd["value"]))): mc = dd.get("misconception"); break
    base = f"{o['item_id']} {o['assistance']} {o['outcome']}" + (f", answered {o['answer']:g}" if o["answer"] is not None else "")
    return (f"[attempt {o['obs_id']}] {base}" + (f" (matches the wrong answer for: {cur.misconceptions[mc]['name']})" if mc in cur.misconceptions else "") + (" [corrected]" if o["kind"] == "correction" else ""), f"{o['obs_id']}:{o['item_id']}:{o['assistance'][0]}{o['outcome'][0]}")


def structured_units(cur, edu, prof, learner: str, plan, now, run_id: str | None, session_id: str | None, actor=None) -> tuple[list[Unit], list[dict]]:
    """Every structured evidence unit that is ELIGIBLE (active, learner-owned) plus the evidence that is withheld by rule (superseded)."""
    units, excluded = [], []
    cs = closure(cur, plan.concept)
    for o in edu.observations(learner, None, actor, ("active", "superseded")):
        if o["kind"] not in ("attempt", "correction") or o["outcome"] not in ("correct", "incorrect"): continue
        if o["status"] == "superseded": excluded.append({"uid": o["obs_id"], "reason": "superseded"}); continue
        t, c = _fmt_attempt(cur, o); units.append(Unit(o["obs_id"], "attempt", t, c, o["concept_id"], o["observed_at"], o["obs_id"], parts={"in_closure": o["concept_id"] in cs, "item": o["item_id"], "assistance": o["assistance"], "outcome": o["outcome"], "misconception": o["misconception_id"]}))
    pr = prof.preferences(learner, now, run_id, actor)
    for h in pr["history"]:
        if h["status"] == "superseded": excluded.append({"uid": h["obs_id"], "reason": "superseded_preference"})
    for key, v in pr["effective"].items():
        t = f"[preference {v['obs_id']}, {v['scope']}] {key.split('.')[1].replace('_', ' ')}: {v['value'] or '(no positive choice)'}" + (f"; avoid: {', '.join(v['avoid'])}" if v["avoid"] else "") + f' (learner said: "{(v["span"] or "")[:90]}")'
        units.append(Unit(v["obs_id"], "preference", t, f"{v['obs_id']}:{key}={v['value']}", None, None, v["obs_id"], parts={"key": key, "scope": v["scope"]}))
    for g in prof.goals(learner, now, actor):
        if g["expired"]: excluded.append({"uid": g["obs_id"], "reason": "goal_expired"}); continue
        units.append(Unit(g["obs_id"], "goal", f"[goal {g['obs_id']}] {g['key'].split('.')[1]}: {cur.names.get(g['concept'], g['concept'])}" + (f", by {g['value'].get('deadline_text')}" if isinstance(g["value"], dict) and g["value"].get("deadline_text") else ""), f"{g['obs_id']}:{g['concept']}", g["concept"], None, g["obs_id"], parts={"concept": g["concept"]}))
    for h in prof.hypotheses(learner, actor):
        if h["status"].startswith("verified"): continue
        units.append(Unit(h["claims"][0]["obs_id"], "hypothesis", f"[claim {h['claims'][0]['obs_id']}] the learner said something consistent with: {h['name']} (their own words: \"{(h['claims'][0]['span'] or '')[:90]}\"); NOT verified by any graded attempt", f"{h['claims'][0]['obs_id']}:{h['id']}", cur.misconceptions[h["id"]]["concept"], None, h["claims"][0]["obs_id"], parts={"misconception": h["id"]}))
    for s in prof.strategies(learner, session_id, True, actor)[-6:]:
        units.append(Unit(s["strat_id"], "strategy", f"[delivered {s['strat_id']}] {s['action']}" + (f" on {s['item_id']}" if s["item_id"] else "") + (f", hint level {s['hint_level']}" if s["hint_level"] else ""), f"{s['strat_id']}:{s['action']}", s["concept_id"], s["observed_at"], s["strat_id"], parts={"action": s["action"], "item": s["item_id"]}))
    return units, excluded


def counterfactual(units: list[Unit], plan, decide_fn, edu, cur) -> None:
    """Fill unit.relevance by re-running the controller without each structured unit. `decide_fn(edu_view, drop_pref_key, drop_goal, drop_hyp) -> Plan`. Units outside the controller's read closure cannot change the
    decision by construction and are labelled irrelevant without a re-run."""
    base_key, base_sup = plan_key(plan), plan_support(plan)
    for u in units:
        if u.kind == "attempt":
            if not u.parts["in_closure"]: u.relevance = "irrelevant"; continue
            q = decide_fn(edu.view_excluding({u.uid}), None, False, None)
        elif u.kind == "preference": q = decide_fn(edu, u.parts["key"], False, None)
        elif u.kind == "goal": q = decide_fn(edu, None, True, None)
        elif u.kind == "hypothesis": q = decide_fn(edu, None, False, u.parts["misconception"])
        else: u.relevance = "irrelevant"; continue      # strategy rows are read only by the experience rules and are handled by their own flag
        u.relevance = "decisive" if plan_key(q) != base_key else ("supporting" if plan_support(q) != base_sup else "irrelevant")


def _applicable(u: Unit, plan) -> bool:
    if u.kind != "preference": return False
    k = u.parts["key"]
    return k == "pref.answer_policy" or plan.action in EXPLANATORY


def classify(units: list[Unit], plan, cur, now: float | None) -> None:
    """Mandatory flags and optional scores (interpretable; see module docstring)."""
    cs = closure(cur, plan.concept); pre = set(cur.prerequisites(plan.concept, 2)) if plan.concept else set()
    active_mc = {plan.misconception} if plan.misconception else set()
    for u in units:
        if u.kind == "episode": continue      # scored by episode_units (concept match alone is relevance, not utility)
        if u.kind == "preference":
            u.mandatory = _applicable(u, plan) or u.relevance in ("decisive", "supporting")
            u.reason = "applicable_preference" if u.mandatory else "preference_not_applicable_to_this_action"; continue
        if u.relevance == "decisive": u.mandatory, u.reason = True, "decisive_for_the_plan"; continue
        if u.relevance == "supporting" and u.kind in ("attempt", "hypothesis"): u.mandatory, u.reason = True, "supports_the_plans_state_summary"; continue
        sc = {"concept": W["concept"] if u.concept == plan.concept else 0.0, "prereq": W["prereq"] if u.concept in pre else 0.0,
              "misconception": W["misconception"] if (u.parts.get("misconception") in active_mc) else 0.0,
              "unresolved": W["unresolved"] if (u.kind == "hypothesis" or (u.kind == "attempt" and u.parts.get("outcome") == "incorrect" and u.parts.get("assistance") == "independent" and u.concept == plan.concept)) else 0.0,
              "action": W["action"] if (u.kind == "strategy" and u.parts.get("action") == plan.action and u.concept == plan.concept) else 0.0}
        age = (now - u.observed_at) if (now is not None and u.observed_at is not None) else None
        sc["recency"] = W["recency"] * (1.0 if age is None else max(0.0, 1.0 - age / (14 * 86400.0)))
        u.parts["score_parts"] = sc; u.score = round(sum(sc.values()), 3); u.reason = "optional"


LEARNER_CUE = re.compile(r"(?i)\b(?:confus\w*|don'?t\s+(?:get|understand)|do\s+not\s+(?:get|understand)|stuck|struggl\w*|hard\s+for\s+me|always\s+(?:forget|mix|get)|mix(?:ed)?\s+up|helps?\s+me|helped|prefer\w*|didn'?t\s+(?:work|help)|too\s+(?:fast|long|short|hard|easy)|again|every\s+time|i\s+keep)\b")


def episode_units(cur, lines: list[tuple], edu, prof, learner: str, plan, now, actor=None) -> tuple[list[Unit], list[dict]]:
    """Episodic memory candidates (parsed from the hybrid memory block: (date, event_id, text)). Withheld with a reason when: superseded; redundant with structured state; or topical only. A topical statement
    (same concept, no statement about the learner's own difficulty, preference or strategy) is RELEVANT but carries no decision value, so concept match alone does not clear the admission threshold; an episode
    needs a learner-state cue (difficulty / preference / strategy outcome) or a link to the plan's active misconception."""
    kept, dropped = [], []
    redundant = {o["source_event_id"] for o in edu.observations(learner, None, actor, ("active",)) if o["source_event_id"]} | {p["source_event_id"] for p in prof.rows(learner, None, ("active",), actor) if p["source_event_id"]}
    superseded_ev = {p["source_event_id"] for p in prof.rows(learner, "preference", ("superseded",), actor) if p["source_event_id"]}
    from .natural import resolve_concept, PATTERNS
    pats = PATTERNS["misconception_patterns"].get(plan.misconception, []) if plan.misconception else []
    pre = set(cur.prerequisites(plan.concept, 2)) if plan.concept else set()
    for day, eid, text in lines:
        if eid in superseded_ev: dropped.append({"uid": eid, "reason": "superseded"}); continue
        if eid in redundant: dropped.append({"uid": eid, "reason": "redundant_with_structured_state"}); continue
        c, _ = resolve_concept(cur, text, plan.concept)
        mlink = any((all(re.search(q, text, re.I) for q in pt) if isinstance(pt, list) else re.search(pt, text, re.I)) for pt in pats)
        sc = {"concept": 0.5 if c == plan.concept else 0.0, "prereq": 0.25 if c in pre else 0.0, "learner_cue": 1.0 if LEARNER_CUE.search(text) else 0.0, "misconception": W["misconception"] if mlink else 0.0, "recency": 0.25}
        u = Unit(eid, "episode", f"[episode {eid}] {text[:220]}", f"{eid}", c, None, eid, eid, parts={"score_parts": sc}); u.score = round(sum(sc.values()), 3); u.reason = "optional"
        kept.append(u)
    return kept, dropped


def select(units: list[Unit], plan, budget_tokens: int) -> dict:
    mand = [u for u in units if u.mandatory]; opt = sorted([u for u in units if not u.mandatory], key=lambda u: (-u.score, u.uid))
    spent = sum(u.tokens() for u in mand); compact = False
    if spent > budget_tokens:
        compact = True; spent = sum(u.tokens(True) for u in mand)
        if spent > HARD_CAP_FACTOR * budget_tokens: raise ContextBudgetExceeded(f"mandatory evidence needs {spent} tokens > {HARD_CAP_FACTOR} x {budget_tokens}")
    chosen, dropped = list(mand), []
    for u in opt:
        if u.score < TAU: dropped.append({"uid": u.uid, "reason": "below_admission_threshold", "score": u.score}); continue
        if compact or spent + u.tokens() > budget_tokens: dropped.append({"uid": u.uid, "reason": "budget", "score": u.score}); continue
        chosen.append(u); spent += u.tokens()
    return {"chosen": chosen, "dropped": dropped, "tokens": spent, "compact": compact, "mandatory": [u.uid for u in mand]}


def render(chosen: list[Unit], compact: bool, header: str = "LEARNER EVIDENCE USED FOR THIS DECISION (every line is source-grounded; evidence that did not affect the plan is omitted; claims are not verified facts):") -> str:
    if not chosen: return ""
    order = {"preference": 0, "goal": 1, "attempt": 2, "hypothesis": 3, "strategy": 4, "episode": 5}
    lines = [(u.compact if compact else u.text) for u in sorted(chosen, key=lambda u: (order.get(u.kind, 9), u.observed_at or 0.0, u.uid))]
    return header + "\n" + "\n".join("- " + l for l in lines)


EP_LINE = re.compile(r"^- \[(\d{4}-\d{2}-\d{2}) E:([^\]]+)\] (.*?)(?: \(stated \d+ times\))?$")


def parse_episode_block(block: str) -> tuple[list[str], list[tuple], list[str]]:
    """Split the hybrid memory block into (other lines, episode lines [(day, event_id, text)], header lines). Anything that is not an episode line (typed items, facts, request overrides) is left untouched."""
    other, eps = [], []
    for ln in (block or "").split("\n"):
        m = EP_LINE.match(ln)
        if m: eps.append((m.group(1), m.group(2), m.group(3)))
        else: other.append(ln)
    return other, eps, [l for l in other if l.startswith("RELEVANT PAST STATEMENTS")]


def compile_context(cur, edu, prof, learner: str, plan, decide_fn, now, run_id, session_id, memory_block: str = "", budget_tokens: int = 350, actor=None) -> dict:
    """One call: eligible units -> counterfactual relevance -> mandatory/optional -> selection -> rendered block + a full decision trace. `memory_block` is the hybrid memory block P1+ would have received;
    episode lines are filtered, every non-episode line (typed memory, current-turn overrides) is passed through unchanged."""
    import time as _t
    t0 = _t.time()
    units, excluded = structured_units(cur, edu, prof, learner, plan, now, run_id, session_id, actor)
    counterfactual(units, plan, decide_fn, edu, cur)
    other, eps, _hdr = parse_episode_block(memory_block)
    ep_units, ep_dropped = episode_units(cur, eps, edu, prof, learner, plan, now, actor)
    all_units = units + ep_units; classify(all_units, plan, cur, now)
    sel = select(all_units, plan, budget_tokens)
    block = render(sel["chosen"], sel["compact"])
    passthrough = [l for l in other if l.strip() and not l.startswith("RELEVANT PAST STATEMENTS")]
    trace = {"units": [{"uid": u.uid, "kind": u.kind, "relevance": u.relevance, "mandatory": u.mandatory, "score": u.score, "reason": u.reason, "chosen": u in sel["chosen"]} for u in all_units],
             "excluded": excluded + ep_dropped + sel["dropped"], "tokens_estimate": sel["tokens"], "compact": sel["compact"], "budget": budget_tokens, "episodes_in": len(eps), "episodes_out": sum(1 for u in sel["chosen"] if u.kind == "episode"),
             "mandatory": sel["mandatory"], "latency_s": round(_t.time() - t0, 4)}
    return {"block": block, "passthrough": "\n".join(passthrough), "trace": trace, "evidence_ids": [u.uid for u in all_units if u.relevance in ("decisive", "supporting")]}
