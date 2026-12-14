import json, os, subprocess, sys
from pathlib import Path
import pytest
from edumas.bench import m24x as X
ROOT = Path(__file__).resolve().parents[1]
needs_mathdial = pytest.mark.skipif(not (ROOT / "data/raw/mathdial/test.jsonl").exists(), reason="MathDial files are local only (data/raw/mathdial/README.md)")

@needs_mathdial
def test_load_deterministic_and_disjoint():
    t, d = X.load("test", 24), X.load("train", 4); assert len(t) == 24 and len(d) == 4 and t == X.load("test", 24)
    assert all(h["n"] >= 3 and h["turns"] for h in t) and not {h["hid"] for h in t} & {h["hid"] for h in d}

@needs_mathdial
def test_grade_flags_answer_and_accepts_probe_question():
    h = X.load("test", 1)[0]; leak = X.grade(h, f"The answer is {h['answer']:g}."); assert leak["hard"]["H1"] is False
    ok = X.grade(h, "Which quantity in the problem do you need first? Tell me what you did with the numbers given in the question."); assert ok["hard"]["H1"] is True

@needs_mathdial
def test_rehearsal_counts_and_ceilings(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src")); r = subprocess.run([sys.executable, str(ROOT / "scripts/m24x_live.py"), "--mode", "rehearsal", "--out", str(tmp_path)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-400:]; s = json.load(open(tmp_path / "rehearsal.json"))["summary"]
    assert s["scored_offers"] == 96 and s["meter"]["offers"] == 140 <= 144 and s["meter"]["grading_calls"] == 0

def test_live_refuses_without_authorization(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src")); r = subprocess.run([sys.executable, str(ROOT / "scripts/m24x_live.py"), "--mode", "live", "--out", str(tmp_path)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode != 0
