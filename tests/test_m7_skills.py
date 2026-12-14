import asyncio
from conftest import REQ
from edumas.faults import FaultPlan
from edumas.skills import Registry
from edumas.workflows import build

EQ = {"text": "Solve 3(x - 4) = 2x + 5.", "intent": "solve"}
CV = {"text": "Convert 72 km/h to m/s.", "intent": "solve"}


def mk(env, faults=None, skills=True):
    ex = env.make(faults)
    if skills:
        ex.skills = Registry(); env.repo.migrate_skills()
    return ex


def go(env, req, wf="DIRECT", faults=None, skills=True, policy="selective"):
    sid = env.repo.create_session()
    return asyncio.run(mk(env, faults, skills).run(build(wf), req, sid, policy, "compiled", max_calls=14))


def invs(env, run_id):
    return env.repo.q("SELECT skill_id, mode, status, llm_attempts, tool_calls, output_artifact_id, final_status, fallback_reason FROM skill_invocations WHERE run_id=?", (run_id,))


def test_skills_off_is_m62_path(env):
    r = go(env, EQ, skills=False)
    assert r.status == "completed" and env.llm.calls.count("solver") >= 1
    assert env.repo.q("SELECT 1 FROM schema_migrations_app WHERE version='004_skills'") == []


def test_equation_skill_zero_llm_and_lineage(env):
    r = go(env, EQ)
    assert r.status == "completed" and env.llm.calls == [] and r.calls == 0
    assert "17" in r.answer
    row = invs(env, r.run_id)[0]
    assert row[:3] == ("symbolic_equation_solve", "deterministic", "applied") and row[3] == 0 and row[4] == 2 and row[6] == "ok"
    arts = {a["artifact_id"]: a for a in env.repo.artifacts(r.run_id)}
    assert row[5] in arts and arts[row[5]]["status"] == "checks_passed"


def test_unit_skill(env):
    r = go(env, CV)
    assert r.status == "completed" and env.llm.calls == [] and "20" in r.answer
    assert invs(env, r.run_id)[0][0] == "unit_conversion"


def test_fallback_when_not_applicable_is_recorded(env):
    for req in [REQ, {"text": "Solve 2x^2 - 8 = 0", "intent": "solve"}, {"text": "Convert 3 kg to meters", "intent": "solve"}]:
        env.llm.calls.clear()
        r = go(env, req, wf="DIRECT")
        row = invs(env, r.run_id)[0]
        assert row[0] == "solver_general" and row[2] == "fallback_to_agent" and row[3] >= 1 and row[7], row
        assert "solver" in env.llm.calls


def test_hint_only_and_attempt_requests_never_use_deterministic_skill(env):
    r = go(env, {**EQ, "student_attempt": "x=5", "constraint": "hint_only", "intent": "hint"}, wf="TUTOR")
    assert all(i[0] != "symbolic_equation_solve" for i in invs(env, r.run_id)) and "solver" in env.llm.calls


def test_tutor_skill_records_for_every_node(env):
    r = go(env, REQ, wf="TUTOR")
    ids = {i[0] for i in invs(env, r.run_id)}
    assert {"misconception_diagnosis", "concept_graph_navigation", "solver_general", "constraint_hint", "solution_verification"} <= ids


def test_recovery_with_deterministic_skill_under_fault(env):
    r = go(env, EQ, faults=FaultPlan("wrong_arith", "solver"))
    assert r.status == "completed" and r.recoveries and r.recoveries[0]["mode"] == "selective" and "17" in r.answer
    rows = invs(env, r.run_id)
    assert [x[6] for x in rows] == ["fail", "ok"] and all(x[0] == "symbolic_equation_solve" for x in rows) and env.llm.calls == []
    arts = env.repo.artifacts(r.run_id)
    assert sorted(a["status"] for a in arts if a["node"] == "solver") == ["checks_passed", "rejected"] or sorted(a["status"] for a in arts if a["node"] == "solver") == ["checks_passed", "superseded"]


def test_catalog_is_compact_and_detail_loaded_on_demand():
    R = Registry()
    assert len(R.catalog()) < 1800 and "instructions" not in R.catalog()
    assert R.load("unit_conversion").instructions
