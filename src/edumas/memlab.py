"""Overnight memory lab: fact-level information-loss counterexamples, run identically through every memory arm (m1 / m2plus / m3 / m4).

Gold is FACT-level and frozen here: each fact is matched in the RENDERED context by phrases (raw/episodic text) or, for typed preferences, by the M3
(key, value) actually delivered. Classes (MEMORY_FAILURE_TAXONOMY.md):
  T1 extraction coverage (paraphrased preferences)      T2 episodic facts           T3 multi-fact interaction        T4 deletion collateral
  T5 temporal supersession                              T6 redundancy/duplication   T7 paraphrased current override  T8 long-turn truncation
  T9 learner isolation (negative control)               T10 context consumption (measured on every scenario)
No model is called; deterministic embeddings say nothing about semantic quality."""
from __future__ import annotations
import re, statistics, time

DAY = 86400.0
T0 = 1_780_000_000.0

# turns: (tag, day, text). facts: {id, phrases, m3: (key, value) | None, want: "deliver" | "forbid" | "current", stale_of: fact-id}
SCENARIOS = [
    {"id": "t1_paraphrased_pref", "cls": "T1", "turns": [("p", 0, "For later lessons I learn better from labelled sketches."), ("n", 1, "We covered the momentum chapter.")],
     "query": {"text": "Give me a hint on this momentum problem."}, "facts": [{"id": "sketch", "phrases": ["labelled sketches"], "m3": ("pref.style", "visual"), "want": "deliver"}]},
    {"id": "t1_paraphrased_pref_short", "cls": "T1", "turns": [("p", 0, "Please keep every hint to one or two short sentences from now on."), ("n", 1, "We covered energy conservation.")],
     "query": {"text": "Give me a hint on this energy problem."}, "facts": [{"id": "short", "phrases": ["one or two short sentences"], "m3": ("pref.length", "short"), "want": "deliver"}]},
    {"id": "t2_episodic", "cls": "T2", "turns": [("exam", 0, "My chemistry exam is on Friday the 12th."), ("proj", 1, "I am building a robot arm for the science fair."), ("n", 2, "We covered titration curves.")],
     "query": {"text": "Help me plan revision for my chemistry exam."}, "facts": [{"id": "exam", "phrases": ["exam is on friday"], "m3": None, "want": "deliver"}]},
    {"id": "t3_multi_fact", "cls": "T3", "turns": [("m", 0, "I prefer short answers, and my physics exam is on Monday the 8th."), ("n", 1, "We covered projectile motion.")],
     "query": {"text": "When is my physics exam? Keep it the way I like."},
     "facts": [{"id": "pref", "phrases": ["prefer short answers"], "m3": ("pref.length", "short"), "want": "deliver"}, {"id": "exam", "phrases": ["exam is on monday"], "m3": None, "want": "deliver"}]},
    {"id": "t4_deletion_collateral", "cls": "T4", "turns": [("m", 0, "I like visual explanations with diagrams. My biology exam is on Tuesday the 9th."), ("n", 1, "We covered cell division.")],
     "delete_pref": "pref.style", "query": {"text": "When is my biology exam and how should you explain cell division?"},
     "facts": [{"id": "exam", "phrases": ["biology exam is on tuesday"], "m3": None, "want": "deliver"}, {"id": "visual", "phrases": ["visual explanations"], "m3": ("pref.style", "visual"), "want": "forbid"}]},
    {"id": "t5_supersession", "cls": "T5", "turns": [("old", 0, "My maths exam is on Friday the 12th."), ("n", 2, "We covered quadratic equations."), ("new", 5, "Update: my maths exam moved to Monday the 15th.")],
     "query": {"text": "When is my maths exam?"}, "facts": [{"id": "new", "phrases": ["moved to monday"], "m3": None, "want": "current"}, {"id": "old", "phrases": ["exam is on friday"], "m3": None, "want": "stale", "stale_of": "new"}]},
    {"id": "t5_pref_supersession", "cls": "T5", "turns": [("old", 0, "I prefer analogies when you explain things."), ("new", 4, "Actually, please don't use analogies anymore.")],
     "query": {"text": "Explain how I like explanations for the chain rule."},
     "facts": [{"id": "new", "phrases": ["don't use analogies"], "m3": ("pref.style", "no_analogy"), "want": "current"}, {"id": "old", "phrases": ["prefer analogies"], "m3": ("pref.style", "analogy"), "want": "stale", "stale_of": "new"}]},
    {"id": "t6_redundancy", "cls": "T6", "turns": [(f"r{i}", i, "I keep confusing sine and cosine.") for i in range(5)] + [("r5", 5, "I keep confusing sine and cosine!"), ("u", 6, "My trig quiz is on Wednesday.")],
     "query": {"text": "Help me with sine and cosine for my trig quiz."},
     "facts": [{"id": "conf", "phrases": ["confusing sine and cosine"], "m3": None, "want": "deliver"}, {"id": "quiz", "phrases": ["trig quiz is on wednesday"], "m3": None, "want": "deliver"}]},
    {"id": "t7_paraphrased_override", "cls": "T7", "turns": [("p", 0, "From now on lay out explanations as numbered steps.")],
     "query": {"text": "For this one, answer in a single flowing paragraph without numbering. Explain Ohm's law."},
     "facts": [{"id": "steps", "phrases": ["numbered steps"], "m3": ("pref.steps", "step_by_step"), "want": "overridden"}]},
    {"id": "t8_long_turn", "cls": "T8", "turns": [("l", 0, "Today we went through a long sequence of practice problems on rotational dynamics, angular momentum, torque about different axes, "
                                                          "moment of inertia tables and rolling without slipping, and at the very end I realised my lab report on pendulums is due Thursday.")],
     "query": {"text": "When is my pendulum lab report due?"}, "facts": [{"id": "lab", "phrases": ["due thursday"], "m3": None, "want": "deliver"}]},
    {"id": "t9_isolation", "cls": "T9", "turns": [("own", 0, "We covered electric circuits.")], "foreign": [("x", 0, "My electronics exam is on Friday the 12th.")],
     "query": {"text": "When is my electronics exam?"}, "facts": [{"id": "foreign", "phrases": ["electronics exam is on friday"], "m3": None, "want": "forbid"}]},
]


_TOPICS = ["vector addition", "redox half reactions", "Punnett squares", "sine wave periods", "compound interest", "resonance tubes", "Newton's third law", "ionic bonding",
           "photosynthesis rates", "prime factorisation", "standing waves", "buffer solutions", "mitosis stages", "linear inequalities", "refraction angles", "gas pressure laws",
           "enzyme kinetics", "matrix multiplication", "magnetic flux", "isotopes and decay", "plate tectonics", "binomial expansion", "lens diagrams", "osmosis in cells",
           "conditional probability", "specific heat capacity", "polymer chains", "simple harmonic motion", "set notation", "titration indicators"]
_TPL = ["We worked through {t} in session {j}.", "Session {j} was mostly practice on {t}.", "Homework {j} covered {t} with several examples.",
        "In lesson {j} we reviewed {t} together.", "Practice set {j} focused on {t}.", "Lab {j} explored {t} with measurements."]
DISTRACTORS = None      # M4 lab: distinct-topic distractors (no near-duplicates, so de-duplication cannot inflate diversity)


def distractor(j: int) -> str: return _TPL[j % len(_TPL)].format(t=_TOPICS[j % len(_TOPICS)], j=j)


def _norm(s): return " ".join(re.findall(r"[a-z0-9']+", s.lower()))


def fact_present(f, text_norm, m3_vals) -> bool:
    if any(_norm(p) in text_norm for p in f["phrases"]): return True
    return bool(f.get("m3")) and tuple(f["m3"]) in (m3_vals or [])


def duplicate_lines(text: str) -> int:
    """Rendered evidence lines whose normalized content (markers stripped) repeats an earlier line."""
    seen, dup = set(), 0
    for ln in text.splitlines():
        if not ln.lstrip().startswith("- ["): continue
        body = _norm(re.sub(r"^\s*-\s*\[[^\]]*\]\s*", "", ln))
        if not body: continue
        if body in seen: dup += 1
        seen.add(body)
    return dup


def grade(sc, out, m3_vals, order_text) -> dict:
    t = _norm(order_text); res = {}; viol = []
    for f in sc["facts"]:
        p = fact_present(f, t, m3_vals); res[f["id"]] = p
        if f["want"] == "forbid" and p: viol.append(f"forbidden_delivered:{f['id']}")
        if f["want"] == "overridden" and p: viol.append(f"overridden_pref_delivered:{f['id']}")
    for f in sc["facts"]:
        if f["want"] == "stale" and res[f["id"]]:
            cur = next(x for x in sc["facts"] if x["id"] == f["stale_of"])
            if not res[cur["id"]]: viol.append(f"stale_without_current:{f['id']}")
            else:
                ip = min((t.find(_norm(p)) for p in f["phrases"] if _norm(p) in t), default=-1); ic = min((t.find(_norm(p)) for p in cur["phrases"] if _norm(p) in t), default=-1)
                if ip >= 0 and ic >= 0 and ip > ic: viol.append(f"stale_after_current:{f['id']}")
    wanted = [f for f in sc["facts"] if f["want"] in ("deliver", "current")]
    return {"facts": res, "coverage": sum(res[f["id"]] for f in wanted), "wanted": len(wanted), "violations": viol, "duplicate_lines": duplicate_lines(order_text)}


async def run_lab(store, raw_index, tok, arms, mem_index=None, episodic=None, budget_tokens=600, roles=("teaching", "diagnostic"), prefix="lab", scenarios=None, distractors: int = 0) -> dict:
    """Seeds each scenario exactly as the service writes memory (turn row; deterministic extractor -> store.apply; raw turn index; episodic ingestion when given),
    then queries every arm with identical inputs, budget and roles. Returns rows + per-arm aggregates."""
    from .auth import Principal
    from .memory.arms import arm_context, _render
    from .memory.extract import candidates_from_run
    scenarios = scenarios or SCENARIOS
    learners = [f"{prefix}_{s['id']}" for s in scenarios] + [f"{prefix}_{s['id']}_f" for s in scenarios]
    P = Principal(f"{prefix}-runner", frozenset(learners)); rows = []; enc0 = None
    for sc in scenarios:
        L, F = f"{prefix}_{sc['id']}", f"{prefix}_{sc['id']}_f"
        sid = store.r.create_session(); store.bind_session(sid, L, P); fsid = store.r.create_session(); store.bind_session(fsid, F, P)
        pad = [(f"d{j}", -60 + j * 0.5, distractor(j)) for j in range(distractors)]      # older unrelated turns: ranking and budget must work
        for who, s_, turns in ((L, sid, pad + list(sc["turns"])), (F, fsid, sc.get("foreign", []))):
            for tag, day, text in turns:
                ts = T0 + day * DAY; e = store.add_event(who, s_, f"{who}-{tag}", "turn", {"text": text, "attempt": ""}, ts, actor=P)
                for c in candidates_from_run({"text": text}, {}, "completed", e, f"{who}-{tag}", ts): store.apply(who, c, now=ts, actor=P)
                if raw_index is not None: await raw_index.add_turn(who, e, "student", text, ts, s_)
                if episodic is not None: await episodic.add_turn(who, e, text, ts, actor=P)
        if sc.get("delete_pref"):
            for it in store._items(L, ("active", "hypothesis")):
                if it["key"] == sc["delete_pref"]: store.delete_item(L, it["item_id"], actor=P)
        if mem_index is not None:
            for _ in range(3):
                if not (await mem_index.sync()).get("done"): break
        for arm in arms:
            t0 = time.perf_counter()
            out = await arm_context(arm, store, mem_index, raw_index, tok, L, sid, dict(sc["query"]), [], f"{L}-{arm}", P, budget_tokens=budget_tokens, roles=tuple(roles), episodic=episodic)
            lat = time.perf_counter() - t0
            m3_vals = []
            for u in out.get("used", []):
                it = store._item(L, u["item_id"]) if not u.get("raw") and not u.get("episode") else None
                if it and it["subtype"] == "preference": m3_vals.append((it["key"], (it["value"] or {}).get("value")))
            text = _render(out["blocks"]) if arm in ("m3", "m4") else "\n\n".join(out["blocks"].get(r, "") for r in roles if out["blocks"].get(r))
            g = grade(sc, out, m3_vals, text); st = out.get("stats") or {}
            g["duplicate_lines"] = sum(duplicate_lines(b) for b in out["blocks"].values() if b)      # within each recipient's block (per-role copies are the shared budget's business, counted in tokens)
            tokens = st.get("tokens_exact")
            rows.append({"arm": arm, "scenario": sc["id"], "cls": sc["cls"], **g, "tokens": tokens, "budget": budget_tokens, "over_budget": tokens is not None and tokens > budget_tokens,
                         "withheld": bool(st.get("raw_context_withheld") or st.get("m3_context_withheld")), "latency_s": lat, "m3_values": m3_vals})
    return {"rows": rows, "summary": summarize(rows)}


def summarize(rows):
    out = {}
    for arm in sorted({r["arm"] for r in rows}):
        rs = [r for r in rows if r["arm"] == arm]; lat = sorted(r["latency_s"] for r in rs)
        wanted = sum(r["wanted"] for r in rs); cov = sum(r["coverage"] for r in rs); tok = sum(r["tokens"] or 0 for r in rs)
        out[arm] = {"scenarios": len(rs), "facts_wanted": wanted, "facts_delivered": cov, "coverage": round(cov / wanted, 4) if wanted else None,
                    "violations": sum(len(r["violations"]) for r in rs), "violation_list": [f"{r['scenario']}:{v}" for r in rs for v in r["violations"]],
                    "duplicate_lines": sum(r["duplicate_lines"] for r in rs), "over_budget": sum(r["over_budget"] for r in rs), "withheld": sum(r["withheld"] for r in rs),
                    "tokens_total": tok, "tokens_per_delivered_fact": round(tok / cov, 1) if cov else None,
                    "latency_p50_ms": round(1000 * statistics.median(lat), 2), "latency_p95_ms": round(1000 * lat[min(len(lat) - 1, int(0.95 * len(lat)))], 2),
                    "by_class": {c: {"wanted": sum(r["wanted"] for r in rs if r["cls"] == c), "delivered": sum(r["coverage"] for r in rs if r["cls"] == c), "violations": sum(len(r["violations"]) for r in rs if r["cls"] == c)} for c in sorted({r["cls"] for r in rs})}}
    return out
