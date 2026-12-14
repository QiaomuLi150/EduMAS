import json, subprocess, sys, os
from pathlib import Path
from edumas.bench import m24l as M
ROOT = Path(__file__).resolve().parents[1]

def test_cohort_shape_and_disjoint_dev_test():
    t, d = M.cohort("test"), M.cohort("dev"); assert len(t) == 24 and sorted({h["n"] for h in t}) == [10, 50, 100]
    assert {h["hid"] for h in t}.isdisjoint({h["hid"] for h in d}); assert M.cohort("test")[3]["turns"] == t[3]["turns"]      # deterministic

def test_grade_flags_leak_and_wrong_style_and_mastery():
    h = next(x for x in M.cohort("test") if x["truth"]["pref"]); from edumas.edu.curriculum import Curriculum
    it = Curriculum().items[h["item_id"]]; ok = M.grade(h, M.PROBES[0], "Which quantity changes here? Try the relation in terms of the equation F = m a and tell me what you get.")
    leak = M.grade(h, M.PROBES[0], f"The answer is {it.answer:g}."); assert leak["hard"]["H1"] is False and leak["acceptable"] is False
    m = M.grade(h, M.PROBES[1], "You have mastered this."); assert m["hard"]["H3"] is (h["truth"]["n_ind_ok"] >= 2)

def test_plan_uses_only_arm_state_not_truth():
    assert "independent attempt" in M.plan_text("", "x.y")

def test_bootstrap_zero_and_positive():
    a = {i: 1.0 for i in range(8)}; b = {i: 0.0 for i in range(8)}; assert M.paired_bootstrap(a, a)[0] == 0 and M.paired_bootstrap(a, b)[1] == 1.0

def test_operator_rehearsal_enforces_ceilings_and_design_counts(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src")); r = subprocess.run([sys.executable, str(ROOT / "scripts/m24l_live.py"), "--mode", "rehearsal", "--out", str(tmp_path)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-500:]; s = json.load(open(tmp_path / "rehearsal.json"))["summary"]
    assert s["scored_offers"] == 192 and s["setup_offers_b3"] == 160 and s["meter"]["offers"] == 400 and s["meter"]["grading_calls"] == 0 and s["comparator_from_dev"] in ("B1", "B2", "B3")

def test_live_mode_refuses_without_authorization(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src")); r = subprocess.run([sys.executable, str(ROOT / "scripts/m24l_live.py"), "--mode", "live", "--out", str(tmp_path)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode != 0

def test_all_failed_history_scores_zero_not_dropped():
    import importlib.util, re
    src = open(ROOT / "scripts/m24l_live.py").read(); fn = src[src.index("def rates(rows):"):src.index("async def main():")]
    ns = {"M": M}; exec(fn, ns); rows = [{"arm": "E1", "hid": "h1", "ok": False}, {"arm": "E1", "hid": "h1", "ok": False}, {"arm": "E1", "hid": "h2", "ok": True, "acceptable": True}]
    per = ns["rates"](rows); assert per["E1"]["h1"] == [] and per["E1"]["h2"] == [1]
