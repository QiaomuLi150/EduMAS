"""M10 failure-injection worker (scripted provider, REAL process death). One OS process = one worker.
  m10_worker.py --db DB --arm D0|D1 --sid S [--wf WF] [--req JSON] [--kill STAGE] [--log FILE] [--lease SEC] [--slow SEC] [--leak]
Provider calls are appended (O_APPEND, fsync) to --log BEFORE and AFTER every call, so counts survive SIGKILL."""
import argparse, asyncio, hashlib, json, os, signal, sys, time, uuid
from contextlib import contextmanager
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.config import Config
from edumas.executor import Executor
from edumas.knowledge import Graph
from edumas.storage import Repo
from edumas.durable import Durable
from edumas.workflows import build


def die():   # genuine, unannounced process death: no finally blocks, no atexit, no flush
    os.kill(os.getpid(), signal.SIGKILL)


class LogFile:
    def __init__(self, p): self.fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    def w(self, s): os.write(self.fd, (s + "\n").encode()); os.fsync(self.fd)


class ScriptedLLM:
    """Deterministic scripted provider (never live evidence). Same behaviour as tests/conftest.FakeLLM, plus durable call log and kill points."""
    def __init__(self, log, kill, slow=0.0, leak=False, stop_after=None):
        self.log, self.kill, self.slow, self.leak, self.n = log, kill, slow, leak, 0
    async def chat(self, messages, budget, max_tokens=None, temperature=0.0, tag="", thinking=False, json_mode=True, meta=None):
        budget.take_call(); sysm, user = messages[0]["content"], messages[-1]["content"]
        role = ("solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "single")
        used_tool = any("TOOL_RESULT" in m["content"] for m in messages); self.n += 1
        attempt = {"attempt_id": "sc_" + uuid.uuid4().hex[:10], **(meta or {}), "status": "ok", "usage_known": True,
                   "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                   "latency_s": 0.0, "t_start": time.time(), "t_end": time.time()}
        budget.reserve_attempt(attempt, hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest())
        if self.kill == "before_provider":
            die()
        budget.invocation_started(attempt["attempt_id"])
        self.log.w(f"S {role} {os.getpid()} {time.time():.4f} tool={int(used_tool)}")
        budget.attempt_log.append(attempt)
        if self.slow: await asyncio.sleep(self.slow)
        if self.kill == "mid_solver_call" and role == "solver" and used_tool: die()      # request sent, answer never recorded
        if self.kill == "freeze_mid_solver" and role == "solver" and used_tool: os.kill(os.getpid(), signal.SIGSTOP)   # process frozen outside any transaction; continues after SIGCONT
        if self.kill == "mid_diagnostic_call" and role == "diagnostic": die()
        if role in ("solver", "verifier", "single") and not used_tool:
            out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
        elif role == "solver":
            out = {"action": "complete", "artifact": {"steps": ["t=sqrt(2h/g)"], "checkable_expression": "sqrt(2*45/9.81)", "numeric_value": 3.0289126640769135, "units": "s", "final_answer": "3.029 s"}}
        elif role == "diagnostic":
            out = {"action": "complete", "artifact": {"evidence": ["student wrote x"], "misconception": "forgot to distribute", "predicted_error": "x=9", "uncertainty": "low"}}
        elif role == "teaching":
            txt = "The answer is 3.029 s." if self.leak and "PREVIOUS ATTEMPT" not in user else "Re-check how you expand the bracket."
            out = {"action": "complete", "artifact": {"mode": "hint", "text": txt, "concept_refs": ["alg.distribute"]}}
        elif role == "verifier":
            out = {"action": "complete", "artifact": {"status": "pass", "independent_answer": "3.03 s", "issue_codes": [], "implicated_roles": [], "notes": "ok"}}
        else:
            out = {"action": "complete", "artifact": {"steps": [], "numeric_value": 3.03, "final_answer": "3.03 s", "response_text": "3.03 s"}}
        self.log.w(f"E {role} {os.getpid()} {time.time():.4f}")
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        if self.kill == "after_provider_before_journal":
            die()
        budget.response_received(attempt["attempt_id"], usage=usage)
        if self.kill == "after_provider_journal":
            die()
        return {"text": json.dumps(out), "usage": usage, "latency": 0.0, "finish": "stop"}
    async def aclose(self): pass


class Faults:
    def __init__(self, kill): self.kill = kill
    def after_node(self, S, name, repo):
        if self.kill == f"post_{name}_commit": die()
        if self.kill == "post_solver_curriculum" and name in ("solver", "curriculum") and "solver" in S.results and "curriculum" in S.results: die()


async def main(a):
    cfg = Config.load(); cfg.limits.request_deadline_s = float(os.environ.get("M12_DEADLINE", 60))
    repo = Repo("sqlite", a.db); log = LogFile(a.log); llm = ScriptedLLM(log, a.kill, a.slow, a.leak)
    ex = Executor(cfg, llm, repo, Graph(), Faults(a.kill)); ex.node_timeout = float(os.environ.get("M12_NODE_TIMEOUT", 30.0))
    kill_after_commit = False
    original_tx = repo.tx

    @contextmanager
    def tx():
        outer = not getattr(repo, "_intx", False)
        with original_tx():
            yield
        if outer and kill_after_commit:
            die()

    repo.tx = tx
    if a.kill in ("pre_publish", "post_publish"):
        orig = repo.finish_run

        def finish(*args, **kwargs):
            nonlocal kill_after_commit
            if a.kill == "pre_publish":
                die()
            outcome = orig(*args, **kwargs)
            if a.arm == "D0":
                die()
            kill_after_commit = True
            return outcome

        repo.finish_run = finish
    if a.kill == "during_recovery":
        event = repo.event

        def record(run_id, kind, data):
            nonlocal kill_after_commit
            event(run_id, kind, data)
            if kind == "recovery":
                if a.arm == "D0":
                    die()
                kill_after_commit = True

        repo.event = record
    if a.arm == "D0":
        req = json.loads(a.req); wf = build(*json.loads(a.wfspec))
        r = await ex.run(wf, req, a.sid, policy="selective", ctx_mode="compiled", run_id=a.run_id or None)
        print(json.dumps({"status": r.status, "run_id": r.run_id})); return
    dur = Durable(repo, lease_s=a.lease); row = None
    lease = dur.acquire(a.owner, a.wf)
    if lease is None: print(json.dumps({"status": "no_lease"})); return
    if a.kill == "before_run_creation":
        die()
    row = dur.get(lease.wf_id); wfspec = json.loads(row["workflow"]); wf = build(*wfspec)
    stop = asyncio.Event()
    async def hb():
        while not stop.is_set():
            await asyncio.sleep(a.lease / 3)
            if not dur.heartbeat(lease): print("HB_FENCED", flush=True); task.cancel(); return
    task = asyncio.create_task(ex.run(wf, json.loads(row["request_json"]), row["session_id"], policy=row["policy"], ctx_mode=row["ctx_mode"], run_id=row["run_id"], dur=dur, lease=lease))
    h = asyncio.create_task(hb())
    try:
        r = await task; res = {"status": r.status, "run_id": r.run_id, "epoch": lease.epoch, "detail": r.detail}
    except asyncio.CancelledError:
        res = {"status": "cancelled_fenced", "epoch": lease.epoch}
    stop.set(); h.cancel(); print(json.dumps(res))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k, d in (("db", None), ("arm", "D1"), ("sid", ""), ("wf", None), ("req", "{}"), ("wfspec", '["TUTOR", true, true]'), ("kill", ""), ("log", "/dev/null"), ("lease", 1.0), ("slow", 0.0), ("owner", None), ("run_id", "")):
        ap.add_argument("--" + k, default=d, type=type(d) if d is not None and not isinstance(d, str) else str)
    ap.add_argument("--leak", action="store_true"); a = ap.parse_args(); a.owner = a.owner or f"w{os.getpid()}"
    asyncio.run(main(a))
