"""M14-E: typed verification semantics. Distinguishes (1) correctness of the STUDENT's answer, (2) correctness of the SOLVER's answer, (3) solver/verifier agreement, (4) verifier uncertainty.
F4 (live Stage-1 failure: solver and verifier both got 4 m/s, the verifier rejected the student's 9 m/s and wrongly implicated the solver) is a permanent regression; structurally different controls follow.
Scripted provider only."""
import asyncio, json
import pytest
from conftest import FakeLLM
from edumas import validators as V
from edumas.workflows import build

F4 = {"text": "A car travels 12 m in 3 s at constant speed. What is its speed?", "student_attempt": "12 m / 3 s = 9 m/s", "intent": "check"}


class Script(FakeLLM):
    """Solver: calc(expr) -> value; verifier: calc(vexpr) then the configured payload."""
    def __init__(self, cfg, expr="12/3", value=4.0, final="4 m/s", vexpr="12/3", verdict=None):
        super().__init__(cfg); self.expr, self.value, self.final, self.vexpr, self.verdict = expr, value, final, vexpr, verdict or {}
    async def chat(self, messages, budget, **kw):
        sysm = messages[0]["content"]; used = any("TOOL_RESULT" in m["content"] for m in messages[1:])
        if "Domain Solver" in sysm or "independent Verifier" in sysm:
            budget.take_call(); import uuid, time as t
            budget.attempt_log.append({"attempt_id": "s_" + uuid.uuid4().hex[:10], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
            solver = "Domain Solver" in sysm
            if not used: out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": self.expr if solver else self.vexpr}}
            elif solver: out = {"action": "complete", "artifact": {"steps": ["v=d/t"], "checkable_expression": self.expr, "numeric_value": self.value, "units": "m/s", "final_answer": self.final}}
            else: out = {"action": "complete", "artifact": {"status": "pass", "independent_answer": self.final, "issue_codes": [], "implicated_roles": [], "notes": "ok", **self.verdict}}
            return {"text": json.dumps(out), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, "latency": 0.0, "finish": "stop"}
        return await super().chat(messages, budget, **kw)


def run(env, req, wf="CHECK", **kw):
    env.llm = Script(env.cfg, **kw); ex = env.make(); ex.llm = env.llm; sid = env.repo.create_session()
    return asyncio.run(ex.run(build(wf, True, gated=False), req, sid, "selective", "compiled", max_calls=14))


FAIL = dict(status="fail", issue_codes=["wrong_answer"], implicated_roles=["solver"], independent_answer="4 m/s", notes="The student divided incorrectly: 12/3 is 4, not 9.")


# ---- F4 regression (live Stage-1 failure) --------------------------------------------------------------------------
def test_f4_student_rejection_is_not_solver_verifier_disagreement(env):
    r = run(env, F4, verdict=FAIL)
    assert r.status == "completed" and not r.unresolved and "could not confirm" not in r.answer
    assert "problem with your answer" in r.answer and "4 m/s" in r.answer                 # rejects 9 m/s and gives the correct 4 m/s
    a = [v for v in r.verdicts if v["node"] == "verifier"][0]["assessment"]
    assert (a["solver_verifier"], a["student_answer"], a["attribution"]) == ("agree", "incorrect", "student") and "solver_implication_contradicted_by_agreement" in a["notes"]


# ---- structurally different controls (different domain, units, numbers, claim form) ----------------------------------
@pytest.mark.parametrize("req,kw", [
    ({"text": "A rectangle is 5 m by 5 m. What is its area?", "student_attempt": "Area = 20 m^2", "intent": "check"}, dict(expr="5*5", vexpr="5*5", value=25.0, final="25 m^2")),
    ({"text": "A force of 10 N acts on 2 kg. Acceleration?", "student_attempt": "so a = 20 m/s^2", "intent": "check"}, dict(expr="10/2", vexpr="10/2", value=5.0, final="5 m/s^2")),
    ({"text": "Convert 3 km to metres", "student_attempt": "300 m", "intent": "check"}, dict(expr="3*1000", vexpr="3*1000", value=3000.0, final="3000 m")),
])
def test_student_wrong_solver_verifier_agree_is_rejection_with_correction(env, req, kw):
    r = run(env, req, verdict=dict(FAIL, independent_answer=kw["final"]), **kw)
    assert r.status == "completed" and not r.unresolved and "problem with your answer" in r.answer and kw["final"] in r.answer


def test_genuine_agreement_student_correct(env):
    r = run(env, {**F4, "student_attempt": "12/3 = 4 m/s"}, verdict=dict(status="pass", independent_answer="4 m/s", issue_codes=[], implicated_roles=[]))
    assert r.status == "completed" and not r.unresolved and "agrees with your answer" in r.answer
    a = [v for v in r.verdicts if v["node"] == "verifier"][0]["assessment"]; assert (a["solver_verifier"], a["student_answer"]) == ("agree", "correct")


def test_genuine_solver_verifier_disagreement_is_unresolved(env):
    r = run(env, F4, vexpr="14/2", verdict=dict(status="fail", independent_answer="7 m/s", issue_codes=["wrong_answer"], implicated_roles=[], notes="I get 7"))      # verifier computed 7 with its own tool
    assert r.status == "abstained" and r.unresolved and "4 m/s" not in r.answer and "9 m/s" not in r.answer
    assert [v for v in r.verdicts if v["node"] == "verifier"][0]["assessment"]["solver_verifier"] == "disagree"


def test_unbacked_verifier_answer_does_not_override_machine_checked_solver(env):
    r = run(env, F4, verdict=dict(FAIL, independent_answer="7 m/s", implicated_roles=[]))                           # verifier claims 7 but its own tool computed 4
    assert r.status == "completed" and not r.unresolved and "4 m/s" in r.answer


def test_verifier_passes_a_wrong_student_attempt_is_contradiction_not_confirmation(env, monkeypatch):
    monkeypatch.setenv("EDUMAS_M412", "0")      # M4.12: with the rule on, an AGREEING independent answer resolves this toward "a problem was found" (see test_m412)
    r = run(env, F4, verdict=dict(status="pass", independent_answer="4 m/s", issue_codes=[], implicated_roles=[]))
    assert r.status == "abstained" and r.unresolved and "agrees with your answer" not in r.answer


def test_m412_pass_flag_with_agreeing_answer_on_wrong_attempt_never_confirms_and_names_a_problem(env):
    r = run(env, F4, verdict=dict(status="pass", independent_answer="4 m/s", issue_codes=[], implicated_roles=[]))
    assert r.status == "completed" and not r.unresolved and "agrees with your answer" not in r.answer and "problem with your answer" in r.answer and "4 m/s" in r.answer
    assert any("status_flag_overridden_by_typed_comparison" in (v.get("codes") or []) for v in r.verdicts)


def test_m412_pass_flag_with_non_agreeing_answer_stays_unresolved(env):
    r = run(env, F4, verdict=dict(status="pass", independent_answer="9 m/s", issue_codes=[], implicated_roles=[]))
    assert r.status == "abstained" and r.unresolved


def test_verifier_rejects_a_student_attempt_that_matches_the_reference_is_contradictory(env):
    r = run(env, {**F4, "student_attempt": "4 m/s"}, verdict=dict(FAIL, implicated_roles=[]))
    assert r.status == "abstained" and r.unresolved and "problem with your answer" not in r.answer


def test_verifier_uncertainty_is_reported_not_converted_into_pass_or_fail(env):
    r = run(env, F4, verdict=dict(status="uncertain", independent_answer="4 m/s", issue_codes=[], implicated_roles=[], notes=""))
    assert r.status == "completed" and not r.unresolved and "could not confirm" in r.answer.lower() and "uncertain" in r.verification_scope
    a = [v for v in r.verdicts if v["node"] == "verifier"][0]["assessment"]; assert a["verifier_uncertainty"] and a["verifier_status"] == "uncertain"


def test_hint_only_check_never_releases_the_reference_through_verifier_notes(env):
    r = run(env, {**F4, "constraint": "hint_only"}, verdict=dict(FAIL, notes="The correct answer is 4 m/s; the student divided wrongly."))
    assert r.status == "completed" and "4" not in r.answer.replace("12", "").replace("3", "") and "4 m/s" not in r.answer and "Reference result" not in r.answer


def test_f4_shape_in_tutor_mode_still_withholds_the_answer(env):
    r = run(env, {**F4, "constraint": "hint_only", "intent": "hint"}, wf="TUTOR", verdict=dict(status="pass", independent_answer="4 m/s", issue_codes=[], implicated_roles=[]))
    assert r.status == "completed" and "4 m/s" not in r.answer and not r.unresolved


# ---- pure unit tests of the typed contract ----------------------------------------------------------------------------
SOL = {"numeric_value": 4.0, "final_answer": "4 m/s"}
@pytest.mark.parametrize("payload,cand,expect", [
    (dict(status="fail", independent_answer="4 m/s", issue_codes=["wrong_answer"], implicated_roles=["solver"]), "student", ("agree", "incorrect", "student")),
    (dict(status="fail", independent_answer="7 m/s", issue_codes=[], implicated_roles=[]), "student", ("disagree", "incorrect", "conflict")),
    (dict(status="fail", independent_answer=None, issue_codes=[], implicated_roles=[]), "student", ("unknown", "incorrect", "unattributed")),
    (dict(status="fail", independent_answer="4 m/s", issue_codes=["answer_leak"], implicated_roles=["teaching"]), "response", ("agree", "not_applicable", "response")),
    (dict(status="pass", independent_answer="4 m/s", issue_codes=[], implicated_roles=[]), "student", ("agree", "incorrect", "unattributed")),
])
def test_typed_assessment(payload, cand, expect):
    a = V.assess_verification({"notes": "", **payload}, {"student_attempt": "9 m/s"}, SOL, cand); assert (a["solver_verifier"], a["student_answer"], a["attribution"]) == expect


def test_untypeable_student_claim_with_unevidenced_fail_stays_unresolved():
    a = V.assess_verification({"status": "fail", "independent_answer": "4 m/s", "issue_codes": ["other"], "implicated_roles": [], "notes": ""}, {"student_attempt": "a"}, SOL, "student")
    assert (a["student_answer"], a["attribution"]) == ("unknown", "unattributed")
    assert V.check_verification({"status": "fail", "independent_answer": "4 m/s", "issue_codes": ["other"], "implicated_roles": [], "notes": ""}, SOL, {"student_attempt": "a"}, "student")[2][0]["code"] == "verifier_unattributed_fail"


def test_check_verification_aggregation_codes():
    st, ck, pr = V.check_verification({"status": "fail", "independent_answer": "4 m/s", "issue_codes": ["wrong_answer"], "implicated_roles": ["solver"], "notes": ""}, SOL, {"student_attempt": "9 m/s"}, "student")
    assert st == "checks_passed" and pr == [] and "student_attempt_rejected" in ck
    st, ck, pr = V.check_verification({"status": "fail", "independent_answer": "7 m/s", "issue_codes": [], "implicated_roles": [], "notes": ""}, SOL, {"student_attempt": "9 m/s"}, "student"); assert pr[0]["code"] == "answer_disagreement" and pr[0]["node"] is None
    st, ck, pr = V.check_verification({"status": "fail", "independent_answer": "4 m/s", "issue_codes": [], "implicated_roles": [], "notes": ""}, SOL, {"student_attempt": "4 m/s"}, "student"); assert pr[0]["code"] == "student_verdict_contradiction"
    st, ck, pr = V.check_verification({"status": "fail", "independent_answer": None, "issue_codes": [], "implicated_roles": [], "notes": ""}, SOL); assert pr[0]["code"] == "verifier_unattributed_fail"


def test_f4_through_the_durable_runtime_keeps_typed_semantics_and_receipts(env, tmp_path, monkeypatch):
    """M14-C durable path + M14-E semantics together: submit -> execute -> readback; the student rejection is published, tickets settle, receipts bind."""
    from m14c_provider import Provider
    from test_m14c_runtime import Stack
    env.repo.create_session("S")
    st = Stack(env, tmp_path, monkeypatch, Provider(verdict={"status": "fail", "issue_codes": ["wrong_answer"], "implicated_roles": ["solver"], "notes": "student error"}))
    req = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81 = 4.6 s", "intent": "check"}
    w = st.rt.submit("S", req, "E2", st.reserve(), st.lid); assert asyncio.run(st.rt.execute(st.rt.acquire("w", w["wf_id"])))["status"] == "completed"
    s = st.rt.status(w["wf_id"]); assert s["result"]["status"] == "completed" and "problem with your answer" in s["result"]["answer"] and s["receipts"]["terminal"] and s["tickets"][0]["status"] == "settled"
