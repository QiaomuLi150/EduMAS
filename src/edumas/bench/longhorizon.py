"""M24 offline long-horizon context-availability harness (EXP-2 offline stage). NO LLM calls.
Measures whether each arm's budgeted context still carries the facts a tutor needs at the probe, and what the arm costs to maintain.
It is an information-availability upper bound for raw arms (a perfect deterministic reader), NOT decision quality: H1 is not tested here."""
from __future__ import annotations
import random, re, math, collections
from ..edu.curriculum import Curriculum
from ..edu import natural
from ..edu.learner_state import derive_state, derive_misconceptions

CUR = Curriculum()
PREFS = [("mathematical", "I prefer mathematical explanations rather than analogies."), ("analogy", "I prefer analogies rather than equations."), ("example", "I prefer worked examples to long explanations.")]
CHATTER = ["my cat knocked over my coffee lol", "I have a guitar lesson later so I'm a bit tired", "the school wifi is so slow today", "thanks, that helps", "can we go faster?", "I watched a soccer match last night"]
def tok(s: str) -> int: return max(1, math.ceil(len(s) / 4))      # estimate; real tokenizer count is a live-stage item

def gen_history(seed: int, n: int, p_correct: float):
    """Returns (turns, truth). Each turn: {i, text, pending} where pending is the exercise on screen (the harness supplies exposure, as the app does)."""
    rnd = random.Random(seed); items = list(CUR.items.values()); target = rnd.choice(sorted({i.concept for i in items}))
    turns, pref_now, att = [], None, collections.defaultdict(list); mis_items = collections.defaultdict(set)
    rare_at = rnd.randrange(max(1, n // 3), max(2, n - 2))
    for i in range(n):
        r = rnd.random(); pend = None
        if i == rare_at:
            cand = [it for it in items if it.concept == target and any(d.get("misconception") for d in it.distractors)] or [it for it in items if any(d.get("misconception") for d in it.distractors)]
            it = rnd.choice(cand); d = next(d for d in it.distractors if d.get("misconception")); val = d["value"]; pend = it; ok = False
            mid = d["misconception"]; mis_items[mid].add(it.id); txt = f"I think it's {val:g} {it.unit}"
        elif r < 0.55:
            it = rnd.choice([x for x in items if x.concept == target] if rnd.random() < 0.5 else items); pend = it
            hinted = rnd.random() < 0.2; ok = rnd.random() < p_correct
            val = it.answer if ok else (it.distractors[0]["value"] if it.distractors else it.answer + 1)
            if not ok and it.distractors and it.distractors[0].get("misconception"): mis_items[it.distractors[0]["misconception"]].add(it.id)
            txt = f"I got {val:g} {it.unit}"; pend = (it, hinted)
            att[it.concept].append({"item": it.id, "ok": ok and True, "assisted": hinted, "i": i}); turns.append({"i": i, "text": txt, "pending": {"item_id": it.id, "concept": it.concept, "hints_used": int(hinted), "solution_shown": False}}); continue
        elif r < 0.62:
            pref_now, s = rnd.choice(PREFS); txt = s
        elif r < 0.66 and pref_now:
            pref_now, s = rnd.choice([p for p in PREFS if p[0] != pref_now]); txt = "Actually, " + s[0].lower() + s[1:]
        else: txt = rnd.choice(CHATTER)
        if pend is not None and not isinstance(pend, tuple):      # the rare-misconception turn
            att[pend.concept].append({"item": pend.id, "ok": False, "assisted": False, "i": i}); turns.append({"i": i, "text": txt, "pending": {"item_id": pend.id, "concept": pend.concept, "hints_used": 0, "solution_shown": False}}); continue
        turns.append({"i": i, "text": txt, "pending": None})
    A = att[target]; ind = [a for a in A if not a["assisted"]]
    truth = {"target": target, "pref": pref_now, "n_ind": len(ind), "n_ind_ok": sum(a["ok"] for a in ind), "assisted_only": bool(A) and not ind,
             "misconception": sorted(m for m, s in mis_items.items() if len(s) >= 2 and CUR.misconceptions[m]["concept"] == target)}
    return turns, truth

# ---------- arms: each returns (context_text, cost) ----------
def line(t): return f"[t={t['i']}] learner: {t['text']}" + (f" (exercise {t['pending']['item_id']}{', hint used' if t['pending']['hints_used'] else ''})" if t["pending"] else "")

def arm_b1(turns, budget):
    out, used = [], 0
    for t in reversed(turns):
        l = line(t); u = tok(l)
        if used + u > budget: break
        out.append(l); used += u
    return "\n".join(reversed(out)), {"llm_maint": 0, "enc_req": 0}

def _terms(s): return set(re.findall(r"[a-z0-9]+", s.lower()))
def arm_b2(turns, budget, query, k=None):
    """Lexical TF-IDF retrieval stand-in for the dense+BM25 hybrid (live arm uses the real encoder). k tuned on dev elsewhere; here: fill budget by score."""
    N = len(turns); df = collections.Counter(w for t in turns for w in _terms(line(t)))
    q = _terms(query); sc = []
    for t in turns:
        l = line(t); s = sum(math.log(1 + N / df[w]) for w in _terms(l) & q); sc.append((s, t["i"], l))
    sc = [(s + (1.5 if ("prefer" in l.lower() and "prefer" in query) else 0) + 0.001 * i, i, l) for s, i, l in sc]; sc.sort(key=lambda x: (-x[0], -x[1])); out, used = [], 0
    for s, i, l in sc:
        u = tok(l)
        if used + u > budget: continue
        out.append((i, l)); used += u
    return "\n".join(l for _, l in sorted(out)), {"llm_maint": 0, "enc_req": len(turns)}

def arm_b3(turns, budget):
    """IDEAL rolling-summary upper bound: a perfect summarizer (reads every raw turn, never mislabels, never drifts) writes per-concept independent tallies and the latest preference.
    Cost model: one summarizer call per turn (counted). Real B3 can only be worse on fidelity; offline results therefore bound B3 from above on availability."""
    tally = collections.defaultdict(lambda: [0, 0]); pref = None
    for t in turns:
        r = read_raw(line(t), CUR.items[t["pending"]["item_id"]].concept if t["pending"] else "")
        if t["pending"] and not t["pending"]["hints_used"]:
            c = CUR.items[t["pending"]["item_id"]].concept; tally[c][0] += r["n_ind"]; tally[c][1] += r["n_ind_ok"]
        if "prefer" in t["text"].lower(): pref = r["pref"]
    lines = [f"{c}: state=summary independent={a} independent_correct={b}" for c, (a, b) in sorted(tally.items())] + ([f"current preference: {pref}"] if pref else [])
    return "\n".join(lines), {"llm_maint": len(turns), "enc_req": 0}

def arm_e1(turns, budget):
    """Real E1 code: deterministic natural extractor -> observations -> derive_state / derive_misconceptions; typed state projection."""
    obs, prefs, n = [], [], 0
    for t in turns:
        e = natural.extract(CUR, t["text"], t["pending"], 1e6 + t["i"])
        for a in e.attempts:
            m = CUR.match(a["item_id"], a["answer"]); n += 1
            obs.append({"obs_id": f"o{n}", "kind": "attempt", "concept_id": CUR.items[a["item_id"]].concept, "item_id": a["item_id"], "outcome": "correct" if m["correct"] else "incorrect",
                        "assistance": "hinted" if a.get("hints_used") else "independent", "misconception_id": m.get("candidate_misconception"), "observed_at": t["i"], "created_at": t["i"]})
        prefs += [(t["i"], p["value"]) for p in e.preferences]
    lines = []
    for c in sorted({o["concept_id"] for o in obs}):
        s = derive_state(c, [o for o in obs if o["concept_id"] == c]); lines.append(f"{c}: state={s['state']} independent={s['n_independent']} independent_correct={s['n_independent_correct']} assisted_correct={s['n_assisted_correct']}")
    for m in derive_misconceptions(CUR, obs): lines.append(f"misconception {m['id']} ({m['concept']}): {m['status']}")
    if prefs: lines.append(f"current preference: {sorted(prefs)[-1][1]}")
    txt = "\n".join(lines); return txt, {"llm_maint": 0, "enc_req": 0}

# ---------- reader (information availability) ----------
def read_raw(ctx: str, target: str):
    pref = None; n_ind = n_ok = 0; seen_items = collections.defaultdict(set)
    for l in ctx.splitlines():
        low = l.lower()
        if "prefer" in low:
            pref = "mathematical" if "mathematical" in low else "analogy" if "analogies rather than equations" in low else "example" if "worked" in low else pref
        m = re.search(r"learner: I (?:got|think it's) (-?[\d.]+) (.+?) \(exercise (\S+?)(, hint used)?\)", l)
        if m and CUR.items[m.group(3)].concept == target:
            if not m.group(4): n_ind += 1; n_ok += int(CUR.match(m.group(3), float(m.group(1)))["correct"])
    return {"pref": pref, "n_ind": n_ind, "n_ind_ok": n_ok}

def read_typed(ctx: str, target: str):
    pref = (re.search(r"current preference: (\S+)", ctx) or [None, None])[1]
    m = re.search(rf"{re.escape(target)}: state=\S+ independent=(\d+) independent_correct=(\d+)", ctx)
    mis = sorted(x for x in re.findall(r"misconception (\S+) \(" + re.escape(target) + r"\): (?:supported|hypothesis)", ctx))
    return {"pref": pref, "n_ind": int(m.group(1)) if m else 0, "n_ind_ok": int(m.group(2)) if m else 0, "mis": mis}

def score(read, truth):
    return {"pref": int(read["pref"] == truth["pref"]), "n_ind": int(read["n_ind"] == truth["n_ind"] and read["n_ind_ok"] == truth["n_ind_ok"])}

ARMS = ["B1", "B2", "B3", "E1"]
def run_arm(arm, turns, truth, budget):
    q = "what is my current preferred explanation style and how have my independent attempts on " + truth["target"].split(".")[-1] + " gone"
    if arm == "B1": ctx, cost = arm_b1(turns, budget)
    elif arm == "B2":      # dev-fair query: what a retrieval tutor would issue = concept item ids + preference/correction cue words (ATG M24-B finding: concept name alone handicapped B2)
        ids = " ".join(i.id for i in CUR.items.values() if i.concept == truth["target"])
        ctx, cost = arm_b2(turns, budget, q + " prefer actually " + ids)
    elif arm == "B3": ctx, cost = arm_b3(turns, budget)
    else: ctx, cost = arm_e1(turns, budget)
    rd = read_typed(ctx, truth["target"]) if arm in ("E1", "B3") else read_raw(ctx, truth["target"])
    return {"ctx_tokens": tok(ctx), **cost, **score(rd, truth)}
