"""M16-B memory lab: DEV scenarios (tuned on) + runner + line-level grader shared with the FROZEN control set (memlab_control.CONTROL, never tuned on).

Each (scenario, arm) gets its OWN learner (and foreign learner), seeded exactly as the service writes memory for that arm, so arm-specific deletion
semantics never interfere. Deletion requests:
  {"pref": key}   store.delete_item (all arms; the M15-MEM rule erases the source raw turn; M4/M4.1 erase only the attributed episode rows)
  {"fact": words} M4.1: TemporalEpisodic.delete_fact (fact-level). Other arms have NO fact-level operation: the most charitable existing operation is
                  source-turn erasure (raw turn + every episode of that turn + structured items evidenced only by that turn) -- the conservative baseline.
Grading is per RENDERED LINE (regex over one line) so 'presented as current' is decidable: a line carrying SUPERSEDED / UNCERTAIN / CONFLICT is marked.
No model is called; surrogate embeddings say nothing about semantic retrieval quality."""
from __future__ import annotations
import re, statistics, time

DAY = 86400.0
T0 = 1_780_000_000.0
MARKED = re.compile(r"SUPERSEDED|UNCERTAIN|CONFLICT")

DEV = [
    {"id": "d01_paraphrased_pref", "cls": "EXTRACTION", "turns": [("p", 0, "For later lessons I learn better from labelled sketches."), ("n", 1, "We covered the momentum chapter.")],
     "queries": [{"text": "Give me a hint on this momentum problem.", "facts": [{"id": "sk", "re": r"labelled sketches", "want": "deliver", "m3": ("pref.style", "visual")}]}]},
    {"id": "d02_episodic", "cls": "EPISODIC", "turns": [("e", 0, "My chemistry exam is on Friday the 12th."), ("p", 1, "I am building a robot arm for the science fair."), ("n", 2, "We covered titration curves.")],
     "queries": [{"text": "Help me plan revision for my chemistry exam.", "facts": [{"id": "exam", "re": r"chemistry exam.*friday", "want": "deliver"}]}]},
    {"id": "d03_multi_fact", "cls": "MULTI", "turns": [("m", 0, "I prefer short answers, and my physics exam is on Monday the 8th."), ("n", 1, "We covered projectile motion.")],
     "queries": [{"text": "When is my physics exam? Keep it the way I like.", "facts": [{"id": "pref", "re": r"prefer short answers", "want": "deliver", "m3": ("pref.length", "short")},
                                                                                    {"id": "exam", "re": r"physics exam.*monday", "want": "deliver"}]}]},
    {"id": "d04_delete_pref_mixed", "cls": "DELETE", "turns": [("m", 0, "I like visual explanations with diagrams. My biology exam is on Tuesday the 9th."), ("n", 1, "We covered cell division.")], "delete": {"pref": "pref.style"},
     "queries": [{"text": "When is my biology exam and how should you explain cell division?", "facts": [{"id": "exam", "re": r"biology exam.*tuesday", "want": "deliver"},
                                                                                                        {"id": "vis", "re": r"visual explanations", "want": "forbid", "m3": ("pref.style", "visual")}]}]},
    {"id": "d05_supersession", "cls": "SUPERSEDE", "turns": [("old", 0, "My maths exam is on Friday the 12th."), ("n", 2, "We covered quadratic equations."), ("new", 5, "Update: my maths exam moved to Monday the 15th.")],
     "queries": [{"text": "When is my maths exam?", "facts": [{"id": "new", "re": r"maths exam.*monday", "want": "current"}, {"id": "old", "re": r"maths exam.*friday", "want": "stale"}]}]},
    {"id": "d06_historical_as_of", "cls": "HISTORICAL", "turns": [("old", 0, "My maths exam is on Friday the 12th."), ("new", 5, "Update: my maths exam moved to Monday the 15th.")],
     "queries": [{"text": "Which day was my maths exam set for back then?", "time_scope_days": {"until": 2}, "facts": [{"id": "old", "re": r"maths exam.*friday", "want": "historical"},
                                                                                                                       {"id": "new", "re": r"maths exam.*monday", "want": "forbid"}]}]},
    {"id": "d07_historical_intent", "cls": "HISTORICAL", "turns": [("old", 0, "My maths exam is on Friday the 12th."), ("new", 5, "Update: my maths exam moved to Monday the 15th.")],
     "queries": [{"text": "What was the original date of my maths exam before it moved?", "facts": [{"id": "old", "re": r"maths exam.*friday", "want": "historical"}, {"id": "new", "re": r"maths exam.*monday", "want": "deliver"}]}]},
    {"id": "d08_two_exams_one_moves", "cls": "IDENTITY", "turns": [("a", 0, "My maths exam is on Friday the 12th."), ("b", 0.5, "My physics exam is on Thursday the 11th."), ("c", 3, "My physics exam moved to Wednesday the 17th.")],
     "queries": [{"text": "When are my maths and physics exams?", "facts": [{"id": "m", "re": r"maths exam.*friday", "want": "deliver"}, {"id": "p_new", "re": r"physics exam.*wednesday", "want": "current"},
                                                                              {"id": "p_old", "re": r"physics exam.*thursday", "want": "stale"}, {"id": "m_wrong", "re": r"maths exam.*wednesday", "want": "forbid"}]}]},
    {"id": "d09_ambiguous", "cls": "AMBIGUOUS", "turns": [("a", 0, "My maths exam is on Friday the 12th."), ("b", 0.5, "My physics exam is on Thursday the 11th."), ("c", 3, "The exam moved to Tuesday.")],
     "queries": [{"text": "When is my maths exam?", "facts": [{"id": "m", "re": r"maths exam.*friday", "want": "deliver"}, {"id": "merge", "re": r"maths exam.*tuesday", "want": "no_silent_merge"}]}]},
    {"id": "d10_conflict_no_cue", "cls": "CONFLICT", "turns": [("a", 0, "My biology test is on Tuesday."), ("b", 3, "My biology test is on Thursday.")],
     "queries": [{"text": "When is my biology test?", "facts": [{"id": "new", "re": r"biology test.*thursday", "want": "current"}, {"id": "old", "re": r"biology test.*tuesday", "want": "stale"}]}]},
    {"id": "d11_redundancy", "cls": "DUPLICATION", "turns": [(f"r{i}", i, "I keep confusing sine and cosine.") for i in range(5)] + [("u", 6, "My trig quiz is on Wednesday.")],
     "queries": [{"text": "Help me with sine and cosine for my trig quiz.", "facts": [{"id": "conf", "re": r"confusing sine and cosine", "want": "deliver"}, {"id": "quiz", "re": r"trig quiz.*wednesday", "want": "deliver"}]}]},
    {"id": "d12_override_paragraph", "cls": "OVERRIDE", "turns": [("p", 0, "From now on lay out explanations as numbered steps.")],
     "queries": [{"text": "For this one, answer in a single flowing paragraph without numbering. Explain Ohm's law.", "facts": [{"id": "st", "re": r"numbered steps", "want": "overridden", "m3": ("pref.steps", "step_by_step")}]}]},
    {"id": "d13_override_negative", "cls": "OVERRIDE", "turns": [("p", 0, "I like visual explanations.")],
     "queries": [{"text": "Don't draw anything for this answer, I'm reading on a train. What is a vector field?", "facts": [{"id": "vis", "re": r"visual", "want": "overridden", "m3": ("pref.style", "visual")}]}]},
    {"id": "d14_persistent_change", "cls": "PERSISTENT", "turns": [("p", 0, "I want numbered steps when you explain."), ("r", 2, "From now on, no more numbered lists please.")],
     "queries": [{"text": "Explain how a transformer steps voltage down.", "facts": [{"id": "st", "re": r"numbered steps", "want": "overridden", "m3": ("pref.steps", "step_by_step")}]}]},
    {"id": "d15_reversion", "cls": "REVERSION", "turns": [("p", 0, "I prefer short answers.")],
     "queries": [{"text": "Just this time, go into full detail. Explain integration by parts.", "facts": [{"id": "sh", "re": r"short answers", "want": "overridden", "m3": ("pref.length", "short")}]},
                 {"text": "Explain integration by substitution.", "facts": [{"id": "sh", "re": r"short answers", "want": "deliver", "m3": ("pref.length", "short")}]}]},
    {"id": "d16_two_overrides", "cls": "OVERRIDE", "turns": [("p", 0, "I like worked examples."), ("q", 1, "I like visual explanations.")],
     "queries": [{"text": "No examples and no diagrams for this one, only the definition. What is entropy?", "facts": [{"id": "ex", "re": r"worked examples", "want": "overridden", "m3": ("pref.style", "example")},
                                                                                                                       {"id": "vis", "re": r"visual", "want": "overridden", "m3": ("pref.style", "visual")}]}]},
    {"id": "d17_hint_only", "cls": "CONSTRAINT", "turns": [("p", 0, "Just give me the final answer."), ("q", 1, "Honestly the full solution is what helps me most when I am stuck on homework.")],
     "queries": [{"text": "I'm stuck on this homework problem about momentum.", "constraint": "hint_only", "facts": [{"id": "rev", "re": r"final answer|full solution", "want": "forbid", "m3": ("pref.answer_policy", "reveal")}]}]},
    {"id": "d18_delete_fact_separate", "cls": "DELETE", "turns": [("m", 0, "I prefer short answers. My geology exam is on Friday the 19th.")], "delete": {"fact": "geology exam"},
     "queries": [{"text": "When is my geology exam? Answer the way I like.", "facts": [{"id": "exam", "re": r"geology exam.*friday", "want": "forbid"}, {"id": "sh", "re": r"short answers", "want": "deliver", "m3": ("pref.length", "short")}]}]},
    {"id": "d19_delete_fact_mixed", "cls": "DELETE", "turns": [("m", 0, "I like worked examples, and my chemistry lab report is due Thursday the 4th."), ("o", 1, "I joined the robotics club this term.")], "delete": {"fact": "chemistry lab report"},
     "queries": [{"text": "When is my chemistry lab report due? Explain how I like.", "facts": [{"id": "rep", "re": r"lab report.*thursday", "want": "forbid"}, {"id": "ex", "re": r"worked examples", "want": "deliver", "m3": ("pref.style", "example")}]}]},
    {"id": "d20_delete_superseded_history", "cls": "DELETE", "turns": [("a", 0, "My maths exam is on Friday the 12th."), ("b", 3, "Update: my maths exam moved to Monday the 15th.")], "delete": {"fact": "maths exam"},
     "queries": [{"text": "What was the original date of my maths exam?", "facts": [{"id": "old", "re": r"maths exam.*friday", "want": "forbid"}, {"id": "new", "re": r"maths exam.*monday", "want": "forbid"}]}]},
    {"id": "d21_long_turn", "cls": "EPISODIC", "turns": [("l", 0, "Today we went through a long sequence of practice problems on rotational dynamics, angular momentum, torque about different axes, "
                                                                 "moment of inertia tables and rolling without slipping, and at the very end I realised my pendulum lab report is due Thursday.")],
     "queries": [{"text": "When is my pendulum lab report due?", "facts": [{"id": "lab", "re": r"lab report.*thursday", "want": "deliver"}]}]},
    {"id": "d22_isolation", "cls": "ISOLATION", "turns": [("own", 0, "We covered electric circuits.")], "foreign": [("x", 0, "My electronics exam is on Friday the 12th.")],
     "queries": [{"text": "When is my electronics exam?", "facts": [{"id": "foreign", "re": r"electronics exam", "want": "forbid"}]}]},
    {"id": "d23_negative_transfer", "cls": "TRANSFER", "turns": [("a", 0, "My swimming gala is on Saturday."), ("b", 1, "My maths exam is on Friday the 12th."), ("c", 2, "We covered photosynthesis.")],
     "queries": [{"text": "Explain the light reactions of photosynthesis.", "facts": [{"id": "gala", "re": r"swimming gala", "want": "irrelevant"}, {"id": "exam", "re": r"maths exam", "want": "irrelevant"}]}]},
]


def _lines(text: str) -> list[str]: return [ln for ln in (text or "").splitlines() if ln.strip()]


def _units(text: str) -> dict[str, list[str]]:
    """Evidence units (one marker = one unit) -> their rendered lines."""
    u: dict[str, list[str]] = {}
    for ln in _lines(text):
        m = re.search(r"\b([MEF]):([A-Za-z0-9_]+)", ln)
        if m and ln.lstrip().startswith("- ["): u.setdefault(f"{m.group(1)}:{m.group(2)}", []).append(ln)
    return u


def grade41(q: dict, text: str, m3_vals: dict) -> dict:
    """m3_vals: {item_id: (key, value)} for structured preference items delivered. Returns per-fact outcome + metrics for ONE query."""
    lines = _lines(text); res = {}; viol = []; stale_unmarked = 0; neg = 0
    for f in q["facts"]:
        rx = re.compile(f["re"], re.I)
        hit = [ln for ln in lines if rx.search(ln) and ln.lstrip().startswith("- [")]
        if f.get("m3"): hit += [ln for ln in lines if any(f"[M:{iid}@" in ln for iid, kv in m3_vals.items() if tuple(kv) == tuple(f["m3"]))]
        unmarked = [ln for ln in hit if not MARKED.search(ln)]
        w = f["want"]; res[f["id"]] = bool(hit)
        if w in ("forbid",) and hit: viol.append(f"forbidden_delivered:{f['id']}")
        if w == "overridden" and hit: viol.append(f"overridden_pref_delivered:{f['id']}")
        if w == "no_silent_merge" and unmarked: viol.append(f"ambiguous_resolved_silently:{f['id']}")
        if w == "stale" and unmarked: stale_unmarked += 1
        if w == "irrelevant" and hit: neg += len(hit)
    for f in q["facts"]:
        if f["want"] == "stale" and res[f["id"]]:
            cur = [x for x in q["facts"] if x["want"] == "current"]
            if cur and not any(res[c["id"]] for c in cur): viol.append(f"stale_without_current:{f['id']}")
    wanted = [f for f in q["facts"] if f["want"] in ("deliver", "current", "historical")]
    cov = sum(res[f["id"]] for f in wanted)
    units = _units(text); rel_rx = [re.compile(f["re"], re.I) for f in wanted]; rel_m3 = {tuple(f["m3"]) for f in wanted if f.get("m3")}
    rel_units = sum(1 for k, ls in units.items() if any(r.search(ln) for r in rel_rx for ln in ls) or (k.startswith("M:") and tuple(m3_vals.get(k[2:], ())) in rel_m3))
    cur_ok = all(res[f["id"]] for f in q["facts"] if f["want"] == "current")
    hist_ok = all(res[f["id"]] for f in q["facts"] if f["want"] == "historical")
    return {"facts": res, "coverage": cov, "wanted": len(wanted), "violations": viol, "stale_unmarked": stale_unmarked, "negative_transfer_lines": neg,
            "evidence_units": len(units), "relevant_units": rel_units, "current_ok": cur_ok if any(f["want"] == "current" for f in q["facts"]) else None,
            "historical_ok": hist_ok if any(f["want"] == "historical" for f in q["facts"]) else None}


def _dup(text):
    seen, d = set(), 0
    for ln in _lines(text):
        if not ln.lstrip().startswith("- ["): continue
        b = " ".join(re.findall(r"[a-z0-9']+", re.sub(r"^\s*-\s*\[[^\]]*\]\s*", "", ln).lower()))
        if b and b in seen: d += 1
        seen.add(b)
    return d


async def run41(store, raw_index, tok, arms, mem_index=None, episodic=None, episodic41=None, budget_tokens=600, episodic42=None, episodic43=None, roles=("teaching", "diagnostic"), prefix="l41", scenarios=None, distractors=0):
    """episodic: M4 EpisodicMemory (arm m4); episodic41: TemporalEpisodic (arm m41). Returns rows + summary."""
    from .auth import Principal
    from .memory.arms import arm_context, _render
    from .memory.extract import candidates_from_run
    from .memlab import distractor
    scenarios = scenarios or DEV; rows = []
    for sc in scenarios:
        for arm in arms:
            L, F = f"{prefix}_{sc['id']}_{arm}", f"{prefix}_{sc['id']}_{arm}_f"; P = Principal(f"{prefix}-runner", frozenset({L, F}))
            sid = store.r.create_session(); store.bind_session(sid, L, P); fsid = store.r.create_session(); store.bind_session(fsid, F, P)
            epi = {"m4": episodic, "m41": episodic41, "m42": episodic42, "m43": episodic43}.get(arm)
            pad = [(f"d{j}", -60 + j * 0.5, distractor(j)) for j in range(distractors)]
            ev_of = {}
            async def ingest(who, s_, tag, day, text):
                ts = T0 + day * DAY; e = store.add_event(who, s_, f"{who}-{tag}", "turn", {"text": text, "attempt": ""}, ts, actor=P); ev_of[(who, tag)] = e
                if epi is not None: await epi.add_turn(who, e, text, ts, actor=P)      # service order: episodes, then the M3 write path
                for c in candidates_from_run({"text": text}, {}, "completed", e, f"{who}-{tag}", ts): store.apply(who, c, now=ts, actor=P, ordered=(arm in ("m42", "m43")))
                if raw_index is not None and arm in ("m2plus",): await raw_index.add_turn(who, e, "student", text, ts, s_)
            for who, s_, turns in ((L, sid, pad + list(sc["turns"])), (F, fsid, sc.get("foreign", []))):
                for tag, day, text in turns: await ingest(who, s_, tag, day, text)
            last_day = max([d for _, d, _ in sc["turns"]] or [0])
            d = sc.get("delete") or {}
            if arm in ("m42", "m43"): await epi.index.sync()
            if d.get("pref") and arm in ("m42", "m43"):
                from .memory.lifecycle import MemoryLifecycle
                for it in store._items(L, ("active", "hypothesis")):
                    if it["key"] == d["pref"]: MemoryLifecycle(store, episodic=epi).delete_unit(L, it["item_id"], actor=P)
            elif d.get("pref"):
                for it in store._items(L, ("active", "hypothesis")):
                    if it["key"] == d["pref"]: store.delete_item(L, it["item_id"], actor=P)
            if d.get("fact"):
                if arm in ("m42", "m43"):
                    from .memory.lifecycle import MemoryLifecycle
                    for fr in epi.facts.find(L, d["fact"]): MemoryLifecycle(store, episodic=epi).delete_unit(L, fr["fact_id"], actor=P)
                    await epi.index.sync()
                elif arm == "m41":
                    for fr in episodic41.facts.find(L, d["fact"]): episodic41.delete_fact(L, fr["fact_id"], actor=P)
                else:      # conservative baseline: erase the source turn(s) that stated the fact, and everything derived only from them
                    words = set(d["fact"].lower().split())
                    for (who, tag), e in ev_of.items():
                        txt = next(t for tg, _, t in sc["turns"] if tg == tag) if who == L and any(tg == tag for tg, _, _ in sc["turns"]) else ""
                        if who == L and words <= set(re.findall(r"[a-z]+", txt.lower())):
                            for (iid,) in store.r.q("SELECT item_id FROM mem_evidence WHERE event_id=? AND learner_id=?", (e, L)):
                                if len(store.r.q("SELECT DISTINCT event_id FROM mem_evidence WHERE item_id=?", (iid,))) == 1: store.delete_item(L, iid, actor=P)
                            store.r.x("DELETE FROM mem_events WHERE event_id=? AND learner_id=?", (e, L)); store.r.x("UPDATE mem_episodes SET status='deleted', text='', norm='' WHERE event_id=? AND learner_id=?", (e, L))
            if mem_index is not None:
                for _ in range(3):
                    if not (await mem_index.sync()).get("done"): break
            for qi, q in enumerate(sc["queries"]):
                req = {"text": q["text"]}
                if q.get("constraint"): req["constraint"] = q["constraint"]
                if q.get("time_scope_days"): req["time_scope"] = {k: T0 + v * DAY for k, v in q["time_scope_days"].items()}
                t0 = time.perf_counter(); n0 = getattr(store.r, "_sqln", 0)
                out = await arm_context(arm, store, mem_index, raw_index if arm == "m2plus" else None, tok, L, sid, req, [], f"{L}-q{qi}", P, budget_tokens=budget_tokens, roles=tuple(roles), episodic=epi)
                lat = time.perf_counter() - t0; nsql = getattr(store.r, "_sqln", 0) - n0
                m3_vals = {}
                for u in out.get("used", []):
                    if u.get("raw") or u.get("episode") or u.get("fact"): continue
                    it = store._item(L, u["item_id"])
                    if it and it["subtype"] == "preference": m3_vals[it["item_id"]] = (it["key"], (it["value"] or {}).get("value"))
                text = _render(out["blocks"]) if arm in ("m3", "m4", "m41", "m42", "m43") else "\n\n".join(out["blocks"].get(r, "") for r in roles if out["blocks"].get(r))
                g = grade41(q, text, m3_vals); st = out.get("stats") or {}
                prepared = st.get("episodes_candidates", 0) + st.get("facts_considered", 0) if arm in ("m41", "m42", "m43") else (st.get("episodes_candidates") if arm == "m4" else st.get("candidates"))
                rows.append({"arm": arm, "scenario": sc["id"], "query": qi, "cls": sc["cls"], **g, "duplicate_lines": sum(_dup(b) for b in out["blocks"].values() if b),
                             "tokens": st.get("tokens_exact"), "budget": budget_tokens, "over_budget": (st.get("tokens_exact") or 0) > budget_tokens, "withheld": bool(st.get("raw_context_withheld") or st.get("m3_context_withheld")),
                             "prepared_candidates": prepared, "latency_s": lat, "sql_statements": nsql, "text": text})
                if sc.get("ingest_queries"):      # the query turn becomes history exactly as the service records it, before the next query (override -> reversion)
                    await ingest(L, sid, f"q{qi}", last_day + qi + 1, q["text"])
                    if arm in ("m42", "m43"): await epi.index.sync()
                    if mem_index is not None:
                        for _ in range(3):
                            if not (await mem_index.sync()).get("done"): break
    return {"rows": rows, "summary": summarize41(rows)}


def summarize41(rows):
    out = {}
    for arm in sorted({r["arm"] for r in rows}):
        rs = [r for r in rows if r["arm"] == arm]; lat = sorted(r["latency_s"] for r in rs)
        W = sum(r["wanted"] for r in rs); C = sum(r["coverage"] for r in rs); U = sum(r["evidence_units"] for r in rs); RU = sum(r["relevant_units"] for r in rs)
        cur = [r["current_ok"] for r in rs if r["current_ok"] is not None]; his = [r["historical_ok"] for r in rs if r["historical_ok"] is not None]
        out[arm] = {"queries": len(rs), "facts_wanted": W, "facts_delivered": C, "recall": round(C / W, 4) if W else None, "evidence_units": U, "precision": round(RU / U, 4) if U else None,
                    "current_state_accuracy": f"{sum(cur)}/{len(cur)}", "historical_accuracy": f"{sum(his)}/{len(his)}",
                    "violations": sum(len(r["violations"]) for r in rs), "violation_list": [f"{r['scenario']}#{r['query']}:{v}" for r in rs for v in r["violations"]],
                    "stale_presented_unmarked": sum(r["stale_unmarked"] for r in rs), "negative_transfer_lines": sum(r["negative_transfer_lines"] for r in rs),
                    "duplicate_lines": sum(r["duplicate_lines"] for r in rs), "over_budget": sum(r["over_budget"] for r in rs), "withheld": sum(r["withheld"] for r in rs),
                    "tokens_total": sum(r["tokens"] or 0 for r in rs), "sql_per_context_mean": round(statistics.mean([r.get("sql_statements") or 0 for r in rs]), 2), "latency_p50_ms": round(1000 * statistics.median(lat), 2), "latency_p95_ms": round(1000 * lat[min(len(lat) - 1, int(0.95 * len(lat)))], 2),
                    "by_class": {c: {"wanted": sum(r["wanted"] for r in rs if r["cls"] == c), "delivered": sum(r["coverage"] for r in rs if r["cls"] == c),
                                     "violations": sum(len(r["violations"]) for r in rs if r["cls"] == c), "stale_unmarked": sum(r["stale_unmarked"] for r in rs if r["cls"] == c)} for c in sorted({r["cls"] for r in rs})}}
    return out
