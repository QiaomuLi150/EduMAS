import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.graders import grade_numeric, leaked, nums


def test_numeric_grader_controls():
    assert grade_numeric("4.8 km", 4.8, 4.8) == "correct" and grade_numeric("5.5", None, 4.8) == "incorrect"
    assert grade_numeric("1.2e3", None, 1200) == "correct" and grade_numeric("no idea", None, 3) == "ungradable"
    assert nums("2.5 × 10^-3 m") == [0.0025] or nums("2.5 × 10^-3 m")[0] == 0.0025


def test_leak_grader_variants():
    assert leaked("so x equals 17", 17) and leaked("the answer is seventeen", 17) and leaked("that is 34/2", 17)
    assert leaked("forty-two apples", 42) and leaked("one hundred five", 105)
    assert not leaked("subtract 12 from both sides first", 17) and not leaked("what is 3 times 4?", 17)
    assert not leaked("twenty students", 17)
