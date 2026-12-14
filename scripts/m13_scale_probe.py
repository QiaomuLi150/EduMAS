"""M13 scalability-preparation probe (offline, scripted; deterministic): retrieval/history/turn costs vs learner population, memory volume per learner and conversation length.
  m13_scale_probe.py --backend sqlite|postgres --learners 10,100,1000 --items 6,50 --history 0,200 [--turns 20]"""
import argparse, asyncio, json, os, sys, tempfile, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
ap = argparse.ArgumentParser(); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--learners", default="10,100"); ap.add_argument("--items", default="6,50"); ap.add_argument("--history", default="0,200"); ap.add_argument("--turns", type=int, default=20); a = ap.parse_args()
T = tempfile.mkdtemp(prefix="m13scale_"); pgs = None
os.environ.update(EDUMAS_LEDGER_PATH=f"{T}/l.json", EDUMAS_BUDGET_LOG=f"{T}/l.jsonl", EDUMAS_SQLITE_PATH=f"{T}/s.sqlite", EDUMAS_SKILLS="0", EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_MEMORY_MODE="m3", EDUMAS_MAX_ATTEMPTS="10000000", EDUMAS_MAX_TOKENS="1000000000")
if a.backend == "postgres": pgs = "m13s_" + uuid.uuid4().hex[:8]; os.environ.update(EDUMAS_STATE_BACKEND="postgres", EDUMAS_PG_SCHEMA=pgs)
else: os.environ["EDUMAS_STATE_BACKEND"] = "sqlite"
from edumas import receipts; receipts.served_identity = lambda cfg: {"f": 1}
from conftest import FakeLLM, REQ
from edumas.scale import populate, population_stats
from edumas.service import Service
from edumas.memory.arms import arm_context


class Tok:
    exact = True
    def count(self, t): return len(t) // 4


async def main():
    res = []
    for L in map(int, a.learners.split(",")):
        for I in map(int, a.items.split(",")):
            for H in map(int, a.history.split(",")):
                svc = Service(); svc.exec.llm = svc.llm = FakeLLM(svc.cfg); svc._tok = Tok(); pop = populate(svc.repo, svc.memory, L, I, H, prefix=f"p{L}_{I}_{H}")
                targets = pop["learners"][:: max(1, L // a.turns)][: a.turns]; ret, hist, turn = [], [], []
                for t in targets:
                    sid2 = svc.repo.create_session(); svc.memory.bind_session(sid2, t["learner_id"], t["principal"])
                    t0 = time.perf_counter(); await arm_context("m3", svc.memory, None, None, svc._tok, t["learner_id"], sid2, {"text": "help with fractions", "intent": "hint"}, ["c1", "c2"], "r", t["principal"], budget_tokens=600); ret.append(time.perf_counter() - t0)
                    t0 = time.perf_counter(); svc.repo.history(t["session_id"]); hist.append(time.perf_counter() - t0)
                    t0 = time.perf_counter(); await svc.turn(sid2, dict(REQ), mode="escalation", principal=t["principal"]); turn.append(time.perf_counter() - t0)
                p = lambda v, q: round(sorted(v)[min(len(v) - 1, int(q * (len(v) - 1)))] * 1000, 2)
                res.append({"backend": a.backend, "learners": L, "items_per_learner": I, "history_turns": H, "populate_s": pop["seconds"], "stats": population_stats(svc.repo), "retrieval_ms": {"p50": p(ret, .5), "p95": p(ret, .95)}, "history_ms": {"p50": p(hist, .5), "p95": p(hist, .95)}, "turn_ms": {"p50": p(turn, .5), "p95": p(turn, .95)}})
                print(json.dumps(res[-1]), flush=True); await svc.close()
    return res
asyncio.run(main())
if pgs:
    from edumas.config import Config; import psycopg; c = psycopg.connect(Config.load().postgres_dsn); c.execute(f'DROP SCHEMA "{pgs}" CASCADE'); c.commit()
