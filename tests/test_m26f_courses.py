"""M26-F: two courses in one namespace, isolation between them, and independently checked calculus answers."""
import json
import pytest
from edumas.config import ROOT
from edumas.edu.curriculum import Curriculum
from edumas.edu.leak import leaks

ALL = Curriculum.multi()
CALC = json.loads((ROOT / "data" / "edu_calculus_v1.json").read_text())


@pytest.mark.parametrize("item", CALC["items"], ids=lambda i: i["id"])
def test_every_calculus_answer_is_confirmed_symbolically(item):
    sympy = pytest.importorskip("sympy")
    x = sympy.symbols("x")
    got = eval(item["check"], {"__builtins__": {}}, {"x": x, "diff": sympy.diff, "limit": sympy.limit, "integrate": sympy.integrate})
    assert float(got) == item["answer"]


@pytest.mark.parametrize("item", CALC["items"], ids=lambda i: i["id"])
def test_hints_never_state_the_answer(item):
    p = {"numeric_value": item["answer"], "final_answer": str(item["answer"]), "unit": ""}
    assert not any(leaks(h, p) for h in item["hints"])


def test_default_curriculum_is_unchanged_and_multi_adds_calculus():
    base = Curriculum()
    assert len(base.items) == 37 and not any(c.startswith("calc.") for c in base.scope)
    assert set(ALL.courses) == {"phys101", "calc101"} and ALL.courses["phys101"]["concepts"] == base.scope
    assert len(ALL.items) == 37 + len(CALC["items"])


@pytest.mark.parametrize("course,other", [("phys101", "calc101"), ("calc101", "phys101")])
def test_a_course_view_contains_nothing_from_the_other_course(course, other):
    v = ALL.view(course); theirs = set(ALL.courses[other]["concepts"])
    assert not (set(v.scope) & theirs) and not any(i.concept in theirs for i in v.items.values()) and not any(m["concept"] in theirs for m in v.misconceptions.values())


def test_no_prerequisite_edge_crosses_courses_and_cross_links_are_informational():
    for a, b in ALL.req.edges: assert ALL.course_of(a) == ALL.course_of(b)
    for link in ALL.cross_links:
        assert ALL.course_of(link["concept"]) != ALL.course_of(link["related"])
        assert link["related"] not in ALL.prerequisites(link["concept"], 5)


def test_dimensionless_leak_check_ignores_bare_numbers():
    p = {"numeric_value": 6.0, "final_answer": "6", "unit": ""}
    assert not leaks("Factor x^2 - 9, then look at what happens near x = 3 after you cancel (x - 3).", {**p})
    assert leaks("So the limit is 6.", p) and leaks("That gives = 6", p)
