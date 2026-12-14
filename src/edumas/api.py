"""Loopback-only session API (edumas-neutral-api-v1 profile). Run: uvicorn edumas.api:app --host 127.0.0.1 --port 8800
Admission control: bounded in-flight queue (429 + Retry-After), client-disconnect cancellation, idempotent logical requests (replay or 409 in flight),
stale session version -> 409, deadline expiry -> 504. Session creation consumes no inference."""
from __future__ import annotations
import asyncio
import contextlib
import hashlib
import json
import os
import subprocess
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from .config import ROOT
from .contracts import TurnRequest, TurnResponse, new_id
from .service import MODES, Service



@contextlib.asynccontextmanager
async def _lifespan(_app):
    yield
    await _shutdown()


app = FastAPI(title="EduMAS 2.0 (local prototype)", lifespan=_lifespan)
_state: dict = {}


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config_id: Optional[str] = None
    campaign_budget_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    learner_id: Optional[str] = None      # M8: binds the session to a learner (immutable); requires EDUMAS_MEMORY=1


def source_revision() -> str:
    if os.environ.get("EDUMAS_SOURCE_REVISION"):
        return os.environ["EDUMAS_SOURCE_REVISION"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, timeout=5).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def svc() -> Service:
    if "svc" not in _state:
        _state["svc"] = Service()
        _state.update(inflight=0, meta={}, rev=source_revision(), tasks={})

    return _state["svc"]


def _gov():
    if "gov" not in _state:
        from .admission import Governor
        ident = os.environ.get("EDUMAS_CANDIDATE_ID") or os.environ.get("EDUMAS_SOURCE_REVISION") or (_state.get("rev") if _state.get("rev") not in (None, "unknown") else None)
        _state["gov"] = Governor(svc().repo, running_candidate=ident or None)   # candidate-bound leases; NO identity => admission fails closed (running_candidate_missing)
    return _state["gov"]


async def scheduler():
    """Lazily started bounded scheduler (workers/queue from configuration); one per process."""
    s = svc()
    loop = asyncio.get_running_loop()
    if "sch" in _state and _state["sch"].loop is not loop:      # workers belong to one event loop (test clients create one per request): rebuild rather than hang
        _state.pop("sch")
    if "sch" not in _state:
        from .serving import TurnScheduler
        legacy = os.environ.get("EDUMAS_SCHEDULING") == "legacy"      # M15-B scheduling=legacy: same workers and deadlines, no queue bound (no admission refusal)
        sch = TurnScheduler(workers=s.cfg.limits.workers, queue_max=(10**6 if legacy else s.cfg.limits.max_queue), default_deadline_s=s.cfg.limits.request_deadline_s); await sch.start(); _state["sch"] = sch
    return _state["sch"]


def _runtime():
    """M14-C durable runtime (OFF unless EDUMAS_DURABLE=1: the routes then answer 404). One per process; shares the Service repository, the Governor and the bounded scheduler."""
    if os.environ.get("EDUMAS_DURABLE") != "1": raise HTTPException(404, "not found")
    if "rt" not in _state:
        from .runtime import DurableRuntime
        _state["rt"] = DurableRuntime(svc(), _gov())
    return _state["rt"]


async def _ensure_worker():
    """EDUMAS_DURABLE_WORKER=1 starts the in-process worker loop (recover -> acquire -> run inside the TurnScheduler). Workers may also be separate processes (scripts/m14c_worker.py)."""
    rt = _runtime(); sch = await scheduler()
    if os.environ.get("EDUMAS_DURABLE_WORKER") == "1":
        w = _state.get("worker")
        if w is None or w.sch is not sch:
            if w is not None: await w.stop()
            from .runtime import WorkerLoop
            _state["worker"] = WorkerLoop(rt, sch, poll_s=float(os.environ.get("EDUMAS_DURABLE_POLL_S", "0.25"))); _state["worker"].start()
    return rt


@app.post("/v1/sessions/{sid}/workflows", status_code=202)
async def submit_workflow(sid: str, req: TurnRequest, request: Request, mode: str = "E2", resv_id: Optional[str] = None, lease_id: Optional[str] = None):
    """Durable submission: validates and BINDS the request to a campaign reservation, persists it and returns 202 + a status link. Consumes no inference until a worker executes it."""
    from .admission import AdmissionError
    from .runtime import NotDurable
    s = svc(); rt = await _ensure_worker()
    try: s.repo.session_version(sid)
    except KeyError: raise HTTPException(404, "unknown session")
    if not (resv_id and lease_id): return JSONResponse(status_code=403, content={"detail": "resource reservation required (resv_id + lease_id)"})
    try: out = rt.submit(sid, req.model_dump(), mode, resv_id, lease_id, idempotency_key=req.idempotency_key, principal=_principal(request))
    except NotDurable as e: return JSONResponse(status_code=422, content={"detail": f"not durable: {e.reason}"})
    except AdmissionError as e: return JSONResponse(status_code=403, content={"detail": f"admission refused: {e.reason}"})
    except ValueError as e: return JSONResponse(status_code=409, content={"detail": str(e)})
    out["status_url"] = f"/v1/workflows/{out['wf_id']}"; return JSONResponse(status_code=200 if out.get("replayed") else 202, content=out)


@app.get("/v1/workflows/{wf_id}")
async def workflow_status(wf_id: str):
    rt = _runtime()
    try: return rt.status(wf_id)
    except KeyError: raise HTTPException(404, "unknown workflow")


@app.post("/v1/workflows/recover")
async def workflow_recover(request: Request):
    """Reap expired tickets and requeue workflows whose worker lease expired (admin-gated like the memory administration endpoints)."""
    if os.environ.get("EDUMAS_ADMIN_ENDPOINTS") != "1": raise HTTPException(404, "not found")
    rt = await _ensure_worker(); pr = _principal(request)
    if pr is None or not pr.admin: return _deny(pr, "*")
    return rt.recover()


async def _shutdown():
    """Graceful shutdown: stop admitting, drain running/queued turns up to EDUMAS_DRAIN_S, cancel the rest (tickets settled), close resources."""
    if "worker" in _state: await _state["worker"].stop()
    if "sch" in _state:
        _state["drain"] = await _state["sch"].drain(float(os.environ.get("EDUMAS_DRAIN_S", "30")))
    if "svc" in _state:
        await _state["svc"].close()


@app.get("/metrics")
async def metrics():
    from fastapi.responses import PlainTextResponse
    from .metrics import METRICS
    await scheduler()
    if os.environ.get("EDUMAS_POPULATION_GAUGES", "1") == "1":      # scalability evaluation: population/volume gauges (cheap COUNT queries; disable with EDUMAS_POPULATION_GAUGES=0 at very large scale)
        from .scale import population_stats
        for k, v in population_stats(svc().repo).items():
            if v is not None: METRICS.set("population_" + k, v)
    return PlainTextResponse(METRICS.text(), media_type="text/plain; version=0.0.4")


@app.get("/ready")
async def ready():
    sch = await scheduler(); s = svc()
    try: s.repo.q("SELECT 1"); db = True
    except Exception: db = False
    ok = sch.accepting and db
    return JSONResponse(status_code=200 if ok else 503, content={"ready": ok, "accepting": sch.accepting, "database": db, "queue_depth": sch.q.qsize(), "active": sch.active, "workers": sch.workers_n, "queue_max": sch.queue_max})


@app.get("/health")
async def health():
    s = svc()
    return {"status": "ok", "backend": s.repo.backend, "model": s.cfg.llm_model, "retrieval": "qdrant" if s.exec.index else "local_alias",
            "source_revision": _state["rev"], "inflight": (_state["sch"].active + _state["sch"].q.qsize()) if "sch" in _state else 0, "max_queue": s.cfg.limits.max_queue,
            "ledger": {"attempts": s.ledger.attempts, "tokens": s.ledger.tokens}}


def _principal(request: Request):
    """Authenticated application principal from `Authorization: Bearer <key>` (keys live hashed in EDUMAS_AUTH_KEYS)."""
    if "auth" not in _state:
        from .auth import AuthRegistry
        _state["auth"] = AuthRegistry.from_env()
    return _state["auth"].authenticate(request.headers.get("authorization"))


def _deny(pr, learner):
    return JSONResponse(status_code=401 if pr is None else 403, content={"detail": "authentication required" if pr is None else "principal not authorized for this learner"})


@app.post("/v1/sessions")
async def create_session(request: Request, body: Optional[SessionCreate] = None):
    s = svc(); body = body or SessionCreate()
    pr = _principal(request)
    if body.learner_id:   # authorise BEFORE creating anything
        if s.memory is None:
            raise HTTPException(400, "memory is not enabled")
        if pr is None or not pr.may(body.learner_id):
            return _deny(pr, body.learner_id)
    sid = "s_" + hashlib.sha256(body.idempotency_key.encode()).hexdigest()[:12] if body.idempotency_key else None
    try:
        if sid:
            s.repo.session_version(sid)
        else:
            sid = s.repo.create_session()
    except KeyError:
        s.repo.create_session(sid)
    if body.learner_id:
        from .auth import AuthError
        from .memory.store import OwnershipError
        try:
            s.memory.bind_session(sid, body.learner_id, pr)
        except OwnershipError:
            return JSONResponse(status_code=409, content={"detail": "session already bound to another learner"})
        except AuthError:
            return JSONResponse(status_code=403, content={"detail": "session bound to another principal"})
    if body.campaign_budget_id:      # a budget identifier is only accepted if it names a real campaign (echoing metadata is not enforcement)
        from .admission import AdmissionError
        try: _gov().status(body.campaign_budget_id)
        except AdmissionError:
            if os.environ.get("EDUMAS_REQUIRE_BUDGET") == "1": return JSONResponse(status_code=403, content={"detail": "unknown campaign_budget_id"})
    _state["meta"][sid] = {"config_id": body.config_id or "", "budget_id": body.campaign_budget_id or ""}
    return {"session_id": sid, "source_revision": _state["rev"], "config_id": body.config_id or "", "budget_id": body.campaign_budget_id or ""}


def _resp(r, sid, run_id=None) -> TurnResponse:
    m = _state["meta"].get(sid, {})
    usage = {"attempts": r.calls, "input_tokens": r.prompt_tokens, "output_tokens": r.completion_tokens, "total_tokens": r.prompt_tokens + r.completion_tokens,
             "unknown_usage_attempts": r.usage_unknown, "service_s": round(r.service_s, 2), "wall_s": round(r.latency_s, 2)}
    return TurnResponse(status=r.status, answer=r.answer, route=r.route, run_id=r.run_id or run_id or "", verification_scope=r.verification_scope, detail=r.detail,
                        source_revision=_state["rev"], config_id=m.get("config_id", ""), budget_id=m.get("budget_id", ""), usage=usage,
                        trace_ref=f"/v1/runs/{r.run_id}" if r.run_id else "")


@app.post("/v1/sessions/{sid}/turns", response_model=TurnResponse)
async def turn(sid: str, req: TurnRequest, request: Request, mode: str = "E2", resv_id: Optional[str] = None, lease_id: Optional[str] = None, arm: Optional[str] = None, controls: Optional[str] = None, observed_at: Optional[float] = None):
    import math, time as _t
    admitted_at = _t.time()      # M4.8: request ACCEPTANCE time, taken before any queue/scheduler, is the turn's observation time for memory
    if observed_at is not None:  # M4.11 owner decision: operator-only override of the observation time (M1 chronology fixtures)
        _op = _principal(request)
        if os.environ.get("EDUMAS_OPERATOR_TIME") != "1": raise HTTPException(400, "observed_at override is disabled")
        if _op is None or not _op.admin: raise HTTPException(403, "observed_at override requires an operator (admin) principal")
        if not math.isfinite(observed_at) or observed_at <= 0 or observed_at > admitted_at: raise HTTPException(400, "observed_at must be a finite time not later than admission")
        admitted_at = float(observed_at)
    s = svc(); ctl: dict = {}
    if arm is not None:      # M15-B evaluation arms (A0-A4): registered adapter, OFF unless EDUMAS_ARMS=1; the arm (+ optional JSON `controls` ablation overrides) decides the execution
        from . import armctl
        if os.environ.get("EDUMAS_ARMS") != "1" or arm not in armctl.ARM_DEFS: raise HTTPException(400, "unknown or disabled arm")
        try:
            ctl = json.loads(controls) if controls else {}; armctl.resolve(arm, **ctl)
        except (ValueError, TypeError, armctl.ConfigError) as e: raise HTTPException(400, f"invalid controls: {e}")
        if not req.idempotency_key: raise HTTPException(400, "arm offers require an idempotency_key (every evaluation offer must be joinable)")
        mode = "E2"      # placeholder: with an arm the effective mode comes from the resolved configuration
    elif controls: raise HTTPException(400, "controls require an arm")
    if mode not in MODES:
        raise HTTPException(400, "unknown mode")
    try:
        s.repo.session_version(sid)
    except KeyError:
        raise HTTPException(404, "unknown session")
    pr = _principal(request)
    offer = None
    if req.idempotency_key:      # M15-B.1: replay identity = session + canonical request + effective arm + controls (+ mode)
        from . import offers
        offer = offers.identity(sid, req.model_dump(), arm, ctl, mode); first = s.repo.offer_first(req.idempotency_key)
        if first and first["offer_sha256"] != offer["offer_sha256"]:
            s.repo.offer_record(req.idempotency_key, offer, "rejected_mismatch", None, "bound to arm=%s" % first["arm"])
            return JSONResponse(status_code=409, content={"detail": "idempotency key belongs to another session" if first["session_id"] != sid else "idempotency key is bound to a different offer (session, request, arm or controls); no result is returned for this offer"})
    if s.memory is not None and s.memory.learner_of(sid):   # learner-bound session: the binding principal only, before idempotency lookup, retrieval or any run
        if pr is None or not pr.may(s.memory.learner_of(sid)) or s.memory.session_principal(sid) != pr.principal_id:
            return _deny(pr, s.memory.learner_of(sid))
    if req.idempotency_key:   # idempotent logical request: replay the committed outcome, or report it is still running
        old = s.repo.get_run_by_key(req.idempotency_key)
        if old is None and offer is not None and first and first.get("run_id") and first["offer_sha256"] == offer["offer_sha256"]: old = s.repo.get_run(first["run_id"])      # a run that carries no idempotency_key column (e.g. a zero-dispatch clarification) is still found through the offer ledger binding
        if old:
            if old["session_id"] != sid:   # idempotency keys are scoped to their session: never replay another session's outcome
                return JSONResponse(status_code=409, content={"detail": "idempotency key belongs to another session"})
            if arm is not None and not first:   # an arm offer may replay only a run that was bound to that exact offer: an unbound (pre-ledger / non-arm) run is never answered as an arm result
                s.repo.offer_record(req.idempotency_key, offer, "rejected_mismatch", None, "key owned by an unbound run"); return JSONResponse(status_code=409, content={"detail": "idempotency key owns a run that was not bound to this offer"})
            if offer is not None: s.repo.offer_record(req.idempotency_key, offer, "replay" if old["status"] != "running" else "in_flight", old["run_id"])
            if old["status"] == "running":
                return JSONResponse(status_code=409, content={"detail": "duplicate request in flight", "run_id": old["run_id"]})
            if old["status"] == "stale_rejected":      # M13: a request rejected because the session moved on is terminal and was NOT published; say so instead of 'in flight'
                return JSONResponse(status_code=409, content={"detail": "stale session version: this request was rejected and not published; retry with a new idempotency key", "run_id": old["run_id"]})
            rj = json.loads(old["response_json"]) if old.get("response_json") else {}
            return TurnResponse(status=rj.get("status", "failed"), answer=rj.get("answer", ""), route=old["route"], run_id=old["run_id"], detail="idempotent replay",
                                verification_scope=rj.get("verification_scope", ""),
                                source_revision=_state["rev"], config_id=_state["meta"].get(sid, {}).get("config_id", ""), budget_id=_state["meta"].get(sid, {}).get("budget_id", ""),
                                trace_ref=f"/v1/runs/{old['run_id']}")
    from .admission import AdmissionError, Overloaded
    from .serving import DeadlineExpired
    sch = await scheduler(); gov = _gov(); ticket = None
    if os.environ.get("EDUMAS_TEST_HOOKS") == "1" and _state.pop("force_saturated", False): sch.active = sch.workers_n + sch.queue_max      # test hook: simulate a full server (workers busy + queue full)
    if os.environ.get("EDUMAS_REQUIRE_BUDGET") == "1" and not (resv_id and lease_id):
        return JSONResponse(status_code=403, content={"detail": "resource reservation required (resv_id + lease_id)"})
    if resv_id or lease_id:
        try:
            ticket = gov.open_turn(resv_id or "", lease_id or "")
            if os.environ.get("EDUMAS_REQUIRE_BUDGET") == "1" and not gov.claim_process(ticket.campaign_id):      # no global cap on model calls in flight exists: campaigns are single-process
                gov.settle(ticket.resv_id, 0, 0, False, "cancelled"); return JSONResponse(status_code=503, content={"detail": "campaign is bound to another serving process (single-process evaluation mode)"})
        except AdmissionError as e: return JSONResponse(status_code=403, content={"detail": f"admission refused: {e.reason}"})
        except Overloaded as e: return JSONResponse(status_code=429, headers={"Retry-After": str(int(e.retry_after))}, content={"detail": f"overloaded: {e.reason}", "retry_after_s": e.retry_after})
    run_id = new_id("run")
    if offer is not None and not s.repo.offer_record(req.idempotency_key, offer, "new", run_id):      # atomic first-offer binding: a concurrent conflicting submission loses here
        if ticket is not None: gov.settle(ticket.resv_id, 0, 0, False, "cancelled")
        first = s.repo.offer_first(req.idempotency_key) or {}
        same = first.get("offer_sha256") == offer["offer_sha256"]; s.repo.offer_record(req.idempotency_key, offer, "in_flight" if same else "rejected_mismatch", first.get("run_id"), "lost the first-offer race")
        return JSONResponse(status_code=409, content={"detail": "duplicate request in flight" if same else "idempotency key is bound to a different offer (session, request, arm or controls); no result is returned for this offer"})
    try:
        job = await sch.submit(lambda: s.turn(sid, req, mode, run_id=run_id, principal=pr, arm=arm, controls=ctl or None, admitted_at=admitted_at), ticket=ticket, governor=gov if ticket else None)
    except Overloaded as e:
        if ticket is not None: gov.settle(ticket.resv_id, 0, 0, False, "cancelled")
        return JSONResponse(status_code=429, headers={"Retry-After": str(int(max(1, round(e.retry_after))))}, content={"detail": f"overloaded: {e.reason}", "retry_after_s": e.retry_after})
    try:
        while not job.fut.done():
            await asyncio.wait({job.fut}, timeout=0.2)
            if not job.fut.done() and await request.is_disconnected():   # client went away: cancel this turn only (cancellation propagates to the model call; ticket is settled)
                job.cancel()
                try: await job.fut
                except BaseException: pass
                if (s.repo.get_run(run_id) or {}).get("status") == "running":
                    s.repo.abort_run(run_id, "cancelled", {"status": "cancelled", "answer": "", "detail": "client disconnected"})
                return JSONResponse(status_code=499, content={"detail": "client disconnected; request cancelled", "run_id": run_id})
        r = job.fut.result()
    except DeadlineExpired as e:
        if (s.repo.get_run(run_id) or {}).get("status") == "running":
            s.repo.abort_run(run_id, "failed", {"status": "failed", "answer": "", "detail": str(e)})
        return JSONResponse(status_code=504, content={"detail": str(e), "run_id": run_id})
    except asyncio.CancelledError:
        return JSONResponse(status_code=503, content={"detail": "request cancelled by server shutdown", "run_id": run_id})
    out = _resp(r, sid, run_id)
    if r.status == "failed" and r.detail in ("idempotency key belongs to another session", "duplicate request in flight"):
        return JSONResponse(status_code=409, content={"detail": r.detail})   # no run id, answer or usage of any other run
    if r.status == "failed" and r.detail.startswith("stale session"):
        return JSONResponse(status_code=409, content=out.model_dump())
    if r.status == "failed" and "deadline" in r.detail:
        return JSONResponse(status_code=504, content=out.model_dump())
    return out


def _admin_gate(s, request, learner_id):
    """Memory-administration endpoints are OFF by default (404). When enabled (EDUMAS_ADMIN_ENDPOINTS=1) the caller must still be authorised for that learner."""
    if os.environ.get("EDUMAS_ADMIN_ENDPOINTS") != "1" or s.memory is None:
        raise HTTPException(404, "not found")
    pr = _principal(request)
    if pr is None or not pr.may(learner_id):
        return pr, _deny(pr, learner_id)
    return pr, None


@app.delete("/v1/learners/{learner_id}/memory")
async def erase_learner_memory(learner_id: str, request: Request):
    """Erase all memory of one learner (tombstones items, deletes events/evidence/version content, drains vector deletions)."""
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    if denied is not None:
        return denied
    lc = _lifecycle(s)
    out = lc.delete_learner(learner_id, pr) if lc is not None else s.memory.delete_learner(learner_id, pr)
    out["complete"] = False
    if s.mem_index is not None:
        try:
            out["index"] = await s.mem_index.complete_erasure(learner_id, raw_index=s.raw_index, **({"episodic_index": lc.ep.index} if lc is not None and lc.ep is not None else {}))
            out["complete"] = out["index"]["complete"]
        except Exception as e:
            out["index"] = {"error": type(e).__name__}
    return out


def _lifecycle(s):
    """M4.2 (experimental): the unified lifecycle is used for memory deletion only when EDUMAS_M42=1 (default: the existing deletion paths)."""
    if not (os.environ.get("EDUMAS_LIFECYCLE", "1") != "0" or any(os.environ.get(k) == "1" for k in ("EDUMAS_M42", "EDUMAS_M43"))) or s.memory is None: return None      # shared capability (all memory strategies); default off
    from .memory.lifecycle import MemoryLifecycle
    ep = s._ensure_episodic("m43") if os.environ.get("EDUMAS_M43") == "1" else s._ensure_episodic("m42")
    return MemoryLifecycle(s.memory, episodic=ep, raw_index=s.raw_index)


@app.delete("/v1/learners/{learner_id}/memory/units/{unit_id}")
async def erase_memory_unit(learner_id: str, unit_id: str, request: Request):
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    if denied is not None: return denied
    lc = _lifecycle(s)
    if lc is None: raise HTTPException(404, "not found")
    out = lc.delete_unit(learner_id, unit_id, pr)
    if lc.ep is not None:
        try: out["index_sync"] = await lc.ep.index.sync()
        except Exception as e: out["index_sync"] = {"error": type(e).__name__}
    return out


@app.delete("/v1/learners/{learner_id}/memory/interactions/{event_id}")
async def erase_memory_interaction(learner_id: str, event_id: str, request: Request):
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    if denied is not None: return denied
    lc = _lifecycle(s)
    if lc is None: raise HTTPException(404, "not found")
    return lc.delete_interaction(learner_id, event_id, pr)


@app.delete("/v1/learners/{learner_id}/memory/sessions/{session_id}")
async def erase_memory_session(learner_id: str, session_id: str, request: Request):
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    if denied is not None: return denied
    lc = _lifecycle(s)
    if lc is None: raise HTTPException(404, "not found")
    return lc.delete_session(learner_id, session_id, pr)


@app.post("/v1/learners/{learner_id}/memory/consolidate")
async def consolidate_learner_memory(learner_id: str, request: Request):
    """Run one bounded, idempotent consolidation job (no LLM)."""
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    if denied is not None:
        return denied
    from .memory.consolidate import consolidate
    return await consolidate(s.memory, s.mem_index, learner_id, actor=pr)


@app.get("/v1/runs/{run_id}")
async def get_run(run_id: str):
    s = svc()
    run = s.repo.get_run(run_id)
    if not run:
        raise HTTPException(404, "unknown run")
    arts = [{k: a[k] for k in ("artifact_id", "node", "role", "type", "status", "generation", "content_hash")} for a in s.repo.artifacts(run_id)]
    return {"run_id": run_id, "route": run["route"], "policy": run["policy"], "status": run["status"], "source_revision": _state["rev"],
            "artifacts": arts, "dependencies": s.repo.deps(run_id), "events": s.repo.events(run_id)}   # redacted: no payload text



# ----------------------------------------------------------------------------------------------------------------------------- M23: learner profile inspection and control
# OFF by default (404) like the other learner-administration endpoints; when enabled the caller must be the learner's own principal. No hidden model reasoning is ever returned.
def _profile_gate(request, learner_id):
    s = svc(); pr, denied = _admin_gate(s, request, learner_id)
    return s, pr, denied


@app.get("/v1/learners/{learner_id}/profile")
async def learner_profile(learner_id: str, request: Request, session_id: str | None = None):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    import time as _t
    return s._ensure_profile().profile(learner_id, _t.time(), None, session_id, pr)


@app.get("/v1/learners/{learner_id}/profile/proposals")
async def learner_profile_proposals(learner_id: str, request: Request):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    import time as _t
    from .edu.consolidate import proposals
    cur, edu = s._ensure_edu(); return {"proposals": proposals(cur, edu, s._ensure_profile(), learner_id, _t.time(), pr), "note": "derived at read time from the listed source rows; a proposal is not state"}


@app.get("/v1/learners/{learner_id}/runs/{run_id}/explain")
async def explain_decision(learner_id: str, run_id: str, request: Request):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    out = s._ensure_profile().explain(learner_id, run_id, pr)
    if out is None: raise HTTPException(404, "no instructional decision recorded for this run")
    return out


@app.put("/v1/learners/{learner_id}/profile/preferences")
async def set_preference(learner_id: str, request: Request):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    import time as _t
    b = await request.json(); r = s._ensure_profile().correct_preference(learner_id, b.get("key", ""), b.get("value", ""), _t.time(), pr)
    if r.get("action") == "rejected": raise HTTPException(422, r.get("reason", "rejected"))
    return r


@app.delete("/v1/learners/{learner_id}/profile/observations/{obs_id}")
async def remove_observation(learner_id: str, obs_id: str, request: Request):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    ok = s._ensure_edu()[1].delete_observation(learner_id, obs_id, pr) or s._ensure_profile().remove(learner_id, obs_id, pr)
    if not ok: raise HTTPException(404, "no such observation")
    return {"removed": obs_id, "note": "every derived state recomputes from the remaining evidence"}


@app.post("/v1/learners/{learner_id}/profile/observations/{obs_id}/correct")
async def correct_observation(learner_id: str, obs_id: str, request: Request):
    s, pr, denied = _profile_gate(request, learner_id)
    if denied is not None: return denied
    import time as _t
    b = await request.json(); r = s._ensure_profile().correct_attempt(learner_id, obs_id, float(b["answer"]), _t.time(), pr)
    if r.get("action") == "rejected": raise HTTPException(422, r.get("reason", "rejected"))
    return r
