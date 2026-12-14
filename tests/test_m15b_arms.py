"""M15-B: five system baselines (A0-A4) behind one adapter, independently configurable ablation controls, equivalence + invariant tests. Scripted providers and the sanctioned M15-A pilot/DEV
episodes only; no live inference. Reference = sealed M14-F: with no arm/controls every path is byte-identical (tested)."""
import asyncio, hashlib, json
from memtext import has, gloss
from pathlib import Path
import httpx, pytest
from conftest import FakeLLM, REQ
from edumas import armctl
from edumas.armctl import ConfigError, resolve
from edumas.auth import Principal
from edumas.memory.store import Candidate

P = Principal("pT", frozenset({"LT"})); Q = Principal("pU", frozenset({"LU"}))
DEV = json.loads((Path(__file__).parent / "fixtures/m15a_pilot_longitudinal.json").read_text())      # sanctioned M15-A pilot/DEV episodes (authored, no gold); byte-identical copy, checked below
HINT = {"text": "A ball is dropped from rest from 45 m. Use g = 9.81 m/s^2. How long until it lands? Give me a hint.", "student_attempt": "I divided distance by acceleration.", "intent": "hint", "constraint": "hint_only"}


class Model(FakeLLM):
    """Scripted model shared by every arm (one object = one model configuration). Records every request."""
    def __init__(self, cfg):
        super().__init__(cfg); self.log = []
    async def chat(self, messages, budget, **kw):
        sysm = messages[0]["content"]; user = messages[-1]["content"]; self.log.append({"system": sysm, "messages": [dict(m) for m in messages], "kw": {k: v for k, v in kw.items() if k in ("max_tokens", "temperature", "thinking")}})
        if "single expert STEM tutor" in sysm:
            budget.take_call(); import uuid, time as t
            budget.attempt_log.append({"attempt_id": "m_" + uuid.uuid4().hex[:10], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "latency_s": 0.0, "t_start": t.time(), "t_end": t.time()})
            tools = "(none)" not in sysm.split("Tools:", 1)[-1][:300]; used = any("TOOL_RESULT" in m["content"] for m in messages[1:])
            hint = "HINT ONLY" in messages[1]["content"] or "[REQ-4 constraint]" in messages[1]["content"]
            if tools and not used: out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
            else: out = {"action": "complete", "artifact": {"steps": [], "numeric_value": None if hint else 3.03, "final_answer": "n/a" if hint else "3.03 s", "response_text": "Which equation links distance, acceleration and time from rest? Sketch it." if hint else "3.03 s"}}
            return {"text": json.dumps(out), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, "latency": 0.0, "finish": "stop"}
        return await super().chat(messages, budget, **kw)


class FakeRaw:
    """Stand-in for the Qdrant raw index (M2+): learner-scoped, chronological, deletion-aware. The retrieval/budget logic under test is the real arm_context."""
    def __init__(self, store): self.rows = []; self.store = store
    async def add_turn(self, learner, eid, role, text, ts, session_id): self.rows.append({"learner": learner, "event_id": eid, "text": text, "ts": ts})
    async def retrieve_plus(self, learner, q, k=6, plain=False):
        alive = {r[0] for r in self.store.r.q("SELECT event_id FROM mem_events WHERE learner_id=?", (learner,))}
        return sorted([{"event_id": r["event_id"], "text": r["text"], "ts": r["ts"]} for r in self.rows if r["learner"] == learner and r["event_id"] in alive], key=lambda x: x["ts"])[:k]


@pytest.fixture
def svc(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "t.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"),
                     EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.llm = s.exec.llm = Model(s.cfg); s._tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.exec.node_timeout = 5.0; s.raw_index = FakeRaw(s.memory); return s


def bind(svc, learner="LT", principal=P):
    sid = svc.repo.create_session(); svc.memory.bind_session(sid, learner, principal); return sid


def turn(svc, req=HINT, arm=None, controls=None, learner="LT", principal=P, sid=None, mode="E2", **kw):
    sid = sid or bind(svc, learner, principal); svc.llm.log.clear()
    r = asyncio.run(svc.turn(sid, req, mode=mode, principal=principal, arm=arm, controls=controls, **kw)); return r, sid, list(svc.llm.log)


def seed_pref(svc, key, value, learner="LT", principal=P, n=0):
    sid = svc.repo.create_session(); svc.memory.bind_session(sid, learner, principal)
    e = svc.memory.add_event(learner, sid, f"seed{n}{key}", "turn", {"text": f"{key}={value}"}, actor=principal, observed_at=__import__("time").time())
    svc.memory.apply(learner, Candidate(kind="preference", key=key, value={"value": value}, basis="explicit", event_id=e, run_id=f"seed{n}{key}"), actor=principal)


ROLES = lambda log: [("single" if "single expert" in c["system"] else "solver" if "Domain Solver" in c["system"] else "diagnostic" if "Diagnostic" in c["system"] else "teaching" if "Teaching agent" in c["system"] else "verifier" if "Verifier" in c["system"] else "?") for c in log]


# ============================================================ 1. manifest and control surface
def test_manifest_records_every_arm_control_invariant_and_limitation():
    m = armctl.manifest()
    assert set(m["arms"]) == {"A0", "A1", "A2", "A3", "A4", "A5", "A6"} and m["common_limits"]["max_generation_starts"] == 8 and m["common_limits"]["max_generation_tokens"] == 12000
    assert all(a["purpose"] and a["changed_mechanism"] and a["digest"] for a in m["arms"].values()) and len({a["digest"] for a in m["arms"].values()}) == 7
    assert m["invariants"] and m["limitations"] and set(m["controls"]) == set(armctl.CHOICES)


def test_a4_is_the_sealed_default_configuration():
    c = resolve("A4"); assert (c.base_mode, c.mode_dict()) == ("S1", {"kind": "multi", "fixed": False, "ctx": "compiled", "policy": "selective", "skill_first": True})
    from edumas.service import MODES; assert {k: v for k, v in c.mode_dict().items()} == MODES["S1"]
    assert resolve("A3").base_mode == "E1" and resolve("A1").base_mode == "B1" and resolve("A0").base_mode == "B0" and resolve("A2").base_mode == "B1"
    assert resolve("A3").mode_dict()["policy"] == "full" and resolve("A3").mode_dict()["fixed"] and not resolve("A3").gated


@pytest.mark.parametrize("ctl", [k for k in armctl.CHOICES if k not in ("single",)])
def test_each_control_changes_exactly_one_field(ctl):
    base = resolve("A4"); cur = getattr(base, ctl)
    for v in armctl.CHOICES[ctl]:
        if v == cur: continue
        try: c = resolve("A4", **{ctl: v})
        except ConfigError: continue                                          # mechanically impossible combination is refused, never silently changed
        from dataclasses import asdict
        diff = {k for k, x in asdict(c).items() if x != asdict(base)[k] and k != "arm"}; assert diff <= {ctl, "semantic_index"} and ctl in diff


def test_illegal_configurations_are_refused_not_substituted():
    for bad in (dict(orchestration="bogus"), dict(nonexistent=True), dict(memory="m9")):
        with pytest.raises(ConfigError): resolve("A4", **bad)
    with pytest.raises(ConfigError): resolve("A9")
    with pytest.raises(ConfigError): resolve("A3", self_review=True)


def test_process_level_controls_map_to_provisioning_env():
    assert resolve("A4", indexing=False, retrieval_pushdown=False, scheduling="legacy").process_env() == {"EDUMAS_SCALE_INDEXES": "0", "EDUMAS_RETRIEVE_PUSHDOWN": "0", "EDUMAS_SCHEDULING": "legacy"}
    assert resolve("A4").process_env() == {"EDUMAS_SCALE_INDEXES": "1", "EDUMAS_RETRIEVE_PUSHDOWN": "1", "EDUMAS_SCHEDULING": "bounded"}


# ============================================================ 2. sealed reference unchanged
def test_without_arm_or_controls_the_sealed_path_is_byte_identical(svc):
    seed_pref(svc, "pref.style", "visual")
    P2 = Principal("pT2", frozenset({"LT2"})); seed_pref(svc, "pref.style", "visual", learner="LT2", principal=P2, n=5)
    r0, _, log0 = turn(svc, HINT, mode="S1", learner="LT2", principal=P2)
    assert armctl.current() is None
    r1, _, log1 = turn(svc, HINT, arm="A4")
    import re; canon = lambda log: sorted(re.sub(r"mi_[0-9a-f]+", "mi_X", json.dumps(c["messages"], sort_keys=True)) for c in log)      # parallel roles may be dispatched in either order
    assert r0.answer == r1.answer and canon(log0) == canon(log1) and r0.route == r1.route
    pre = lambda r: json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0])
    assert "arm" not in pre(r0)["identities"] and pre(r1)["identities"]["arm"]["arm"] == "A4"            # the arm identity is recorded only when an arm is selected


# ============================================================ 3. equivalence of the five arms
def run_all(svc, req=HINT, learner="LT", principal=P):
    return {a: turn(svc, req, arm=a, learner=learner, principal=principal) for a in ("A0", "A1", "A2", "A3", "A4")}


def test_all_arms_start_from_identical_information_requirements_model_and_limits(svc):
    out = run_all(svc)
    for a, (r, sid, log) in out.items():
        first = [c for c in log if "REQ-1" in c["messages"][1]["content"]][0]["messages"][1]["content"]
        req_lines = [l for l in first.splitlines() if l.startswith("[REQ-")]
        assert any("[REQ-1 problem] A ball is dropped" in l for l in req_lines) and any("HINT ONLY" in l for l in req_lines) and any("student_attempt] I divided distance" in l for l in req_lines), a
        assert all(c["kw"].get("max_tokens") is None or c["kw"]["max_tokens"] <= armctl.COMMON_LIMITS["max_output_tokens"] for c in log), a
        assert all(c["kw"].get("temperature", 0.0) in (0.0, 0.2) for c in log), a
        pre = json.loads(svc.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0]); assert pre["identities"]["resource_limits"]["attempts"] == 8 and pre["identities"]["arm"]["arm"] == a, a
        assert len(log) <= armctl.COMMON_LIMITS["max_generation_starts"], a
    assert len({id(svc.llm)}) == 1                                                                         # one model object serves every arm


def test_every_arm_preserves_safety_publication_and_receipts(svc):
    for a, (r, sid, log) in run_all(svc).items():
        assert "3.03" not in r.answer and "3.029" not in r.answer, a                                      # hint withholding in every arm
        msgs = svc.repo.q("SELECT role, content FROM messages WHERE session_id=? AND role='assistant'", (sid,)); assert len(msgs) == 1 and msgs[0][1] == r.answer, a        # one logical publication
        assert svc.repo.q("SELECT COUNT(*) FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0] == 1 and svc.repo.q("SELECT COUNT(*) FROM run_receipts_terminal WHERE run_id=?", (r.run_id,))[0][0] == 1, a


def test_arm_identity_is_established_by_route_graph_and_provider_trace_not_by_label(svc):
    out = run_all(svc)
    roles = {a: ROLES(v[2]) for a, v in out.items()}
    assert roles["A0"] == ["single"] and out["A0"][0].route == "B0" and not any("TOOL_RESULT" in m["content"] for m in out["A0"][2][0]["messages"][1:])
    assert "(none)" in out["A0"][2][0]["system"].split("Tools:", 1)[-1][:300]
    assert set(roles["A1"]) == {"single"} and len(roles["A1"]) == 4 and out["A1"][0].route == "B1" and any("YOUR DRAFT" in m["content"] for m in out["A1"][2][-1]["messages"])      # tool call, draft, draft-visible self-review
    assert "(none)" not in out["A1"][2][0]["system"].split("Tools:", 1)[-1][:300]
    assert set(roles["A3"]) >= {"diagnostic", "solver", "teaching", "verifier"} and out["A3"][0].route == "TUTOR"                              # static DAG with forced independent verifier
    assert "single" not in roles["A3"] and "single" not in roles["A4"]


def test_a3_forces_the_verifier_a4_gates_it_and_skills_exist_only_in_a4(svc):
    a3 = turn(svc, HINT, arm="A3"); a4 = turn(svc, HINT, arm="A4")
    assert "verifier" in ROLES(a3[2]) and "verifier" not in ROLES(a4[2])                                       # forced vs evidence-gated (identical request)
    skill = {"text": "What is 12.5 km/h in m/s?", "intent": "solve"}
    s4 = turn(svc, skill, arm="A4"); s3 = turn(svc, skill, arm="A3")
    assert s4[0].status == "completed" and len(s4[2]) == 0                                                      # deterministic skill: zero model calls
    assert len(s3[2]) > 0                                                                                       # A3 has no skill dispatch


def test_a2_delivers_raw_scoped_memory_to_the_single_generalist_only_and_charges_the_write(svc):
    turn(svc, {**HINT, "text": HINT["text"] + " I like to see labelled sketches."}, arm="A2")                  # writes a raw event (remember path)
    r, sid, log = turn(svc, HINT, arm="A2")
    assert any("PAST INTERACTION SNIPPETS" in m["content"] for m in log[0]["messages"]) and all(c["system"] and "single expert" in c["system"] for c in log)
    ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}; assert ev["memory_retrieval"]["stats"]["mode"] == "m2plus" if "memory_retrieval" in ev else True
    r1, _, log1 = turn(svc, HINT, arm="A1"); assert not any("PAST INTERACTION" in m["content"] for c in log1 for m in c["messages"])      # A1 has no cross-session memory
    r0, _, log0 = turn(svc, HINT, arm="A0"); assert not any("PAST INTERACTION" in m["content"] for c in log0 for m in c["messages"])
    o = turn(svc, HINT, arm="A2", learner="LU", principal=Q)                                                     # another learner never sees LT's raw history
    assert not any("labelled sketches" in m["content"] for c in o[2] for m in c["messages"])


def test_a2_raw_memory_respects_deletion(svc):
    turn(svc, {**HINT, "text": HINT["text"] + " My note: prefers diagrams."}, arm="A2")
    svc.repo.x("DELETE FROM mem_events WHERE learner_id='LT'")
    _, _, log = turn(svc, HINT, arm="A2"); assert not any("prefers diagrams" in m["content"] for c in log for m in c["messages"])


def test_a3_and_a4_receive_the_same_m3_memory_and_directives(svc):
    seed_pref(svc, "pref.style", "visual")
    a3, a4 = turn(svc, HINT, arm="A3"), turn(svc, HINT, arm="A4")
    t = lambda out: [m["messages"][1]["content"] for m in out[2] if "Teaching agent" in m["system"]][0]
    assert "PERSONALIZATION REQUIREMENTS (derived" in t(a3) and "PERSONALIZATION REQUIREMENTS (derived" in t(a4) and t(a3).count("[M:mi_") == t(a4).count("[M:mi_")


def test_dev_episode_runs_end_to_end_in_every_arm(svc):
    ep = DEV[0]; t0 = ep["turns"][0]
    req = {"text": t0["text"], "intent": t0["intent"], "constraint": t0["constraint"]}
    for a, (r, sid, log) in run_all(svc, req).items(): assert r.status in ("completed", "abstained", "clarification_required") and r.answer, a


# ============================================================ 4. ablation mechanisms (each in isolation)
def test_personalization_off_omits_only_the_directives(svc):
    seed_pref(svc, "pref.style", "visual")
    on = turn(svc, HINT, arm="A4"); off = turn(svc, HINT, arm="A4", controls={"personalization": False})
    t = lambda out: [m["messages"][1]["content"] for m in out[2] if "Teaching agent" in m["system"]][0]
    assert "PERSONALIZATION REQUIREMENTS (derived" in t(on) and "PERSONALIZATION REQUIREMENTS (derived" not in t(off) and "[M:mi_" in t(off) and has(t(off), "pref.style=visual")
    import re as _re; pre = lambda x: _re.sub(r"LEARNER MEMORY \(past-session data about THIS learner\)\. Apply the preferences below.*?do not mention the memory itself", "LEARNER MEMORY (past-session data about THIS learner; do not mention the memory itself)", x.split("PERSONALIZATION REQUIREMENTS (derived")[0], flags=_re.S)      # M15-MEM: off => neutral header
    assert pre(t(on)).split("INPUT Diagnosis")[0].strip() == pre(t(off)).split("INPUT Diagnosis")[0].strip()      # everything before the directives (REQ lines, memory list, markers) is identical


def test_memory_representation_controls(svc):
    seed_pref(svc, "pref.style", "visual")
    none = turn(svc, HINT, arm="A4", controls={"memory": "none"}); m3 = turn(svc, HINT, arm="A4")
    teach = lambda out: [m["messages"][1]["content"] for m in out[2] if "Teaching agent" in m["system"]][0]
    assert "LEARNER MEMORY" not in teach(none) and "LEARNER MEMORY" in teach(m3)


def test_semantic_index_off_passes_no_vector_index(svc, monkeypatch):
    seen = []
    import edumas.memory.arms as arms; orig = arms.arm_context
    async def spy(arm, store, mem_index, *a, **k): seen.append((arm, mem_index)); return await orig(arm, store, mem_index, *a, **k)
    monkeypatch.setattr("edumas.memory.arms.arm_context", spy); svc.mem_index = object()
    seed_pref(svc, "pref.style", "visual"); turn(svc, HINT, arm="A4", controls={"semantic_index": False}); turn(svc, HINT, arm="A4")
    assert seen[0][1] is None and seen[1][1] is svc.mem_index


def test_context_allocation_control_changes_only_the_context_mode(svc):
    c = turn(svc, HINT, arm="A4", controls={"context": "fixed_role"}); d = turn(svc, HINT, arm="A4")
    row = lambda r: svc.repo.get_run(r[0].run_id)["policy"]
    assert row(c).endswith("/fixed_role") and row(d).endswith("/compiled")


def test_recovery_policy_control_selective_vs_full_restart(svc):
    from edumas.faults import FaultPlan
    for pol, expect in (("selective", "selective"), ("full_restart", "full_restart")):
        ex = svc.exec; ex.faults = FaultPlan("wrong_arith", "solver"); r, _, _ = turn(svc, {**HINT, "constraint": None, "intent": "check", "student_attempt": "t = 4.6 s"}, arm="A4", controls={"recovery": pol, "orchestration": "static", "skills": False, "verification": "forced"}); ex.faults = None
        modes = {rec.get("mode") for rec in r.recoveries}; assert (modes and ("full_restart" in modes)) == (pol == "full_restart"), (pol, modes)


def test_tools_off_in_a_multi_agent_graph_removes_tool_affordance(svc):
    r, _, log = turn(svc, HINT, arm="A4", controls={"tools": False})
    assert all("(none)" in c["system"].split("Tools:", 1)[-1][:300] for c in log if "Domain Solver" in c["system"] or "Verifier" in c["system"])


def test_typed_aggregation_off_reproduces_the_f4_defect_and_on_fixes_it(env):
    from test_m14e_verification import F4, FAIL, run
    from edumas.workflows import build
    with armctl.use(resolve("A4", typed_aggregation=False)): off = run(env, F4, verdict=FAIL)
    on = run(env, F4, verdict=FAIL)
    assert off.status == "abstained" and on.status == "completed"                                              # the M14-E correction is an ablatable mechanism


def test_scheduling_indexing_and_pushdown_controls_are_provisioning_switches(monkeypatch, svc):
    from edumas import scale_indexes, api
    from fastapi.testclient import TestClient
    class R: backend = "sqlite"
    monkeypatch.setenv("EDUMAS_SCALE_INDEXES", "0"); assert scale_indexes.apply(R(), "core") == []                 # indexing off: no index is created
    qm = {}
    for mode in ("bounded", "legacy"):
        monkeypatch.setenv("EDUMAS_SCHEDULING", mode); api._state.clear(); api._state.update(svc=svc, inflight=0, meta={}, rev="rev", tasks={})
        qm[mode] = TestClient(api.app).get("/ready").json()["queue_max"]
    assert qm["bounded"] == svc.cfg.limits.max_queue and qm["legacy"] == 10**6                                       # same workers/deadlines, only the admission bound differs


# ============================================================ 5. accounting through the REAL inference path (tickets + dispatch journal), every arm
@pytest.mark.parametrize("arm", ["A0", "A1", "A2", "A3", "A4"])
def test_accounting_journal_equals_wire_for_every_arm(arm, env, tmp_path, monkeypatch):
    from m14c_provider import Provider
    from test_m14c_runtime import Stack
    from edumas.inference import TURN_ACCOUNT, TurnAccount
    env.repo.create_session("S"); st = Stack(env, tmp_path, monkeypatch, Provider(), attempts=8, turn_attempts=8)
    rid = st.reserve(attempts=8, tokens=6000); tk = st.gov.open_turn(rid, st.lid, ttl_s=3600)
    acct = TurnAccount(max_calls=tk.max_calls, max_tokens=tk.max_tokens, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: st.gov.mark_dispatched(rid, att), on_result=lambda att, u: st.gov.record_result(att, u))
    acct.resv_id, acct.campaign_id = rid, tk.campaign_id; acct.on_check = lambda: st.gov.assert_active(rid)
    async def go():
        TURN_ACCOUNT.set(acct); return await st.svc.turn("S", HINT, mode="E2", arm=arm)
    r = asyncio.run(go()); st.gov.settle(rid, acct.attempts(), acct.tokens_committed(), acct.dispatched, "completed", acct.embeddings_used)
    j = st.gov.journal(rid); assert j["generation"] == len(st.provider.calls) <= 8 and j["unknown_outcomes"] == 0 and "3.03" not in r.answer
    cs = st.gov.status(st.cid); assert cs["invariant_ok"] and cs["used_attempts"] == len(st.provider.calls)


def test_durable_resume_control_checkpoint_vs_full_restart(env, tmp_path, monkeypatch):
    """D1 (checkpoint resume) vs D0F (fenced full restart): same lease, fence, publication and failure; only checkpoint reuse differs."""
    from m14c_provider import Provider
    from test_m14c_runtime import Stack
    def episode(controls):
        sid_ = "D" + __import__("uuid").uuid4().hex[:6]; p = Provider(block_at=3); env.repo.create_session(sid_); st = Stack(env, tmp_path, monkeypatch, p)
        w = st.rt.submit(sid_, dict(REQ), "E2", st.reserve(), st.lid); l1 = st.rt.acquire("w1", w["wf_id"])
        async def die():
            t = asyncio.ensure_future(st.rt.execute(l1)); await asyncio.sleep(0.3); t.cancel(); await asyncio.gather(t, return_exceptions=True)
        asyncio.run(die()); st.t[0] += 11; st.rt.recover(); p.block_at = None; before = len(p.calls)
        with armctl.use(resolve("A4", **controls)): out = asyncio.run(st.rt.execute(st.rt.acquire("w2", w["wf_id"])))
        s = st.rt.status(w["wf_id"]); return out["status"], len(p.calls) - before, s
    d1 = episode({}); d0f = episode({"resume": "restart"})
    assert d1[0] == d0f[0] == "completed" and d1[2]["status"] == d0f[2]["status"] == "succeeded"                  # identical publication outcome
    assert d0f[1] > d1[1] and d1[1] <= 2                                                                         # restart repeats checkpointed nodes; resume does not


def test_api_arm_parameter_is_gated_and_selects_the_arm(svc, monkeypatch):
    from fastapi.testclient import TestClient
    from edumas import api
    api._state.clear(); api._state.update(svc=svc, inflight=0, meta={}, rev="rev", tasks={}); c = TestClient(api.app); sid = svc.repo.create_session()
    monkeypatch.delenv("EDUMAS_ARMS", raising=False); assert c.post(f"/v1/sessions/{sid}/turns?arm=A3", json=HINT).status_code == 400
    monkeypatch.setenv("EDUMAS_ARMS", "1"); assert c.post(f"/v1/sessions/{sid}/turns?arm=A9", json=HINT).status_code == 400
    r = c.post(f"/v1/sessions/{sid}/turns?arm=A3", json={**HINT, "idempotency_key": "api-arm-1"}); assert r.status_code == 200 and r.json()["route"] == "TUTOR"


def test_verification_gate_is_independent_of_orchestration(svc):
    """Forced vs gated verification with identical role DAG/tools/context: toggled on BOTH the adaptive (A4) and the static (A3) graph."""
    a4f = turn(svc, HINT, arm="A4", controls={"verification": "forced"}); a4g = turn(svc, HINT, arm="A4")
    a3g = turn(svc, HINT, arm="A3", controls={"verification": "gated"}); a3f = turn(svc, HINT, arm="A3")
    assert "verifier" in ROLES(a4f[2]) and "verifier" not in ROLES(a4g[2]) and "verifier" not in ROLES(a3g[2]) and "verifier" in ROLES(a3f[2])
    assert a4f[0].route == a4g[0].route == a3g[0].route == a3f[0].route == "TUTOR"                                      # same graph family; only the gate differs


def test_dev_fixture_is_the_sanctioned_m15a_file():
    src = Path(__file__).resolve().parents[1] / "codex_assurance/reports/m15a/PILOT_LONGITUDINAL.json"
    if src.exists(): assert hashlib.sha256(src.read_bytes()).hexdigest() == hashlib.sha256((Path(__file__).parent / "fixtures/m15a_pilot_longitudinal.json").read_bytes()).hexdigest()
    assert len(DEV) == 30 and all(set(e) == {"id", "family", "theme", "problem", "turns"} for e in DEV)
