"""M12.2 offline final demonstration: existing application + scripted fixtures only (ZERO live inference / embeddings). Prints and writes reports/EDUMAS3_M12_2/final_demo.json.
Sections: 1 semantic skill routing | 2 multi-agent DAG | 3 hierarchical memory (budgeted) | 4 adaptive compute | 5 durable resume | 6 fencing + idempotent publication | 7 trace-driven discovery + controlled evaluation."""
import asyncio, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
T = tempfile.mkdtemp(prefix="m122demo_")
os.environ.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=f"{T}/s.sqlite", EDUMAS_LEDGER_PATH=f"{T}/l.json", EDUMAS_BUDGET_LOG=f"{T}/l.jsonl", EDUMAS_SKILLS="1", EDUMAS_RETRIEVAL="local_alias",
                  EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_MEMORY_MODE="m3")
from edumas import receipts
receipts.served_identity = lambda cfg: {"fixture": "scripted"}
from conftest import FakeLLM, REQ
from edumas.auth import Principal
from edumas.durable import Durable
from edumas.executor import Executor
from edumas.knowledge import Graph
from edumas.memory.store import Candidate
from edumas.service import Service
from edumas.workflows import build
OUT = {}


class Crash(BaseException): pass
class CrashAfter:
    def __init__(self, node): self.node, self.fired = node, False
    def after_node(self, S, name, repo):
        if name == self.node and not self.fired: self.fired = True; raise Crash()


async def main():
    svc = Service(); fake = FakeLLM(svc.cfg); svc.exec.llm = svc.llm = fake
    # 1 semantic skill routing (deterministic skill, zero model calls) vs fallback agent
    r1 = await svc.turn(svc.repo.create_session(), {"text": "What is 12.5 km/h in m/s?", "intent": "solve"}, mode="skill_first")
    inv = svc.repo.q("SELECT skill_id,status FROM skill_invocations WHERE run_id=?", (r1.run_id,))
    OUT["1_skill_routing"] = {"status": r1.status, "model_calls": r1.calls, "skill": inv[0][0] if inv else None, "answer": r1.answer.splitlines()[0]}
    # 2 multi-agent DAG
    sid = svc.repo.create_session(); r2 = await svc.turn(sid, dict(REQ), mode="escalation")
    OUT["2_dag"] = {"route": r2.route, "nodes": [e["node"] for e in r2.node_executions], "calls": r2.calls, "status": r2.status, "verification_scope": r2.verification_scope}
    # 3 hierarchical memory retrieval under an exact budget
    lid = "demo_learner"; pr = Principal("demo", frozenset({lid})); ms = svc.repo.create_session(); svc.memory.bind_session(ms, lid, pr)
    ev = svc.memory.add_event(lid, ms, "seed", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
    for k, v in (("pref.style", "visual"), ("pref.length", "short")): svc.memory.apply(lid, Candidate(kind="preference", key=k, value={"value": v}, basis="explicit", event_id=ev, run_id="seed", observed_at=1.0), 1.0, actor=pr)
    from edumas.memory.arms import arm_context
    class CharTok:
        exact = True
        def count(self, t): return len(t)
    ms2 = svc.repo.create_session(); svc.memory.bind_session(ms2, lid, pr)
    ctx = await arm_context("m3", svc.memory, None, None, CharTok(), lid, ms2, {"text": "help with fractions", "intent": "hint"}, [], "demo_run", pr, budget_tokens=400)
    OUT["3_memory"] = {"roles_delivered": sorted(ctx["blocks"]), "tokens_exact": ctx["stats"]["tokens_exact"], "budget": 400, "certified": ctx["stats"]["m3_budget_certified"], "token_count_kind": ctx["stats"]["token_count_kind"]}
    # 4 adaptive compute: same hint request under three policies; leaking model forces ONE selective recovery under E2
    rows = {}
    for mode in ("single_specialist", "independent_verification", "escalation"):
        fake.leak = False; rr = await svc.turn(svc.repo.create_session(), dict(REQ), mode=mode); rows[mode] = {"calls": rr.calls, "status": rr.status, "recoveries": len(rr.recoveries)}
    fake.leak = True; rl = await svc.turn(svc.repo.create_session(), dict(REQ), mode="escalation"); fake.leak = False
    rows["escalation_with_leaking_model"] = {"calls": rl.calls, "status": rl.status, "recoveries": len(rl.recoveries), "recovery_mode": rl.recoveries[0].get("mode") if rl.recoveries else None, "preserved": rl.recoveries[0].get("preserved") if rl.recoveries else None}
    OUT["4_adaptive_compute"] = rows
    # 5 + 6: durable resume, fencing, idempotent publication (scripted crash)
    d = Durable(svc.repo, lease_s=5.0); sid2 = svc.repo.create_session(); wf = d.submit("TUTOR", REQ, sid2, "selective", "compiled", wf_args=(True, True)); a = d.acquire("worker-A"); row = d.get(wf)
    ex = Executor(svc.cfg, FakeLLM(svc.cfg), svc.repo, Graph(), CrashAfter("solver")); ex.node_timeout = 5
    try: await ex.run(build("TUTOR", True, True), json.loads(row["request_json"]), sid2, policy="selective", ctx_mode="compiled", run_id=row["run_id"], dur=d, lease=a)
    except Crash: pass
    ck = [c["node"] for c in d.checkpoints(wf)]; svc.repo.x("UPDATE wf_workflows SET lease_until=0 WHERE wf_id=?", (wf,)); d.recover_expired(); b = d.acquire("worker-B")
    # obsolete worker A returns: its publication is fenced
    from edumas.durable import FencedOut
    try: svc.repo.finish_run(row["run_id"], sid2, 0, "completed", {"answer": "zombie"}, "q", in_tx=d.publish_hook(a)); fenced = False
    except FencedOut: fenced = True
    ex2 = Executor(svc.cfg, FakeLLM(svc.cfg), svc.repo, Graph(), None); ex2.node_timeout = 5
    rb = await ex2.run(build("TUTOR", True, True), json.loads(row["request_json"]), sid2, policy="selective", ctx_mode="compiled", run_id=row["run_id"], dur=d, lease=b)
    resumed = [e for e in svc.repo.events(row["run_id"]) if e["kind"] == "run_resumed"][0]["data"]
    again = svc.repo.finish_run(row["run_id"], sid2, 0, "completed", {"answer": "dup"}, "q", in_tx=lambda s: None)
    OUT["5_durable_resume"] = {"checkpoints_before_crash": ck, "restored_after_takeover": resumed["restored"], "recomputed": resumed["recompute"], "final_status": rb.status, "epoch": d.get(wf)["epoch"]}
    OUT["6_fencing_idempotency"] = {"obsolete_worker_publication_fenced": fenced, "second_publish_result": again, "assistant_messages": len(svc.repo.q("SELECT 1 FROM messages WHERE session_id=? AND role='assistant'", (sid2,))), "session_version": svc.repo.session_version(sid2)}
    await svc.close()


asyncio.run(main())
# 7 trace-driven failure discovery -> proposal -> controlled evaluation (existing ATG framework + adapter, existing evidence, no inference)
R = ROOT / "reports/EDUMAS3_M12_2/demo_trace"; R.mkdir(parents=True, exist_ok=True); atg = ROOT / "atg_trace_analysis"
if atg.exists():
    adapted = R / "m10_atg.jsonl"
    subprocess.run([sys.executable, str(ROOT / "scripts/m11_export_adapter.py"), "--kind", "m10", "--src", str(ROOT / "reports/EDUMAS3_M10/failure_injection/rows.jsonl"), "--candidate", "candidate-edumas3-m10", "--config", "scripted_sqlite", "--scope", "infra", "--out", str(adapted), "--validate"], check=True, capture_output=True)
    a = subprocess.run([sys.executable, "-B", "-m", "trace_analysis", "analyze-path", str(adapted), "--cohort", "m10", "--candidate", "candidate-edumas3-m10", "--config", "cfg", "--scope", "infra", "--out-dir", str(R), "--stem", "analysis"], cwd=atg, capture_output=True, text=True)
    rp = subprocess.run([sys.executable, "-B", "-m", "trace_analysis", "replay", "--inputs", "fixtures/replay_inputs.json", "--baseline", "fixtures/replay_baseline.json", "--candidate", "fixtures/replay_candidate.json", "--out-dir", str(R), "--stem", "replay"], cwd=atg, capture_output=True, text=True)
    rep = json.load(open(R / "replay.json")) if (R / "replay.json").exists() else {}
    OUT["7_trace_driven"] = {"analysis": json.loads(a.stdout.strip().splitlines()[-1]) if a.stdout.strip() else a.stderr[-200:], "controlled_replay_gate_readiness": rep.get("gate_readiness"), "note": "evaluation fixtures are ATG's replay envelopes; promotion/assurance/owner steps stay human"}
(ROOT / "reports/EDUMAS3_M12_2").mkdir(parents=True, exist_ok=True); (ROOT / "reports/EDUMAS3_M12_2/final_demo.json").write_text(json.dumps(OUT, indent=1, default=str)); print(json.dumps(OUT, indent=1, default=str))
