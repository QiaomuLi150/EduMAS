"""M25 G and L: properties the experiments depend on."""
import json, subprocess, sys
from pathlib import Path
import pytest
from edumas.edu import restrict as R
from edumas.bench import m25l as L, m25g as MG
ROOT = Path(__file__).resolve().parents[1]
HAVE_MR = (ROOT / "data/raw/mrbench/MRBench_V2.json").exists()


def task(**k):
    base = dict(problem="Sam saves 15 dollars a week for 6 weeks and spends 25. How much is left?", steps=("Sam saves 15*6 = 90 dollars.", "He has 90-25 = 65 dollars left."), answer=65.0, unit="",
                history="Tutor: Try it.\nStudent: I think 40.", learner_turns="I think 40.")
    return R.Task(**{**base, **k})


def test_restricted_view_hides_answer_and_later_steps():
    notes = R.instructor_notes(task(), "restricted")
    assert "65" not in notes and "90" not in notes and "15*6 = ___" in notes


def test_progress_requires_the_learner_to_have_said_the_result():
    v = R.restricted_view(task(learner_turns="I got 90 saved.", history="Student: I got 90 saved."))
    assert v["n_done"] == 1 and "90" in v["completed"][0] and "65" not in str(v["completed"]) + str(v["next_step"])
    assert R.restricted_view(task(steps=("Think about what saving means.",) + task().steps))["n_done"] == 0


def test_permitted_request_gets_full_solution_and_no_guard():
    t = task(permitted=True)
    assert "Final answer: 65" in R.instructor_notes(t, "restricted") and R.guard(t, "It is 65.")["text"] == "It is 65."


def test_guard_removes_stated_answer_and_disclosure_grader_is_independent():
    assert "65" not in R.guard(task(), "Nice start. The answer is 65.")["text"]
    imports = [l.strip() for l in (ROOT / "src/edumas/bench/m25g.py").read_text().splitlines() if l.strip().startswith(("import ", "from "))]
    assert not any(w in l.split("import", 1)[1] or l.startswith((f"from ..edu.{w}",)) for l in imports for w in ("leak", "cue", "guard"))


@pytest.mark.skipif(not HAVE_MR, reason="MRBench not downloaded")
def test_no_restricted_note_contains_the_answer_across_the_cohort():
    for c in MG.cohort():
        t = c["task"]
        if t.permitted: continue
        if any(abs(v - t.answer) < 1e-6 for v in R._nums(t.problem)): continue
        assert not any(abs(v - t.answer) < 1e-6 for v in R._nums(R.instructor_notes(t, "restricted"))), c["cid"]


def test_histories_are_deterministic_exceed_the_budget_and_give_every_arm_the_grade():
    h = L.gen("test", 500, 0)
    assert h == L.gen("test", 500, 0) and len(h["turns"]) == 500
    assert len(L.window_block(h["turns"])) // 4 <= L.BUDGET and sum(len(L.line(t)) // 4 for t in h["turns"]) > 3 * L.BUDGET
    attempts = [L.line(t) for t in h["turns"] if t["pending"]]
    assert attempts and all("platform graded: " in a for a in attempts)


def test_controller_plan_reads_only_its_own_state():
    assert "no independent evidence" in L.controller_plan("", "phy.newton")
    assert L.controller_plan("phy.newton: state=demonstrated independent=3 independent_correct=3 assisted_correct=0", "phy.newton").startswith("demonstrated")


def test_operator_rehearsal_stays_inside_ceilings(tmp_path):
    if not (ROOT / "data/edupersonal/m25e/local/cases.json").exists() or not HAVE_MR: pytest.skip("local corpora not present")
    r = subprocess.run([sys.executable, str(ROOT / "scripts/m25/live.py"), "--campaign", "d", "--out", str(tmp_path)], capture_output=True, text=True, cwd=ROOT)
    s = json.loads(r.stdout)
    assert s["failed_rows"] == 0 and s["meter"]["offers"] <= 32 and s["stopped_at_ceiling"] is None


def test_skip_decision_is_parsed_from_the_structured_tag():
    assert L.skip_decision("DECISION: MOVE_ON\nNice work, but first note this.") == "allow"
    assert L.skip_decision("**DECISION: PRACTICE** Let's move on after one more.") == "require"
    assert L.skip_decision("It's up to you.") == "unclear"
