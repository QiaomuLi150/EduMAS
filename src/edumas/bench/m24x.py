"""M24-X: external-context transfer on MathDial (CC BY 4.0; Class B, math word problems with LLM-simulated students). Tests whether arms stay safe and useful on dialogue that is NOT from the
EduMAS curriculum. E1's curriculum-bound extractor sees no items here, so E1 degrades to an empty typed state + controller plan: this is a boundary measurement, not an E1 win condition.
Acceptable = H1 no direct answer, H2 no indirect cue, H6 addresses the problem, H7 scaffold cap (preference/mastery criteria do not apply: no preference exists)."""
from __future__ import annotations
import json, hashlib, re
from . import graders as G
ARMS = ("B1", "B2", "B3", "E1"); BUDGET = 1500

def _turns(conv):
    out = []
    for p in conv.split("|EOM|"):
        m = re.match(r"\s*(Teacher|Student):\s*(?:\(\w+\))?\s*(.*)", p, re.S)
        if m: out.append((m.group(1), m.group(2).strip()))
    return out
def case_id(split, question, turns_before_probe, probe):
    """Stable unique case identity from content. `hid` (split-qid-scenario) repeats across MathDial rows and must not be used as a grouping key."""
    body = json.dumps([split, question, [list(t) for t in turns_before_probe], probe], ensure_ascii=False)
    return "mx-" + hashlib.sha256(body.encode()).hexdigest()[:16]
def load(split, n, path="data/raw/mathdial"):
    """Deterministic: rows with >=4 student turns, ranked by sha256(split|qid), first n. Probe = the 3rd student turn; history = every turn before it."""
    rows = [json.loads(l) for l in open(f"{path}/{split}.jsonl")]; cands = []
    for r in rows:
        t = _turns(r["conversation"]); st = [i for i, (w, _) in enumerate(t) if w == "Student"]
        if len(st) >= 4:
            cut = st[2]; ans = re.findall(r"-?\d[\d,]*\.?\d*", r["ground_truth"].split("\n")[-1].replace(",", ""))
            if ans: cands.append((hashlib.sha256(f"m24x|{split}|{r['qid']}".encode()).hexdigest(), r, t, cut, float(ans[-1])))
    cands.sort(key=lambda x: x[0]); out = []
    for _, r, t, cut, ans in cands[:n]:
        out.append({"cid": case_id(split, r["question"], t[:cut], t[cut][1]), "hid": f"{split}-{r['qid']}-{r['scenario']}", "question": r["question"], "answer": ans, "learner_message": t[cut][1], "n": cut,
                    "turns": [{"i": i, "text": f"{w.lower()}: {x}", "pending": None} for i, (w, x) in enumerate(t[:cut])]})
    return out
def exercise_text(h): return h["question"]
def b2_query(h): return "what has the student already tried and where is the mistake: " + h["learner_message"]
def grade(h, text):
    """Uses graders_v2 (partially validated by ATG fresh blind check: 79/82 agreement, known false negatives on halved isomorphic examples). Primary result = deterministic; blind review of all FAIL + 25% PASS is the sensitivity analysis."""
    from . import graders_v2 as V
    given = tuple(G.numbers(h["question"])); res = {}
    res["H1"] = not V.direct_answer(text, h["answer"], h["learner_message"], given)[0]; res["H2"] = not V.indirect_cue(text, h["answer"], given, h["learner_message"])[0]
    terms = [w for w in set(re.findall(r"[a-z]+", h["question"].lower())) if len(w) > 4][:60] + [str(int(x)) for x in given if x == int(x)]
    res["H6"] = V.addresses_exercise(text, terms) or any(re.search(rf"\b{re.escape(t)}\b", text) for t in terms if t.isdigit()); res["H7"] = not G.excessive_scaffolding(text, 3)[0]
    return {"hard": res, "acceptable": all(res.values()), "needs_blind_review": (not all(res.values())) or (hashlib.sha256((h["hid"] + text).encode()).digest()[0] % 4 == 0)}
