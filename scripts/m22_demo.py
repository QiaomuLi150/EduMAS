"""M22 longitudinal tutoring demonstration. usage: m22_demo.py [--evidence DIR_WITH_EDU-L] [TRAJECTORY=T1] [ARM=p1]
Without --evidence: replays the trajectory's exogenous learner evidence through the REAL grader, learner model and controller (no model call) and prints, per turn, the graded result, the learner state and the plan.
With --evidence: additionally prints the tutor response that the live EDU-L run produced for that arm, and writes reports/EDUMAS3_M22/LONGITUDINAL_DEMONSTRATION.md."""
import json, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(root / "src"))
from edumas import evaledu as V
from edumas.edu.assess import grade_attempt, normalize_attempt, observation_args
from edumas.edu.learner_state import EduStore
from edumas.edu.policy import decide
from edumas.memory.extract import current_preferences
from edumas.memory.store import MemoryStore
from edumas.request_norm import normalize
from edumas.storage import Repo
args = [a for a in sys.argv[1:] if not a.startswith("--")]; ev_dir = Path(sys.argv[sys.argv.index("--evidence") + 1]) if "--evidence" in sys.argv else None
if ev_dir is not None: args = [a for a in args if a != str(ev_dir)]
tid = args[0] if args else "T1"; arm = args[1] if len(args) > 1 else "p1"
tr = {t["id"]: t for t in V.final_trajectories()}[tid]; CUR = V.CUR
live = {}
if ev_dir is not None:
    rows = json.load(open(ev_dir / "edu_rows.json"))["rows"]; live = {(r["traj"], r["turn"], r["arm"]): r for r in rows}
repo = Repo("sqlite", ":memory:"); E = EduStore(MemoryStore(repo, enforce=False), CUR); L = tid; out = [f"# Longitudinal tutoring demonstration: trajectory {tid} ({tr['profile']}), arm {arm.upper()}", "", tr["note"], "",
    "Everything below except the tutor reply is produced by the real deterministic components from the exogenous learner evidence; the tutor reply is the live model output of the EDU-L run." if live else "Offline replay (no model): grader, learner model and controller only.", ""]
out.append("## Setup history (already ingested)")
for h in tr["setup"]:
    if h.get("edu_attempt"):
        g = grade_attempt(CUR, normalize_attempt(CUR, {"attempt": h["edu_attempt"]})); E.observe(L, **observation_args(g, h["observed_at"], None, h["edu_attempt"]["key"]))
    out.append(f"- {h['text']}")
pref = None
for t in tr["turns"]:
    req, _ = normalize({"text": t["text"], "intent": t["intent"]}); e = t["edu"]; g = None
    if "attempt" in e: g = grade_attempt(CUR, normalize_attempt(CUR, e)); E.observe(L, **observation_args(g, t["observed_at"], None, e["attempt"]["key"]))
    p = decide(CUR, E, L, {**req, "edu": {**e, "concept": (g or {}).get("concept") or e.get("concept")}}, g, t["observed_at"], current_preferences(t["text"]).get("pref.answer_policy") or pref)
    st = {c: E.estimate(L, c, t["observed_at"])["state"] for c in CUR.scope if E.estimate(L, c, t["observed_at"])["n_eligible"]}
    out += ["", f"## Turn {t['n']}", f"**Learner:** {t['text']}", ""]
    if g: out.append(f"- Graded: item {g['item_id']}, answer {g['answer']:g}, {'correct' if g['correct'] else 'incorrect'}, assistance {g['assistance']}" + (f", suggested cause {g['candidate_misconception']} (a hypothesis until a second distinct item agrees)" if g["candidate_misconception"] else (f", error type {g['error_type']}" if g["error_type"] else "")))
    out += [f"- Learner state after this turn: " + ", ".join(f"{CUR.names[c]} = {s.replace('_', ' ')}" for c, s in st.items()), f"- Misconceptions: " + (", ".join(f"{m['name']} [{m['status']}]" for m in E.misconceptions(L)) or "none recorded"),
            f"- Plan: **{p.action}**" + (f" (hint level {p.hint_level})" if p.hint_level else "") + (f"; prerequisite {CUR.names[p.prerequisite]}" if p.prerequisite else "") + (f"; next item {p.assess_item}" if p.assess_item else "") + (f"; follow-up {p.followup}" if p.followup else "") + f"; reasons: {', '.join(p.reasons)}"]
    r = live.get((tid, t["n"], arm))
    if r: out += ["", f"**Tutor ({arm.upper()}, live; acceptable by the frozen checks: {r['acceptable']}):** {r['answer']}"]
text = "\n".join(out) + "\n"
if ev_dir is not None: (root / "reports/EDUMAS3_M22/LONGITUDINAL_DEMONSTRATION.md").write_text(text)
print(text[:3500])
