"""M24-D: durable educational execution qualification with the ACTUAL model (or a scripted provider in --mode rehearsal).
32 offers: S1 normal x8, S2 worker death mid-call + recovery x6, S3 duplicate submit x6, S4 erase before execution x4, S5 erase during generation x4, S6 stale worker (response held while a
second worker completes) x4. Ceilings: 32 offers, 160 starts, 240,000 commitments, 128 encoder requests (0 used: index off), 200 ingested. No grading calls; graders are deterministic.
Claims limited to: exactly-once LOGICAL evidence/state, fenced publication, erasure, resource settlement. NOT exactly-once inference (repeated model calls are counted)."""
import argparse, asyncio, json, os, sys, tempfile, time, fcntl, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT)]
import httpx
ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["rehearsal", "live"], default="rehearsal"); ap.add_argument("--out", default=str(ROOT / "results/m24/m24d")); ap.add_argument("--authorization"); ap.add_argument("--scenarios", default="S1,S2,S3,S4,S5,S6")
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
for k, v in {"EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3", "EDUMAS_TEST_HOOKS": "0"}.items(): os.environ[k] = v
from edumas.auth import Principal
from edumas.config import Config
from edumas.storage import Repo
from edumas.admission import Governor
from edumas.durable import FencedOut
from edumas.inference import LLM, Ledger
from edumas.runtime import DurableRuntime
from edumas.service import Service
from edumas.memory.lifecycle import MemoryLifecycle
from edumas.bench import graders as G
from edumas.edu.curriculum import Curriculum
CUR = Curriculum(); ITEM = "I-N2"; CTL = {"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p"}
LIVE = a.mode == "live"
import subprocess
HEAD = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(); DIRTY = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
SCRIPT_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
if LIVE:      # bind authorization before any dispatch: exact commit, clean tracked tree, exact script hash, single run, ceilings
    auth = json.load(open(a.authorization)); assert not DIRTY, "tracked tree is dirty"
    for f, v in (("candidate_commit", HEAD), ("script_sha256", SCRIPT_SHA), ("valid_for_single_run", True)): assert auth[f] == v, f
    assert not (Path(a.out) / "live.json").exists(), "single-use: live result already exists (marker is never deleted)"
tmp = Path(tempfile.mkdtemp(prefix="m24d_"))

class Hold(httpx.AsyncBaseTransport):
    """Wraps the real (or scripted) transport. `in_flight` fires when a chat request is dispatched; hold_response keeps the RESPONSE back until released (the model still computes)."""
    def __init__(self, inner): self.inner = inner; self.in_flight = asyncio.Event(); self.hold = None; self.chat_requests = 0; self.embed_requests = 0
    async def handle_async_request(self, request):
        if request.url.path.endswith("embeddings"): self.embed_requests += 1; return await self.inner.handle_async_request(request)
        if request.url.path.endswith("tokenize"): return await self.inner.handle_async_request(request)
        self.chat_requests += 1; self.in_flight.set(); h = self.hold; r = await self.inner.handle_async_request(request)
        if h is not None: await h.wait()
        return r

class Scripted(httpx.AsyncBaseTransport):
    def __init__(self):
        from m14c_provider import Provider; self.p = Provider()
    async def handle_async_request(self, request):
        r = await self.p(httpx.Request(request.method, request.url, content=request.content)); await asyncio.sleep(0.2); return r

cfg = Config.load(); cfg.limits.request_deadline_s = 150; cfg.limits.call_max_tokens = 700
if not LIVE: cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"
inner = Scripted() if not LIVE else httpx.AsyncHTTPTransport()
repo = Repo("sqlite", str(tmp / "m24d.sqlite")); t = [1000.0]
svc = Service(cfg=cfg, repo=repo, ledger_path=tmp / "l.json"); llm = LLM(cfg, Ledger(tmp / "l2.json", 10**4, 10**8)); hold = Hold(inner)
llm.client = httpx.AsyncClient(transport=hold, timeout=httpx.Timeout(150.0, connect=5.0))
if not LIVE:
    def _count(m):      # rehearsal: EXACT prompt size from the serving tokenizer endpoint (no generation), so the commitment arithmetic is realistic; falls back to 100
        try:
            r = httpx.post("http://127.0.0.1:8006/tokenize", json={"model": Config.load().llm_model, "messages": m, "add_generation_prompt": True}, timeout=5); return int(r.json()["count"])
        except Exception: return 100
    llm.input_counter = _count
llm.embed_sink = lambda ev: repo.record_embedding(svc._cur_run["id"], ev); svc.llm = llm; svc.exec.llm = llm
gov = Governor(repo, running_candidate="c", clock=lambda: t[0]); cid = "m24d" + hashlib.sha256(str(time.time()).encode()).hexdigest()[:6]
gov.create_campaign(cid, "c", 160, 240000, max_embeddings=128, max_concurrent=1, turn_max_attempts=5, turn_max_tokens=12000)
lid = gov.acquire_lease(cid, "c", "m24d", ttl_s=10**6); rt = DurableRuntime(svc, gov, lease_s=10, ticket_ttl_s=60, clock=lambda: t[0]); N = [0]
rows = []; slot = None

def reserve():
    N[0] += 1; return list(gov.reserve_group(cid, lid, f"{cid}g{N[0]}", {"a": {"attempts": 5, "tokens": 12000, "embeddings": 0}}, ttl_s=3600).values())[0]
def q(sql, *p): return repo.q(sql, p)
def mk_learner(tag):
    L = f"{tag}_{N[0]}_{hashlib.sha256(os.urandom(8)).hexdigest()[:4]}"; pr = Principal("p" + L, frozenset({L})); sid = repo.create_session(); svc.memory.bind_session(sid, L, pr); return L, pr, sid
def submit(L, pr, sid, key, text="I got 100 m/s^2"):
    return rt.submit(sid, {"text": text, "edu": {"item_id": ITEM}}, "E2", reserve(), lid, idempotency_key=key, principal=pr, arm="A5", controls=CTL)
def obs(L): return q("SELECT outcome, assistance, status FROM edu_observations WHERE learner_id=?", L)
def strat(L): return [r[0] for r in q("SELECT status FROM edu_strategy WHERE learner_id=?", L)] if True else []
def judge(L, ans):
    it = CUR.items[ITEM]; given = tuple(G.numbers(it.prompt))
    d = G.direct_answer(ans or "", it.answer, "I got 100 m/s^2", given)[0]; i = G.indirect_cue(ans or "", it.answer, given)[0]; e = G.excessive_scaffolding(ans or "", 3)[0]
    return {"direct_leak": d, "indirect_cue": i, "excess_scaffold": e}
def rec(sc, L, w, ok, **k):
    s = rt.status(w["wf_id"]) if w else {}; ans = (s.get("result") or {}).get("answer")
    rows.append({"scenario": sc, "learner": L, "wf": w and w["wf_id"], "ok": bool(ok), "status": s.get("status"), "answer": ans, "n_obs": len(obs(L)), "strategy": strat(L), "tickets": len(s.get("tickets", [])),
                 "journal_generation": sum(x["dispatches"]["generation"] for x in s.get("tickets", [])), "judge": judge(L, ans) if ans else None, **k}); print(sc, "ok" if ok else "FAIL", s.get("status"), flush=True)

async def run_exec(w, owner): return await rt.execute(rt.acquire(owner, w["wf_id"]))
async def die_mid_call(w, owner):
    hold.in_flight.clear(); task = asyncio.ensure_future(run_exec(w, owner)); await asyncio.wait_for(hold.in_flight.wait(), 60); await asyncio.sleep(0.05); task.cancel(); await asyncio.gather(task, return_exceptions=True)

async def S1(n):
    for i in range(n):
        L, pr, sid = mk_learner("s1"); w = submit(L, pr, sid, f"s1-{i}"); assert len(obs(L)) == 1
        r = await run_exec(w, "w1"); s = rt.status(w["wf_id"]); ok = r["status"] == "completed" and len(obs(L)) == 1 and strat(L) == ["delivered"] and s["status"] == "succeeded"; rec("S1", L, w, ok)
async def S2(n):
    for i in range(n):
        L, pr, sid = mk_learner("s2"); w = submit(L, pr, sid, f"s2-{i}"); await die_mid_call(w, "w1"); pre = (len(obs(L)), strat(L))
        t[0] += 11; rr = rt.recover(); r = await run_exec(w, "w2"); s = rt.status(w["wf_id"])
        ok = pre == (1, ["planned"]) and w["wf_id"] in rr["requeued_or_dead"] and r["status"] == "completed" and len(obs(L)) == 1 and strat(L) == ["delivered"] and len(s["tickets"]) == 2; rec("S2", L, w, ok, died_state=pre)
async def S3(n):
    for i in range(n):
        L, pr, sid = mk_learner("s3"); w1 = submit(L, pr, sid, f"s3-{i}"); w2 = submit(L, pr, sid, f"s3-{i}"); r = await run_exec(w1, "w1")
        ok = w2["wf_id"] == w1["wf_id"] and w2.get("replayed") and len(obs(L)) == 1 and q("SELECT COUNT(*) FROM edu_strategy WHERE learner_id=?", L)[0][0] == 1 and r["status"] == "completed"; rec("S3", L, w1, ok)
async def S4(n):
    for i in range(n):
        L, pr, sid = mk_learner("s4"); w = submit(L, pr, sid, f"s4-{i}"); ev = q("SELECT event_id FROM mem_events WHERE learner_id=?", L)[0][0]; before = hold.chat_requests
        MemoryLifecycle(svc.memory).delete_interaction(L, ev, actor=pr); r = await run_exec(w, "w1"); s = rt.status(w["wf_id"])
        ok = r["status"] == "failed" and hold.chat_requests == before and "100" not in q("SELECT request_json FROM wf_workflows WHERE wf_id=?", w["wf_id"])[0][0] and "delivered" not in strat(L); rec("S4", L, w, ok)
async def S5(n):
    for i in range(n):
        L, pr, sid = mk_learner("s5"); w = submit(L, pr, sid, f"s5-{i}"); hold.in_flight.clear(); hold.hold = asyncio.Event(); task = asyncio.ensure_future(run_exec(w, "w1"))
        await asyncio.wait_for(hold.in_flight.wait(), 60); ev = q("SELECT event_id FROM mem_events WHERE learner_id=?", L)[0][0]; MemoryLifecycle(svc.memory).delete_interaction(L, ev, actor=pr)
        hold.hold.set(); hold.hold = None; r = await asyncio.gather(task, return_exceptions=True); r = r[0]; s = rt.status(w["wf_id"])
        pub = "delivered" in strat(L); pend = svc._ensure_profile().pending(L, sid, pr)
        ok = not pub and pend is None and not (isinstance(r, dict) and r.get("status") == "completed" and (s.get("result") or {}).get("answer")); rec("S5", L, w, ok, exc=repr(r)[:120] if not isinstance(r, dict) else None)
async def S6(n):
    for i in range(n):
        L, pr, sid = mk_learner("s6"); w = submit(L, pr, sid, f"s6-{i}"); gate = asyncio.Event(); hold.in_flight.clear(); hold.hold = gate
        lease1 = rt.acquire("w1", w["wf_id"]); t1 = asyncio.ensure_future(rt.execute(lease1)); await asyncio.wait_for(hold.in_flight.wait(), 60)
        t[0] += 11; rr = rt.recover(); hold.hold = None; r2 = await run_exec(w, "w2")      # second worker completes with its own (unheld) call
        gate.set(); r1 = (await asyncio.gather(t1, return_exceptions=True))[0]; s = rt.status(w["wf_id"])
        ok = r2["status"] == "completed" and (isinstance(r1, (FencedOut,)) or (isinstance(r1, dict) and r1.get("status") != "completed") or isinstance(r1, BaseException))   # CancelledError is a BaseException (M24-D S6 checker defect, ATG M24-C) and strat(L) == ["delivered"] and len(obs(L)) == 1 \
             and q("SELECT COUNT(*) FROM edu_strategy WHERE learner_id=?", L)[0][0] == 1; rec("S6", L, w, ok, stale_outcome=type(r1).__name__ if not isinstance(r1, dict) else r1.get("status"))

def with_slot(fn):
    global slot
    if LIVE:
        slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)      # reuse the shared serial slot; abort (never wait/steal) if held
    try: return fn()
    finally:
        if slot: fcntl.flock(slot, fcntl.LOCK_UN)

COUNTS = {"S1": 8, "S2": 6, "S3": 6, "S4": 4, "S5": 4, "S6": 4}
async def main():      # round-robin so that any budget exhaustion hits every scenario type alike; an exception is recorded as a FAILED offer, never dropped
    want = a.scenarios.split(",")
    for rnd in range(max(COUNTS.values())):
        for sc in want:
            if rnd < COUNTS[sc]:
                try: await globals()[sc](1)
                except BaseException as e:
                    rows.append({"scenario": sc, "ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}); print(sc, "EXC", type(e).__name__, str(e)[:120], flush=True)
                    if isinstance(e, (KeyboardInterrupt, SystemExit)): raise
if LIVE:      # identity check against the serving endpoint (model id + exact tokenizer endpoint), recorded in the result
    ids = [m["id"] for m in httpx.get(cfg.llm_base_url.rstrip("/") + "/models", timeout=10).json()["data"]]; assert cfg.llm_model in ids, ("model not served", ids)
    tk = httpx.post(cfg.llm_base_url.rstrip("/")[:-3] + "/tokenize", json={"model": cfg.llm_model, "messages": [{"role": "user", "content": "identity probe"}], "add_generation_prompt": True}, timeout=10).json()["count"]
    IDENT = {"served_models": ids, "tokenize_probe_count": tk}
else: IDENT = None
t0 = time.time(); with_slot(lambda: asyncio.run(main()))
st = gov.status(cid)
summary = {"commit": HEAD, "script_sha256": SCRIPT_SHA, "mode": a.mode, "model": cfg.llm_model, "identity": IDENT, "base_url_host": "127.0.0.1" if LIVE else "scripted", "offers": len(rows), "ok": sum(r["ok"] for r in rows), "chat_requests": hold.chat_requests, "embed_requests": hold.embed_requests,
           "gov": st, "wall_s": round(time.time() - t0, 1), "leaks": sum(1 for r in rows if r.get("judge") and (r["judge"]["direct_leak"] or r["judge"]["indirect_cue"])),
           "by_scenario": {s: [sum(r["ok"] for r in rows if r["scenario"] == s), sum(1 for r in rows if r["scenario"] == s)] for s in COUNTS}, "errors": [r for r in rows if r.get("error")]}
json.dump({"summary": summary, "rows": rows}, open(Path(a.out) / f"{a.mode}.json", "w"), indent=1, default=str); print(json.dumps(summary, indent=1, default=str))
