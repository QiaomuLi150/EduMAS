"""M14-C durable runtime integration. Connects the EXISTING durable engine (durable.Durable leases/fencing/checkpoints, executor resume) to the serving application and to campaign admission.
No new workflow engine: this module only (1) binds a submitted workflow to a campaign reservation, (2) opens a ticket for every execution epoch, (3) runs Service.turn under the
workflow lease, (4) settles every ticket from the dispatch journal and (5) reads the outcome back.

Ticket rules
  * first execution  : the submitted reservation is opened (open_turn) -> ticket 1.
  * every later epoch: the previous ticket is settled (journal authoritative: dispatched requests stay charged, unknown outcomes at their estimate) and a NEW reservation is
                       taken for the REMAINING workflow allowance = original allowance - everything already charged to earlier tickets. Checkpointed nodes are not re-dispatched, so
                       previously charged usage is never charged twice, and the sum over all tickets can never exceed the allowance the submitter reserved.
  * a ticket that expired, was reaped or was settled cannot authorize a dispatch (Governor.assert_active inside mark_dispatched); a zombie worker is also fenced by its lease epoch.
Limitations (documented): single-agent baselines, clarifications and learner-memory sessions have no durable form (memory retrieval is not checkpointed); they are refused/handled synchronously."""
from __future__ import annotations
import asyncio, hashlib, json, os, time, uuid

from .admission import AdmissionError, Governor, Overloaded
from .durable import Durable, FencedOut, Lease
from .inference import TURN_ACCOUNT, TurnAccount

DDL = [
    "CREATE TABLE IF NOT EXISTS wf_admission(wf_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, session_id TEXT NOT NULL, mode TEXT NOT NULL, campaign_id TEXT NOT NULL, lease_id TEXT NOT NULL, "
    "base_resv_id TEXT NOT NULL UNIQUE, allow_attempts INTEGER NOT NULL, allow_tokens INTEGER NOT NULL, allow_embeddings INTEGER NOT NULL, raw_request_json TEXT NOT NULL, created_at DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS wf_tickets(resv_id TEXT PRIMARY KEY, wf_id TEXT NOT NULL, epoch INTEGER NOT NULL, opened_at DOUBLE PRECISION)",
]
TERMINAL_OK = ("completed", "abstained", "clarification_required")


class NotDurable(Exception):
    def __init__(self, reason): super().__init__(reason); self.reason = reason


class DurableRuntime:
    def __init__(self, svc, gov: Governor, lease_s: float | None = None, ticket_ttl_s: float | None = None, clock=None):
        self.svc, self.gov, self.repo = svc, gov, svc.repo
        self.lease_s = float(lease_s if lease_s is not None else os.environ.get("EDUMAS_DURABLE_LEASE_S", "15"))
        self.ticket_ttl_s = float(ticket_ttl_s if ticket_ttl_s is not None else os.environ.get("EDUMAS_DURABLE_TICKET_TTL_S", "120"))
        self.dur = Durable(self.repo, lease_s=self.lease_s, clock=clock)
        with self.repo.tx():
            if not self.repo.q("SELECT 1 FROM schema_migrations_app WHERE version='016_durable_runtime'"):
                for d in DDL: self.repo.x(d)
                self.repo.x("INSERT INTO schema_migrations_app VALUES('016_durable_runtime', ?)", (time.time(),))

    # ------------------------------------------------------------------ submission
    def submit(self, session_id: str, raw_req: dict, mode: str, resv_id: str, lease_id: str, idempotency_key: str | None = None, principal=None, arm: str | None = None, controls: dict | None = None) -> dict:
        import contextlib
        from . import armctl
        from .request_norm import normalize
        from .service import MODES, POLICY_ALIASES
        if mode not in MODES: raise NotDurable("unknown_mode")
        c = armctl.resolve(arm, **(controls or {})) if (arm or controls) else None      # M23: educational single-agent arms have a durable form (accept-then-generate; see edu/accept.py)
        edu_arm = c is not None and getattr(c, "pedagogy", "none") in ("p0p", "p1p", "p3")
        if self.svc.memory is not None and self.svc.memory.learner_of(session_id) and not edu_arm: raise NotDurable("durable_memory_sessions_unsupported")
        req, notes = normalize(dict(raw_req))
        if notes["clarify"]: raise NotDurable("clarification_needs_no_workflow")
        with (armctl.use(c) if c is not None else contextlib.nullcontext()): plan = self.svc.plan(req, mode)
        if plan is None: raise NotDurable("mode_has_no_durable_form")
        key = idempotency_key or raw_req.get("idempotency_key")
        run_id = ("run_" + hashlib.sha256(f"{session_id}\0{key}".encode()).hexdigest()[:12]) if key else "run_" + uuid.uuid4().hex[:12]
        if key:
            ex = self.repo.q("SELECT wf_id,session_id FROM wf_admission WHERE run_id=?", (run_id,))
            if ex: return {**self.status(ex[0][0]), "replayed": True}
        if self.repo.q("SELECT 1 FROM wf_admission WHERE base_resv_id=?", (resv_id,)): raise AdmissionError("reservation_already_bound", resv_id)      # one workflow per reservation
        allow = self.gov.check_reservation(resv_id, lease_id)       # raises AdmissionError: unknown / not reserved / lease expired / candidate mismatch
        stored = json.dumps(raw_req, sort_keys=True)
        if edu_arm:      # ACCEPTED-INPUT BOUNDARY: the learner's evidence is committed (idempotently, keyed by the run id) before the workflow exists; generation is the recoverable step
            acc = self.svc.edu_accept(session_id, raw_req, principal, run_id, c); learner = acc["learner_id"]
            stored = json.dumps({"__envelope__": 1, "req": raw_req, "arm": arm, "controls": controls, "principal_id": principal.principal_id if principal is not None else None, "learner": learner}, sort_keys=True)
        wf_id = self.dur.submit(plan["wf_name"], req, session_id, plan["policy"], plan["ctx_mode"], run_id=run_id, wf_args=tuple(plan["wf_args"]))      # idempotent on run_id
        with self.repo.tx():      # a crash between the two commits leaves a workflow without binding: re-submitting the same key completes it, and a worker fails it closed (see execute)
            self.repo.x("INSERT INTO wf_admission VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(wf_id) DO NOTHING", (wf_id, run_id, session_id, mode, allow["campaign_id"], lease_id, resv_id, allow["attempts"], allow["tokens"],
                                                                                                                  allow["embeddings"], stored, time.time()))
        return self.status(wf_id)

    # ------------------------------------------------------------------ execution (one lease epoch)
    def _adm(self, wf_id):
        r = self.repo.q("SELECT wf_id,run_id,session_id,mode,campaign_id,lease_id,base_resv_id,allow_attempts,allow_tokens,allow_embeddings,raw_request_json FROM wf_admission WHERE wf_id=?", (wf_id,))
        return dict(zip(("wf_id", "run_id", "session_id", "mode", "campaign_id", "lease_id", "base_resv_id", "allow_attempts", "allow_tokens", "allow_embeddings", "raw_request_json"), r[0])) if r else None

    def tickets(self, wf_id) -> list[dict]:
        out = []
        for resv_id, epoch in self.repo.q("SELECT resv_id,epoch FROM wf_tickets WHERE wf_id=? ORDER BY epoch", (wf_id,)):
            j = self.gov.journal(resv_id); rv = self.gov.reservation(resv_id) or {}
            out.append({"resv_id": resv_id, "epoch": epoch, "status": rv.get("status"), "outcome": rv.get("outcome"), "charged_attempts": rv.get("charged_attempts"), "charged_tokens": rv.get("charged_tokens"),
                        "dispatches": {"generation": j["generation"], "encoder": j["encoder"], "unknown_outcomes": j["unknown_outcomes"]}})
        return out

    def _open_ticket(self, adm, lease: Lease):
        wf_id = adm["wf_id"]; prior = [r[0] for r in self.repo.q("SELECT resv_id FROM wf_tickets WHERE wf_id=? ORDER BY epoch", (wf_id,))]
        if not prior:
            tk = self.gov.open_turn(adm["base_resv_id"], adm["lease_id"], ttl_s=self.ticket_ttl_s)
        else:
            used_a = used_t = used_e = 0
            for rid in prior:
                rv = self.gov.reservation(rid) or {}
                if rv.get("status") in ("reserved", "active"): self.gov.settle(rid, 0, 0, bool(rv.get("dispatched")), "interrupted")      # the dead epoch's ticket: journal-authoritative charge, slot freed
                rv = self.gov.reservation(rid) or {}; j = self.gov.journal(rid)
                used_a += int(rv.get("charged_attempts") or 0); used_t += int(rv.get("charged_tokens") or 0); used_e += j["encoder"]
            rem = {"attempts": adm["allow_attempts"] - used_a, "tokens": adm["allow_tokens"] - used_t, "embeddings": adm["allow_embeddings"] - used_e}
            if rem["attempts"] <= 0 or rem["tokens"] <= 0: raise AdmissionError("workflow_allowance_exhausted", json.dumps(rem))
            gid = f"{wf_id}:e{lease.epoch}"
            rid = list(self.gov.reserve_group(adm["campaign_id"], adm["lease_id"], gid, {"resume": {k: max(0, v) for k, v in rem.items()}}, ttl_s=self.ticket_ttl_s).values())[0]
            tk = self.gov.open_turn(rid, adm["lease_id"], ttl_s=self.ticket_ttl_s)
        self.repo.x("INSERT INTO wf_tickets VALUES(?,?,?,?)", (tk.resv_id, wf_id, lease.epoch, time.time()))
        return tk

    def _fail(self, adm, lease: Lease, detail: str):
        """Terminal, published failure under the workflow lease (fenced, same transaction as the workflow marker)."""
        resp = {"status": "failed", "answer": "", "route": "", "detail": detail}
        try:
            if not self.repo.get_run(adm["run_id"]): self.repo.start_run(adm["run_id"], adm["session_id"], "DURABLE", "durable/none")
            self.repo.abort_run(adm["run_id"], "failed", resp, in_tx=self.dur.publish_hook(lease))
        except FencedOut: pass

    async def execute(self, lease: Lease) -> dict:
        """Run one lease epoch of an already-acquired workflow to a terminal state, a fenced exit or an interruption (exception/cancel leaves the lease to expire -> recovery)."""
        adm = self._adm(lease.wf_id)
        if adm is None:      # never bound to a reservation (submit crashed between its two commits): no authority to dispatch => terminal failure, zero provider requests
            row = self.dur.get(lease.wf_id); adm = {"run_id": row["run_id"], "session_id": row["session_id"]}; self._fail(adm, lease, "admission refused: workflow_not_bound"); return {"wf_id": lease.wf_id, "status": "failed", "detail": "workflow_not_bound"}
        if os.environ.get("EDUMAS_REQUIRE_BUDGET") == "1" and not self.gov.claim_process(adm["campaign_id"]):      # M14-A invariant: campaigns are single-process (no global in-flight cap exists)
            self.dur.release(lease); return {"wf_id": lease.wf_id, "status": "requeued", "detail": "campaign_bound_to_another_process"}
        try:
            tk = self._open_ticket(adm, lease)
        except Overloaded:
            self.dur.release(lease); return {"wf_id": lease.wf_id, "status": "requeued", "detail": "campaign_concurrency"}
        except AdmissionError as e:
            self._fail(adm, lease, f"admission refused: {e.reason}"); return {"wf_id": lease.wf_id, "status": "failed", "detail": f"admission refused: {e.reason}"}
        gov = self.gov
        acct = TurnAccount(max_calls=tk.max_calls, max_tokens=tk.max_tokens, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: gov.mark_dispatched(tk.resv_id, att), on_result=lambda att, usage: gov.record_result(att, usage))
        acct.resv_id, acct.campaign_id = tk.resv_id, tk.campaign_id; acct.on_check = lambda: gov.assert_active(tk.resv_id)
        TURN_ACCOUNT.set(acct); stop = asyncio.Event(); outcome = "interrupted"; res = None
        payload = json.loads(adm["raw_request_json"]); arm = controls = principal = None; raw = payload
        if isinstance(payload, dict) and payload.get("erased"):      # the turn was erased while the workflow waited: no provider call, a content-free terminal failure
            self._fail(adm, lease, "source_erased"); self.gov.settle(tk.resv_id, 0, 0, False, "failed"); return {"wf_id": lease.wf_id, "run_id": lease.run_id, "epoch": lease.epoch, "status": "failed", "detail": "source_erased", "resv_id": tk.resv_id}
        if isinstance(payload, dict) and payload.get("__envelope__"):      # the worker acts with the SUBMITTING principal, scoped to this one learner (never admin, never another learner)
            from .auth import Principal, AuthError
            raw, arm, controls = payload["req"], payload.get("arm"), payload.get("controls")
            if self.svc.memory is not None and self.svc.memory.enforce:
                if self.svc.memory.session_principal(adm["session_id"]) != payload.get("principal_id"): self._fail(adm, lease, "principal_no_longer_bound"); self.gov.settle(tk.resv_id, 0, 0, False, "failed"); return {"wf_id": lease.wf_id, "status": "failed", "detail": "principal_no_longer_bound"}
                principal = Principal(payload["principal_id"], frozenset({payload["learner"]}), False)
        task = asyncio.ensure_future(self.svc.turn(adm["session_id"], raw, adm["mode"], run_id=lease.run_id, durable=(self.dur, lease), principal=principal, arm=arm, controls=controls))

        async def beat():
            while not stop.is_set():
                try: await asyncio.wait_for(stop.wait(), timeout=max(0.05, self.lease_s / 3))
                except asyncio.TimeoutError: pass
                if stop.is_set(): return
                if not self.dur.heartbeat(lease) or not gov.extend(tk.resv_id, self.ticket_ttl_s): task.cancel(); return      # fenced out or the ticket is no longer live: stop dispatching
        hb = asyncio.ensure_future(beat())
        try:
            res = await task; outcome = "completed" if res.status in TERMINAL_OK else ("interrupted" if res.status == "fenced" else "failed")
        except asyncio.CancelledError:
            outcome = "interrupted"
            if not stop.is_set() and not task.cancelled(): task.cancel()
            raise
        except Exception: outcome = "failed"
        finally:
            stop.set(); hb.cancel()
            try: gov.settle(tk.resv_id, acct.attempts(), acct.tokens_committed(), acct.dispatched, outcome, acct.embeddings_used)
            except Exception: pass
        return {"wf_id": lease.wf_id, "run_id": lease.run_id, "epoch": lease.epoch, "status": res.status if res else "failed", "resv_id": tk.resv_id}

    # ------------------------------------------------------------------ worker control
    def recover(self) -> dict:
        reaped = self.gov.reap(); wf = self.dur.recover_expired(); return {"requeued_or_dead": wf, "reaped_tickets": reaped}

    def acquire(self, owner: str, wf_id: str | None = None) -> Lease | None:
        return self.dur.acquire(owner, wf_id)

    # ------------------------------------------------------------------ readback
    def status(self, wf_id: str) -> dict:
        row = self.dur.get(wf_id); adm = self._adm(wf_id)
        if not row or not adm: raise KeyError(wf_id)
        out = {"wf_id": wf_id, "run_id": row["run_id"], "session_id": row["session_id"], "status": row["status"], "attempts": row["attempts"], "max_attempts": row["max_attempts"], "epoch": row["epoch"],
               "campaign_id": adm["campaign_id"], "allowance": {"attempts": adm["allow_attempts"], "tokens": adm["allow_tokens"], "embeddings": adm["allow_embeddings"]},
               "tickets": self.tickets(wf_id), "checkpoints": [c["node"] if isinstance(c, dict) and "node" in c else c for c in self.dur.checkpoints(wf_id)] if hasattr(self.dur, "checkpoints") else []}
        run = self.repo.get_run(row["run_id"])
        if run and run["status"] != "running":
            rj = json.loads(run["response_json"]) if run.get("response_json") else {}
            out["result"] = {"status": rj.get("status", run["status"]), "answer": rj.get("answer", ""), "detail": rj.get("detail", ""), "run_id": row["run_id"], "trace_ref": f"/v1/runs/{row['run_id']}"}
        rc = self.repo.q("SELECT receipt_sha256 FROM run_receipts WHERE run_id=?", (row["run_id"],)); rt = self.repo.q("SELECT receipt_sha256 FROM run_receipts_terminal WHERE run_id=?", (row["run_id"],))
        out["receipts"] = {"pre": rc[0][0] if rc else None, "terminal": rt[0][0] if rt else None}
        return out


class WorkerLoop:
    """In-process worker: reaps/recovers, acquires queued workflows and runs each epoch inside the bounded TurnScheduler (its workers/queue/deadline/cancellation/drain are reused as-is)."""
    def __init__(self, rt: DurableRuntime, sch, owner: str | None = None, poll_s: float = 0.5):
        self.rt, self.sch, self.owner, self.poll_s = rt, sch, owner or f"w{os.getpid()}-{uuid.uuid4().hex[:6]}", poll_s; self.task = None; self.stopping = False

    async def tick(self) -> int:
        n = 0
        try: self.rt.recover()
        except Exception: pass
        while self.sch.accepting and self.sch.active + self.sch.q.qsize() < self.sch.workers_n + self.sch.queue_max:
            lease = self.rt.acquire(self.owner)
            if lease is None: break
            async def factory(lease=lease): return await self.rt.execute(lease)
            try: await self.sch.submit(factory, deadline_s=float(os.environ.get("EDUMAS_DURABLE_DEADLINE_S", "3600")), name="durable")
            except Overloaded: self.rt.dur.release(lease); break
            n += 1
        return n

    async def run(self):
        while not self.stopping:
            try: await self.tick()
            except Exception: pass
            await asyncio.sleep(self.poll_s)

    def start(self): self.task = asyncio.ensure_future(self.run())

    async def stop(self):
        self.stopping = True
        if self.task: self.task.cancel(); await asyncio.gather(self.task, return_exceptions=True)
