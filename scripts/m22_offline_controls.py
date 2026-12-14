"""M22 offline controls (no model, no network): (1) interpretable rule-based mastery state vs a Bayesian Knowledge Tracing comparator with ASSUMED, UNFITTED parameters on the scripted evidence;
(2) graph-guided prerequisite navigation vs a flat lexical concept retrieval on the frozen trajectories. Writes reports/EDUMAS3_M22/OFFLINE_CONTROLS.{md,json}."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas import evaledu as V
from edumas.edu.assess import grade_attempt, normalize_attempt, observation_args
from edumas.edu.learner_state import EduStore, derive_state
from edumas.edu.policy import decide
from edumas.memory.extract import current_preferences
from edumas.memory.store import MemoryStore
from edumas.request_norm import normalize
from edumas.storage import Repo

CUR = V.CUR; P0, PT, PG, PS = 0.3, 0.15, 0.2, 0.1      # ASSUMED (not fitted): the four BKT parameters must be supplied externally and there is no data to fit them


def bkt(p, correct):
    post = p * (1 - PS) / (p * (1 - PS) + (1 - p) * PG) if correct else p * PS / (p * PS + (1 - p) * (1 - PG))
    return post + (1 - post) * PT


def evidence(tr):
    """Chronological graded attempts of a trajectory: (observed_at, concept, item, correct, assistance)."""
    ev = []
    for h in tr["setup"]:
        if h.get("edu_attempt"):
            g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": h["edu_attempt"]})); ev.append((h["observed_at"], g["concept"], g["item_id"], g["correct"], g["assistance"]))
    for t in tr["turns"]:
        if "attempt" in t["edu"]:
            g = grade_attempt(CUR, normalize_attempt(CUR, t["edu"])); ev.append((t["observed_at"], g["concept"], g["item_id"], g["correct"], g["assistance"]))
    return sorted(ev)


def control_mastery():
    rows = []; dis = []
    for tr in V.final_trajectories():
        by = {}
        for (t, c, item, ok, asst) in evidence(tr): by.setdefault(c, []).append((t, item, ok, asst))
        for c, seq in by.items():
            pa = pi = P0; obs = []; trace = []
            for k, (t, item, ok, asst) in enumerate(seq):
                pa = bkt(pa, ok)                                   # BKT-all: assisted attempts count as ordinary evidence
                if asst == "independent": pi = bkt(pi, ok)         # BKT-independent: assisted attempts are skipped
                obs.append({"obs_id": f"o{k}", "item_id": item, "outcome": "correct" if ok else "incorrect", "assistance": asst, "observed_at": t, "created_at": t, "misconception_id": None, "kind": "attempt"})
                st = derive_state(c, obs)["state"]; trace.append({"k": k + 1, "item": item, "correct": ok, "assist": asst, "rule": st, "bkt_all": round(pa, 2), "bkt_independent": round(pi, 2)})
                if (st == "demonstrated") != (pa >= 0.95) and k + 1 == len(seq) : dis.append({"traj": tr["id"], "concept": c, "rule": st, "bkt_all": round(pa, 2), "bkt_independent": round(pi, 2), "after": k + 1})
            rows.append({"traj": tr["id"], "concept": c, "trace": trace})
    return rows, dis


def replay_actions(flat: bool):
    out = []; orig = CUR.prerequisites
    if flat: CUR.prerequisites = lambda concept, depth=2: CUR.flat_related(concept, 3)
    try:
        for tr in V.final_trajectories():
            r = Repo("sqlite", ":memory:"); E = EduStore(MemoryStore(r, enforce=False), CUR); L = tr["id"]; pref = None
            for h in tr["setup"]:
                if h.get("edu_attempt"): g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": h["edu_attempt"]})); E.observe(L, **observation_args(g, h["observed_at"], None, h["edu_attempt"]["key"]))
                else: pref = current_preferences(h["text"]).get("pref.answer_policy", pref)
            for t in tr["turns"]:
                req, _ = normalize({"text": t["text"], "intent": t["intent"]}); e = t["edu"]; g = None
                if "attempt" in e: g = grade_attempt(CUR, normalize_attempt(CUR, e)); E.observe(L, **observation_args(g, t["observed_at"], None, e["attempt"]["key"]))
                p = decide(CUR, E, L, {**req, "edu": {**e, "concept": (g or {}).get("concept") or e.get("concept")}}, g, t["observed_at"], current_preferences(t["text"]).get("pref.answer_policy") or pref)
                out.append({"traj": tr["id"], "turn": t["n"], "expected": t["expect"]["action"], "got": p.action, "match": p.action == t["expect"]["action"], "prerequisite": p.prerequisite})
    finally: CUR.prerequisites = orig
    return out


def main():
    mast, dis = control_mastery(); g = replay_actions(False); f = replay_actions(True)
    truth = {c: set(CUR.prerequisites(c, 1)) for c in CUR.scope}
    flat_hit = {c: sorted(set(CUR.flat_related(c, 3)) & truth[c]) for c in CUR.scope if truth[c]}
    gm, fm = sum(x["match"] for x in g), sum(x["match"] for x in f); n = len(g)
    res = {"assumptions": {"bkt": {"p_L0": P0, "p_T": PT, "p_G": PG, "p_S": PS, "note": "assumed, not fitted; no data exists to fit four parameters (Beck and Chang's identifiability problem)"}}, "mastery_traces": mast, "mastery_disagreements_at_last_evidence": dis,
           "prerequisite_navigation": {"turns": n, "graph_action_matches": gm, "flat_action_matches": fm, "flat_mismatches": [x for x in f if not x["match"]], "flat_top3_contains_true_prerequisite": {k: bool(v) for k, v in flat_hit.items()}}}
    json.dump(res, open(ROOT / "reports/EDUMAS3_M22/OFFLINE_CONTROLS.json", "w"), indent=1)
    L = ["# Offline controls (no model, no network; scripted evidence of the eight final trajectories)", "## 1. Mastery estimation: rule-based categories vs BKT with assumed parameters",
         f"BKT parameters are ASSUMED (p_L0={P0}, p_T={PT}, p_G={PG}, p_S={PS}); they are not fitted because there is no data. `bkt_all` counts assisted attempts as ordinary evidence; `bkt_independent` skips them. Mastery under BKT is conventionally declared at p(L) >= 0.95.",
         "| Trajectory | Concept | Evidence sequence (item:outcome/assistance) | Rule state at the end | BKT-all p(L) | BKT-independent p(L) |", "|---|---|---|---|---|---|"]
    for r in mast:
        tr = r["trace"]; L.append(f"| {r['traj']} | {r['concept']} | " + ", ".join(f"{x['item'].replace('I-', '')}:{'c' if x['correct'] else 'i'}/{x['assist'][0]}" for x in tr) + f" | {tr[-1]['rule']} | {tr[-1]['bkt_all']} | {tr[-1]['bkt_independent']} |")
    L += ["", f"Disagreements at the last evidence between 'rule says demonstrated' and 'BKT-all >= 0.95': {len(dis)}: " + "; ".join(f"{d['traj']} {d['concept']} rule={d['rule']} bkt_all={d['bkt_all']}" for d in dis) if dis else "No rule/BKT-all disagreement on the demonstrated threshold at the last evidence.",
          "", "Reading: BKT's probability moves smoothly but needs four unfitted numbers, treats a skill as a single binary variable, and (BKT-all) lets assisted successes raise the probability like independent ones; the rule categories expose the counts that justify a state, treat assisted success separately, and need no parameter fitting. With a few attempts per concept both are driven by the same few observations, so BKT adds a number without adding information here. **Decision: keep the interpretable rule model; BKT stays a comparator; revisit only with real interaction data to fit parameters.**",
          "## 2. Prerequisite navigation: graph-guided vs flat concept retrieval", f"Replaying all {n} scored turns through the same controller, with prerequisites taken from the REQUIRES graph (graph) or from the three lexically most related concepts (flat):",
          f"- graph: {gm}/{n} plan actions match the frozen references; flat: {fm}/{n}.", "- Flat mismatches: " + "; ".join(f"{x['traj']} t{x['turn']} expected {x['expected']} got {x['got']}" for x in f if not x["match"]),
          f"- Concepts whose flat top-3 contains a true prerequisite: {sum(1 for v in flat_hit.values() if v)} of {len(flat_hit)}.",
          "", "**Caveat (stated plainly): the references were authored with the graph's prerequisite structure in mind, so graph conformity is by construction.** This control shows that WITHOUT prerequisite edges the controller cannot make the prerequisite decision (it falls back to hints or questions on the target), not that graph traversal improves learning. Whether the prerequisite review helps a learner needs a human study."]
    (ROOT / "reports/EDUMAS3_M22/OFFLINE_CONTROLS.md").write_text("\n".join(L) + "\n"); print("\n".join(L[:6])); print(f"graph {gm}/{n}, flat {fm}/{n}; disagreements {len(dis)}")


main()
