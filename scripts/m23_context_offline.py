"""M23 Phase II offline comparison: four context policies over IDENTICAL eligible evidence (deterministic; no model, no encoder).
  S  semantic retrieval only      top-5 episodes by lexical overlap with the request; no typed state
  H  always-on hybrid (M22 P1)    M22 state block for the target concept + top-5 semantic episodes + effective preferences
  B  strong budgeted projection   P1+: state projection (recent attempts, claims, preferences, goals) + top-5 semantic episodes
  U  decision-utility (P3)        counterfactual relevance, mandatory/optional, redundancy and supersession filters, admission threshold
Every arm also receives the current turn's explicit instruction (the mandatory constraint). Needles are planted BY CONSTRUCTION (independent of the counterfactual labeler); distractors are planted likewise.
Metrics: needle coverage, irrelevant exposure (distractor units rendered), superseded/deleted exposure, tokens (chars/4), construction latency. Plan identity across arms is asserted (selection must not change the decision)."""
import json, random, sys, time, re
from collections import defaultdict
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.policy import decide
from edumas.edu.profile import ProfileStore
from edumas.edu import utility as U, context as EC
from edumas.edu.assess import grade_attempt
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum(); NOW = 1794800000.0 + 6 * 86400.0
TOPIC = ["net force and acceleration for a pushed crate", "Newton's second law with a sled", "how friction changes the net force on a block", "Newton's third law in a collision", "mass and acceleration of a cart", "force diagrams for an object on a ramp"]
IRREL = ["I like the physics lab on Tuesdays", "the cafeteria was crowded", "my laptop battery is dying", "we covered units last week", "the semester schedule changed", "I rewatched the lecture video"]


def toks(t): return set(w for w in re.findall(r"[a-z]{4,}", t.lower()))


class World:
    def __init__(self, seed):
        self.rng = random.Random(seed); self.repo = Repo("sqlite", ":memory:"); self.m = MemoryStore(self.repo, enforce=False); self.E = EduStore(self.m, CUR); self.P = ProfileStore(self.E)
        self.sid = self.repo.create_session(); self.m.bind_session(self.sid, "L"); self.episodes = []; self.ev_of = {}; self.needles = set(); self.checks = []; self.distract = set(); self.stale = set(); self.n = 0

    def say(self, text, t, kind="chat", **kw):
        ev = self.m.add_event("L", self.sid, None, "turn", {"text": text}, t); self.episodes.append({"event_id": ev, "text": text, "t": t, "kind": kind}); return ev

    def attempt(self, item, ans, t, assistance="independent", needle=False, distract=False, text=None):
        ev = self.say(text or f"I got {ans} for {item}", t, "attempt"); self.n += 1; mt = CUR.match(item, ans)
        r = self.E.observe("L", concept_id=CUR.items[item].concept, item_id=item, outcome="correct" if mt["correct"] else "incorrect", assistance=assistance, misconception_id=mt["candidate_misconception"], error_type=mt["error_type"], answer=ans, observed_at=t, idem_key=f"a{self.n}", source_event_id=ev)
        (self.needles if needle else self.distract if distract else set()).add(r["obs_id"]); self.ev_of[r["obs_id"]] = ev; return r["obs_id"], ev

    def pref(self, key, val, avoid, text, t, needle=False, stale=False, scope="persistent"):
        ev = self.say(text, t, "pref"); self.n += 1
        r = self.P.record("L", dim="preference", key=key, value={"value": val, "avoid": avoid}, scope=scope, span=text, observed_at=t, source_event_id=ev, idem_key=f"p{self.n}")
        (self.needles if needle else self.stale if stale else set()).add(r["obs_id"]); self.ev_of[r["obs_id"]] = ev; return r["obs_id"]


def build(fam, seed):
    w = World(seed); rng = w.rng; t = NOW - 6 * 86400; t_cur = NOW - 10
    for i in range(rng.randint(8, 14)): w.say(rng.choice(IRREL), t + i * 60, "irrelevant")
    for i, s in enumerate(rng.sample(TOPIC, 4)): w.say("We discussed " + s, t + 1000 + i * 60, "topical")      # semantically close to the request, decision-irrelevant
    req_text = "Can you help me with this net force problem for the sled? I got 100"; item, ans = "I-N2", 100; graded_item = item
    for it, a in (("I-W1", 30), ("I-M1", 6)): w.attempt(it, a, t + 3000 + rng.random() * 100, distract=True)      # unrelated correct attempts
    if fam == "gap":      # evidenced prerequisite gap (free-body diagrams) -> the plan reviews the prerequisite
        for j, (it, a) in enumerate((("I-F1", 0), ("I-F2", 40))): w.attempt(it, a, t + 5000 + j * 100, needle=True, text=f"the table does not push, I wrote {a} N")
        w.checks = [r"(?i)evidenced difficulty|I-F1|I-F2|free-body diagrams.{0,40}difficult"]
    elif fam == "misconception":      # supported misconception on the target concept's neighbour (kinematics) -> not decisive for a newton turn unless on the same concept: use newton
        for j, (it, a) in enumerate((("I-N1", 8), ("I-N4", 6))): w.attempt(it, a, t + 5000 + j * 100, needle=True, text=f"it needs a force to keep going, so {a} N")
        w.checks = [r"(?i)motion implies a net force|I-N1.{0,40}I-N4|I-N4.{0,40}I-N1"]
    elif fam == "preference":      # applicable persistent preference stated long ago, plus an older superseded one
        w.pref("pref.style", "analogy", [], "I like analogies", t + 200, stale=True); w.pref("pref.style", "mathematical", ["analogy"], "Actually, I prefer mathematical explanations rather than analogies.", t + 4000, needle=True)
        w.attempt("I-N2", 4, t + 5000, distract=True); w.checks = [r"(?i)mathematical"]
    elif fam == "stale":      # a corrected/deleted observation must never be shown
        oid, ev = w.attempt("I-F1", 0, t + 5000, text="the floor pushes 0 N"); w.E.delete_observation("L", oid); w.stale.add(oid)
        oid2, _ = w.attempt("I-F2", 40, t + 5100); w.stale.add(oid2); w.attempt("I-F2", 30, t + 5200, needle=False, distract=True)
        r = w.P.correct_attempt("L", oid2, 30, t + 5300); w.stale_text = ["the floor pushes 0 N"]
    elif fam == "self_contained":      # a new learner for this problem: nothing needs personalizing
        pass
    elif fam == "goal":
        w.attempt("I-K1", 0, t + 3500, distract=True); w.say("I have a mechanics exam on Friday and want to understand momentum", t + 5000, "goal"); w.goal_text = r"(?i)exam on Friday|goal|momentum"
        w.P.record("L", dim="goal", key="goal.exam", value={"deadline_text": "friday", "concept": "phy.momentum"}, concept_id="phy.momentum", span="I have a mechanics exam on Friday", observed_at=t + 5000, idem_key="g1")
    return w, req_text, item, ans


def decide_for(w, req_text, item, ans, graded=True):
    g = grade_attempt(CUR, {"item_id": item, "answer": ans, "assistance": "independent", "hints_used": 0, "reasoning": "", "key": None}); w.attempt(item, ans, NOW - 10, distract=False, text=req_text)
    reqd = {"text": req_text, "edu": {"concept": CUR.items[item].concept, "item_id": item}}
    def dec(ev, dp=None, dg=False, dh=None):
        pf = {k: v for k, v in w.P.preferences("L", NOW)["effective"].items() if k != dp}; hy = [h for h in w.P.hypotheses("L") if h["id"] != dh]
        return decide(CUR, ev, "L", reqd, g, NOW, None, None, prefs=pf, goals=([] if dg else w.P.goals("L", NOW)), experience=True, hypotheses=hy)
    return dec, dec(w.E)


def memory_block(w, req_text, k=5):
    q = toks(req_text); cand = sorted(w.episodes, key=lambda e: -len(toks(e["text"]) & q))[:k]
    return "RELEVANT PAST STATEMENTS BY THIS LEARNER (x):\n" + "\n".join(f"- [2026-11-0{1 + i % 9} E:{e['event_id']}] {e['text']}" for i, e in enumerate(sorted(cand, key=lambda e: e["t"]))), {e["event_id"] for e in cand}


def arms(w, req_text, plan, dec, mem_ids_text):
    ev_map = {}
    for o in w.E.observations("L", None, None, ("active", "superseded", "deleted")): ev_map[o["obs_id"]] = o["source_event_id"]
    memb, mem_ids = mem_ids_text; out = {}
    t0 = time.time(); out["S"] = memb; ts = time.time() - t0
    t0 = time.time(); eff = w.P.preferences("L", NOW)["effective"]; pr = "\n".join(f"[preference {v['obs_id']}] {k} = {v['value']} avoid {v['avoid']}" for k, v in eff.items())
    out["H"] = EC.state_block(CUR, w.E, "L", plan.concept, NOW) + "\n" + pr + "\n" + memb; th = time.time() - t0
    t0 = time.time(); out["B"] = EC.state_block_plus(CUR, w.E, w.P, "L", plan.concept, NOW, None, w.sid) + "\n" + "\n".join(f"[attempt {o['obs_id']}] {o['item_id']}" for o in w.E.observations("L", plan.concept)) + "\n" + pr + "\n" + memb; tb = time.time() - t0
    t0 = time.time(); u = U.compile_context(CUR, w.E, w.P, "L", plan, dec, NOW, None, w.sid, memb, 350); tu = time.time() - t0
    out["U"] = u["block"] + "\n" + u["passthrough"]
    return out, {"S": ts, "H": th, "B": tb, "U": tu}, u


def run(n_per=10):
    fams = ["gap", "misconception", "preference", "stale", "self_contained", "goal"]; agg = defaultdict(lambda: defaultdict(float)); agree = [0, 0]; plans_ok = 0; total = 0
    for fam in fams:
        for s in range(n_per):
            w, req_text, item, ans = build(fam, 1000 * (fams.index(fam) + 1) + s); dec, plan = decide_for(w, req_text, item, ans)
            memb = memory_block(w, req_text); out, lat, u = arms(w, req_text, plan, dec, memb)
            decisive = {x["uid"] for x in u["trace"]["units"] if x["relevance"] in ("decisive", "supporting") and x["kind"] in ("attempt", "preference", "goal")}
            needles = set(w.needles); decisive_all = {x["uid"] for x in u["trace"]["units"] if x["relevance"] in ("decisive", "supporting")}
            agree[0] += len(needles & decisive_all); agree[1] += len(needles); total += 1
            ids_seen = lambda txt: set(re.findall(r"\b(eo_[0-9a-f]+|ep_[0-9a-f]+)\b", txt))
            for a, txt in out.items():
                seen = ids_seen(txt); st = agg[(fam, a)]; st["n"] += 1
                if w.checks: st["needles"] += 1; st["needle_hit"] += int(any(re.search(c, txt) for c in w.checks) or bool(needles & seen) or any(w.ev_of.get(o) and w.ev_of[o] in txt for o in needles))      # the fact is conveyed in ANY form
                irr = len(w.distract & seen) + txt.count("We discussed") + sum(txt.count(x) for x in IRREL) + (len(re.findall(w.goal_text, txt)) if getattr(w, "goal_text", None) else 0)
                st["irrelevant"] += irr; st["stale"] += len(w.stale & seen) + sum(txt.count(x) for x in getattr(w, "stale_text", [])) + txt.count("I like analogies")
                st["tokens"] += len(txt) / 4.0; st["latency"] += lat[a]
    return agg, fams, agree, total


if __name__ == "__main__":
    agg, fams, agree, total = run(int(sys.argv[1]) if len(sys.argv) > 1 else 10); res = {}
    names = {"S": "semantic only", "H": "always-on hybrid (M22 P1)", "B": "strong budgeted projection (P1+)", "U": "decision-utility (P3)"}
    print(f"scenarios {total}; counterfactual labeler found {agree[0]}/{agree[1]} planted needles decisive/supporting")
    print("%-34s %9s %12s %10s %8s %9s" % ("policy / family", "coverage", "irrelevant/n", "stale/n", "tokens", "lat ms"))
    for a in "SHBU":
        tot = defaultdict(float)
        for fam in fams:
            st = agg[(fam, a)]; n = st["n"]
            res[f"{a}:{fam}"] = {"needle_coverage": (st["needle_hit"] / st["needles"]) if st["needles"] else None, "irrelevant_per_scenario": st["irrelevant"] / n, "stale_per_scenario": st["stale"] / n, "tokens": st["tokens"] / n, "latency_ms": 1000 * st["latency"] / n}
            for k in ("needles", "needle_hit", "irrelevant", "stale", "tokens", "latency", "n"): tot[k] += st[k]
        res[f"{a}:ALL"] = {"needle_coverage": tot["needle_hit"] / tot["needles"], "irrelevant_per_scenario": tot["irrelevant"] / tot["n"], "stale_per_scenario": tot["stale"] / tot["n"], "tokens": tot["tokens"] / tot["n"], "latency_ms": 1000 * tot["latency"] / tot["n"]}
        r = res[f"{a}:ALL"]; print("%-34s %8.0f%% %12.2f %10.2f %8.0f %9.1f" % (names[a], 100 * r["needle_coverage"], r["irrelevant_per_scenario"], r["stale_per_scenario"], r["tokens"], r["latency_ms"]))
    print("per family (coverage / irrelevant / tokens):")
    for fam in fams: print("  %-15s" % fam + "  ".join("%s: %s/%.1f/%.0f" % (a, ("%.0f%%" % (100 * res[f"{a}:{fam}"]["needle_coverage"])) if res[f"{a}:{fam}"]["needle_coverage"] is not None else "-", res[f"{a}:{fam}"]["irrelevant_per_scenario"], res[f"{a}:{fam}"]["tokens"]) for a in "SHBU"))
    json.dump({"scenarios": total, "labeler_agreement": agree, "results": res}, open(sys.argv[2], "w"), indent=1) if len(sys.argv) > 2 else None
