"""M20 verification contract: mandatory vs optional verification, resource-aware (local deterministic denial is not a transient failure), validator false-rejection, hygiene. Scripted dispatch only."""
import pytest
from edumas import hygiene
from edumas.validators import check_solution
from test_m444_cap_skip import CHECK, E0_03, Relay, _run
from test_m15b1_integrity import stack  # noqa: F401  (fixture)


def test_check_with_typed_comparison_does_not_abstain_when_the_optional_verifier_is_cap_denied(stack):
    relay = Relay(CHECK); _, _, r, j = _run(stack, CHECK, "A4", "chk420", relay)
    d = r.json()
    assert d["status"] == "completed" and relay.local == ["verifier"] and j.get("terminal_receipt")
    assert "independent second check was run" in d["answer"] and "independent model check not run" in d["verification_scope"]
    assert not any(e["kind"] == "recovery" for e in stack.repo.events(j["run"]["run_id"]))      # a deterministic denial is not retried or recovered
    assert any(e["kind"] == "node_skipped" and e["data"].get("reason") == "cap_denied" for e in stack.repo.events(j["run"]["run_id"]))


def test_forced_verification_still_never_publishes_without_the_verifier(stack, monkeypatch):
    # A3 forces the independent verifier (owner decision M4.11): the typed-comparison contract applies to gated verification only.
    relay = Relay(CHECK); _, _, r, _ = _run(stack, CHECK, "A3", "chk420f", relay)
    assert r.json()["status"] != "completed" or "UNVERIFIED" not in r.json()["answer"]


def test_rollback_restores_the_abstention(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M420", "0")
    relay = Relay(CHECK); _, _, r, _ = _run(stack, CHECK, "A4", "chk420rb", relay)
    assert r.json()["status"] == "abstained"


@pytest.mark.parametrize("fa,nv", [("The claim is false: the 6 cm by 6 cm rectangle has area 36 cm^2 but 5 by 7 has area 35 cm^2", 1.0), ("No, 12 is not prime", 0.0), ("Incorrect: 7 x 8 = 56", 1.0)])
def test_qualitative_verdict_with_a_flag_is_not_an_arithmetic_contradiction(fa, nv):
    st, codes, probs = check_solution({"final_answer": fa, "numeric_value": nv, "checkable_expression": None})
    assert st == "unverified" and probs == [] and codes == ["qualitative_verdict_not_numeric"]


@pytest.mark.parametrize("fa,nv", [("x = 5", 4.0), ("False, the answer is 12", 7.0), ("The claim is false: area is 36", 5.0)])
def test_real_numeric_contradictions_are_still_rejected(fa, nv):
    assert check_solution({"final_answer": fa, "numeric_value": nv, "checkable_expression": None})[0] == "rejected"


def test_hygiene_strips_tool_echoes_and_third_person_verifier_notes_but_keeps_mathematics():
    steps = ["3x + 6 = 48", "calc(31) returned 31.0", "x = 14", "solve(3*x+6=48) => 14"]
    assert hygiene.clean_steps(steps) == ["3x + 6 = 48", "x = 14"]
    notes = "Candidate correctly identifies x=5 as the correct answer and verifies by substitution; student's x=4 is indeed wrong. Substituting x = 5 gives 4(2*5-3) = 28."
    assert hygiene.student_notes(notes) == "Substituting x = 5 gives 4(2*5-3) = 28."
    assert hygiene.student_notes("An independent check found a mismatch. Recheck the second step.") == "Recheck the second step."


def test_hygiene_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M420", "0")
    assert hygiene.clean_steps(["calc(1) returned 1.0"]) == ["calc(1) returned 1.0"] and hygiene.student_notes("Candidate is right.") == "Candidate is right."
