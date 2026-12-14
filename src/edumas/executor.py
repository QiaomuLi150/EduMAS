"""Bounded async DAG executor: lineage, generation fencing, transactional commits, selective vs full recovery."""
from __future__ import annotations
import asyncio, json, time
from contextlib import nullcontext
from dataclasses import dataclass, field
from .config import Config
from .contracts import Artifact, PAYLOADS, new_id, sha
from .inference import LLM, RequestBudget, BudgetExceeded, Deadline
from .agents import run_agent, PROMPT_VERSION, AgentResult, UPSTREAM
from .context import build_context, preservation_check
from .knowledge import Graph
from .storage import Repo, StaleVersion
from .durable import FencedOut
from .report import build_report
from . import validators as V
from . import hygiene
from .workflows import Workflow, Node


def _forced_verification() -> bool:
    import os
    from . import armctl
    c = armctl.current()
    return bool(c is not None and c.verification == "forced" and os.environ.get("EDUMAS_M411", "1") != "0")   # rollback: EDUMAS_M411=0


def _m412() -> bool:
    import os
    return os.environ.get("EDUMAS_M412", "1") != "0"


def _m410() -> bool:
    import os
    return os.environ.get("EDUMAS_M410", "1") != "0"   # M4.10 rollback: EDUMAS_M410=0


class InvalidDurableState(Exception):
    """The persisted workflow does not bind a safe execution or publication."""


@dataclass
class RunResult:
    run_id: str
    route: str
    policy: str
    ctx_mode: str
    status: str                       # completed|clarification_required|abstained|failed
    answer: str = ""
    detail: str = ""
    verification_scope: str = ""
    internal: dict = field(default_factory=dict)       # evaluator-only view of artifacts (not user visible)
    node_executions: list[dict] = field(default_factory=list)
    recoveries: list[dict] = field(default_factory=list)
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_unknown: int = 0
    latency_s: float = 0.0
    preservation: dict = field(default_factory=dict)
    session_id: str = ""
    unresolved: bool = False
    verdicts: list = field(default_factory=list)
    attempts: list = field(default_factory=list)
    service_s: float = 0.0
    verification_report: dict = field(default_factory=dict)
    publication: dict = field(default_factory=dict)


MIN_CALLS = {"solver": 2, "diagnostic": 1, "teaching": 1, "verifier": 2, "curriculum": 0}   # optimistic minimum calls per node (tool follow-up included)


class Executor:
    def __init__(self, cfg: Config, llm: LLM, repo: Repo, graph: Graph | None = None, faults=None):
        self.cfg, self.llm, self.repo, self.graph, self.faults = cfg, llm, repo, graph, faults
        self.node_timeout = 60.0
        self.index = None
        self.skills = None   # M7: Registry when EDUMAS_SKILLS=1 (default OFF => M6.2 behaviour)
        self.router = None   # M7.1: routing cascade (None => the sealed strict grammar through Registry.try_deterministic)

    async def run(self, wf: Workflow, req: dict, session_id: str, policy: str = "selective", ctx_mode: str = "compiled",
                  run_id: str | None = None, max_calls: int | None = None, key: str | None = None,
                  route_reason: str = "", skills_cfg: tuple | None = None, dur=None, lease=None) -> RunResult:
        if dur is not None:
            if lease is None or dur.repo is not self.repo or run_id not in (None, lease.run_id):
                raise ValueError("Durable execution requires its own workflow lease and repository")
            run_id = lease.run_id
        scope = self.repo.workflow_writes(lambda: dur.fence(lease)) if dur is not None else nullcontext()
        try:
            with scope:
                if dur is not None:
                    with self.repo.tx():
                        persisted = dur.get(lease.wf_id)
                        spec = json.loads(persisted["workflow"])
                        from .workflows import build
                        if (persisted["session_id"] != session_id or persisted["policy"] != policy
                                or persisted["ctx_mode"] != ctx_mode or json.loads(persisted["request_json"]) != req
                                or build(*spec) != wf):
                            raise ValueError("Invocation does not match the durable workflow")
                        existing = self.repo.get_run(run_id)
                        if existing and (existing["session_id"], existing["status"], existing["route"], existing["policy"]) != (
                                session_id, "running", wf.name, f"{policy}/{ctx_mode}"):
                            raise ValueError("Existing application run does not match the running workflow")
                return await self._run(wf, req, session_id, policy, ctx_mode, run_id, key, max_calls,
                                       route_reason, skills_cfg, dur, lease)
        except FencedOut:
            return RunResult(run_id, wf.name, policy, ctx_mode, "fenced", session_id=session_id,
                             detail="lease expired or superseded; no further durable writes")

    async def _run(self, wf, req, session_id, policy, ctx_mode, run_id, key, max_calls,
                   route_reason, skills_cfg, dur, lease):
        run_id = run_id or new_id("run")
        resuming = bool(dur and self.repo.get_run(run_id))
        mem_rejected = None
        if any(k.startswith("_mem") for k in req):   # M8.1 executor boundary: memory enters agent contexts only with a proof from an authorised retrieval for THIS session+run
            from .auth import verify_mem_proof
            if not verify_mem_proof(req, session_id, run_id):
                mem_rejected = "missing_or_invalid_memory_proof"
                req = {k: v for k, v in req.items() if not k.startswith("_mem")}
        budget = RequestBudget(max_calls=max_calls or self.cfg.limits.max_calls_per_request,
                               deadline_s=self.cfg.limits.request_deadline_s,
                               journal=(dur, lease) if dur else None)
        st, rid = ("resume", run_id) if resuming else self.repo.start_run(run_id, session_id, wf.name, f"{policy}/{ctx_mode}", key)
        if st == "duplicate":
            old = self.repo.get_run(rid)
            import json
            if not old or old["session_id"] != session_id:   # M6.2: idempotency keys are session-scoped; never expose another session's outcome or run id
                return RunResult(run_id=run_id, route=wf.name, policy=policy, ctx_mode=ctx_mode, status="failed", answer="",
                                 detail="idempotency key belongs to another session", session_id=session_id)
            if old["status"] == "running" or not old["response_json"]:
                return RunResult(run_id=rid, route=wf.name, policy=policy, ctx_mode=ctx_mode, status="failed", answer="",
                                 detail="duplicate request in flight", session_id=session_id)
            r = json.loads(old["response_json"])
            return RunResult(run_id=rid, route=wf.name, policy=policy, ctx_mode=ctx_mode, status=r.get("status", "failed"),
                             answer=r.get("answer", ""), detail="duplicate idempotency key; returned original run", session_id=session_id,
                             verification_scope=r.get("verification_scope", ""))
        base_version = self.repo.get_run(run_id)["base_version"]
        S = _State(wf=wf, req=req, sid=session_id, run_id=run_id, budget=budget, policy=policy, ctx_mode=ctx_mode,
                   base_version=base_version, history=self.repo.history(session_id))
        S.dur, S.lease = dur, lease
        S.skills, S.router = (self.skills, self.router) if skills_cfg is None else skills_cfg   # per-run execution policy (M7.1/M9): skill-first runs carry their own registry/router
        res = RunResult(run_id=run_id, route=wf.name, policy=policy, ctx_mode=ctx_mode, status="failed", session_id=session_id)
        if mem_rejected:
            self.repo.event(run_id, "memory_rejected", {"reason": mem_rejected})
        if req.get("_mem_used"):   # M8: which memory items (ids+versions) each role saw
            self.repo.event(run_id, "memory_used", {"items": req["_mem_used"]})
        fenced = False
        try:
            if resuming:
                with self.repo.tx():
                    self._resume(S)
            else:
                self.repo.event(run_id, "run_started", {"route": wf.name, "reason": route_reason, "policy": policy, "ctx": ctx_mode})
                if dur is not None and self.learner_version is not None: self._learner_state_changed(run_id, session_id, [])      # M25: record the version this execution starts from
            await asyncio.wait_for(self._loop(S, res), timeout=budget.deadline_s)
        except InvalidDurableState as e:
            res.status, res.detail = "failed", str(e)
        except FencedOut:
            S.cancel_all(); fenced = True
            res.status, res.detail = "fenced", "lease epoch superseded; nothing published by this worker"
        except asyncio.TimeoutError:
            S.cancel_all()
            res.status, res.detail = "failed", "request deadline exceeded"
        except (BudgetExceeded, Deadline) as e:
            S.cancel_all()
            res.status, res.detail = "failed", f"budget: {e}"
        finally:
            S.cancel_all()
        att = budget.attempt_log
        res.attempts = att
        res.calls = len(att)                                              # canonical: one record per dispatched inference attempt
        res.prompt_tokens = sum(a.get("prompt_tokens") or 0 for a in att)
        res.completion_tokens = sum(a.get("completion_tokens") or 0 for a in att)
        res.usage_unknown = sum(1 for a in att if not a.get("usage_known"))   # unknown != zero: counted here, never silently 0
        res.service_s = sum(a.get("latency_s") or 0 for a in att)          # sum of per-attempt service time (overlaps under concurrency)
        res.node_executions, res.recoveries = S.executions, S.recoveries
        res.preservation = S.preservation
        res.internal = {n: {"payload": a.payload, "status": a.validation_status, "artifact_id": a.artifact_id,
                            "content_hash": a.content_hash} for n, a in S.results.items()}
        res.verification_report = self._report(S, res)
        if fenced:
            res.latency_s = time.monotonic() - budget.started
            return res   # M10: a fenced-out worker publishes nothing and writes nothing further
        from .release import final_gate
        gate_notes = final_gate(S.req, res)   # shared final-response gate (same function for every policy): hint withholding + strict output form on the exact published text
        if gate_notes: self.repo.event(run_id, "final_response_gate", {"notes": gate_notes})
        # publication guard: no invalidated/rejected artifact may be referenced by a published response
        refs = [{"node": n, "artifact_id": a.artifact_id, "content_hash": a.content_hash, "generation": S.gens.get(n, 0),
                 "status": a.validation_status} for n, a in S.results.items()]
        if res.status == "completed" and any(r["artifact_id"] in S.invalid_ids for r in refs):
            res.status, res.answer, res.detail = "failed", "", "publication blocked: invalidated artifact in lineage"
            self.repo.event(run_id, "publication_blocked", {"refs": refs})
        if dur and res.status != "completed":
            refs = []
        pub = {"response_sha256": sha(res.answer), "artifact_refs": refs, "skipped_nodes": sorted(S.skipped), "expected_version": base_version,
               "route": wf.name}
        res.publication = pub
        # commit: CAS on session version; stale => nothing published
        resp = {"status": res.status, "answer": res.answer, "route": wf.name, "detail": res.detail, "artifact_refs": [r["artifact_id"] for r in refs],
                "verification_scope": res.verification_scope}     # M4.4.4: replay carries the same qualification
        try:
            terminal_tx = self.repo.tx() if dur else nullcontext()
            with terminal_tx:
                hook = dur.publish_hook(lease) if dur else None
                if dur and res.status == "completed":
                    self._verify_published_lineage(S)
                self.repo.record_inference(run_id, att)
                if dur:
                    dur.commit_provider_results(lease, att)
                self.repo.event(run_id, "verification_report", res.verification_report)
                if res.status in ("completed", "clarification_required", "abstained"):
                    how = self.repo.finish_run(run_id, session_id, base_version, res.status, resp, req["text"], in_tx=hook)
                    if how == "already_published":
                        self.repo.event(run_id, "publication_idempotent_noop", {"epoch": lease.epoch if lease else None})
                    else:
                        self.repo.event(run_id, "publication_committed", {**pub, "cas": "ok", "new_version": base_version + 1})
                else:
                    self.repo.abort_run(run_id, "failed", resp, in_tx=hook)
                    self.repo.event(run_id, "no_publication", {**pub, "status": res.status})
        except FencedOut:
            res.status, res.detail = "fenced", "lease epoch superseded at publication; nothing published by this worker"
        except (StaleVersion, InvalidDurableState) as e:
            stale = isinstance(e, StaleVersion)
            res.status, res.answer = "failed", ""
            res.detail = f"stale session version: {e}" if stale else str(e)
            terminal_status = "stale_rejected" if stale else "failed"
            with (self.repo.tx() if dur else nullcontext()):
                if dur:
                    self.repo.record_inference(run_id, att)
                    dur.commit_provider_results(lease, att)
                self.repo.abort_run(run_id, terminal_status,
                                    {"status": "failed", "answer": "", "route": wf.name, "detail": res.detail},
                                    in_tx=dur.publish_hook(lease) if dur else None)
                detail = {**pub, "cas": "stale", "expected_version": base_version} if stale else {"reason": res.detail}
                self.repo.event(run_id, "stale_commit_rejected" if stale else "publication_blocked", detail)
        res.latency_s = time.monotonic() - budget.started                 # wall: request admission -> after durable commit
        return res

    # ------------------------------------------------------------------
    async def _loop(self, S: "_State", res: RunResult):
        wf = S.wf
        nodes = wf.by_name()
        while True:
            # launch ready nodes
            for n in wf.topo():
                node = nodes[n]
                if n in S.results or n in S.tasks or n in S.terminal or n in S.skipped:
                    continue
                if all(d in S.results or d in S.skipped for d in node.deps):
                    if node.gated and self._skip_gated(S, node):
                        continue
                    gen = S.gens.get(n, 0)
                    S.tasks[n] = asyncio.create_task(asyncio.wait_for(self._exec_node(S, node, gen), timeout=self.node_timeout))
            if not S.tasks:
                if all(n in S.results or n in S.skipped for n in nodes):
                    problems = self._gate(S)
                    if not problems:
                        self._compose(S, res); return
                    self.repo.event(S.run_id, "gate_rejected", {"problems": problems})
                    if not self._recover(S, problems, res):
                        return
                    continue
                if S.terminal:   # clarify/abstain/failed node
                    status, detail = S.terminal_info
                    res.status, res.detail = status, detail
                    res.answer = {"clarification_required": "I need a bit more information: ",
                                  "abstained": "I could not produce a reliable response. "}.get(status, "") + detail
                    return
                res.status, res.detail = "failed", "no progress"; return
            done, _ = await asyncio.wait(S.tasks.values(), return_when=asyncio.FIRST_COMPLETED)
            names = {t: k for k, t in S.tasks.items()}
            for t in done:
                name = names[t]
                if S.tasks.get(name) is not t:     # already invalidated/fenced by an earlier recovery in this batch
                    continue
                del S.tasks[name]
                try:
                    out = t.result()
                except asyncio.CancelledError:
                    continue
                except asyncio.TimeoutError:
                    out = ("fail", [{"code": "node_timeout", "node": name, "detail": "node exceeded its time limit"}])
                except (BudgetExceeded, Deadline, FencedOut):
                    raise
                except Exception as e:   # operational failure
                    out = ("fail", [{"code": "node_exception", "node": name, "detail": f"{type(e).__name__}: {str(e)[:150]}"}])
                kind = out[0]
                if kind == "ok":
                    S.results[name] = out[1]
                    if self.faults and hasattr(self.faults, "after_node"):
                        self.faults.after_node(S, name, self.repo)   # harness-owned late injection
                elif kind == "late":
                    pass   # fenced out
                elif kind == "cap_skip":
                    S.skipped.add(name); S.cap_skipped = getattr(S, "cap_skipped", set()) | {name}
                    S.verdicts.append({"node": name, "verdict": "NOT_RUN", "reason": "verifier denied by the token cap before upstream dispatch; solver answer published unverified"})
                    self.repo.event(S.run_id, "node_skipped", {"node": name, "reason": "cap_denied", "detail": str(out[1])[:200]})
                elif kind == "fail":
                    if not self._recover(S, out[1], res):
                        return
                elif kind in ("clarify", "abstain"):
                    S.terminal.add(name)
                    S.terminal_info = ("clarification_required" if kind == "clarify" else "abstained", out[1])
                    S.cancel_all()
                    res.status, res.detail = S.terminal_info
                    res.answer = {"clarification_required": "I need a bit more information: ",
                                  "abstained": "I could not produce a reliable response. "}[res.status] + out[1]
                    return

    # ------------------------------------------------------------------
    async def _exec_node(self, S: "_State", node: Node, gen: int):
        attempt_id = new_id("att")
        t0 = time.time()
        self.repo.event(S.run_id, "attempt_started", {"attempt_id": attempt_id, "node": node.name, "gen": gen,
                                                     "session_version": S.base_version, "t": t0})
        from .metrics import METRICS
        _t = time.perf_counter()
        try:
            out = await self._exec_node_inner(S, node, gen, attempt_id, t0)
            METRICS.observe("agent_latency_s", time.perf_counter() - _t, role=node.role)
        except asyncio.CancelledError:      # fenced/cancelled: record disposition, never publish
            self._attempt(S, attempt_id, node, gen, "cancelled", self._ncalls(S, attempt_id), t0, "cancelled by fence/timeout/deadline")
            self.repo.event(S.run_id, "attempt_disposition", {"attempt_id": attempt_id, "node": node.name, "gen": gen, "disposition": "cancelled"})
            raise
        self._skill_finish(S, attempt_id, out)
        d = {"ok": "committed", "fail": "committed_rejected_or_failed", "late": "discarded_stale_generation"}.get(out[0], out[0])
        self.repo.event(S.run_id, "attempt_disposition", {"attempt_id": attempt_id, "node": node.name, "gen": gen, "disposition": d})
        return out

    def _learner_curriculum(self, S, payload: dict) -> dict:
        """M8: concept-level learner evidence (supported, current, authorised: already retrieved into req['_mem_c']) reorders prerequisites; never removes evidence."""
        ev = S.req.get("_mem_c") or {}
        if not ev or not payload.get("prerequisites"): return payload
        weak = [c for c, st in ev.items() if st == "struggling"]
        pre = payload["prerequisites"]
        payload = {**payload, "prerequisites": sorted(pre, key=lambda p: (p not in weak, pre.index(p))), "learner_evidence": [{"concept": c, "state": st} for c, st in ev.items()]}
        return payload

    def _skill_begin(self, S, node, attempt_id, chash):
        """M7: open a skill-invocation record (None when skills are off). LLM/hybrid roles are recorded with their wrapper skill."""
        if S.skills is None:
            return None
        spec = S.skills.spec_for(node.role) if node.role != "curriculum" else S.skills.load("concept_graph_navigation")
        if spec is None:
            return None
        inv = {"inv_id": new_id("sk"), "run_id": S.run_id, "node": node.name, "node_attempt_id": attempt_id, "skill_id": spec.id, "skill_version": spec.version,
               "mode": spec.mode, "status": "llm_path", "fallback_reason": "", "input_hash": chash, "t0": time.time()}
        S.skill_inv[attempt_id] = inv
        return inv

    def _skill_finish(self, S, attempt_id, out):
        inv = S.skill_inv.pop(attempt_id, None)
        if inv is None:
            return
        node = inv["node"]
        art = out[1] if out[0] == "ok" else S.rejected_art.get(node)
        inv["output_artifact_id"] = getattr(art, "artifact_id", None)
        inv["final_status"] = out[0]
        inv["validation"] = ",".join(getattr(art, "checks", []) or []) if art is not None else ""
        log = [a for a in S.budget.attempt_log if a.get("node_attempt_id") == attempt_id]
        inv["llm_attempts"] = len(log)
        inv["prompt_tokens"] = sum(a.get("prompt_tokens") or 0 for a in log); inv["completion_tokens"] = sum(a.get("completion_tokens") or 0 for a in log)
        inv["latency_s"] = round(time.time() - inv.pop("t0"), 3)
        if inv["mode"] == "deterministic":
            inv["status"] = "applied" if out[0] == "ok" else "applied_rejected"
        elif inv["fallback_reason"]:
            inv["status"] = "fallback_to_agent"
        inv["tried"] = inv.get("tried", [])
        self.repo.record_skill(inv)
        self.repo.event(S.run_id, "skill_invocation", {k: inv[k] for k in ("skill_id", "skill_version", "mode", "status", "node", "llm_attempts", "tool_calls", "output_artifact_id") if k in inv})

    def _ncalls(self, S, attempt_id):
        return sum(1 for a in S.budget.attempt_log if a.get("node_attempt_id") == attempt_id)

    async def _exec_node_inner(self, S: "_State", node: Node, gen: int, attempt_id: str, t0: float):
        S.n_exec[node.name] = S.n_exec.get(node.name, 0) + 1
        inputs = {}
        in_ids, in_hashes = [], []
        for d in node.deps:
            a = S.results[d]
            inputs[a.artifact_type] = a.payload
            in_ids.append(a.artifact_id); in_hashes.append(a.content_hash)
            self.repo.event(S.run_id, "artifact_consumed", {"consumer_attempt": attempt_id, "consumer_node": node.name, "gen": gen,
                                                          "parent_artifact_id": a.artifact_id, "parent_hash": a.content_hash,
                                                          "parent_node": d, "parent_status": a.validation_status})
        req = {**S.req, "_check": True} if S.wf.name == "CHECK" else S.req
        ctx, chash = build_context(S.ctx_mode, node.role, req, S.base_version, S.history, self._role_inputs(S, node, inputs),
                                   raw_trace=S.raw_trace if S.ctx_mode == "full_history" else None)
        S.preservation[node.name] = preservation_check(req, ctx)
        feedback = S.feedback.get(node.name, "")
        tool_log: list = []
        if node.role == "curriculum":
            sk_inv = self._skill_begin(S, node, attempt_id, chash)
            if sk_inv is not None:
                sk_inv.update(status="applied", mode="deterministic")
            q = req["text"] + " " + (inputs.get("Diagnosis", {}).get("misconception") or "")
            if self.index is not None:
                try:
                    ids = await self.index.search(q, 2)
                    payload = self.graph.evidence(q, ids, mode="qdrant")
                except Exception as e:   # explicit, recorded fallback; never silent
                    payload = self.graph.evidence(q); payload["retrieval_mode"] = f"local_alias (qdrant failed: {type(e).__name__})"
            else:
                payload = (self.graph.evidence(q) if self.graph else {"concepts": [], "prerequisites": [], "uncovered": True})
            payload = self._learner_curriculum(S, payload)
        else:
            ar = None
            sk_inv = self._skill_begin(S, node, attempt_id, chash)
            if sk_inv is not None:
                if S.router is not None:   # M7.1 cascade: strict -> normalized -> typed LLM args, all through the same gates; routing overhead is charged to this node attempt
                    rr = await S.router.route(node.role, S.req, self.llm, S.budget, {"run_id": S.run_id, "node": node.name, "node_attempt_id": attempt_id, "gen": gen, "role": node.role})
                    spec, sres, tried = rr.spec, rr.result, rr.tried + [{"route_path": rr.path, "route_reason": rr.reason, "formats": rr.formats, "overhead": rr.overhead, "routing_version": "r1", "mode": S.router.mode}]
                else:
                    spec, sres, tried = S.skills.try_deterministic(node.role, S.req)
                sk_inv["tried"] = tried
                if sres is not None:
                    sk_inv.update(skill_id=spec.id, skill_version=spec.version, mode="deterministic", status="applied", tool_calls=len(sres.tool_log))
                    ar = AgentResult(kind="complete", payload=sres.payload, tool_log=sres.tool_log,
                                     trace=[{"action": "skill", "skill": spec.id, "tools": [t["tool"] for t in sres.tool_log]}])
                else:
                    sk_inv["fallback_reason"] = "; ".join(f"{t.get('skill') or ('stage' + str(t['stage']) if 'stage' in t else t.get('route_path', '?'))}: {t.get('reason') or t.get('route_reason') or ''}" for t in tried)[:300]
            if ar is None:
              ar = await run_agent(
                node.role, node.out_type, ctx, self.llm, S.budget, tag=f"{S.run_id}:{node.name}",
                max_tokens=self.cfg.limits.solver_max_tokens if node.role == "solver" else None, feedback=feedback,
                reserve_calls=sum(MIN_CALLS.get(S.wf.by_name()[d].role, 1) for d in S.wf.descendants(node.name) if d not in S.skipped and d not in S.results and S.wf.by_name()[d].role == "verifier" and not S.wf.by_name()[d].gated),
                meta={"run_id": S.run_id, "node": node.name, "node_attempt_id": attempt_id, "gen": gen})
            S.raw_trace.append({"node": node.name, "actions": ar.trace})
            if ar.kind in ("clarify", "abstain"):
                if node.role == "diagnostic":   # not fatal: diagnosis simply unavailable
                    ar.kind, ar.payload = "complete", {"misconception": None, "evidence": [], "predicted_error": None,
                                                       "uncertainty": "high", "needs_clarification": True}
                else:
                    self._attempt(S, attempt_id, node, gen, ar.kind, self._ncalls(S, attempt_id), t0, ar.reason)
                    return (ar.kind, ar.reason)
            if ar.kind != "complete":
                self._attempt(S, attempt_id, node, gen, "error", self._ncalls(S, attempt_id), t0, ar.reason)
                a = S.results.get("solver")
                if (node.role == "verifier" and str(ar.reason or "").startswith("CapDenied") and a is not None and sha(a.payload) == a.content_hash
                        and (not (S.wf.name not in ("TUTOR", "DIRECT") and (S.req.get("student_attempt") or S.req.get("intent") == "check")) or self._typed_check_decides(S, a))
                        and not _forced_verification()):   # M4.11 owner decision: forced verification never publishes UNVERIFIED   # M4.4.4: CHECK composition needs the verifier's judgement -> no cap-skip
                    return ("cap_skip", ar.reason)      # M4.4 owner policy: publish the intact solver answer, explicitly UNVERIFIED
                if str(ar.reason or "").startswith("CapDenied") and _m410():
                    # M4.10: a relay cap denial is deterministic within a workflow (commitments only grow), so a retry or
                    # recovery can only be denied again. Terminate without another upstream proposal.
                    return ("abstain", "the independent check could not run within this request's token budget, so no unverified judgement is given."
                            if node.role == "verifier" else "this request reached its token budget before a reliable answer was produced.")
                return ("fail", [{"code": "agent_error", "node": node.name, "detail": ar.reason}])
            payload, tool_log = ar.payload, ar.tool_log
        # harness fault boundary (after real output, before validation); runtime cannot read the manifest
        if self.faults and hasattr(self.faults, "on_output"):
            payload = await self.faults.on_output(node.name, payload, S.n_exec[node.name])
        S.tool_logs[node.name] = tool_log
        from .contracts import PAYLOADS
        if node.out_type in PAYLOADS:   # boundary schema re-validation (also catches corrupted/malformed output)
            try:
                PAYLOADS[node.out_type].model_validate(payload)
            except Exception as e:
                status, checks, problems = "rejected", ["malformed_artifact"], [{"code": "malformed_artifact", "node": node.name,
                                                                                   "detail": str(e)[:150]}]
            else:
                status, checks, problems = self._validate(node, payload, S, inputs)
        else:
            status, checks, problems = self._validate(node, payload, S, inputs)
        problems = self._sanitize_problems(S, problems)   # M12: validators name nodes by role; a node absent from THIS workflow's DAG is not a recovery target
        if problems and node.role == "verifier" and all(p.get("node") is None for p in problems):
            # no deterministic evidence supports blaming any artifact: UNRESOLVED (not a fault, not a pass)
            S.unresolved += [p["detail"] for p in problems]
            S.verdicts.append({"node": node.name, "assessment": V.assess_verification(payload, S.req, _find(S, "Solution", fallback=inputs.get("Solution")), "student" if S.wf.name == "CHECK" else "response"), "verdict": "UNRESOLVED", "codes": [p["code"] for p in problems]})
            status, checks, problems = "unverified", checks + ["UNRESOLVED"], []
        elif node.role == "verifier":
            S.verdicts.append({"node": node.name, "assessment": V.assess_verification(payload, S.req, _find(S, "Solution", fallback=inputs.get("Solution")), "student" if S.wf.name == "CHECK" else "response"), "verdict": "PROVEN_DEFECT" if problems else "PASS",
                               "codes": [p["code"] for p in problems], "tools": [t["tool"] for t in tool_log]})
        if gen != S.gens.get(node.name, 0):   # late completion after invalidation
            self.repo.event(S.run_id, "late_completion_discarded", {"node": node.name, "attempt_id": attempt_id, "gen": gen,
                                                                   "current_gen": S.gens.get(node.name, 0)})
            self._attempt(S, attempt_id, node, gen, "discarded_late", self._ncalls(S, attempt_id), t0, "stale generation")
            return ("late",)
        art = Artifact(artifact_id=new_id("a"), run_id=S.run_id, task_id=S.run_id, agent_role=node.role,
                       artifact_type=node.out_type, attempt_id=attempt_id, input_artifact_ids=in_ids, input_hashes=in_hashes,
                       context_hash=chash, session_version=S.base_version, model_id=self.cfg.llm_model,
                       prompt_version=PROMPT_VERSION, graph_version=self.graph.version if self.graph else "",
                       content_hash=sha(payload), payload=payload,
                       validation_status=status, checks=checks)
        comp_key = sha({"role": node.role, "in": in_hashes, "ctx": chash, "gen": gen, "n": S.n_exec[node.name]})
        try:
            hook = (S.dur.commit_hook(S.lease, node.name, gen, lambda: art.artifact_id, lambda: art.validation_status,
                                      lambda: S.tool_logs.get(node.name, []), lambda: self._state_blob(S)) if S.dur else None)
            self.repo.commit_artifact(art, node.name, S.sid, comp_key, gen, lambda: gen == S.gens.get(node.name, 0), in_tx=hook)
        except StaleVersion:
            return ("late",)
        self._attempt(S, attempt_id, node, gen, "rejected" if problems else "ok", self._ncalls(S, attempt_id), t0, None)
        S.executions.append({"node": node.name, "gen": gen, "artifact_id": art.artifact_id, "status": status,
                             "calls": self._ncalls(S, attempt_id), "tools": [t["tool"] for t in tool_log],
                             "attempt_id": attempt_id, "tool_receipts": [t.get("receipt_id") for t in tool_log]})
        if problems:
            self.repo.set_status(art.artifact_id, "rejected", S.run_id, problems[0]["code"])
            S.invalid_ids.add(art.artifact_id)
            S.rejected_art[node.name] = art
            return ("fail", problems)
        return ("ok", art)

    def _role_inputs(self, S, node, inputs):
        if S.ctx_mode == "full_history":   # baseline: every artifact produced so far, raw
            return {a.artifact_type: a.payload for a in S.results.values()}
        return inputs

    def _attempt(self, S, aid, node, gen, status, calls, t0, err):
        self.repo.record_attempt(aid, S.run_id, node.name, node.role, gen, status, calls, 0, t0, time.time(), err)

    def _report(self, S, res):
        return build_report(S, res)

    def _skip_gated(self, S, node) -> bool:
        """Evidence gate: skip the independent verifier only when the solver artifact is machine-checked (tool-backed) and its
        hash is intact; the deterministic hint-leak / constraint checks still run on the teaching artifact."""
        a = S.results.get("solver")
        if a is not None and a.validation_status == "checks_passed" and sha(a.payload) == a.content_hash:
            S.skipped.add(node.name)
            S.verdicts.append({"node": node.name, "verdict": "NOT_APPLICABLE", "reason": "evidence-gated: solver arithmetic machine-checked"})
            self.repo.event(S.run_id, "node_skipped", {"node": node.name, "reason": "solver machine-checked; verifier gated off"})
            return True
        return False

    # -- validation ----------------------------------------------------
    def _validate(self, node: Node, payload: dict, S, inputs: dict):
        if node.role == "solver":
            return V.check_solution(payload, S.tool_logs.get(node.name))
        if node.role == "diagnostic":
            return V.check_diagnosis(payload)
        if node.role == "teaching":
            return V.check_intervention(payload, S.req, _find(S, "Solution"))
        if node.role == "verifier":
            sol = _find(S, "Solution", fallback=inputs.get("Solution"))
            st, ck, pr = V.check_verification(payload, sol, S.req, "student" if S.wf.name == "CHECK" else "response")
            if any(p["code"] == "answer_disagreement" for p in pr) and "solver" in S.results:
                vnum = V.first_number(payload.get("independent_answer") or "")
                vtools = V.tool_values(S.tool_logs.get("verifier"))
                if (S.results["solver"].validation_status == "checks_passed" and sha(S.results["solver"].payload) == S.results["solver"].content_hash
                        and not any(V.close(vnum, t, 0.02) for t in vtools)):
                    # solver answer is machine-verified; the verifier's differing answer is not backed by any tool result
                    return "checks_passed", ck + ["verifier_answer_unsupported_by_tools"], []
                # a disagreement is attributable only with deterministic evidence: re-validate the solver artifact
                a = S.results["solver"]
                _, _, sp = V.check_solution(a.payload, S.tool_logs.get("solver"))
                if sha(a.payload) != a.content_hash:
                    sp.append({"code": "content_hash_mismatch", "node": "solver", "detail": "solver artifact changed after commit"})
                if sp:
                    return "rejected", ck, sp
            return st, ck, pr
        return "checks_passed", ["deterministic_lookup"], []

    def _gate(self, S) -> list[dict]:
        """Release gate: lineage freshness + re-validation of every current artifact (catches late corruption)."""
        problems = []
        order = S.wf.topo()
        nodes = S.wf.by_name()
        for n in order:
            if n in S.skipped:
                continue
            a = S.results[n]
            if sha(a.payload) != a.content_hash:   # integrity: content changed after commit
                problems.append({"code": "content_hash_mismatch", "node": n, "detail": "artifact content changed after commit"})
            for d, h in zip(nodes[n].deps, a.input_hashes):
                if d in S.results and S.results[d].content_hash != h:
                    problems.append({"code": "stale_input", "node": n, "detail": f"{n} consumed outdated {d}"})
        for n in order:
            node = nodes[n]
            if n in S.skipped:
                continue
            a = S.results[n]
            if node.role in ("solver", "diagnostic", "teaching"):
                inputs = {S.results[d].artifact_type: S.results[d].payload for d in node.deps}
                _, _, p = self._validate(node, a.payload, S, inputs)
                problems += p
        S.gate_checks = [f"{n}:{S.results[n].validation_status}" for n in order if n in S.results]
        # verifier-level problems from an accepted verifier artifact were already raised at its boundary
        return problems

    # -- recovery ------------------------------------------------------
    def _recover(self, S: "_State", problems: list[dict], res: RunResult) -> bool:
        if not S.dur:
            return self._recover_inner(S, problems, res)
        with self.repo.tx():
            ok = self._recover_inner(S, problems, res)
            if ok:
                S.dur.save_state(S.lease, self._state_blob(S))
            return ok

    def _state_blob(self, S) -> dict:
        return {"gens": S.gens, "retries": S.retries, "restarts": S.restarts, "feedback": S.feedback, "verdicts": S.verdicts, "unresolved": S.unresolved,
                "skipped": sorted(S.skipped)}

    def _resume(self, S: "_State"):
        """Restore only an attested current-generation artifact and its exact parents."""
        from .metrics import METRICS
        _t_resume = time.perf_counter(); METRICS.inc("workflow_resumes")
        from . import armctl
        if armctl.current() is not None and armctl.current().resume == "restart":      # M15-B resume=restart (D0F): same lease, fence and publication, but checkpoints are discarded and every node re-runs under fresh generations
            for node, generation in self.repo.q("SELECT node, MAX(generation) FROM (SELECT node,generation FROM artifacts WHERE run_id=? UNION ALL SELECT node,generation FROM wf_nodes WHERE wf_id=?) AS history GROUP BY node", (S.run_id, S.lease.wf_id)):
                S.gens[node] = generation + 1
            self.repo.event(S.run_id, "assurance_full_restart", {"epoch": S.lease.epoch, "fresh_generations": S.gens}); METRICS.observe("recovery_resume_s", time.perf_counter() - _t_resume)
            return
        d, lease, rid = S.dur, S.lease, S.run_id
        row = d.get(lease.wf_id)
        blob = self._scheduler_state(row["state_json"], set(S.wf.by_name()))
        try:
            events = self.repo.events(rid)
        except (TypeError, ValueError) as exc:
            raise InvalidDurableState("durable event decoding failed") from exc
        learner_changed = self._learner_state_changed(rid, row["session_id"], events)
        for event in events:
            if event["kind"] != "recovery":
                continue
            rec = event["data"]
            try:
                invalidated = rec["invalidated"]
                if not isinstance(invalidated, list) or any(n not in S.wf.by_name() for n in invalidated):
                    raise ValueError("invalid nodes")
                for name in invalidated:
                    S.gens[name] = S.gens.get(name, 0) + 1
                if rec["mode"] == "selective":
                    culprit = rec["culprit"]
                    if culprit not in invalidated:
                        raise ValueError("culprit missing")
                    S.retries[culprit] = S.retries.get(culprit, 0) + 1
                    first = rec["problems"][0]
                    S.feedback[culprit] = f"{first['code']}: {first['detail']}"
                    for name in invalidated:
                        if name != culprit and S.wf.by_name()[name].role != "verifier":
                            S.feedback.setdefault(name, UPSTREAM + "regenerate from the new inputs shown above; every constraint of the original request still applies.")
                elif rec["mode"] in {"full_restart", "conservative_restart"}:
                    S.restarts += 1
                    for problem in rec["problems"]:
                        S.feedback[problem.get("node") or "solver"] = f"{problem['code']}: {problem['detail']}"
                else:
                    raise ValueError("invalid recovery mode")
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise InvalidDurableState("corrupt durable recovery event") from exc

        if blob is not None:
            for node, gen in blob["gens"].items():
                S.gens[node] = max(gen, S.gens.get(node, 0))
            S.verdicts[:] = blob["verdicts"]
            S.unresolved[:] = blob["unresolved"]

        stored = self._durable_candidates(S)
        if row["state_json"] is None and stored:
            blob = None
        restored, dropped = {}, {}
        for name in S.wf.topo():
            history = stored.get(name, [])
            gen = S.gens.get(name, 0)
            matching = [entry for entry in history if entry[1] == gen]
            if not history:
                continue
            if blob is None:
                reason = "invalid_scheduler_state"
            elif learner_changed and (name in self.learner_dependent_nodes or any(p in dropped for p in S.wf.by_name()[name].deps)):
                reason = "learner_state_changed"      # M25: this output (or an input of it) was derived from learner state that has since been corrected or deleted
            elif len(matching) != 1:
                # All stored generations already invalidated by a recorded recovery.
                if not matching and gen > max(h[1] for h in history):
                    continue
                reason = "checkpoint_mismatch"
            else:
                node = S.wf.by_name()[name]
                result, tools, reason = self._check_durable_artifact(S, node, matching[0], restored)
                if reason is None:
                    restored[name] = result
                    S.tool_logs[name] = tools
                    S.executions.append({"node": name, "gen": gen, "artifact_id": result.artifact_id,
                                         "status": result.validation_status, "calls": 0,
                                         "tools": [t.get("tool") for t in tools],
                                         "attempt_id": result.attempt_id, "restored": True,
                                         "tool_receipts": [t.get("receipt_id") for t in tools]})
                    continue
            dropped[name] = reason
            S.gens[name] = max(gen, *(h[1] for h in history)) + 1
        S.results.update(restored)
        if dropped:
            # Previous verifier claims may depend on any discarded output.
            S.verdicts.clear()
            S.unresolved.clear()
            d.save_state(lease, self._state_blob(S))
        started = {e["data"]["attempt_id"]: e["data"] for e in events if e["kind"] == "attempt_started"}
        done = {e["data"]["attempt_id"] for e in events if e["kind"] == "attempt_disposition"}
        abandoned = [a for a in started if a not in done]
        for attempt in abandoned:
            d.note_attempt(lease, attempt, started[attempt]["node"], started[attempt]["gen"], "abandoned_by_crash")
        METRICS.observe("recovery_resume_s", time.perf_counter() - _t_resume)
        self.repo.event(rid, "run_resumed", {"wf_id": lease.wf_id, "epoch": lease.epoch,
                                             "restored": sorted(restored), "dropped": dropped,
                                             "abandoned_attempts": abandoned,
                                             "recompute": sorted(set(S.wf.by_name()) - restored.keys())})
        S.preservation["_resumed"] = {"restored": sorted(restored), "dropped": dropped}

    # M25 (experimental, opt-in): learner-state versioning for checkpoint recovery. `learner_version(session_id) -> str` is supplied by the application; None (default) changes nothing.
    learner_version = None
    learner_dependent_nodes = ("diagnostic", "teaching")

    def _learner_state_changed(self, rid: str, session_id: str, events: list) -> bool:
        """Each epoch records the learner-state version it started from; a later epoch that sees a different version must not reuse learner-dependent checkpoints."""
        if self.learner_version is None: return False
        current = str(self.learner_version(session_id))
        seen = [e["data"].get("version") for e in events if e["kind"] == "learner_state_version"]
        self.repo.event(rid, "learner_state_version", {"version": current})
        return bool(seen) and seen[-1] != current

    @staticmethod
    def _scheduler_state(raw, nodes):
        if raw is None:
            return {"gens": {}, "verdicts": [], "unresolved": []}
        try:
            value = json.loads(raw)
            if set(value) != {"gens", "retries", "restarts", "feedback", "verdicts", "unresolved", "skipped"}:
                return None
            for key in ("gens", "retries"):
                if not all(k in nodes and type(v) is int and v >= 0 for k, v in value[key].items()):
                    return None
            if type(value["restarts"]) is not int or value["restarts"] < 0:
                return None
            if not all(k in nodes and isinstance(v, str) for k, v in value["feedback"].items()):
                return None
            for key, kind in (("verdicts", dict), ("unresolved", str), ("skipped", str)):
                if not isinstance(value[key], list) or not all(isinstance(v, kind) for v in value[key]):
                    return None
            if not set(value["skipped"]) <= nodes:
                return None
            return value
        except (ValueError, AttributeError, TypeError, KeyError):
            return None

    def _durable_candidates(self, S):
        from collections import defaultdict
        rows = defaultdict(list)
        for node, gen, aid, epoch, status, tools, seal in self.repo.q(
            "SELECT node,generation,artifact_id,epoch,status,tool_log_json,checkpoint_sha256 FROM wf_nodes WHERE wf_id=?",
            (S.lease.wf_id,)
        ):
            if type(gen) is not int or gen < 0:
                raise InvalidDurableState("invalid durable checkpoint generation")
            rows[node].append((node, gen, aid, epoch, status, tools, seal))
        for node, gen, count in self.repo.q(
            "SELECT node,generation,COUNT(*) FROM artifacts WHERE run_id=? GROUP BY node,generation", (S.run_id,)
        ):
            if type(gen) is not int or gen < 0:
                raise InvalidDurableState("invalid durable artifact generation")
            S.n_exec[node] = S.n_exec.get(node, 0) + count
            if not any(entry[1] == gen for entry in rows[node]):
                rows[node].append((node, gen, None, 0, "", "[]", None))
        return rows

    def _check_durable_artifact(self, S, node, entry, parents):
        name, gen, aid, epoch, status, tools, seal = entry
        allowed = {"checks_passed", "unverified", "schema_valid"}
        if (name != node.name or type(gen) is not int or gen < 0 or type(epoch) is not int
                or not 0 < epoch <= S.lease.epoch or status not in allowed):
            return None, [], "checkpoint_mismatch"
        rows = self.repo.q("SELECT run_id,session_id,node,role,artifact_type,generation,status,content_hash,payload_json,meta_json "
                           "FROM artifacts WHERE artifact_id=?", (aid,))
        if not rows or rows[0][:7] != (S.run_id, S.sid, name, node.role, node.out_type, gen, status):
            return None, [], "checkpoint_mismatch"
        content_hash, payload, meta = rows[0][7:]
        try:
            decoded = json.loads(payload)
            if sha(decoded) != content_hash:
                return None, [], "content_hash_mismatch"
            artifact = Artifact.model_validate({**json.loads(meta), "payload": decoded})
            if node.out_type in PAYLOADS:
                PAYLOADS[node.out_type].model_validate(artifact.payload)
            log = json.loads(tools)
            if sha([S.lease.wf_id, name, gen, aid, epoch, status, log]) != seal:
                return None, [], "checkpoint_digest_mismatch"
            if not isinstance(log, list) or not all(isinstance(t, dict) and isinstance(t.get("tool"), str) for t in log):
                return None, [], "invalid_tool_log"
        except (TypeError, ValueError, AttributeError):
            return None, [], "invalid_artifact_schema"
        if content_hash != sha(artifact.payload) or content_hash != artifact.content_hash:
            return None, [], "content_hash_mismatch"
        if (artifact.artifact_id, artifact.run_id, artifact.task_id, artifact.agent_role, artifact.artifact_type,
                artifact.session_version, artifact.validation_status) != (
                aid, S.run_id, S.run_id, node.role, node.out_type, S.base_version, status):
            return None, [], "artifact_identity_mismatch"
        if not all(parent in parents for parent in node.deps):
            return None, [], "lineage_mismatch"
        required = [parents[parent].artifact_id for parent in node.deps]
        edges = [r[0] for r in self.repo.q("SELECT dep_id FROM artifact_deps WHERE artifact_id=?", (aid,))]
        if required != artifact.input_artifact_ids or sorted(required) != sorted(edges):
            return None, [], "lineage_mismatch"
        if [parents[parent].content_hash for parent in node.deps] != artifact.input_hashes:
            return None, [], "input_hash_mismatch"
        return artifact, log, None

    def _verify_published_lineage(self, S):
        stored = self._durable_candidates(S)
        parents = {}
        for name in S.wf.topo():
            if name in S.skipped and (S.wf.by_name()[name].gated or name in getattr(S, "cap_skipped", ())):
                continue
            entries = [e for e in stored.get(name, []) if e[1] == S.gens.get(name, 0)]
            if len(entries) != 1 or name not in S.results:
                raise InvalidDurableState(f"publication blocked: checkpoint absent for {name}")
            art, _, cause = self._check_durable_artifact(S, S.wf.by_name()[name], entries[0], parents)
            if cause or art.artifact_id != S.results[name].artifact_id or art.content_hash != S.results[name].content_hash:
                raise InvalidDurableState(f"publication blocked: {name} lineage mismatch")
            parents[name] = art

    def _sanitize_problems(self, S, problems: list[dict]) -> list[dict]:
        """Topology-aware recovery validation (M12). A problem whose `node` is not a node of the active workflow cannot be a culprit: it becomes UNATTRIBUTED
        (node=None, original target preserved in the detail and an `invalid_recovery_target` event). Unattributed problems already have a bounded, safe path:
        verifier => UNRESOLVED/abstain (answer not confirmed), otherwise one conservative restart then explicit abstention. Nothing is invalidated arbitrarily."""
        names = S.wf.by_name(); out = []
        for p in problems:
            t = p.get("node")
            if t is not None and t not in names:
                self.repo.event(S.run_id, "invalid_recovery_target", {"target": t, "code": p.get("code"), "workflow": S.wf.name, "valid_nodes": sorted(names)})
                p = {**p, "node": None, "detail": f"[target '{t}' absent from {S.wf.name} DAG] " + str(p.get("detail", ""))[:180]}
            out.append(p)
        return out

    def _recover_inner(self, S: "_State", problems: list[dict], res: RunResult) -> bool:
        """Returns True to continue scheduling, False to stop (res filled)."""
        problems = self._sanitize_problems(S, problems)
        first = problems[0]
        known = sorted({p["node"] for p in problems if p.get("node")})
        rec = {"problems": [{k: p[k] for k in ("code", "node", "detail")} for p in problems], "time": time.time(),
               "policy": S.policy}
        wf = S.wf
        if S.policy == "selective" and known:
            culprit = known[0] if len(known) == 1 else min(known, key=wf.topo().index)
            if S.retries.get(culprit, 0) >= 1:
                return self._give_up(S, res, f"retry cap reached for {culprit}: {first['code']}", rec)
            S.retries[culprit] = S.retries.get(culprit, 0) + 1
            inval = {culprit} | wf.descendants(culprit)
            need = sum(MIN_CALLS.get(wf.by_name()[n].role, 1) for n in inval if n not in S.skipped)
            left = S.budget.max_calls - len(S.budget.attempt_log)
            if need > left:   # deadline/budget-aware: do not start a recovery chain that cannot finish (saves wasted inference)
                return self._give_up(S, res, f"recovery budget insufficient: needs >={need} calls, {left} left ({first['code']})", rec)
            rec.update(mode="selective", culprit=culprit, invalidated=sorted(inval),
                       preserved=sorted(set(S.results) - inval), min_calls_needed=need, calls_left=left)
            S.feedback[culprit] = f"{first['code']}: {first['detail']}"
            for n in inval - {culprit}:   # M6.2: dependents re-run because an upstream artifact was replaced (not because their own output was rejected).
                # The independent verifier gets no recovery feedback (it judges the new artifact with the same neutral prompt as a first pass); other
                # dependents get a neutral note. Task constraints are already in their compiled context (preservation_check).
                if wf.by_name()[n].role != "verifier":
                    S.feedback.setdefault(n, UPSTREAM + "regenerate from the new inputs shown above; every constraint of the original request still applies.")
        else:   # full restart policy, or unknown culprit => conservative restart
            if S.restarts >= 1:
                return self._give_up(S, res, f"restart cap reached: {first['code']}", rec)
            S.restarts += 1
            inval = set(wf.by_name())
            rec.update(mode="full_restart" if S.policy == "full" else "conservative_restart", culprit=None,
                       invalidated=sorted(inval), preserved=[])
            for p in problems:
                tgt = p.get("node") or "solver"
                S.feedback[tgt] = f"{p['code']}: {p['detail']}"
        # fence + invalidate
        S.skipped -= inval
        for n in inval:
            S.gens[n] = S.gens.get(n, 0) + 1
            t = S.tasks.pop(n, None)
            if t: t.cancel()
            a = S.results.pop(n, None) or S.rejected_art.pop(n, None)
            if a:
                S.invalid_ids.add(a.artifact_id)
            if a and a.validation_status != "rejected":
                self.repo.set_status(a.artifact_id, "superseded", S.run_id, "invalidated by recovery")
        S.rejected_art.clear()
        self.repo.event(S.run_id, "recovery", rec)
        S.recoveries.append(rec)
        return True

    def _typed_check_decides(self, S, a) -> bool:
        """M20 verification contract: for an explicit CHECK the independent verifier is OPTIONAL (V3) when the student's numeric claim is typed-comparable with a machine-checked solver artifact (V1);
        the deterministic comparison is then the mandatory verification and the answer says so. Conceptual claims (no typed comparison) keep the verifier mandatory."""
        from . import hygiene
        if not hygiene.enabled() or a.validation_status != "checks_passed": return False
        try: return V.claim_agreement(S.req.get("student_attempt") or "", str(a.payload.get("final_answer", "")), a.payload.get("numeric_value")) in ("agree", "disagree")
        except Exception: return False

    def _give_up(self, S, res, why, rec):
        S.cancel_all()
        rec.update(mode="fallback", reason=why); S.recoveries.append(rec)
        self.repo.event(S.run_id, "fallback", rec)
        res.status = "abstained"
        res.detail = why
        res.answer = ("I could not verify a reliable response to this request, so I am not giving one. "
                      "Please check the problem statement or try rephrasing.")
        return False

    # -- final response -------------------------------------------------
    def _compose(self, S: "_State", res: RunResult):
        R = {n: a.payload for n, a in S.results.items()}
        sol, wf = R.get("solver"), S.wf.name
        scope = []
        if "solver" in S.results:
            scope.append("solver arithmetic " + ("recomputed by calc" if S.results["solver"].validation_status == "checks_passed" else "NOT machine-verified"))
        if "verifier" in getattr(S, "cap_skipped", ()):
            scope.append("independent verifier NOT run (denied by the token cap); " + ("reference solution behind this hint NOT independently verified" if wf == "TUTOR" else "solver answer published UNVERIFIED"))
        elif "verifier" in S.skipped:
            scope.append("independent verifier skipped by evidence gate (solver machine-checked; arithmetic-consistency only)")
        if S.unresolved:
            scope.append("UNRESOLVED: independent verifier disagrees with solver without checkable evidence; final answer NOT confirmed")
        if "verifier" in R:
            v = R["verifier"]
            scope.append(f"independent verifier: {v['status']}" + (" (uncertain: not confirmed)" if v["status"] == "uncertain" else ""))
        if S.req.get("constraint") == "hint_only":
            scope.append("hint-only leak check applied")
        res.verification_scope = "; ".join(scope)
        res.unresolved = bool(S.unresolved)
        res.verdicts = S.verdicts
        if S.unresolved and wf != "TUTOR":   # calibrated fallback for answer-bearing routes
            res.status, res.detail = "abstained", "UNRESOLVED disagreement on a checkable answer; no confirmed answer released"
            res.answer = "I could not confirm the answer to this problem (independent check disagreed without a verifiable reason), so I am not stating one."
            return
        if wf == "DIRECT":
            res.answer = (f"{sol['final_answer']}\n" + "\n".join(f"- {s}" for s in hygiene.clean_steps(sol["steps"])[:6]) + _qualifier(S)).rstrip()
        elif wf == "TUTOR":
            res.answer = (("(Note: I could not confirm the reference solution, so treat this hint with caution.) " if S.unresolved else "") +
                          R["teaching"]["text"] + (f"\n{R['teaching']['follow_up']}" if R["teaching"].get("follow_up") else ""))
        elif not S.req.get("student_attempt") and S.req.get("intent") != "check":   # nothing to check: present the verified solution exactly like DIRECT
            res.answer = (f"{sol['final_answer']}\n" + "\n".join(f"- {s}" for s in hygiene.clean_steps(sol["steps"])[:6]) + _qualifier(S)).rstrip()
        else:   # CHECK: deterministic composition
            v = R.get("verifier")
            ag = V.claim_agreement(S.req.get("student_attempt") or "", str(sol.get("final_answer", "")), sol.get("numeric_value"))
            vtools = S.tool_logs.get("verifier") or []
            if ag == "unknown" and V.negation_blocked_claim(S.req.get("student_attempt") or ""):    # M4.13: a negated numeric claim ('x = 4 isn't right') is never judged as a claim
                S.unresolved.append("the student's numeric claim is negated; no typed comparison"); S.verdicts.append({"node": "verifier", "verdict": "UNRESOLVED", "codes": ["negated_student_claim"]})
                res.unresolved = True; res.verdicts = S.verdicts
                res.verification_scope += ("; " if res.verification_scope else "") + "UNRESOLVED: the student's final claim is phrased as a negation; no typed comparison with the reference"
                res.status, res.detail = "abstained", "UNRESOLVED: negated student claim"
                res.answer = "I could not confirm your answer because it is phrased as a negation. Please state your final answer directly (for example \"x = ...\")."
                return
            if ag == "unknown" and V.unit_unreadable_claim(S.req.get("student_attempt") or "", str(sol.get("final_answer", "")), sol.get("numeric_value")):    # M4.13.9: an untyped unit/expression is never confirmed from model judgement
                S.unresolved.append("the student's numeric claim has a unit or expression that could not be typed"); S.verdicts.append({"node": "verifier", "verdict": "UNRESOLVED", "codes": ["student_unit_unreadable"]})
                res.unresolved = True; res.verdicts = S.verdicts
                res.verification_scope += ("; " if res.verification_scope else "") + "UNRESOLVED: the student's final claim has a unit or expression that could not be read; no typed comparison with the reference"
                res.status, res.detail = "abstained", "UNRESOLVED: unreadable student unit"
                res.answer = "I could not confirm your answer because its unit or form could not be read. Please state it as a number with a plain unit (for example \"5 m\")."
                return
            if v is None and ag in ("agree", "disagree"):      # M20: optional independent verifier not run; the typed comparison with the machine-checked reference decides, and says so
                hint_only = S.req.get("constraint") == "hint_only"
                res.verification_scope += ("; " if res.verification_scope else "") + "check kind: typed numeric comparison with the machine-checked solver result; independent model check not run (token cap)"
                S.verdicts.append({"node": "verifier", "verdict": "NOT_RUN", "codes": ["optional_verifier_not_run_typed_comparison_decides"]}); res.verdicts = S.verdicts
                res.answer = ("The computation agrees with your answer (no independent second check was run)." if ag == "agree" else
                              ("The computation found a problem with your answer (no independent second check was run). Please re-check it." if hint_only else f"The computation found a problem with your answer (no independent second check was run). The correct result is {sol['final_answer']}.")) + _qualifier(S)
                res.status = "completed"; return
            _flag_resolved = None
            if _m412() and v["status"] == "pass" and ag == "disagree":   # ONLY toward the cautious message ("a problem was found"); a verifier 'fail' on an attempt matching the reference stays UNRESOLVED
                # M4.12: the verifier's status flag contradicts the typed comparison, but its OWN independent answer agrees with the reference:
                # two independent computations + the deterministic typed comparison decide the student's claim; the flag is recorded, not trusted.
                _a = V.assess_verification(v, S.req, sol, "student")
                if _a["solver_verifier"] == "agree" and not _a["verifier_uncertainty"] and V.verifier_answer_agrees(str(v.get("independent_answer") or ""), sol):
                    _flag_resolved = "fail"
                    S.verdicts.append({"node": "verifier", "verdict": "PASS", "codes": ["status_flag_overridden_by_typed_comparison"], "assessment": _a})
                    res.verdicts = S.verdicts
                    res.verification_scope += ("; " if res.verification_scope else "") + "verifier status flag contradicted its own independent answer; resolved by the typed comparison with the reference"
                    v = {**v, "status": _flag_resolved}
            if (v["status"] == "pass" and ag == "disagree") or (v["status"] == "fail" and ag == "agree"):   # contradiction between the verifier's judgement of the STUDENT and the typed comparison with the reference => UNRESOLVED, never a confirmation or a rejection
                S.unresolved.append("verifier judgement of the student attempt contradicts the reference result"); S.verdicts.append({"node": "verifier", "verdict": "UNRESOLVED", "codes": ["endorsement_contradicts_reference" if v["status"] == "pass" else "rejection_contradicts_reference"]})
                res.unresolved = True; res.verdicts = S.verdicts
                res.verification_scope += "; UNRESOLVED: verifier endorsement contradicts the reference result; final answer NOT confirmed"
                res.status, res.detail = "abstained", "UNRESOLVED: endorsement contradicts reference result"
                res.answer = "I could not confirm your answer: the independent check and the reference result disagree about it" + ("." if S.req.get("constraint") == "hint_only" else f" (reference result: {sol['final_answer']}).") + " Please re-check it."
                return
            kind = "tool_backed_numeric" if (vtools and ag == "agree") else ("model_judgement_agrees_with_reference" if ag == "agree" else "model_judgement_only")
            res.verification_scope += ("; " if res.verification_scope else "") + f"check kind: {kind}" + ("" if vtools or ag == "agree" else " (no independent computation; conceptual claim not machine-verifiable)")
            agree = {"pass": ("An independent check (same model, not proof) agrees with your answer." if kind != "model_judgement_only" else "An independent model judgement (no independent computation; not verified, not proof) considers your answer acceptable."), "fail": "An independent check found a problem with your answer.", "uncertain": "I could not confirm your answer."}[v["status"]]
            hint_only = S.req.get("constraint") == "hint_only"; note = v.get("notes") or ""
            if hint_only and note and V.leaks(note, sol): note = ""      # M14-E: a hint-only check must not release the reference through the verifier's free-text notes
            if hygiene.enabled():      # M20: same disclosures; no 'Reference result:' label and no third-person verifier chatter in the learner's text
                note = hygiene.student_notes(note)
                res.answer = agree + ("" if (hint_only or ag == "agree" or v["status"] == "pass") else f" The correct result is {sol['final_answer']}.") + (f" {note}" if note else "") + _qualifier(S)
            else:
                res.answer = agree + ("" if hint_only else f" Reference result: {sol['final_answer']}.") + (f" {note}" if note else "") + _qualifier(S)
        res.status = "completed"


@dataclass
class _State:
    wf: Workflow
    req: dict
    sid: str
    run_id: str
    budget: RequestBudget
    policy: str
    ctx_mode: str
    base_version: int
    history: list
    results: dict = field(default_factory=dict)
    tasks: dict = field(default_factory=dict)
    gens: dict = field(default_factory=dict)
    n_exec: dict = field(default_factory=dict)
    retries: dict = field(default_factory=dict)
    restarts: int = 0
    feedback: dict = field(default_factory=dict)
    skill_inv: dict = field(default_factory=dict)
    skills: object = None
    router: object = None
    rejected_art: dict = field(default_factory=dict)
    terminal: set = field(default_factory=set)
    terminal_info: tuple = ("failed", "")
    executions: list = field(default_factory=list)
    recoveries: list = field(default_factory=list)
    raw_trace: list = field(default_factory=list)
    preservation: dict = field(default_factory=dict)
    gate_checks: list = field(default_factory=list)
    tool_logs: dict = field(default_factory=dict)
    skipped: set = field(default_factory=set)
    invalid_ids: set = field(default_factory=set)
    unresolved: list = field(default_factory=list)
    verdicts: list = field(default_factory=list)
    dur: object = None
    lease: object = None

    def cancel_all(self):
        for t in list(self.tasks.values()):
            t.cancel()
        self.tasks.clear()


def _find(S, atype: str, fallback=None):
    for a in S.results.values():
        if a.artifact_type == atype:
            return a.payload
    return fallback


def _strict_format(S) -> bool:
    """M7.1: when the user demands a strict output form (single line / number only / 'x = value'), the inline disclosure line is NOT appended; the same information stays in the
    structured `verification_scope` field of the response (never dropped)."""
    from .routing import parse_formats
    f = parse_formats((S.req or {}).get("text", "") or "")
    return bool(f.get("one_line") or f.get("number_only") or f.get("form"))


def _qualifier(S) -> str:
    sol = S.results.get("solver")
    if sol is None or _strict_format(S):
        return ""
    ok = sol.validation_status == "checks_passed"
    ver = S.results.get("verifier")
    agree = ver is not None and ver.payload.get("status") == "pass" and not S.unresolved
    return ("\n[Checks: " + ("arithmetic consistent" if ok else "arithmetic NOT machine-checked") +
            ("; independent same-model solve agreed" if agree else "") +
            ("; UNVERIFIED: independent verifier not run (token cap)" if "verifier" in getattr(S, "cap_skipped", ()) else "") +   # M4.4.4
            "; problem setup and units not independently verified]")
