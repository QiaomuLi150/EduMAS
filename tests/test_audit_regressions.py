"""Revision-linked regression closure for the 4 independent audit findings (NOV26-01..04) and the 9 historical defects (H1..H9).
All offline/scripted inference unless stated. Each test docstring names the finding it closes."""
import asyncio, json, subprocess, sys
from pathlib import Path
import pytest
from conftest import REQ, FakeLLM
from edumas import validators as V
from edumas.agents import run_agent
from edumas.context import build_context
from edumas.export import export_run
from edumas.faults import FaultPlan
from edumas.inference import RequestBudget
from edumas.report import unit_check
from edumas.workflows import build
from benchmarks.graders import grade_numeric

ROOT = Path(__file__).resolve().parents[1]


def run(env, wf="TUTOR", req=REQ, policy="selective", faults=None, gated=False, ctx="compiled"):
    sid = env.repo.create_session()
    return asyncio.run(env.make(faults).run(build(wf, True, gated), req, sid, policy, ctx, max_calls=14)), sid


# ---------------- NOV26-01 inference accounting ----------------
def test_nov26_01_counts_reconcile_direct_and_multiagent(env):
    """NOV26-01: request total == canonical attempts == sum of node counters == persisted inference rows; ids unique."""
    for wf, req in (("DIRECT", {"text": "q"}), ("TUTOR", REQ)):
        res, _ = run(env, wf, req)
        ex = export_run(env.repo, res.run_id)
        assert res.calls == len(res.attempts) == len(ex["inference_attempts"]) == sum(n["calls"] for n in ex["node_attempts"]) > 0
        assert ex["invariants"]["attempt_ids_unique"] and ex["invariants"]["attempt_count_reconciles"]
        assert res.latency_s >= 0 and res.service_s >= 0


def test_nov26_01_parse_retry_and_timeout_are_attempts(env):
    """NOV26-01: parse repairs and timed-out attempts are counted as attempts; timeout usage is unknown, not zero."""
    orig, n = env.llm.chat, {"i": 0}
    async def chat(messages, budget, **kw):
        n["i"] += 1
        if "Domain Solver" in messages[0]["content"] and n["i"] <= 2 and not any("INVALID" in m["content"] for m in messages):
            budget.take_call()
            budget.attempt_log.append({**(kw.get("meta") or {}), "attempt_id": f"t{n['i']}", "status": "timeout", "usage_known": False, "latency_s": 1.0})
            raise RuntimeError("llm timeout")
        return await orig(messages, budget, **kw)
    env.llm.chat = chat
    res, _ = run(env, "DIRECT", {"text": "q"})
    assert any(a["status"] == "timeout" for a in res.attempts) and res.usage_unknown >= 1
    assert res.calls == len(res.attempts)


def test_nov26_01_parse_repair_purpose():
    """NOV26-01: a non-JSON reply is a counted parse_repair attempt."""
    class L:
        def __init__(self): self.i = 0
        async def chat(self, messages, budget, **kw):
            budget.take_call(); self.i += 1
            budget.attempt_log.append({**(kw.get("meta") or {}), "attempt_id": f"p{self.i}", "status": "ok", "usage_known": True, "total_tokens": 1})
            txt = "not json" if self.i == 1 else json.dumps({"action": "complete", "artifact": {"final_answer": "5"}})
            return {"text": txt, "usage": None, "latency": 0, "finish": "stop"}
    b = RequestBudget(); r = asyncio.run(run_agent("solver", "Solution", "x", L(), b))
    assert r.kind == "complete" and [a["purpose"] for a in b.attempt_log] == ["initial", "parse_repair"] and r.calls == 2


# ---------------- NOV26-02 provenance ----------------
def test_nov26_02_edges_consumption_and_publication(env):
    """NOV26-02: parent id/hash/generation edges, consumption events and final publication refs are exported."""
    res, _ = run(env)
    ex = export_run(env.repo, res.run_id)
    teach = next(a for a in ex["artifacts"] if a["node"] == "teaching")
    parents = {e["parent_node"] for e in ex["edges"] if e["child_id"] == teach["artifact_id"]}
    assert parents == {"diagnostic", "solver", "curriculum"} and ex["invariants"]["edge_hashes_match"] and ex["invariants"]["edges_resolve"]
    cons = [e for e in ex["events"] if e["kind"] == "artifact_consumed" and e["data"]["consumer_node"] == "teaching"]
    assert len(cons) == 3 and all(c["data"]["parent_hash"] for c in cons)
    refs = ex["publication"]["data"]["artifact_refs"]
    assert {r["node"] for r in refs} == {"diagnostic", "solver", "curriculum", "teaching", "verifier"}
    assert ex["invariants"]["published_refs_all_active"]


def test_nov26_02_selective_recovery_identity_and_no_invalid_ancestor(env):
    """NOV26-02: unaffected artifacts keep identity; invalidated ancestors never appear in published refs."""
    res, _ = run(env, faults=FaultPlan("late_invalidation", "solver"))
    ex = export_run(env.repo, res.run_id)
    by = {}
    for a in ex["artifacts"]: by.setdefault(a["node"], []).append(a)
    assert len(by["diagnostic"]) == 1 and len(by["curriculum"]) == 1 and len(by["solver"]) == 2
    pub_ids = {r["artifact_id"] for r in ex["publication"]["data"]["artifact_refs"]}
    dead = {a["artifact_id"] for a in ex["artifacts"] if a["status"] in ("superseded", "rejected")}
    assert dead and not (pub_ids & dead)
    assert by["diagnostic"][0]["artifact_id"] in pub_ids
    assert any(e["kind"] == "recovery" for e in ex["events"]) and ex["invariants"]["published_refs_all_active"]


def test_nov26_02_generation_fencing_evidence(env):
    """NOV26-02/P1: timed-out attempt is cancelled with a recorded disposition and cannot publish."""
    ex_ = env.make(FaultPlan("timeout", "solver")); ex_.node_timeout = 0.5
    sid = env.repo.create_session()
    res = asyncio.run(ex_.run(build("TUTOR"), REQ, sid))
    ex = export_run(env.repo, res.run_id)
    assert any(e["kind"] == "attempt_disposition" and e["data"]["disposition"] == "cancelled" for e in ex["events"])
    assert res.status == "completed" and ex["invariants"]["published_refs_all_active"]


# ---------------- NOV26-03 verification correctness ----------------
def _wrong_model(env, expr, value):
    orig = env.llm.chat
    async def chat(messages, budget, **kw):
        out = await orig(messages, budget, **kw)
        if "Domain Solver" in messages[0]["content"] and '"complete"' in out["text"]:
            out["text"] = json.dumps({"action": "complete", "artifact": {"steps": ["model"], "checkable_expression": expr, "numeric_value": value,
                                                                           "units": "s", "final_answer": f"{value:.4g} s"}})
        return out
    env.llm.chat = chat


def test_nov26_03_wrong_model_consistent_arithmetic_vs_control(env):
    """NOV26-03: wrong physical model with consistent arithmetic is NOT described as scientifically verified; control differs only in the objective grade."""
    gold = 3.0289126640769135
    _wrong_model(env, "45/9.81", 45 / 9.81)          # wrong model (forgot sqrt(2h/g)) but arithmetic consistent
    bad, _ = run(env, "DIRECT", {"text": "A ball is dropped from rest from 45 m. Give the final numeric answer in s."})
    rep = bad.verification_report
    assert rep["computational"]["status"] == "arithmetic_consistent" and rep["verified_scientifically"] is False
    assert rep["semantic_domain"]["status"] in ("not_verified", "independent_agreement") and "not independently verified" in bad.answer
    assert grade_numeric(bad.answer.splitlines()[0], None, gold) == "incorrect"          # graded on the published response
    env.llm.chat = FakeLLM(env.cfg).chat
    good, _ = run(env, "DIRECT", {"text": "A ball is dropped from rest from 45 m. Give the final numeric answer in s."})
    assert good.verification_report["computational"]["status"] == "arithmetic_consistent" and good.verification_report["verified_scientifically"] is False
    assert grade_numeric(good.answer.splitlines()[0], None, gold) == "correct"


def test_nov26_03_report_separates_checks_and_units():
    """NOV26-03: structural / computational / unit / semantic are separate typed fields; unit mismatch is detected."""
    assert unit_check("find v. Give the final numeric answer in $\\mathrm{m} / \\mathrm{s}$.", {"units": "kg"})["status"] == "dimension_mismatch"
    assert unit_check("find v. Give the final numeric answer in $\\mathrm{m} / \\mathrm{s}$.", {"units": "km/h"})["status"] == "dimension_consistent"
    assert unit_check("find v.", {"units": "kg"})["status"] == "not_checked"


def test_nov26_03_unsupported_disagreement_no_unnecessary_abstention(env):
    """NOV26-03: tool-unsupported verifier disagreement with a machine-checked solver neither abstains nor restarts; it is recorded."""
    orig = env.llm.chat
    async def chat(messages, budget, **kw):
        out = await orig(messages, budget, **kw)
        if "Verifier" in messages[0]["content"] and "TOOL_RESULT" in messages[-1]["content"]:
            out["text"] = out["text"].replace("3.03 s", "13")
        return out
    env.llm.chat = chat
    res, _ = run(env)
    assert res.status == "completed" and not res.recoveries and not res.unresolved


# ---------------- NOV26-04 benchmark integrity ----------------
def test_nov26_04_summary_rejects_duplicate_unknown_and_keeps_unstarted(tmp_path):
    """NOV26-04: duplicate/unknown rows rejected; failed and not_started rows retained in denominators."""
    rows = [{"row_id": f"t1|{a}|r0", "task_id": "t1", "family": "solve", "arm": a, "repeat": 0} for a in ("B0", "E2")]
    plan = {"campaign_id": "c", "arms": ["B0", "E2"], "repeats": 1, "tasks": ["t1"], "rows": rows, "candidate_id": {}}
    d = tmp_path / "c"; d.mkdir(); (d / "campaign_plan.json").write_text(json.dumps(plan))
    g = {"outcome": "correct", "internal_flag": "correct"}
    base = {"campaign_id": "c", "attempted": True, "attempts_calls": 2, "prompt_tokens": 10, "completion_tokens": 5, "usage_unknown_attempts": 0, "wall_s": 1.0, "grade": g}
    out = [{**rows[0], **base}, {**rows[0], **base}, {"row_id": "ghost|B0|r0", "campaign_id": "c", **base}, {**rows[1], "campaign_id": "c", "attempted": False, "exec_status": "not_started"}]
    (d / "eval_results.jsonl").write_text("\n".join(json.dumps(x) for x in out))
    subprocess.run([sys.executable, str(ROOT / "scripts/summarize2.py"), str(d)], check=True, capture_output=True)
    m = json.loads((d / "metrics.json").read_text())
    assert m["rejected_rows"]["duplicate"] == 1 and m["rejected_rows"]["unknown"] == 1 and m["not_started_rows"] == 1 and m["planned_rows"] == 2
    assert m["fully_paired_tasks"] == 0


# ---------------- P1 hidden-label negative control ----------------
def test_p1_runtime_attribution_independent_of_hidden_label(env):
    """P1: same injected action, different hidden label => identical runtime recovery decisions."""
    outs = []
    for lab in (None, "teaching", "diagnostic"):
        res, _ = run(env, faults=FaultPlan("late_invalidation", "solver", label_override=lab))
        r = res.recoveries[0]
        outs.append((r["culprit"], r["mode"], tuple(r["invalidated"]), tuple(p["code"] for p in r["problems"])))
    assert outs[0] == outs[1] == outs[2]
    src = [p for p in (ROOT / "src/edumas").glob("*.py") if p.name != "faults.py"]
    assert not [p.name for p in src if "expected_culprit" in p.read_text() or "label_override" in p.read_text() or "from .faults" in p.read_text()]


# ---------------- nine historical defects ----------------
def test_h1_flattened_tool_args_rejected_then_repaired():
    """H1: flat tool arguments violate the strict action schema and are repaired through a counted retry."""
    from edumas.contracts import ToolCall
    with pytest.raises(Exception):
        __import__("pydantic").TypeAdapter(__import__("edumas.contracts", fromlist=["Action"]).Action).validate_python({"action": "tool_call", "tool": "calc", "expression": "1+1"})
    assert ToolCall(action="tool_call", tool="calc", arguments={"expression": "1+1"})


def test_h2_solver_context_has_only_problem():
    """H2: solver context excludes student attempt and hint constraint."""
    txt, _ = build_context("compiled", "solver", REQ, 0, [], {})
    assert REQ["text"] in txt and REQ["student_attempt"] not in txt and "HINT ONLY" not in txt


def test_h3_h4_residual_and_inconsistency():
    """H3/H4: residual-zero expression and numeric/text inconsistency are rejected."""
    assert V.check_solution({"numeric_value": 17.0, "final_answer": "17", "checkable_expression": "3*(17-4)-(2*17+5)"})[0] == "rejected"
    assert V.check_solution({"numeric_value": 72.0, "final_answer": "8 laps"})[0] == "rejected"


def test_h5_verifier_context_excludes_student_attempt():
    """H5: in TUTOR the verifier judges the candidate response; the student's attempt is not in its task block."""
    txt, _ = build_context("compiled", "verifier", REQ, 0, [], {"Intervention": {"mode": "hint", "text": "t"}})
    assert REQ["student_attempt"] not in txt and "HINT ONLY" in txt
    txt2, _ = build_context("compiled", "verifier", {**REQ, "_check": True}, 0, [], {})
    assert REQ["student_attempt"] in txt2


def test_h6_duplicate_tool_requests_reused():
    """H6: an identical repeated tool request reuses the immutable dispatcher result (flagged, not re-dispatched)."""
    class L:
        def __init__(self): self.i = 0
        async def chat(self, messages, budget, **kw):
            budget.take_call(); self.i += 1
            budget.attempt_log.append({"attempt_id": f"d{self.i}", "status": "ok", "usage_known": True, "total_tokens": 1})
            a = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "2+2"}} if self.i <= 2 else {"action": "complete", "artifact": {"final_answer": "4", "numeric_value": 4.0}}
            return {"text": json.dumps(a), "usage": None, "latency": 0, "finish": "stop"}
    r = asyncio.run(run_agent("solver", "Solution", "x", L(), RequestBudget()))
    assert [t.get("reused", False) for t in r.tool_log] == [False, True] and r.tool_log[0]["receipt_id"] == r.tool_log[1]["receipt_id"]


def test_h7_simultaneous_failures_in_one_wait_batch(env):
    """H7: two nodes failing in the same wait batch do not crash the scheduler (task-map race)."""
    class Both:
        fired = set()
        async def on_output(self, node, payload, n):
            if node in ("diagnostic", "solver") and node not in self.fired:
                self.fired.add(node); return {"garbage": 1}
            return payload
    res, _ = run(env, faults=Both())
    assert res.status == "completed"


def test_h8_h9_exist():
    """H8/H9 closure tests live in test_core.py (unsupported disagreement, late corruption attribution)."""
    src = (ROOT / "tests/test_core.py").read_text()
    assert "test_unsupported_verifier_disagreement_does_not_restart" in src and "test_late_invalidation_preserves_siblings" in src


# ---------------- M6 remediation ----------------
def test_m6_verifier_tool_cap_is_one():
    """M6: verifier may dispatch at most one tool (live cohort showed 3 follow-ups)."""
    class L:
        def __init__(self): self.i = 0
        async def chat(self, messages, budget, **kw):
            budget.take_call(); self.i += 1
            budget.attempt_log.append({"attempt_id": f"v{self.i}", "status": "ok", "usage_known": True, "total_tokens": 1})
            a = ({"action": "tool_call", "tool": "calc", "arguments": {"expression": f"{self.i}+1"}} if self.i <= 3
                 else {"action": "complete", "artifact": {"status": "pass", "independent_answer": "2"}})
            return {"text": json.dumps(a), "usage": None, "latency": 0, "finish": "stop"}
    r = asyncio.run(run_agent("verifier", "Verification", "x", L(), RequestBudget(max_calls=8)))
    assert r.kind == "complete" and sum(1 for t in r.tool_log if not t.get("reused")) == 1


def test_m6_recovery_gives_up_early_when_budget_cannot_finish(env):
    """M6: a recovery chain that cannot fit the remaining call budget is refused up front (explicit fallback, no half-finished chain)."""
    sid = env.repo.create_session()
    res = asyncio.run(env.make(FaultPlan("late_invalidation", "solver")).run(build("TUTOR"), REQ, sid, "selective", "compiled", max_calls=7))
    assert res.status == "abstained" and "recovery budget insufficient" in res.detail
    assert res.calls <= 7 and res.answer.startswith("I could not verify")


def test_m6_dependents_get_constraint_reminder_after_upstream_replacement(env):
    """M6 behaviour superseded in M6.2: dependents get a neutral upstream-replaced note (not a rejection message); see test_m62.py."""
    seen = []
    orig = env.llm.chat
    async def chat(messages, budget, **kw):
        if "Teaching agent" in messages[0]["content"]: seen.append(messages[1]["content"])
        return await orig(messages, budget, **kw)
    env.llm.chat = chat
    run(env, faults=FaultPlan("late_invalidation", "solver"))
    assert len(seen) == 2 and "PREVIOUS ATTEMPT REJECTED" not in seen[0] and "PREVIOUS ATTEMPT REJECTED" not in seen[1] and "every constraint of the original request still applies" in seen[1]


def test_m6_env_deadlines(monkeypatch):
    from edumas.service import Service
    monkeypatch.setenv("EDUMAS_DEADLINE_S", "180"); monkeypatch.setenv("EDUMAS_NODE_TIMEOUT_S", "60")
    s = Service(ledger_path=Path("/tmp/claude-1003/ledger_envtest.json"))
    assert s.cfg.limits.request_deadline_s == 180.0 and s.exec.node_timeout == 60.0
