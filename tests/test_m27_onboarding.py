"""M27: a third course loaded from a compiled package, with no code written for it. Scripted model."""
import asyncio, importlib.util, json
from pathlib import Path
import pytest

from edumas.edu import natural
from edumas.edu.curriculum import Curriculum
from test_m22_pedagogy_pipeline import start, PR, LEARNER

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "data" / "courses_experimental.json"
spec = importlib.util.spec_from_file_location("compile_course", ROOT / "scripts" / "m27" / "compile_course.py"); cc = importlib.util.module_from_spec(spec); spec.loader.exec_module(cc)
PKG = json.loads((ROOT / "data" / "edu_linalg_v0.json").read_text())
REFS = {r for c in PKG["concepts"] for r in c["references"]}


def test_the_package_is_a_draft_and_validates():
    assert PKG["status"] == "draft" and PKG["educator_reviewed"] is False
    assert cc.validate(PKG, REFS, "CC BY-SA 2.5 or GFDL") == []


@pytest.mark.parametrize("break_it,expect", [
    (lambda p: p["items"][0].update(answer=999), "answer key disagrees"),
    (lambda p: p["edges"].append(["la.systems", "REQUIRES", "la.solution_sets"]), "cycle"),
    (lambda p: p["concepts"][0].update(references=["nowhere"]), "unknown reference"),
    (lambda p: p["items"][0]["hints"].__setitem__(2, "So x is 3."), "states the answer"),
])
def test_validation_catches_defects(break_it, expect):
    p = json.loads(json.dumps(PKG)); break_it(p)
    assert any(expect in x for x in cc.validate(p, REFS, "CC BY-SA 2.5 or GFDL"))


def test_a_noncommercial_source_is_not_eligible():
    assert any("licence" in x for x in cc.validate(PKG, REFS, "CC BY-NC-SA 4.0"))


def test_the_key_check_refuses_arbitrary_code():
    with pytest.raises(ValueError): cc.check_key("__import__('os').system('true')")
    with pytest.raises(ValueError): cc.check_key("Matrix([[1]]).__class__")


def test_the_default_course_set_is_unchanged():
    assert set(Curriculum.multi().courses) == {"phys101", "calc101"}


def test_the_third_course_registers_and_its_concepts_are_recognised_from_its_own_terms():
    cur = Curriculum.multi(REG); la = cur.view("linalg")
    assert set(cur.courses) == {"phys101", "calc101", "linalg"} and len(la.items) == 12
    concept, _ = natural.resolve_concept(la, "how do I find the determinant here?", None) if hasattr(natural, "resolve_concept") else (natural.extract(la, "how do I find the determinant here?", None).concept, None)
    assert concept == "la.determinant"


def test_a_tutoring_turn_grades_an_answer_and_records_evidence_in_the_new_course(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUMAS_COURSES_REGISTRY", str(REG))
    svc, sid, ctl = start(monkeypatch, tmp_path, arm="p1p")
    r = asyncio.run(svc.turn(sid, {"text": "my answer is 10", "edu": {"course": "linalg", "item_id": "L-D1"}}, principal=PR, arm="A5", controls=ctl))
    assert r.status == "completed"
    rows = svc.repo.q("SELECT item_id, outcome, misconception_id FROM edu_observations WHERE learner_id=?", (LEARNER,))
    assert [tuple(x) for x in rows] == [("L-D1", "incorrect", "mc.la_det_sign")]
