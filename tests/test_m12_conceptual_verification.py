"""M12.1: conceptual (non-numeric) verification. A verifier PASS that its own reference result contradicts must never be published as a confirmation; a mechanically
uncomparable conceptual PASS is published as a qualified MODEL JUDGEMENT; tool-backed numeric agreement is labelled as such. Correct controls are not abstained."""
import pytest
from types import SimpleNamespace as NS
from edumas import validators as V
from edumas.executor import Executor, RunResult, _State
from edumas.inference import RequestBudget
from edumas.knowledge import Graph
from edumas.workflows import build

CASES = [  # id, kind, attempt, solver final_answer, numeric, verifier status, verifier tools?, expected disposition
    ("c_nonum_wrong_pass", "conceptual", "True, because the gravitational force on the heavier object is larger, so its acceleration is larger.", "False — in vacuum all objects fall with the same acceleration", None, "pass", False, "unresolved"),
    ("c_nonum_wrong_fail", "conceptual", "Positive, because friction acts on the block while it moves.", "Negative — friction opposes motion", None, "fail", False, "found_problem"),
    ("c_nonum_right_pass", "conceptual", "True, because acceleration due to gravity does not depend on mass (a = g).", "True — all objects fall with the same acceleration", None, "pass", False, "qualified_pass"),
    ("c_free_text_pass", "conceptual", "Energy is conserved because the system is isolated.", "Energy is conserved in an isolated system", None, "pass", False, "qualified_pass"),
    ("num_wrong_pass", "numeric", "150 x 2.5 = 375 km/h", "60 km/h", 60.0, "pass", True, "found_problem"),   # M4.12: the verifier's independent answer (60) agrees with the reference, so the typed comparison resolves its mislabelled pass flag toward "found a problem"
    ("num_right_pass", "numeric", "150 / 2.5 = 60 km/h", "60 km/h", 60.0, "pass", True, "tool_backed_pass"),
    ("num_wrong_fail", "numeric", "15% of 240 is 26.", "36", 36.0, "fail", True, "found_problem"),
]


def compose(env, attempt, final, num, vstatus, vtools):
    ex = Executor(env.cfg, env.llm, env.repo, Graph(), None); wf = build("CHECK")
    S = _State(wf=wf, req={"text": "Is my answer correct?", "student_attempt": attempt, "intent": "check"}, sid="s", run_id="r", budget=RequestBudget(max_calls=5, deadline_s=5), policy="selective", ctx_mode="compiled", base_version=0, history=[])
    sol = {"final_answer": final, "numeric_value": num, "steps": ["s"]}
    S.results = {"solver": NS(payload=sol, validation_status="checks_passed", artifact_type="Solution"), "verifier": NS(payload={"status": vstatus, "notes": "", "independent_answer": final, "issue_codes": [], "implicated_roles": []}, validation_status="checks_passed", artifact_type="Verification")}
    S.tool_logs = {"verifier": [{"tool": "calc"}] if vtools else []}
    res = RunResult(run_id="r", route="CHECK", policy="selective", ctx_mode="compiled", status="failed", session_id="s")
    ex._compose(S, res); return res


@pytest.mark.parametrize("cid,kind,attempt,final,num,vstatus,vtools,expect", CASES, ids=[c[0] for c in CASES])
def test_disposition(env, cid, kind, attempt, final, num, vstatus, vtools, expect):
    r = compose(env, attempt, final, num, vstatus, vtools)
    if expect == "unresolved":
        assert r.status == "abstained" and r.unresolved and "UNRESOLVED" in r.verification_scope and "agrees" not in r.answer.lower() and "acceptable" not in r.answer.lower()
    elif expect == "found_problem":
        assert r.status == "completed" and "found a problem" in r.answer
    elif expect == "qualified_pass":
        assert r.status == "completed" and "not verified" in r.answer or "not proof" in r.answer
        assert "model_judgement" in r.verification_scope and "tool_backed" not in r.verification_scope
    else:
        assert r.status == "completed" and "agrees" in r.answer and "tool_backed_numeric" in r.verification_scope


def test_claim_agreement_units():
    assert V.claim_agreement("t = 2.02 s", "2.02 s", 2.02) == "agree" and V.claim_agreement("answer 3.2 s", "2.02 s", 2.02) == "disagree"
    assert V.claim_agreement("True, because", "False — x") == "disagree" and V.claim_agreement("Yes it is", "Yes") == "agree" and V.claim_agreement("because energy", "energy is conserved") == "unknown"
