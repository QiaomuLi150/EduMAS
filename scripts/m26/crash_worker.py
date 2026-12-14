"""scripts/m10_worker.py with the scripted provider replaced by the real one (same kill points; 'mid_solver_call' kills while the request is in flight)."""
import asyncio, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import m10_worker as W
from edumas.config import Config
from edumas.inference import LLM, Ledger


class RealLLM(LLM):
    def __init__(self, log, kill, slow=0.0, leak=False):
        super().__init__(Config.load(), Ledger(Path(os.environ["CRASH_LEDGER"]), 60, 10 ** 7)); self.log, self.kill = log, kill

    async def chat(self, messages, budget, *a, **k):
        solver = "Domain Solver" in messages[0]["content"]
        self.log.w(f"S {'solver' if solver else 'other'} {os.getpid()}")
        if self.kill == "mid_solver_call" and solver:
            asyncio.ensure_future(super().chat(messages, budget, *a, **k)); await asyncio.sleep(0.7); W.die()
        r = await super().chat(messages, budget, *a, **k); self.log.w(f"E {os.getpid()}"); return r


W.ScriptedLLM = RealLLM

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    for k, d in (("db", None), ("arm", "D1"), ("sid", ""), ("wf", None), ("req", "{}"), ("wfspec", '["TUTOR", true, true]'), ("kill", ""), ("log", "/dev/null"), ("lease", 1.0), ("slow", 0.0), ("owner", None), ("run_id", "")):
        ap.add_argument("--" + k, default=d, type=type(d) if d is not None and not isinstance(d, str) else str)
    ap.add_argument("--leak", action="store_true"); a = ap.parse_args(); a.owner = a.owner or f"w{os.getpid()}"
    asyncio.run(W.main(a))
