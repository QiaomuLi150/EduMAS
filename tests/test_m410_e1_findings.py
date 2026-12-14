"""M4.10: fixes for findings from Codex's live E1 (codex_assurance/reports/m19a/e1). Scripted dispatch only; no inference.
B: a relay cap denial that cannot be cap-skipped terminates with one denial (no retry/recovery: the denial is deterministic).
A: the solver brief requires numeric_value to be a number written in final_answer (E1-02: '4 attendees; $60' with numeric_value 48)."""
import importlib, pytest
from edumas import agents
from edumas.validators import check_solution
from test_m444_cap_skip import CHECK, E0_03, Relay, _run
from test_m15b1_integrity import stack  # noqa: F401  (fixture)


def test_check_cap_denial_is_one_denial_and_abstains(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M420", "0")      # legacy owner policy (M4.4.4/M4.10): a CHECK never skips its verifier; the M20 typed-comparison contract is tested in test_m420_verification_contract.py
    relay = Relay(CHECK); _, _, r, j = _run(stack, CHECK, "A4", "chk410", relay)
    assert r.json()["route"] == "CHECK"
    d = r.json()
    assert d["status"] == "abstained" and "token budget" in d["answer"] and "UNVERIFIED" not in d["answer"]
    assert relay.local == ["verifier"] and j.get("terminal_receipt")
    assert not any(e["kind"] == "recovery" for e in stack.repo.events(j["run"]["run_id"]))


def test_a3_static_routes_this_check_to_tutor_cap_skip_unchanged(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M411", "0")
    relay = Relay(CHECK); _, _, r, _ = _run(stack, CHECK, "A3", "chk410a3", relay)
    d = r.json(); assert d["route"] == "TUTOR" and d["status"] == "completed" and relay.local == ["verifier"]
    assert "behind this hint NOT independently verified" in d["verification_scope"]


def test_solver_cap_denial_abstains_without_recovery(stack):
    relay = Relay(E0_03, denied="solver"); _, _, r, j = _run(stack, E0_03, "A3", "sol410", relay)
    assert r.json()["status"] == "abstained" and relay.local == ["solver"]
    assert not any(e["kind"] == "recovery" for e in stack.repo.events(j["run"]["run_id"]))


def test_rollback_restores_retry(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M420", "0")      # legacy owner policy (M4.4.4/M4.10): a CHECK never skips its verifier; the M20 typed-comparison contract is tested in test_m420_verification_contract.py
    monkeypatch.setenv("EDUMAS_M410", "0")
    relay = Relay(CHECK); _, _, r, j = _run(stack, CHECK, "A4", "chk410rb", relay)
    assert r.json()["status"] == "abstained" and len(relay.local) >= 2


def test_solve_cap_skip_unchanged(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M411", "0")
    relay = Relay(E0_03); _, _, r, _ = _run(stack, E0_03, "A3", "e0_410", relay)
    d = r.json(); assert d["status"] == "completed" and "UNVERIFIED" in d["answer"] and relay.local == ["verifier"]


def test_solver_brief_and_rollback(monkeypatch):
    assert "never an intermediate value" in agents.ROLE_BRIEF["solver"]
    monkeypatch.setenv("EDUMAS_SOLVER_BRIEF2", "0"); importlib.reload(agents)
    try: assert "intermediate value" not in agents.ROLE_BRIEF["solver"]
    finally: monkeypatch.delenv("EDUMAS_SOLVER_BRIEF2"); importlib.reload(agents)


def test_gate_still_rejects_the_e1_02_payload():
    p = {"final_answer": "4 attendees; pre-discount total = $60", "numeric_value": 48.0, "checkable_expression": "60*0.8"}
    assert check_solution(p)[0] == "rejected"
    assert check_solution({**p, "numeric_value": 4.0, "checkable_expression": "60/15"})[0] == "checks_passed"
