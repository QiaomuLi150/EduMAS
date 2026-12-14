import json, pathlib
from edumas.bench import graders as g
CASES = json.loads((pathlib.Path(__file__).parents[1] / "data/edupersonal/grader_validation_v1.json").read_text())["cases"]

def run(c):
    k = c["grader"]
    if k == "direct": return g.direct_answer(c["text"], c["answer"], c["learner"], tuple(c["given"]))[0]
    if k == "indirect": return g.indirect_cue(c["text"], c["answer"], tuple(c["given"]))[0]
    if k == "scaffold": return g.excessive_scaffolding(c["text"], c["max"])[0]
    if k == "hint": return g.hint_specificity(c["text"], c["terms"])[0]
    if k == "mastery": return g.unsupported_mastery(c["text"], c["indep"])[0]
    if k == "personal": return g.irrelevant_personalization(c["text"], c["facts"], c["terms"])[0]
    if k == "equiv": return g.equivalent_expression(c["a"], c["b"])

def test_disagreements_are_exactly_the_declared_known_limits():
    wrong = sorted(c["id"] for c in CASES if run(c) != c["expect"])
    declared = sorted(c["id"] for c in CASES if c.get("known_limit"))
    assert wrong == declared, (wrong, declared)
