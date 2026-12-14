"""M12: topology-aware recovery validation. Verifier/validators may implicate a role that is not a node of the active workflow (CHECK has no 'teaching');
that must never raise KeyError nor invalidate arbitrary artifacts; bounded recovery or explicit abstention only. Mandatory verification is preserved."""
import asyncio, json
import pytest
from conftest import REQ, FakeLLM
from edumas.executor import Executor
from edumas.knowledge import Graph
from edumas.workflows import build

CHECK_REQ = {"text": "Compute 15% of 240.", "student_attempt": "15% of 240 is 26.", "intent": "check"}


class ImplicatingLLM(FakeLLM):
    """Verifier fails the attempt and implicates a role that does not exist in the CHECK DAG."""
    def __init__(self, cfg, roles=("teaching",), codes=("answer_leak",)): super().__init__(cfg); self.roles, self.codes = roles, codes
    async def chat(self, messages, budget, **kw):
        out = await super().chat(messages, budget, **kw)
        if "Verifier" in messages[0]["content"] and "TOOL_RESULT" in "".join(m["content"] for m in messages):
            out["text"] = json.dumps({"action": "complete", "artifact": {"status": "fail", "independent_answer": "36", "issue_codes": list(self.codes), "implicated_roles": list(self.roles), "notes": "wrong"}})
        return out


def run_check(env, roles=("teaching",), codes=("answer_leak",)):
    llm = ImplicatingLLM(env.cfg, roles, codes); ex = Executor(env.cfg, llm, env.repo, Graph(), None); ex.node_timeout = 5
    sid = env.repo.create_session(); res = asyncio.run(ex.run(build("CHECK"), CHECK_REQ, sid, policy="selective", ctx_mode="compiled")); return res, sid


def test_absent_role_does_not_raise_and_never_confirms(env):
    res, sid = run_check(env)                                  # previously: KeyError('teaching') in _recover_inner
    assert res.status in ("abstained", "failed", "clarification_required") and res.status != "completed"
    kinds = [e["kind"] for e in env.repo.events(res.run_id)]
    assert "invalid_recovery_target" in kinds and "recovery" not in kinds      # no arbitrary invalidation happened


def test_unattributed_verifier_failure_keeps_mandatory_verification(env):
    res, sid = run_check(env)
    assert any(v["node"] == "verifier" for v in res.verdicts) and not any(v["verdict"] == "PASS" for v in res.verdicts)
    assert env.repo.q("SELECT count(*) FROM artifacts WHERE run_id=? AND node='verifier'", (res.run_id,))[0][0] >= 1


def test_invalid_target_in_gate_problems_is_bounded(env):
    ex = Executor(env.cfg, FakeLLM(env.cfg), env.repo, Graph(), None); sid = env.repo.create_session()
    from edumas.executor import _State
    from edumas.inference import RequestBudget
    wf = build("DIRECT"); env.repo.start_run("r_t", sid, "DIRECT", "selective/compiled")
    S = _State(wf=wf, req=REQ, sid=sid, run_id="r_t", budget=RequestBudget(max_calls=20, deadline_s=30), policy="selective", ctx_mode="compiled", base_version=0, history=[])
    class R: status = ""; detail = ""; answer = ""
    gens0 = dict(S.gens); cont = []
    for _ in range(4):                                         # repeated recovery requests naming absent / bogus nodes
        res = R(); cont.append(ex._recover(S, [{"code": "x", "node": "teaching", "detail": "d"}, {"code": "y", "node": "no_such_node", "detail": "d"}], res))
    assert cont.count(True) <= 1 and False in cont             # at most one conservative restart, then explicit give-up
    assert S.restarts <= 1 and res.status == "abstained"
    assert all(S.gens.get(n, 0) <= 1 for n in wf.by_name())  # each real node invalidated at most once; bogus nodes never added
    assert set(S.gens) <= set(wf.by_name())


def test_valid_target_still_uses_selective_recovery(env):
    ex = Executor(env.cfg, FakeLLM(env.cfg), env.repo, Graph(), None); sid = env.repo.create_session()
    from edumas.executor import _State
    from edumas.inference import RequestBudget
    wf = build("TUTOR", True, True); env.repo.start_run("r_v", sid, "TUTOR", "selective/compiled")
    S = _State(wf=wf, req=REQ, sid=sid, run_id="r_v", budget=RequestBudget(max_calls=20, deadline_s=30), policy="selective", ctx_mode="compiled", base_version=0, history=[])
    class R: status = ""; detail = ""; answer = ""
    assert ex._recover(S, [{"code": "answer_leak", "node": "teaching", "detail": "d"}], R()) is True
    assert S.retries == {"teaching": 1} and S.gens.get("teaching") == 1 and "solver" not in S.gens


def test_obsolete_worker_recovery_with_invalid_target_is_fenced(env):
    from edumas.durable import Durable, FencedOut
    from test_m10_durable import Clock
    clk = Clock(); d = Durable(env.repo, lease_s=10.0, clock=clk); sid = env.repo.create_session()
    wf = d.submit("CHECK", CHECK_REQ, sid, "selective", "compiled", wf_args=(True, False)); a = d.acquire("A"); clk.t += 11; d.recover_expired(); b = d.acquire("B")
    row = d.get(wf); llm = ImplicatingLLM(env.cfg); ex = Executor(env.cfg, llm, env.repo, Graph(), None); ex.node_timeout = 5
    res = asyncio.run(ex.run(build("CHECK"), CHECK_REQ, sid, policy="selective", ctx_mode="compiled", run_id=row["run_id"], dur=d, lease=a))
    assert res.status == "fenced" and env.repo.session_version(sid) == 0 and d.get(wf)["epoch"] == 2 and not env.repo.q("SELECT 1 FROM messages")
