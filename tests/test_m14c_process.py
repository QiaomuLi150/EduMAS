"""M14-C: REAL process death. A worker OS process is SIGKILLed while a provider request is in flight; a second worker process recovers the workflow after lease expiry and completes it.
SQLite file database (isolated), scripted provider only.

M28-R: the first worker holds a LONG lease (it can never be fenced before the kill point, however loaded the host is) and the second worker's clock is advanced past the dead worker's lease and ticket,
instead of the test sleeping for a 1 s lease. The earlier version gave the first worker a 1 s lease; on a loaded host (load average about 180) the lease expired before the third provider request in about a third of the
runs, the worker correctly fenced itself and exited 0, and the assertion for the SIGKILL failed. That was test timing, not a recovery defect. The process is still really killed, mid-request, by the provider."""
import json, os, subprocess, sys, time
from pathlib import Path
import pytest
from conftest import REQ
ROOT = Path(__file__).resolve().parents[1]
LEASE = "60"; SKEW = "300"      # a lease far longer than any scheduling delay; a clock skew beyond the lease and the 4 x lease ticket TTL


def run(args, env, timeout=60):
    return subprocess.run([sys.executable, "-B", str(ROOT / "tests" / "m14c_worker.py"), *args], capture_output=True, text=True, timeout=timeout, env=env, cwd=ROOT)


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_sigkill_midrequest_then_second_process_recovers_and_reads_back(tmp_path, monkeypatch, backend):
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.runtime import DurableRuntime
    from edumas.service import Service
    from edumas.storage import Repo
    db = str(tmp_path / "s.db"); led = str(tmp_path / "led.json"); log = str(tmp_path / "calls.log"); monkeypatch.setenv("EDUMAS_BUDGET_LOG", str(tmp_path / "b.jsonl"))
    env = {**os.environ, "EDUMAS_BUDGET_LOG": str(tmp_path / "b.jsonl"), "EDUMAS_SOURCE_REVISION": os.environ["EDUMAS_SOURCE_REVISION"], "EDUMAS_STATE_BACKEND": "sqlite"}
    dsn = os.environ.get("EDUMAS_TEST_PG_DSN"); sch = None; dbargs = ["--sqlite", db]
    if backend == "postgres":
        if not dsn: pytest.skip("EDUMAS_TEST_PG_DSN not set")
        import uuid; sch = "m14c_" + uuid.uuid4().hex[:8]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", sch); env.update(EDUMAS_PG_SCHEMA=sch, EDUMAS_POSTGRES_DSN=dsn, EDUMAS_DATABASE_URL=dsn); dbargs = ["--pg"]
    repo = Repo("postgres", dsn=dsn) if sch else Repo("sqlite", db)
    try: _body(tmp_path, env, repo, db, led, log, dbargs)
    finally:
        if sch: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); repo.conn.commit(); repo.conn.close()


def _body(tmp_path, env, repo, db, led, log, dbargs):
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.runtime import DurableRuntime
    from edumas.service import Service
    repo.create_session("S"); cfg = Config.load(); svc = Service(cfg=cfg, repo=repo, ledger_path=Path(led)); gov = Governor(repo, running_candidate="c")
    gov.create_campaign("camp", "c", 100, 10**6, max_embeddings=10, max_concurrent=5, turn_max_attempts=12, turn_max_tokens=6000); lid = gov.acquire_lease("camp", "c", "h", ttl_s=10**6)
    rid = list(gov.reserve_group("camp", lid, "g", {"a": {"attempts": 12, "tokens": 6000, "embeddings": 2}}, ttl_s=3600).values())[0]
    rt = DurableRuntime(svc, gov, lease_s=float(LEASE), ticket_ttl_s=4 * float(LEASE)); w = rt.submit("S", dict(REQ), "E2", rid, lid)
    common = [*dbargs, "--ledger", led, "--log", log, "--lease", LEASE, "--wf", w["wf_id"]]
    p1 = run(common + ["--kill-at", "3", "--owner", "w1"], env); assert p1.returncode == -9, (p1.returncode, p1.stderr[-400:])                 # SIGKILL at the 3rd provider request
    s = rt.status(w["wf_id"]); assert s["status"] == "running" and s["tickets"][0]["status"] == "active" and s["tickets"][0]["dispatches"]["generation"] == 3       # death left the ticket open and the journal durable
    assert rt.acquire("early", w["wf_id"]) is None                                                                                          # lease still valid: nobody may steal it
    p2 = run(common + ["--owner", "w2", "--clock-skew", SKEW], env)                                                                         # for w2 the lease AND the ticket TTL (4 x lease) of the dead worker have expired; no sleeping
    assert p2.returncode == 0, p2.stderr[-600:]; assert json.loads(p2.stdout.strip().splitlines()[-1])["done"][0]["status"] == "completed"
    s = rt.status(w["wf_id"]); assert s["status"] == "succeeded" and s["result"]["status"] == "completed" and s["epoch"] == 2
    assert [t["status"] for t in s["tickets"]] == ["interrupted_charged", "settled"] and sum(t["charged_attempts"] for t in s["tickets"]) == len(Path(log).read_text().splitlines())      # every provider request (both processes) charged exactly once
    pids = {l.split()[0] for l in Path(log).read_text().splitlines()}; assert len(pids) == 2
    cs = gov.status("camp"); assert cs["invariant_ok"] and cs["reserved_attempts"] == 0
    assert s["receipts"]["pre"] and s["receipts"]["terminal"]
