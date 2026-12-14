"""M12 actual-model durability pilot worker. Reuses scripts/m10_worker.py (fenced durable worker, kill stages, publication fence) but the provider is the REAL endpoint
(edumas.inference.LLM through the shared ledger). Provider calls are logged S/E to an append-only file around the real call. Arms: D1 (checkpoint resume) | D0F (Codex fenced full restart:
same worker, same fence, same publication, but checkpoints are discarded on resume)."""
import argparse, asyncio, hashlib, json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "src"))
import m10_worker as W
from edumas.inference import LLM, Ledger
import edumas.executor as EX


class RealLLM:
    def __init__(self, log, kill, slow=0.0, leak=False):
        from edumas.config import Config
        cfg = Config.load(); self.log, self.kill = log, kill
        led = Ledger(Path(os.environ["EDUMAS_LEDGER_PATH"]), int(os.environ["EDUMAS_MAX_ATTEMPTS"]), int(os.environ["EDUMAS_MAX_TOKENS"]), log_path=Path(os.environ["EDUMAS_BUDGET_LOG"]))
        self.real = LLM(cfg, led)
    async def chat(self, messages, budget, **kw):
        sysm = messages[0]["content"]
        role = ("solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "single")
        used_tool = any("TOOL_RESULT" in m["content"] for m in messages)
        self.log.w(f"S {role} {os.getpid()} {time.time():.4f} tool={int(used_tool)}")
        if self.kill in ("mid_solver_call", "mid_diagnostic_call") and ((self.kill == "mid_solver_call" and role == "solver" and used_tool) or (self.kill == "mid_diagnostic_call" and role == "diagnostic")):
            t = asyncio.create_task(self.real.chat(messages, budget, **kw)); await asyncio.sleep(0.5); W.die()      # real request in flight, answer never recorded
        out = await self.real.chat(messages, budget, **kw)
        self.log.w(f"E {role} {os.getpid()} {time.time():.4f}")
        return out
    async def aclose(self): await self.real.client.aclose()


class FullRestartExecutor(EX.Executor):
    def _resume(self, state):
        r = self.repo
        for node, generation in r.q("SELECT node, MAX(generation) FROM (SELECT node,generation FROM artifacts WHERE run_id=? UNION ALL SELECT node,generation FROM wf_nodes WHERE wf_id=?) AS history GROUP BY node", (state.run_id, state.lease.wf_id)):
            state.gens[node] = generation + 1
        r.event(state.run_id, "assurance_full_restart", {"epoch": state.lease.epoch, "fresh_generations": state.gens})


W.ScriptedLLM = RealLLM
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k, d in (("db", None), ("arm", "D1"), ("sid", ""), ("wf", None), ("req", "{}"), ("wfspec", '["TUTOR", true, true]'), ("kill", ""), ("log", "/dev/null"), ("lease", 3.0), ("slow", 0.0), ("owner", None), ("run_id", "")):
        ap.add_argument("--" + k, default=d, type=type(d) if d is not None and not isinstance(d, str) else str)
    ap.add_argument("--leak", action="store_true"); a = ap.parse_args(); a.owner = a.owner or f"w{os.getpid()}"
    if a.arm == "D0F": W.Executor = FullRestartExecutor; a.arm = "D1"      # durable path, checkpoints discarded
    asyncio.run(W.main(a))
