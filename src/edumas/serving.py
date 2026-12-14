"""M13-A serving layer: bounded queue, configurable worker pool, admission control, per-request deadlines (queue wait included), cancellation propagation,
graceful drain, resource-ticket settlement and latency decomposition. Pure asyncio on top of the existing Service; the durable PostgreSQL scheduler is reused unchanged.

Latency decomposition per completed turn:  e2e = queue_wait + inference_wall + app_processing
  queue_wait      time between admission and a worker picking the job up
  inference_wall  length of the UNION of the turn's model-attempt intervals (overlapping parallel calls are not double counted)
  app_processing  e2e - queue_wait - inference_wall  (agent orchestration, validation, DB, receipts)
"""
from __future__ import annotations
import asyncio, time
from .admission import Overloaded
from .inference import TURN_ACCOUNT, TurnAccount
from .metrics import METRICS


class DeadlineExpired(Exception): pass


def _union_s(attempts) -> float:
    iv = sorted((a["t_start"], a.get("t_end") or a["t_start"]) for a in (attempts or []) if a.get("t_start"))
    tot, cur_s, cur_e = 0.0, None, None
    for s, e in iv:
        if cur_e is None or s > cur_e:
            if cur_e is not None: tot += cur_e - cur_s
            cur_s, cur_e = s, e
        else: cur_e = max(cur_e, e)
    return tot + (cur_e - cur_s if cur_e is not None else 0.0)


class Job:
    def __init__(self, factory, deadline_at, ticket, governor, name):
        self.factory, self.deadline_at, self.ticket, self.governor, self.name = factory, deadline_at, ticket, governor, name
        self.fut: asyncio.Future = asyncio.get_running_loop().create_future(); self.enq = time.monotonic(); self.task: asyncio.Task | None = None; self.cancelled = False

    def cancel(self):
        self.cancelled = True
        if self.task is not None and not self.task.done(): self.task.cancel()      # running: propagates CancelledError into the turn (executor -> LLM)
        if not self.fut.done() and self.task is None: self.fut.cancel()           # still queued: never started

    async def result(self): return await self.fut


class TurnScheduler:
    def __init__(self, workers: int = 8, queue_max: int = 16, default_deadline_s: float = 120.0, metrics=METRICS):
        self.workers_n, self.queue_max, self.deadline_s, self.m = max(1, workers), max(0, queue_max), default_deadline_s, metrics
        self.q: asyncio.Queue | None = None; self._workers: list[asyncio.Task] = []; self.accepting = False; self.active = 0; self._wait_ewma = 0.5; self._running_jobs: set = set()

    async def start(self):
        self.loop = asyncio.get_running_loop(); self.q = asyncio.Queue(); self.accepting = True      # unbounded container; the BOUND is the admission check in submit() (single-threaded: check+put are atomic)
        self._workers = [asyncio.create_task(self._worker(i)) for i in range(self.workers_n)]; self.m.set("workers", self.workers_n); self._gauges()

    def _gauges(self):
        self.m.set("queue_depth", self.q.qsize() if self.q else 0); self.m.set("active_workflows", self.active)

    def retry_after(self) -> float: return round(max(1.0, min(60.0, (self.q.qsize() + 1) * self._wait_ewma / self.workers_n)), 1)

    async def submit(self, factory, *, deadline_s: float | None = None, ticket=None, governor=None, name="turn") -> Job:
        """Admission control: an explicit Overloaded (HTTP 429 + Retry-After) rather than unbounded buffering. Capacity = workers running + queue_max waiting."""
        self.m.inc("requests_arrived")
        if not self.accepting: self.m.inc("overload_rejections", reason="draining"); raise Overloaded("draining", 5.0)
        if self.active + self.q.qsize() >= self.workers_n + self.queue_max: self.m.inc("overload_rejections", reason="queue_full"); raise Overloaded("queue_full", self.retry_after())
        job = Job(factory, time.monotonic() + (deadline_s or self.deadline_s), ticket, governor, name); self.q.put_nowait(job); self._gauges(); return job

    async def _worker(self, i):
        while True:
            job = await self.q.get()
            try:
                if job.cancelled or job.fut.done(): self._release_unstarted(job, "cancelled"); continue
                wait = time.monotonic() - job.enq; self.m.observe("queue_wait_s", wait); self._wait_ewma = 0.8 * self._wait_ewma + 0.2 * wait
                if time.monotonic() >= job.deadline_at:
                    self.m.inc("timeouts", where="queue"); self._release_unstarted(job, "failed", cancel_future=False); job.fut.set_exception(DeadlineExpired("deadline expired while queued")); continue
                self.active += 1; self._gauges()
                try: await self._run(job, wait)
                finally: self.active -= 1; self._gauges()
            except asyncio.CancelledError: raise
            except Exception as e:
                if not job.fut.done(): job.fut.set_exception(e)
            finally: self.q.task_done()

    def _release_unstarted(self, job, outcome, cancel_future=True):
        if job.ticket is not None and job.governor is not None:
            try: job.governor.settle(job.ticket.resv_id, 0, 0, False, outcome)
            except Exception: pass
        if cancel_future and not job.fut.done(): job.fut.cancel()

    async def _run(self, job: Job, wait: float):
        tk, gv = job.ticket, job.governor
        acct = TurnAccount(max_calls=tk.max_calls if tk else None, max_tokens=tk.max_tokens if tk else None, max_embeddings=getattr(tk, "max_embeddings", 0) if tk else None,
                           on_dispatch=(lambda att: gv.mark_dispatched(tk.resv_id, att)) if tk and gv else None, on_result=(lambda att, usage: gv.record_result(att, usage)) if tk and gv else None)
        if tk:
            acct.resv_id, acct.campaign_id = tk.resv_id, tk.campaign_id
            if gv:
                def _chk(): gv.assert_active(tk.resv_id)
                acct.on_check = _chk
        t0 = time.monotonic(); outcome = "completed"; res = None

        async def runner():
            TURN_ACCOUNT.set(acct)
            return await asyncio.wait_for(job.factory(), timeout=max(0.001, job.deadline_at - time.monotonic()))
        job.task = asyncio.create_task(runner()); self._running_jobs.add(job)
        try:
            res = await job.task
            if not job.fut.done(): job.fut.set_result(res)
        except asyncio.CancelledError:
            outcome = "cancelled"; self.m.inc("cancellations")
            if not job.fut.done(): job.fut.cancel()
        except asyncio.TimeoutError:
            outcome = "failed"; self.m.inc("timeouts", where="run")
            if not job.fut.done(): job.fut.set_exception(DeadlineExpired("request deadline exceeded"))
        except Exception as e:
            outcome = "failed"
            if not job.fut.done(): job.fut.set_exception(e)
        finally:
            self._running_jobs.discard(job); e2e = time.monotonic() - job.enq
            self.m.observe("e2e_latency_s", e2e); self.m.inc("requests_completed", outcome=outcome)
            if res is not None:
                inf = _union_s(getattr(res, "attempts", None)); self.m.observe("inference_wall_s", inf); self.m.observe("app_processing_s", max(0.0, e2e - wait - inf))
                self.m.inc("inference_attempts", len(getattr(res, "attempts", None) or [])); self.m.inc("inference_tokens", (getattr(res, "prompt_tokens", 0) or 0) + (getattr(res, "completion_tokens", 0) or 0))
            if job.ticket is not None and job.governor is not None:
                try: job.governor.settle(job.ticket.resv_id, acct.attempts(), acct.tokens_committed(), acct.dispatched, outcome, acct.embeddings_used)
                except Exception: self.m.inc("settlement_errors")

    async def drain(self, timeout: float = 30.0) -> dict:
        """Graceful shutdown: stop admitting, let running and queued work finish up to `timeout`, then cancel what remains (settling their tickets) and stop the workers."""
        self.accepting = False; t0 = time.monotonic(); remaining_cancelled = 0
        try: await asyncio.wait_for(self.q.join(), timeout=timeout)
        except asyncio.TimeoutError:
            for j in list(self._running_jobs): j.cancel(); remaining_cancelled += 1
            while not self.q.empty():
                try: j = self.q.get_nowait()
                except asyncio.QueueEmpty: break
                j.cancelled = True; self._release_unstarted(j, "cancelled"); self.q.task_done(); remaining_cancelled += 1
            try: await asyncio.wait_for(self.q.join(), timeout=5)
            except asyncio.TimeoutError: pass
        for w in self._workers: w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True); self._gauges()
        return {"drained_s": round(time.monotonic() - t0, 3), "cancelled_at_deadline": remaining_cancelled}
