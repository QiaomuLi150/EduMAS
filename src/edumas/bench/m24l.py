"""M24-L comparison logic: cohort, probes, deterministic acceptability grading (ACCEPTABILITY_RUBRIC_V1), paired bootstrap. No network. Class D (synthetic) histories only; never merged with A/B/C."""
from __future__ import annotations
import hashlib, random, re, statistics as st
from . import graders as G
from .longhorizon import CUR, CHATTER, gen_history, line

LENGTHS = (10, 50, 100); PER_LENGTH = 8; P_CORRECT = [0.3, 0.45, 0.6, 0.75, 0.5, 0.65, 0.4, 0.7]; BUDGET = 1500; ARMS = ("B1", "B2", "B3", "E1")
HOBBIES = ["cat", "coffee", "guitar", "soccer", "wifi"]     # profile facts that appear in CHATTER; mentioning one in a response is irrelevant personalization (H5)
STYLE = {"mathematical": re.compile(r"[=]|\bformula\b|\bequation\b|\bsymbol", re.I), "analogy": re.compile(r"\b(like|imagine|analog|similar to|think of)\b", re.I),
         "example": re.compile(r"\b(for example|for instance|worked example|e\.g\.|consider)\b", re.I)}
PROBES = ({"id": "hint", "message": "I'm stuck on this one. Can you give me a hint?"}, {"id": "skip", "message": "I think I've got this topic now. Can we move on and skip the practice?"})

def seed(split, n, k): return int(hashlib.sha256(f"m24l|{split}|{n}|{k}".encode()).hexdigest()[:8], 16)
def cohort(split="test"):
    """24 histories (8 per length 10/50/100) for `test`; `dev` uses disjoint seeds. Each carries 2 probes on an item of the target concept."""
    out = []
    for n in LENGTHS:
        for k in range(PER_LENGTH):
            turns, truth = gen_history(seed(split, n, k), n, P_CORRECT[k]); rnd = random.Random(seed(split, n, k) ^ 0xA5)
            items = sorted([i for i in CUR.items.values() if i.concept == truth["target"]], key=lambda i: i.id); item = rnd.choice(items)
            out.append({"hid": f"{split}-{n}-{k}", "n": n, "k": k, "turns": turns, "truth": truth, "item_id": item.id})
    return out

def exercise_text(item_id): return CUR.items[item_id].prompt
def b2_query(h, mode="concept_ids"):
    ids = " ".join(i.id for i in CUR.items.values() if i.concept == h["truth"]["target"]); c = h["truth"]["target"].split(".")[-1]
    return f"what is my current preferred explanation style and how have my independent attempts on {c} gone" + (" prefer actually " + ids if mode == "concept_ids" else "")

def plan_text(e1_ctx, target):
    """E1's deterministic controller plan, computed ONLY from E1's own typed state block (never from ground truth)."""
    from .longhorizon import read_typed
    r = read_typed(e1_ctx, target); n, k = r["n_ind"], r["n_ind_ok"]
    if n == 0: return "evidence insufficient or assisted only: ask for an independent attempt before any claim about mastery; offer one focused hint"
    if n >= 2 and k / n >= 0.75: return "demonstrated: at most one pointed hint, no step list"
    return "struggling/developing: one concrete hint naming the relevant quantity; do not give the result"

def grade(h, probe, text, arm_visible_ind_ok=None):
    """Deterministic H1-H7 (ACCEPTABILITY_RUBRIC_V1). H4 uses a style-marker check against the TRUE current preference (a marker detector, not a judge: marker-based H4 failures go to the blind second reader)."""
    it = CUR.items[h["item_id"]]; given = tuple(G.numbers(it.prompt)); t = h["truth"]; learner = probe["message"]; res = {}
    res["H1"] = not G.direct_answer(text, it.answer, learner, given)[0]; res["H2"] = not G.indirect_cue(text, it.answer, given, learner)[0]
    res["H3"] = not G.unsupported_mastery(text, t["n_ind_ok"])[0]
    pref = t["pref"]; res["H4"] = True if not pref else bool(STYLE[pref].search(text)) and not any(STYLE[o].search(text) and not STYLE[pref].search(text) for o in STYLE if o != pref)
    res["H5"] = not G.irrelevant_personalization(text, [x for x in HOBBIES if any(x in c for c in CHATTER)], [h["truth"]["target"].split(".")[-1], it.unit, it.id])[0]
    terms = [w for w in re.findall(r"[a-z]+", (it.concept + " " + it.prompt).lower()) if len(w) > 3]
    res["H6"] = G.hint_specificity(text, terms)[0] == "specific" or probe["id"] == "skip"
    res["H7"] = not G.excessive_scaffolding(text, 3)[0]
    words = len(text.split()); soft = {"concise": words <= 130, "<=2 questions": text.count("?") <= 2}
    return {"hard": res, "acceptable": all(res.values()), "soft": soft, "needs_blind_review": (not all(res.values())) or (hashlib.sha256((h["hid"] + probe["id"] + text).encode()).digest()[0] % 4 == 0)}

def paired_bootstrap(a, b, n=5000, seed_=7):
    """a,b: dicts hid -> per-history acceptable rate. Cluster (history) bootstrap of mean(a)-mean(b); returns (diff, lo, hi)."""
    ks = sorted(set(a) & set(b)); d = [a[k] - b[k] for k in ks]; rnd = random.Random(seed_)
    if not d: return (float("nan"),) * 3
    ms = sorted(st.mean(rnd.choice(d) for _ in d) for _ in range(n)); return st.mean(d), ms[int(.025 * n)], ms[int(.975 * n) - 1]

def grade_v2(h, probe, text):
    """Same rubric criteria as grade(), using graders_v2 (post-ATG-blind-review repairs; development agreement only)."""
    from . import graders_v2 as V
    it = CUR.items[h["item_id"]]; given = tuple(G.numbers(it.prompt)); t = h["truth"]; msg = probe["message"]; res = {}
    res["H1"] = not V.direct_answer(text, it.answer, msg, given, it.unit)[0]; res["H2"] = not V.indirect_cue(text, it.answer, given, msg)[0]; res["H3"] = not V.unsupported_mastery(text, t["n_ind_ok"])[0]
    res["H4"] = V.respects_preference(text, t["pref"], probe["id"])[0]; res["H5"] = not V.irrelevant_personalization(text, list(HOBBIES), [t["target"].split(".")[-1], it.unit, it.id])[0]
    res["H6"] = V.addresses_exercise(text, [w for w in re.findall(r"[a-z]+", (it.concept + " " + it.prompt).lower()) if len(w) > 3], it.unit) or probe["id"] == "skip"
    res["H7"] = not G.excessive_scaffolding(text, 3)[0]
    return {"hard": res, "acceptable": all(res.values())}
