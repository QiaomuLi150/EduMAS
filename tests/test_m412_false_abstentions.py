"""M4.12: false abstentions found by live E1 on M4.10 (codex_assurance/reports/m410/e1). Scripted dispatch only; no inference.
E1-05: a correctly ROUNDED numeric_value was rejected as arithmetic_mismatch (5.83 vs 875/150) -> restart -> abstain.
E1-08: CHECK with a wrong student attempt: the verifier's independent answer agreed with the reference and the typed comparison said the student is wrong, but the
       verifier's status flag said 'pass' -> UNRESOLVED -> abstain. Now resolved by the typed comparison (flag recorded), still UNRESOLVED when the verifier's own answer does not agree."""
import json
import httpx, pytest
from edumas.validators import check_solution
from m14c_provider import Provider
from test_m444_cap_skip import CTRL, _run
from test_m15b1_integrity import stack  # noqa: F401  (fixture)

E105 = {"intent": "solve", "text": "A sampler logs 875 readings in 2.5 minutes. Assuming a constant rate, calculate the average readings per second. Round to two decimal places."}
E108 = {"intent": "check", "student_attempt": "8x − 12 = 28. Then 8x = 40, so x = 4. Final answer: x = 4.",
        "text": "Check my equation and final answer for the original equation 4(2x − 3) = 28. State whether the final answer is correct and verify the corrected value by substituting it into the original equation."}


def _ok(artifact):
    return httpx.Response(200, json={"id": "s", "choices": [{"message": {"content": json.dumps({"action": "complete", "artifact": artifact})}, "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})


class Wire:
    def __init__(self, solver, verifier): self.base, self.solver, self.verifier, self.roles = Provider(), solver, verifier, []
    async def __call__(self, request):
        system = json.loads(request.content)["messages"][0]["content"]
        role = "solver" if "Domain Solver" in system else "verifier" if "Verifier" in system else "other"; self.roles.append(role)
        if role == "solver" and self.solver: return _ok(self.solver)
        if role == "verifier" and self.verifier: return _ok(self.verifier)
        return await self.base(request)


def _p(ce, nv, fa): return {"checkable_expression": ce, "numeric_value": nv, "final_answer": fa}


@pytest.mark.parametrize("nv,fa,ok", [(5.83, "5.83 readings per second", True), (5.8, "5.8 readings/s", True), (5.9, "5.9", False), (5.84, "5.84", False), (6, "6", False),
                                      (5.83, "about 6 readings per second", False)])
def test_rounding_is_exact_rounding_only(nv, fa, ok):
    assert (check_solution(_p("875/(2.5*60)", nv, fa))[0] == "checks_passed") is ok


def test_rounding_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M412", "0")
    assert check_solution(_p("875/(2.5*60)", 5.83, "5.83"))[0] == "rejected"


@pytest.mark.parametrize("arm", ["A3", "A4"])
def test_e1_05_rounded_answer_is_published(stack, arm):
    w = Wire(_p("875/(2.5*60)", 5.83, "5.83 readings per second") | {"steps": ["875/150 = 5.8333", "round to 5.83"], "units": "readings/s"}, None)
    stack.wire.base = w; sid = stack.session(learner=False)
    r = stack.offer(sid, arm, "r105" + arm, body=E105, resv=stack.reserve(emb=0), controls=CTRL); d = r.json()
    assert d["status"] == "completed" and "5.83" in d["answer"], d


def _e108(stack, verifier, key, arm="A4"):
    sol = {"steps": ["8x-12=28", "8x=40", "x=5"], "checkable_expression": None, "numeric_value": 5, "units": None, "final_answer": "x = 5"}
    w = Wire(sol, verifier); stack.wire.base = w; sid = stack.session(learner=False)
    r = stack.offer(sid, arm, key, body=E108, resv=stack.reserve(emb=0), controls=CTRL); return r.json(), w


def test_e1_08_flag_contradiction_resolved_by_typed_comparison(stack):
    d, w = _e108(stack, {"status": "pass", "independent_answer": "x = 5", "issue_codes": [], "implicated_roles": [], "notes": ""}, "r108")
    assert d["status"] == "completed" and "problem with your answer" in d["answer"] and "x = 5" in d["answer"]
    assert "resolved by the typed comparison" in d["verification_scope"] and "UNRESOLVED" not in d["verification_scope"]


def test_e1_08_still_unresolved_when_verifier_answer_does_not_agree(stack):
    d, _ = _e108(stack, {"status": "pass", "independent_answer": "x = 4", "issue_codes": [], "implicated_roles": [], "notes": ""}, "u108")
    assert d["status"] == "abstained"


def test_e1_08_still_unresolved_without_independent_answer(stack):
    d, _ = _e108(stack, {"status": "pass", "independent_answer": None, "issue_codes": [], "implicated_roles": [], "notes": ""}, "n108")
    assert d["status"] == "abstained"


def test_e1_08_rollback_restores_abstain(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M412", "0")
    d, _ = _e108(stack, {"status": "pass", "independent_answer": "x = 5", "issue_codes": [], "implicated_roles": [], "notes": ""}, "b108")
    assert d["status"] == "abstained"


def test_e1_05_rollback_reproduces_the_abstention(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M412", "0")
    w = Wire(_p("875/(2.5*60)", 5.83, "5.83 readings per second") | {"steps": ["x"], "units": "readings/s"}, None)
    stack.wire.base = w; sid = stack.session(learner=False)
    d = stack.offer(sid, "A4", "r105rb", body=E105, resv=stack.reserve(emb=0), controls=CTRL).json()
    assert d["status"] == "abstained"


def test_solver_brief_addresses_hint_only_instruction_and_rolls_back(monkeypatch):
    import importlib
    from edumas import agents
    assert "addressed to the tutoring response, not to you" in agents.ROLE_BRIEF["solver"] and "never an intermediate value" in agents.ROLE_BRIEF["solver"]
    monkeypatch.setenv("EDUMAS_SOLVER_BRIEF2", "0"); importlib.reload(agents)
    try: assert "tutoring response" not in agents.ROLE_BRIEF["solver"]
    finally: monkeypatch.delenv("EDUMAS_SOLVER_BRIEF2"); importlib.reload(agents)
