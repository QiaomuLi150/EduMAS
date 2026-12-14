"""M28-F (campaign FR): crash and change recovery of a durable CALCULUS turn with the real model, at the FINAL DEFAULT (EDUMAS_PEDAGOGY unset = the code default of the revision under test). Four cases, one offer each, booked against campaign FR (scripts/m28/meter.py).
Same cases and pass rules as M26-D and M28-D (evidence/m26f/d, evidence/m28/d); the earlier real-model runs were at p3, this one is at the shipped default. Its own ledger is a sub-allocation (30 starts, 60,000 tokens); afterwards its use is booked into FR so that the browser run and this one share the FR ceilings.
Pass rules, fixed before the run:
 1. kill:   the worker process is SIGKILLed while the model is generating; a second process finishes it. Exactly one reply, one recorded answer, one delivered strategy.
 2. change: the course preference is corrected while the model is generating. The turn is replanned once and exactly one reply is published.
 3. delete: the learner deletes the interaction while the model is generating. Nothing is published.
 4. zombie: the worker is frozen (SIGSTOP) past its lease, a second process finishes, the first is resumed. Still exactly one reply.
usage: python scripts/m28/recovery_real.py [--rehearse]      (--rehearse: scripted slow provider, own ledger, no offers, no model)"""
from __future__ import annotations
import asyncio, fcntl, json, os, signal, subprocess, sys, tempfile, time, uuid
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "tests"))
ROOT = HERE.parents[1]; sys.path.insert(0, str(ROOT / "src"))
REHEARSE = "--rehearse" in sys.argv
TMP = Path(tempfile.mkdtemp(prefix="m28fr_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "d.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_PEDAGOGY", "EDUMAS_QUESTION_FIRST", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE"): os.environ.pop(k, None)      # the product defaults
from edumas.config import Config
from edumas.inference import LLM, Ledger
from meter import AUTHORIZATION_F as AUTHORIZATION, CEIL, Meter


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)


class D:
    """What the checks share: configuration, the committed-token ledger and the offer meter (every offer is booked before it starts)."""
    ROOT = ROOT; Config = Config; OUT = ROOT / "results" / "m28" / "fr_recovery"
    OUT.mkdir(parents=True, exist_ok=True)
    ledger = Commitments(OUT / "ledger.json", 30, 60_000)

    @staticmethod
    def take(): Meter("FR").take(offers=1)


os.environ.update(EDUMAS_MEMORY_MODE="m3")
from edumas.admission import Governor
from edumas.auth import Principal
from edumas.edu.curriculum import Curriculum
from edumas.inference import LLM, Ledger
from edumas.memory.lifecycle import MemoryLifecycle
from edumas.runtime import DurableRuntime
from edumas.service import Service
from edumas.storage import Repo

LEASE_S = 6.0; ITEM = "C-P1"; LEARNER = "L_rec"; PR = Principal("p_rec", frozenset({LEARNER}))
CTL = {"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p"}


def stack(work: Path):
    cfg = D.Config.load(); cfg.limits.request_deadline_s = 120
    repo = Repo("sqlite", str(work / "s.sqlite")); svc = Service(cfg=cfg, repo=repo, ledger_path=work / "svc_ledger.json")
    if REHEARSE:
        import httpx
        from m14c_provider import Provider
        inner = Provider()
        async def slow(request): await asyncio.sleep(2.0); return await inner(request)
        llm = LLM(cfg, Ledger(work / "led.json", 100, 10 ** 7)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(slow)); llm.input_counter = lambda m: 100
    else: llm = LLM(cfg, D.ledger)
    llm.embed_sink = lambda ev: repo.record_embedding(svc._cur_run["id"], ev); svc.llm = llm; svc.exec.llm = llm
    return svc, DurableRuntime(svc, Governor(repo, running_candidate="c"), lease_s=LEASE_S, ticket_ttl_s=300), llm


def starts(llm) -> int:
    p = llm.ledger.path; return json.loads(p.read_text())["attempts"] if p.exists() else 0


async def worker(work: Path, wf: str, owner: str):
    svc, rt, _ = stack(work); rt.recover(); lease = rt.acquire(owner, wf)
    try: r = await rt.execute(lease) if lease else {"status": "nothing_to_do"}
    except Exception as e: r = {"status": "error", "detail": type(e).__name__}
    print("RESULT " + json.dumps({"status": r.get("status"), "detail": str(r.get("detail", ""))[:200]}), flush=True)


def child(work, wf, owner):
    return subprocess.Popen([sys.executable, __file__, "--worker", str(work), wf, owner] + (["--rehearse"] if REHEARSE else []), stdout=subprocess.PIPE, text=True)


def result_of(p, timeout=240):
    out, _ = p.communicate(timeout=timeout)
    lines = [l for l in out.splitlines() if l.startswith("RESULT ")]; return json.loads(lines[-1][7:]) if lines else None


def prepare(work, text):
    svc, rt, llm = stack(work); sid = svc.repo.create_session(); svc.memory.bind_session(sid, LEARNER, PR)
    svc._ensure_profile().correct_preference(LEARNER, "pref.style@calc101", "example", time.time() - 60, PR)
    cid = "c" + uuid.uuid4().hex[:8]; rt.gov.create_campaign(cid, "c", 100, 10 ** 6, max_embeddings=10, max_concurrent=5, turn_max_attempts=8, turn_max_tokens=24000)
    lid = rt.gov.acquire_lease(cid, "c", "h", ttl_s=10 ** 6)
    resv = list(rt.gov.reserve_group(cid, lid, cid + "g", {"a": {"attempts": 8, "tokens": 24000, "embeddings": 2}}, ttl_s=3600).values())[0]
    w = rt.submit(sid, {"text": text, "edu": {"course": "calc101", "item_id": ITEM}}, "E2", resv, lid, idempotency_key="k1", principal=PR, arm="A5", controls=CTL)
    return svc, rt, llm, sid, w


def wait_for_generation(llm, before, timeout=60):
    t = time.time()
    while starts(llm) <= before:
        assert time.time() - t < timeout, "the model was never called"; time.sleep(0.05)
    time.sleep(0.7)      # the request is on the wire


def facts(svc, rt, w, sid):
    q = svc.repo.q
    replies = [r[0] for r in q("SELECT content FROM messages WHERE session_id=? AND role<>'user' AND content<>''", (sid,))]
    s = rt.status(w["wf_id"])
    return {"workflow": s["status"], "replies": len(replies), "reply": replies[0] if replies else "", "answers_recorded": q("SELECT COUNT(*) FROM edu_observations WHERE learner_id=? AND status='active'", (LEARNER,))[0][0],
            "delivered": q("SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0], "replans": q("SELECT replans FROM edu_accept WHERE run_id=?", (w["run_id"],))[0][0], "epochs": len(s["tickets"]),
            "model_calls": sum(t["dispatches"]["generation"] for t in s["tickets"])}


def process_case(name, work):
    wrong = Curriculum.multi().items[ITEM].answer + 1000
    svc, rt, llm, sid, w = prepare(work, f"I got {wrong:g}")
    before = starts(llm); a = child(work, w["wf_id"], "worker-a"); wait_for_generation(llm, before)
    a.send_signal(signal.SIGKILL if name == "kill" else signal.SIGSTOP)
    if name == "kill": a.wait(timeout=10)
    time.sleep(LEASE_S + 2)
    b = result_of(child(work, w["wf_id"], "worker-b")); ra = None
    if name == "zombie": a.send_signal(signal.SIGCONT); ra = result_of(a)
    f = facts(svc, rt, w, sid)
    f.update({"first_worker_exit": a.returncode, "first_worker_result": ra, "second_worker_result": b})
    ok = f["workflow"] == "succeeded" and f["replies"] == 1 and f["answers_recorded"] == 1 and f["delivered"] == 1
    ok = ok and (f["first_worker_exit"] == -signal.SIGKILL if name == "kill" else (ra is None or ra["status"] != "completed"))
    return {**f, "passed": ok}


async def live_change_case(name, work):
    svc, rt, llm, sid, w = prepare(work, "I'm stuck, can I get a hint?")
    before = starts(llm); task = asyncio.ensure_future(rt.execute(rt.acquire("worker-a", w["wf_id"])))
    t = time.time()
    while starts(llm) <= before:
        assert time.time() - t < 60 and not task.done(), "the model was never called"; await asyncio.sleep(0.05)
    await asyncio.sleep(0.7); assert not task.done(), "generation finished before the change could be made"
    if name == "change": svc._ensure_profile().correct_preference(LEARNER, "pref.style@calc101", "analogy", time.time(), PR)
    else: MemoryLifecycle(svc.memory).delete_interaction(LEARNER, svc.repo.q("SELECT event_id FROM mem_events WHERE learner_id=?", (LEARNER,))[0][0], actor=PR)
    r = await task; f = facts(svc, rt, w, sid); f["worker_result"] = {"status": r.get("status"), "detail": str(r.get("detail", ""))[:200]}
    if name == "change": ok = f["workflow"] == "succeeded" and f["replans"] == 1 and f["replies"] == 1 and f["delivered"] == 1
    else: ok = f["workflow"] == "failed" and f["replies"] == 0 and f["delivered"] == 0
    await llm.aclose(); return {**f, "passed": ok}


def main():
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    out = D.OUT / "recovery.json"; slot = None
    if not REHEARSE:
        assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "tracked tree is dirty"
        assert AUTHORIZATION.exists(), "no owner authorization on file"
        assert not out.exists(), "single-use"
        slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    rows = []
    try:
        for name in ("kill", "change", "delete", "zombie"):
            if not REHEARSE: D.take()
            work = Path(tempfile.mkdtemp(prefix=f"m28rec_{name}_"))
            try: row = process_case(name, work) if name in ("kill", "zombie") else asyncio.run(live_change_case(name, work))
            except Exception as e: row = {"passed": False, "error": f"{type(e).__name__}: {e}"[:300]}
            rows.append({"case": name, **row}); print(json.dumps(rows[-1]), flush=True)
    finally:
        if slot: fcntl.flock(slot, fcntl.LOCK_UN)
    res = {"commit": head, "rehearsal": REHEARSE, "rows": rows, "passed": all(r["passed"] for r in rows)}
    if not REHEARSE:
        led = json.loads(D.ledger.path.read_text())
        Meter("FR").take(starts=led["attempts"], tokens=led["tokens"], interactions=0)      # joint accounting with the browser run
        res.update(campaign_offers=Meter("FR").read()["offers"], campaign_generation_starts=led["attempts"], campaign_token_commitments=led["tokens"])
        out.write_text(json.dumps(res, indent=1) + "\n")
    print({k: v for k, v in res.items() if k != "rows"})


if __name__ == "__main__":
    if "--worker" in sys.argv:
        i = sys.argv.index("--worker"); asyncio.run(worker(Path(sys.argv[i + 1]), sys.argv[i + 2], sys.argv[i + 3]))
    else: main()
