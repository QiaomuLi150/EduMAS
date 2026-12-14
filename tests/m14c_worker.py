#!/usr/bin/env python
"""M14-C durable worker process (scripted provider ONLY; never contacts a model). One OS process = one worker: recover -> acquire -> execute until no queued work.
  tests/m14c_worker.py --sqlite DB | --pg  [--kill-at N] [--clock-skew SEC] [--log FILE] [--owner NAME] [--lease SEC] [--wf WF] [--candidate C]
Used by tests/test_m14c_process.py (SIGKILL mid-request, restart, readback). The production worker is the API's EDUMAS_DURABLE_WORKER loop; both call DurableRuntime.execute."""
import argparse, asyncio, json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import httpx
from edumas.admission import Governor
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.runtime import DurableRuntime
from edumas.service import Service
from edumas.storage import Repo
from m14c_provider import Provider


async def main(a):
    cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.request_deadline_s = 60
    repo = Repo("sqlite", a.sqlite) if a.sqlite else Repo("postgres", dsn=cfg.postgres_dsn)
    svc = Service(cfg=cfg, repo=repo, ledger_path=Path(a.ledger)); llm = LLM(cfg, Ledger(Path(a.ledger + ".w"), 10**4, 10**8))
    log = os.open(a.log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644) if a.log else None
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(Provider(kill_at=a.kill_at, log=log))); llm.input_counter = lambda m: 100
    llm.embed_sink = lambda ev: repo.record_embedding(svc._cur_run["id"], ev); svc.llm = llm; svc.exec.llm = llm
    clock = (lambda: time.time() + a.clock_skew) if a.clock_skew else None      # test hook: this worker believes it is later than it is, so leases and tickets of a dead worker are already expired for it (no wall-clock wait)
    rt = DurableRuntime(svc, Governor(repo, running_candidate=a.candidate, **({"clock": clock} if clock else {})), lease_s=a.lease, ticket_ttl_s=a.lease * 4, clock=clock); done = []
    deadline = time.time() + a.wait
    while True:
        rt.recover()
        lease = rt.acquire(a.owner or f"w{os.getpid()}", a.wf)
        if lease is None:
            if a.wf is None and not done and time.time() < deadline: await asyncio.sleep(0.2); continue
            break
        done.append(await rt.execute(lease))
        if a.wf: break
    print(json.dumps({"pid": os.getpid(), "done": done})); await svc.close()

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--sqlite"); ap.add_argument("--pg", action="store_true"); ap.add_argument("--kill-at", type=int, default=None); ap.add_argument("--log"); ap.add_argument("--owner")
    ap.add_argument("--lease", type=float, default=1.0); ap.add_argument("--wf"); ap.add_argument("--candidate", default="c"); ap.add_argument("--ledger", default="/tmp/m14c_ledger.json"); ap.add_argument("--wait", type=float, default=0.0); ap.add_argument("--clock-skew", type=float, default=0.0)
    asyncio.run(main(ap.parse_args()))
