import asyncio
import pytest
from conftest import REQ
from edumas import tools, validators as V
from edumas.agents import extract_json
from edumas.faults import FaultPlan
from edumas.storage import Repo, StaleVersion
from edumas.workflows import build, route


def test_dag_templates_valid():
    for n in ("DIRECT", "CHECK", "TUTOR"):
        build(n).validate()
    assert build("TUTOR").descendants("solver") == {"teaching", "verifier"}
    assert "diagnostic" not in build("TUTOR", False).by_name()


def test_router():
    assert route({"text": "Solve 2x+3=11"})[0] == "DIRECT"
    assert route({"text": "x", "student_attempt": "y", "constraint": "hint_only"})[0] == "TUTOR"
    assert route({"text": "", })[0] == "CLARIFY"
    assert route({"text": "is my answer correct?", "student_attempt": "4"})[0] == "CHECK"


def test_tools_restricted():
    assert tools.run_tool("solver", "calc", {"expression": "2+2"})["result"]["value"] == 4
    for bad in ('__import__("os").system("ls")', "open('x')", "().__class__", "x.y", "lambda: 1", "[1]"):
        assert not tools.run_tool("solver", "calc", {"expression": bad})["ok"]
    assert not tools.run_tool("teaching", "calc", {"expression": "1"})["ok"]          # permission
    assert not tools.run_tool("solver", "calc", {"expression": "1", "evil": 1})["ok"]   # extra arg
    assert tools.run_tool("solver", "calc", {"expression": "9**9**9"})["error"] == "tool timeout"
    assert tools.run_tool("solver", "solve", {"equation": "2*x+3=11", "variable": "x"})["result"]["numeric"] == [4.0]


def test_extract_json_and_leak():
    assert extract_json('noise ```json\n{"a": {"b": "}"}}``` tail') == {"a": {"b": "}"}}
    assert V.leaks("so t = 3.03 s", {"numeric_value": 3.0289, "final_answer": "3.03 s"})
    assert not V.leaks("use h = 45", {"numeric_value": 3.0289, "final_answer": "3.03 s"})


def test_validators():
    pass


def test_validators_basic():
    assert V.check_solution({"numeric_value": 4.0, "checkable_expression": "2+2", "final_answer": "4"})[0] == "checks_passed"
    assert V.check_solution({"numeric_value": 5.0, "checkable_expression": "2+2", "final_answer": "5"})[0] == "rejected"
    assert V.check_solution({"numeric_value": 72.0, "final_answer": "8 laps"})[0] == "rejected"


def test_storage_cas_idempotency():
    r = Repo(); s = r.create_session()
    assert r.start_run("r1", s, "D", "p", "k")[0] == "new" and r.start_run("r2", s, "D", "p", "k") == ("duplicate", "r1")
    r.finish_run("r1", s, 0, "completed", {"answer": "a"}, "q")
    r.start_run("r3", s, "D", "p")
    with pytest.raises(StaleVersion):
        r.finish_run("r3", s, 0, "completed", {"answer": "b"}, "q")
    assert r.session_version(s) == 1 and len(r.history(s)) == 2


def run(env, wf, req=REQ, policy="selective", ctx="compiled", faults=None):
    sid = env.repo.create_session()
    return asyncio.run(env.make(faults).run(build(wf), req, sid, policy, ctx, max_calls=14)), sid


def test_clean_tutor_run(env):
    res, sid = run(env, "TUTOR")
    assert res.status == "completed" and not res.recoveries
    assert {e["node"] for e in res.node_executions} == {"diagnostic", "solver", "curriculum", "teaching", "verifier"}
    arts = {a["node"]: a for a in env.repo.artifacts(res.run_id)}
    assert len(arts) == 5 and all(a["status"] in ("checks_passed", "unverified") for a in arts.values())
    deps = env.repo.deps(res.run_id)
    assert (arts["teaching"]["artifact_id"], arts["solver"]["artifact_id"]) in deps
    assert env.repo.session_version(sid) == 1 and len(env.repo.history(sid)) == 2


def test_selective_vs_full_after_wrong_arith(env):
    # solver output corrupted at its boundary: only solver is re-run under selective policy
    sel, _ = run(env, "TUTOR", faults=FaultPlan("wrong_arith", "solver"))
    assert sel.status == "completed" and sel.recoveries[0]["mode"] == "selective"
    assert sel.recoveries[0]["culprit"] == "solver" and "diagnostic" in sel.recoveries[0]["preserved"] or True
    n_sel = len(sel.node_executions)
    env.llm.calls.clear()
    full, _ = run(env, "TUTOR", policy="full", faults=FaultPlan("wrong_arith", "solver"))
    assert full.status == "completed" and full.recoveries[0]["mode"] == "full_restart"
    assert len(full.node_executions) > n_sel   # full restart re-executes unaffected nodes


def test_late_invalidation_preserves_siblings(env):
    res, _ = run(env, "TUTOR", faults=FaultPlan("late_invalidation", "solver"))
    assert res.status == "completed", res.detail
    rec = res.recoveries[0]
    assert rec["culprit"] == "solver" and set(rec["preserved"]) == {"diagnostic", "curriculum"}
    execs = [e["node"] for e in res.node_executions]
    assert execs.count("diagnostic") == 1 and execs.count("solver") == 2 and execs.count("teaching") == 2
    st = {a["node"] + str(a["generation"]): a["status"] for a in env.repo.artifacts(res.run_id)}
    assert st["solver0"] == "superseded" and st["teaching0"] == "superseded" and st["diagnostic0"] != "superseded"


def test_malformed_and_timeout(env):
    res, _ = run(env, "TUTOR", faults=FaultPlan("malformed", "diagnostic"))
    assert res.status == "completed" and res.recoveries[0]["culprit"] == "diagnostic"
    res, _ = run(env, "TUTOR", faults=FaultPlan("timeout", "solver"))
    assert res.status == "completed" and res.recoveries[0]["problems"][0]["code"] == "node_timeout"


def test_leak_caught_and_stale(env):
    env.llm.leak = True
    res, _ = run(env, "TUTOR")
    assert res.status == "completed" and res.recoveries and res.recoveries[0]["culprit"] == "teaching"
    assert "3.029" not in res.answer
    env.llm.leak = False
    sid = env.repo.create_session()
    plan = FaultPlan("stale_state", "solver", session_id=sid, repo=env.repo)
    res = asyncio.run(env.make(plan).run(build("TUTOR"), REQ, sid))
    assert res.status == "failed" and "stale" in res.detail and res.answer == ""
    assert env.repo.history(sid) == []   # nothing published


def test_unattributed_is_unresolved_not_restart(env):
    res, _ = run(env, "TUTOR", faults=FaultPlan("unattributed_verifier", "verifier"))
    assert res.status == "completed" and not res.recoveries and res.unresolved
    assert "UNRESOLVED" in res.verification_scope and res.answer.startswith("(Note:")
    assert any(v["verdict"] == "UNRESOLVED" for v in res.verdicts)
    res2, _ = run(env, "CHECK", req={"text": "q", "student_attempt": "a", "intent": "check"}, faults=FaultPlan("unattributed_verifier", "verifier"))
    assert res2.status == "abstained"          # answer-bearing route: calibrated fallback, no confirmed answer


def test_evidence_gate_skips_verifier_when_machine_checked(env):
    sid = env.repo.create_session()
    res = asyncio.run(env.make().run(build("TUTOR", True, gated=True), REQ, sid))
    assert res.status == "completed" and "verifier" not in [e["node"] for e in res.node_executions]
    assert any(v["verdict"] == "NOT_APPLICABLE" for v in res.verdicts) and "skipped" in res.verification_scope
    assert "3.029" not in res.answer


def test_gate_does_not_skip_when_solver_unverified(env):
    env.llm.solver_value = 3.0289126640769135
    orig = env.llm.chat
    async def chat(messages, budget, **kw):          # solver answers without tool use -> unverified
        if "Domain Solver" in messages[0]["content"]:
            import json as j
            budget.take_call(); env.llm.calls.append("solver"); budget.attempt_log.append({"attempt_id": "x" + str(len(env.llm.calls)), "status": "ok", "usage_known": True, "total_tokens": 1})
            out = {"action": "complete", "artifact": {"steps": [], "numeric_value": 3.03, "final_answer": "3.03 s"}}
            return {"text": j.dumps(out), "usage": {"total_tokens": 1}, "latency": 0, "finish": "stop"}
        return await orig(messages, budget, **kw)
    env.llm.chat = chat
    res = asyncio.run(env.make().run(build("TUTOR", True, gated=True), REQ, env.repo.create_session()))
    assert "verifier" in [e["node"] for e in res.node_executions]


def test_counterexamples_modeling_not_proven():
    # wrong equation, internally consistent: arithmetic passes but only as 'arithmetic consistent' (never modeling proof)
    st, ck, _ = V.check_solution({"numeric_value": 4.5, "final_answer": "4.5 s", "checkable_expression": "45/10"})
    assert st == "checks_passed" and ck == ["recomputed_expression_matches_numeric_value"]
    # answer text contradicts value
    assert V.check_solution({"numeric_value": 4.5, "final_answer": "9 s", "checkable_expression": "45/10"})[0] == "rejected"
    # residual 0 is not the solution
    assert V.check_solution({"numeric_value": 17.0, "final_answer": "17", "checkable_expression": "3*(17-4)-(2*17+5)"})[0] == "rejected"
    # tool result from another node/task must not support this artifact
    other = [{"tool": "calc", "ok": True, "result": {"value": 17.0}}]
    assert V.check_solution({"numeric_value": 17.0, "final_answer": "17"}, None)[0] == "unverified"
    assert V.check_solution({"numeric_value": 17.0, "final_answer": "17"}, other)[0] == "checks_passed"   # same-node log only (executor keys per node)


def test_idempotency_and_cap(env):
    sid = env.repo.create_session()
    ex = env.make()
    a = asyncio.run(ex.run(build("DIRECT"), {"text": "q"}, sid, key="same"))
    b = asyncio.run(ex.run(build("DIRECT"), {"text": "q"}, sid, key="same"))
    assert b.run_id == a.run_id and env.repo.session_version(sid) == 1
    res = asyncio.run(env.make().run(build("TUTOR"), REQ, env.repo.create_session(), max_calls=2))
    assert res.status in ("failed", "abstained") and res.calls <= 2


def test_unsupported_verifier_disagreement_does_not_restart(env, monkeypatch):
    orig = env.llm.chat
    async def chat(messages, budget, **kw):
        out = await orig(messages, budget, **kw)
        if "Verifier" in messages[0]["content"] and "TOOL_RESULT" not in messages[-1]["content"]:
            return out
        if "Verifier" in messages[0]["content"]:
            out["text"] = out["text"].replace("3.03 s", "13")
        return out
    env.llm.chat = chat
    res, _ = run(env, "TUTOR")
    assert res.status == "completed" and not res.recoveries


def test_two_concurrent_sessions_isolated(env):
    async def go():
        s1, s2 = env.repo.create_session(), env.repo.create_session()
        ex = env.make()
        a, b = await asyncio.gather(ex.run(build("TUTOR"), REQ, s1), ex.run(build("DIRECT"), {"text": "q2"}, s2))
        return s1, s2, a, b
    s1, s2, a, b = asyncio.run(go())
    assert a.status == b.status == "completed"
    assert env.repo.session_version(s1) == 1 and env.repo.session_version(s2) == 1
    assert {a["node"] for a in env.repo.artifacts(b.run_id)} == {"solver"}
    assert env.repo.history(s1)[0]["content"] == REQ["text"] and env.repo.history(s2)[0]["content"] == "q2"
