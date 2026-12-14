"""Service facade: configuration -> LLM/ledger/repo/graph/executor; modes B0, B1, B2, E1, E2."""
from __future__ import annotations
import os
import json
from pathlib import Path
from .config import Config, ROOT
from .contracts import TurnRequest
from .executor import Executor, RunResult
from .inference import LLM, Ledger
from .knowledge import Graph
from .storage import StaleVersion, Repo
from .workflows import build, route
from .baselines import run_single

POLICY_ALIASES = {"single_specialist": "B0", "independent_verification": "B1", "collaborative": "B2", "escalation": "E2", "skill_first": "S1"}   # names used by the M9 policy schema

MODES = {
    "B0": dict(kind="single", review=False),
    "B1": dict(kind="single", review=True),
    "B5": dict(kind="single", review="adaptive"),
    "B6": dict(kind="single", review="workload"),
    "B2": dict(kind="multi", fixed=True, ctx="fixed_role", policy="full"),
    "E1": dict(kind="multi", fixed=True, ctx="compiled", policy="full"),
    "E2": dict(kind="multi", fixed=False, ctx="compiled", policy="selective"),
    "S1": dict(kind="multi", fixed=False, ctx="compiled", policy="selective", skill_first=True),   # skill router first; adaptive multi-agent fallback
}


def req_tpl(req):
    return "TUTOR" if req.get("student_attempt") or req.get("constraint") == "hint_only" else "CHECK"


class Service:
    def __init__(self, cfg: Config | None = None, repo: Repo | None = None, ledger_path: Path | None = None,
                 call_log: Path | None = None, faults=None):
        self.cfg = cfg or Config.load()
        import os
        lp = ledger_path or Path(os.environ.get("EDUMAS_LEDGER_PATH", ROOT / "data" / "ledger_m3.json"))
        self.ledger = Ledger(lp, int(os.environ.get("EDUMAS_MAX_ATTEMPTS", 800)), int(os.environ.get("EDUMAS_MAX_TOKENS", 800000)),
                             log_path=Path(os.environ.get("EDUMAS_BUDGET_LOG", ROOT / "data" / "budget_ledger_m3.jsonl")))
        self.llm = LLM(self.cfg, self.ledger)
        self.repo = repo or Repo(self.cfg.backend, self.cfg.sqlite_path, self.cfg.postgres_dsn)
        self.graph = Graph()
        self.exec = Executor(self.cfg, self.llm, self.repo, self.graph, faults)
        self.repo.migrate_receipts(); self.repo.migrate_offers()
        self._cur_run = {"id": None}
        self.llm.embed_sink = lambda ev: self.repo.record_embedding(self._cur_run["id"], ev)
        from .skills import Registry as _Reg
        from .routing import Router as _Router
        _rm = os.environ.get("EDUMAS_SKILL_ROUTING", "normalized")   # M9-B: R2 (normalized) is the default; the cascade with typed-LLM arguments (R3) is experimental and needs an explicit second flag
        self.routing_requested = _rm
        if _rm == "cascade" and os.environ.get("EDUMAS_SKILL_ROUTING_EXPERIMENTAL") != "1": _rm = "normalized"
        self._skill_policy_cfg = (_Reg(), _Router(_Reg(), _rm))   # used only by the explicit skill_first policy (S1)
        self.repo.migrate_skills()
        if os.environ.get("EDUMAS_SKILLS") == "1":   # M7: opt-in; default OFF keeps the M6.2 execution path
            self.exec.skills = self._skill_policy_cfg[0]
            if os.environ.get("EDUMAS_SKILL_ROUTING") in ("normalized", "cascade"): self.exec.router = self._skill_policy_cfg[1]
        self.memory = None; self.mem_index = None; self.raw_index = None; self.memory_mode = "m3"
        if os.environ.get("EDUMAS_MEMORY") == "1":   # M8: opt-in; default OFF keeps the M6.2 execution path
            from .memory.store import MemoryStore
            self.memory = MemoryStore(self.repo, enforce=True)
            self.memory_mode = os.environ.get("EDUMAS_MEMORY_MODE", "m3")   # m3 = hierarchical memory (default) | m2plus = raw retrieval with hygiene (baseline)
            if self.cfg.qdrant_url and os.environ.get("EDUMAS_MEMORY_INDEX", "1") == "1":
                from .memory.index import MemoryIndex
                self.mem_index = MemoryIndex(self.cfg.qdrant_url, self.llm, self.memory)
                if self.memory_mode in ("m2", "m2plus"):
                    from .memory.baselines import RawIndex
                    self.raw_index = RawIndex(self.cfg.qdrant_url, self.llm, self.memory)
        self.cfg.limits.request_deadline_s = float(os.environ.get("EDUMAS_DEADLINE_S", self.cfg.limits.request_deadline_s))
        self.exec.node_timeout = float(os.environ.get("EDUMAS_NODE_TIMEOUT_S", self.exec.node_timeout))
        import os
        if os.environ.get("EDUMAS_RETRIEVAL") == "qdrant" and self.cfg.qdrant_url:
            from .knowledge import QdrantIndex
            self.exec.index = QdrantIndex(self.cfg.qdrant_url, self.llm, self.graph)

    async def turn(self, session_id: str, req: dict | TurnRequest, mode: str = "E2", fixed_template: str | None = None,
                   run_id: str | None = None, max_calls: int | None = None, policy: str | None = None,
                   ctx_mode: str | None = None, principal=None, durable=None, arm: str | None = None, controls: dict | None = None, admitted_at: float | None = None) -> RunResult:
        """`arm` (A0-A4) and/or `controls` select an M15-B evaluation configuration for this turn only; with neither, the sealed M14-F path runs unchanged (an enclosing armctl.use() is honoured)."""
        if arm is None and not controls: return await self._turn_main(session_id, req, mode, fixed_template, run_id, max_calls, policy, ctx_mode, principal, durable, admitted_at)
        from . import armctl
        c = armctl.resolve(arm, **(controls or {}))
        if max_calls is None: max_calls = armctl.COMMON_LIMITS["max_generation_starts"]
        with armctl.use(c): return await self._turn_main(session_id, req, mode, fixed_template, run_id, max_calls, policy, ctx_mode, principal, durable, admitted_at)

    async def _turn_main(self, session_id, req, mode, fixed_template, run_id, max_calls, policy, ctx_mode, principal, durable, admitted_at=None) -> RunResult:
        from . import armctl
        import time
        admitted_at = admitted_at if admitted_at is not None else time.time()      # M4.8: the API passes its acceptance time (before any queue); M4.7: the turn's observation time is its ADMISSION, not its completion (a slow earlier turn must not look newer)
        if durable is not None and run_id:      # a durable workflow re-enters here on every epoch: its observation time is the original submission
            try:
                _w = self.repo.q("SELECT created_at FROM wf_workflows WHERE run_id=?", (run_id,))
                if _w and _w[0][0] is not None: admitted_at = float(_w[0][0])
            except Exception:
                pass
        _c = armctl.current()
        req = req.model_dump() if isinstance(req, TurnRequest) else req
        requested_mode = _c.arm if _c is not None else mode; mode = _c.base_mode if _c is not None else POLICY_ALIASES.get(mode, mode); m = _c.mode_dict() if _c is not None else MODES[mode]
        mm = (("m0" if _c.memory == "none" else _c.memory) if _c is not None else self.memory_mode)      # effective memory representation for this turn
        ma_policy = (mm == "ma"); mm = "m43" if ma_policy else mm      # M21: MA retrieves selectively but WRITES exactly like the hybrid (same evidence), so every arm sees the same source history
        edu_dur = durable is not None and _c is not None and m["kind"] == "single" and getattr(_c, "pedagogy", "none") in ("p0p", "p1p", "p3")      # M23: structured-state-only context; hybrid episodic retrieval inside a durable workflow stays unsupported
        single_mem = _c is not None and m["kind"] == "single" and _c.memory != "none" and not edu_dur
        canon = {v: k for k, v in POLICY_ALIASES.items()}.get(mode, mode)   # canonical policy name used in receipts
        from .request_norm import normalize
        if req.get("intent") == "ingest": return await self._ingest_batch(session_id, req, run_id, principal, admitted_at, mm, requested_mode, max_calls, _c)
        raw_req = dict(req); req, norm_notes = normalize(req)   # M9-B: one normalization for all five policies, before memory / routing / agents
        if m["kind"] == "single" and not run_id:   # M8.3: single-agent baselines also get a run id and an immutable receipt
            from .contracts import new_id as _n; run_id = _n("run")
        learner = self.memory.learner_of(session_id) if self.memory else None
        if learner and self.memory.enforce and (principal is None or not principal.may(learner) or self.memory.session_principal(session_id) != principal.principal_id):
            from .auth import AuthError   # M8.1: a bound session is usable only by the principal that bound it (checked before any retrieval, run or replay)
            raise AuthError("principal not authorized for this learner session")
        if norm_notes["clarify"]:   # ambiguous units / nothing to check: ask, identically for every policy, without any model call. M14-A: decided BEFORE memory retrieval, so a clarification can never send an encoder request ahead of (or without) its pre-receipt
            from .contracts import new_id as _nid
            from .receipts import write_pre, write_terminal
            run_id = run_id or _nid("run"); res = RunResult(run_id=run_id, route="CLARIFY", policy=m.get("policy", "single"), ctx_mode=m.get("ctx", "single"), status="clarification_required", answer=norm_notes["clarify"], session_id=session_id, detail="request_normalization")
            psha, pbody = write_pre(self, run_id, session_id, requested_mode, "clarification:request_normalization", raw_req, req, norm_notes, max_calls)
            self.repo.event(run_id, "request_normalized", norm_notes)
            # M12.1: the terminal receipt must bind a PERSISTED terminal application row (run + response + messages), exactly like every other terminal path
            base_v = self.repo.session_version(session_id); self.repo.start_run(run_id, session_id, "CLARIFY", f"{res.policy}/{res.ctx_mode}")
            try: self.repo.finish_run(run_id, session_id, base_v, res.status, {"status": res.status, "answer": res.answer, "route": "CLARIFY", "detail": res.detail}, req.get("text", ""))
            except StaleVersion: self.repo.abort_run(run_id, "stale_rejected", {"status": "failed", "answer": "", "route": "CLARIFY", "detail": "stale session version"}); res.status, res.answer, res.detail = "failed", "", "stale session version"
            write_terminal(self, psha, pbody, res); return res
        pre_sha = pre_body = None
        if m["kind"] in ("multi", "single") and not norm_notes["clarify"]:   # M13-D: the immutable PRE-receipt precedes EVERY provider dispatch, including memory-retrieval encoder requests
            from .contracts import new_id as _nid0
            from .receipts import write_pre as _wp
            run_id = run_id or _nid0("run"); self._cur_run["id"] = run_id
            prior = self.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (run_id,)) if durable else None
            if prior: pre_sha, pre_body = prior[0][0], json.loads(prior[0][1])      # M14-C: a RESUMED durable run keeps its original immutable pre-receipt (written before the first dispatch)
            else:
                pre_sha, pre_body = _wp(self, run_id, session_id, requested_mode, canon, raw_req, req, norm_notes, max_calls)   # strict mode refuses to run without it
                self.repo.event(run_id, "request_normalized", norm_notes)
        if learner and durable is None and m["kind"] == "single" and getattr(_c, "pedagogy", "none") in ("p1p", "p3"):
            used = await self._hybrid_extract(learner, session_id, req, run_id, principal, max_calls)      # M26, on by default (EDUMAS_HYBRID_EXTRACT=0 disables); after the pre-receipt, before any state is written
            if used: max_calls = max(1, (max_calls or self.cfg.limits.max_calls_per_request) - used)      # the extraction call comes out of this turn's allowance
        if learner and (m["kind"] == "multi" or single_mem):
            if mm in ("m2", "m2plus"): self._ensure_raw_index()
            from .contracts import new_id
            from .auth import mem_proof
            run_id = run_id or new_id("run")
            try:
                cids = self.graph.lookup_alias((req.get("text") or "") + " " + (req.get("student_attempt") or ""))
                if mm in ("m4", "m41", "m42", "m43"): self._ensure_episodic(mm)
                if mm in ("m42", "m43") and getattr(self, "episodic", None) is not None and hasattr(self.episodic, "index"):
                    try: await self.episodic.index.sync()      # M4.2: drain durable episodic index work (bounded) before reading
                    except Exception: pass
                if mm in ("m0", "m1", "m2", "m2plus", "m3", "m4", "m41", "m42", "m43"):
                    from .memory.arms import arm_context, Tokenizer, rename_role_stats
                    self._tok = getattr(self, "_tok", None) or Tokenizer(self.cfg.llm_base_url, self.cfg.llm_model)
                    mem = await arm_context("ma" if ma_policy else mm, self.memory, (self.mem_index if (_c is None or _c.semantic_index) else None), self.raw_index, self._tok, learner, session_id, req, cids, run_id, principal,
                                            budget_tokens=int(__import__("os").environ.get("EDUMAS_MEMORY_BUDGET_TOKENS", "600")), roles=(("teaching",) if single_mem else ("teaching", "diagnostic")), episodic=(self._ensure_episodic(mm) if mm in ("m4", "m41", "m42", "m43") else None))
                    if single_mem:      # M15-B A2: the single generalist is the only recipient; roles are renamed so delivery evidence names the real recipient
                        mem = {**mem, "blocks": ({"single": mem["blocks"].get("teaching", "")} if mem["blocks"].get("teaching") else {}), "used": [{**u, "roles": ["single"]} for u in mem["used"]], "stats": rename_role_stats(mem["stats"], "teaching", "single")}
                else:
                    raise ValueError("unknown EDUMAS_MEMORY_MODE")
                if _c is not None and getattr(_c, "pedagogy", "none") == "p3" and single_mem:      # M23 P3: the hybrid block is FILTERED by decision utility before it is accounted (same retrieval, same eligible evidence; only what the plan needs is delivered)
                    try:
                        _ep = self._edu_prepare_m23(learner, session_id, req, _c, run_id, admitted_at, principal, mem=mem); self._edu_cache = getattr(self, "_edu_cache", {}); self._edu_cache[run_id] = _ep
                        _ov = _ep.get("_mem_override")
                        if _ov is not None:
                            n_ep = len([u for u in mem["used"] if u.get("episode")]); st2 = dict(mem["stats"]); n_tok, exact = (self._tok.count_checked(_ov) if _ov.strip() else (0, True))
                            mem = {**mem, "blocks": ({"single": _ov} if _ov.strip() else {}), "used": [u for u in mem["used"] if not u.get("episode")], "stats": {**st2, "tokens_exact": n_tok if exact else None, "tokens_estimated": n_tok, "token_count_kind": "exact" if exact else "estimated", "role_tokens": ({"single": n_tok} if _ov.strip() else {}), "p3_filtered": True, "episodes_before_utility": n_ep, "budget_ok": True}}
                    except Exception as e:
                        self._edu_cache = getattr(self, "_edu_cache", {}); self._edu_cache[run_id] = {"_edu_error": f"{type(e).__name__}: {str(e)[:160]}"}
                ev = {}
                for it in self.memory._items(learner, ("active",)):   # retrieval above already authorised this principal
                    if it["subtype"] == "concept_outcome" and set(it["concept_ids"]) & set(cids): ev[it["concept_ids"][0]] = it["value"].get("state")
                self._trace_injection(learner, session_id, run_id, req, mem)
                req = {**req, "_mem": mem["blocks"], "_mem_used": mem["used"], "_mem_c": ev, "_mem_stats": mem["stats"], "_mem_learner": learner,
                       "_mem_proof": mem_proof(session_id, learner, run_id, mem["blocks"], ev, mem["used"])}
                from .receipts import memory_account; self._mem_acct = getattr(self, "_mem_acct", {}); self._mem_acct[run_id] = memory_account(self, req)      # actual allocation, bound into the TERMINAL receipt
            except Exception as e:   # memory is optional context: never fail the user's turn because retrieval failed
                req = {**req, "_mem_error": f"{type(e).__name__}: {str(e)[:100]}"}
                from .receipts import memory_account; self._mem_acct = getattr(self, "_mem_acct", {}); self._mem_acct[run_id] = memory_account(self, req)
        if edu_dur and learner:
            from .edu.accept import EduErased
            self._turn_ctx = getattr(self, "_turn_ctx", {}); self._turn_ctx[run_id] = (principal, admitted_at)      # the replan inside _turn needs the SAME authenticated principal and admission time
            try: req = {**req, "_edu": self._edu_durable_load(session_id, req, _c, run_id, admitted_at, principal)}
            except EduErased as e:
                res = RunResult(run_id=run_id, route="B0", policy="single", ctx_mode="single", status="failed", answer="", session_id=session_id, detail="source_erased")
                _ex = self.repo.get_run(run_id)
                if _ex is None: self.repo.start_run(run_id, session_id, "B0", "single", None)
                self.repo.abort_run(run_id, "failed", {"status": "failed", "answer": "", "route": "B0", "detail": "source_erased"}, in_tx=(durable[0].publish_hook(durable[1]) if durable else None)); self.repo.event(run_id, "edu_source_erased", {"why": str(e)[:120]})
                if pre_body is not None:
                    from .receipts import write_terminal
                    write_terminal(self, pre_sha, pre_body, res)
                return res
        elif learner and _c is not None and getattr(_c, "pedagogy", "none") != "none" and m["kind"] == "single":
            try:
                if _c.pedagogy in ("p0p", "p1p", "p3"):
                    _ep = (getattr(self, "_edu_cache", {}) or {}).pop(run_id, None) or self._edu_prepare_m23(learner, session_id, req, _c, run_id, admitted_at, principal)
                    if _ep.get("_edu_error"): raise RuntimeError(_ep["_edu_error"])
                    req = {**req, "_edu": _ep["_edu"]}
                else: req = {**req, **self._edu_prepare(learner, session_id, req, _c, run_id, admitted_at, principal)}
            except Exception as e:      # an educational-layer failure degrades to the memory-only tutor and is recorded; it never fails the learner's turn
                req = {**req, "_edu_error": f"{type(e).__name__}: {str(e)[:160]}"}; self.repo.event(run_id, "edu_error", {"error": req["_edu_error"]})
        try:
            res = await self._turn(session_id, req, mode, m, fixed_template, run_id, max_calls, policy, ctx_mode, durable)
        except BaseException as e:      # M13 invariant: no admitted turn may leave ITS OWN run row 'running' (cancellation, deadline, crash in the turn path)
            self._close_orphan(run_id, "cancelled" if isinstance(e, __import__("asyncio").CancelledError) else "failed", f"{type(e).__name__}")
            raise
        self._close_orphan(run_id, "failed", "turn ended without a terminal state")
        if pre_body is not None:
            from .receipts import write_terminal
            write_terminal(self, pre_sha, pre_body, res)   # linked terminal receipt after the final (gated, persisted) response
        if learner and m["kind"] == "multi" and res.run_id and req.get("_mem_used"):
            self._trace_delivery(res.run_id, req)
        if learner and m["kind"] == "multi" and res.run_id and req.get("_mem_inj"):
            from .memory.trace import utilization
            try:
                self.repo.event(res.run_id, "memory_utilization", {"items": utilization(res.answer, req["_mem_inj"]), "status": res.status})
            except Exception:
                pass
        if m["kind"] == "multi" and res.run_id and (self.memory is not None or self.exec.skills is not None or m.get("skill_first")):   # M9-prep telemetry (features/ids/costs only)
            try:
                from . import telemetry
                telemetry.record(self.repo, res, {k: v for k, v in req.items() if not k.startswith("_")}, learner, list((self.exec.skills or self._skill_policy_cfg[0]).specs) if (self.exec.skills or m.get("skill_first")) else [], req.get("_mem_stats"), req.get("_mem_used"), policy=mode)
            except Exception:
                pass
        if learner and (m["kind"] == "multi" or single_mem) and res.run_id and res.status in ("completed", "abstained", "clarification_required") and mm != "m0":
            _out = await self.remember(learner, session_id, req, res, principal, mode_override=mm if _c is not None else None, observed_at=admitted_at)
            _eo = (req.get("_edu") or {}).get("obs_id")
            if _eo and _out.get("event_id"): self.repo.x("UPDATE edu_observations SET source_event_id=? WHERE obs_id=? AND learner_id=? AND source_event_id IS NULL", (_out["event_id"], _eo, learner))
            _lk = (req.get("_edu") or {}).get("link") or {}
            if _out.get("event_id") and _lk:      # M23: every row this turn produced joins the turn's source event (erasing the turn tombstones them)
                with self.repo.tx():
                    for _o in _lk.get("obs", []): self.repo.x("UPDATE edu_observations SET source_event_id=? WHERE obs_id=? AND learner_id=? AND source_event_id IS NULL", (_out["event_id"], _o, learner))
                    for _o in _lk.get("profile", []): self.repo.x("UPDATE edu_profile_obs SET source_event_id=? WHERE obs_id=? AND learner_id=? AND source_event_id IS NULL", (_out["event_id"], _o, learner))
                    if _lk.get("strategy"): self.repo.x("UPDATE edu_strategy SET source_event_id=? WHERE strat_id=? AND learner_id=? AND source_event_id IS NULL", (_out["event_id"], _lk["strategy"], learner))
        if learner and (req.get("_edu") or {}).get("link", None) is not None and res.run_id and res.status in ("completed", "clarification_required"):
            try: self._ensure_profile().mark_delivered(learner, res.run_id)      # the reply was published: the planned strategy is now interaction state
            except Exception as e: self.repo.event(res.run_id, "edu_error", {"error": f"mark_delivered: {type(e).__name__}"})
        return res

    def _ensure_edu(self):
        if getattr(self, "_edu_pair", None) is None:
            from .edu.curriculum import Curriculum
            from .edu.learner_state import EduStore
            cur = Curriculum.multi(); self._edu_pair = (cur, EduStore(self.memory, cur))
        return self._edu_pair

    def _ensure_profile(self):
        if getattr(self, "_prof", None) is None:
            from .edu.profile import ProfileStore
            self._prof = ProfileStore(self._ensure_edu()[1])
        return self._prof

    def _edu_for(self, course: str | None):
        """(curriculum, learner store, profile store), restricted to `course` when the request names a registered one."""
        cur, edu = self._ensure_edu(); prof = self._ensure_profile()
        if course not in cur.courses: return cur, edu, prof
        p = prof.for_course(course); return p.cur, p.e, p

    async def _hybrid_extract(self, learner, session_id, req, run_id, principal, max_calls) -> int:
        """M26: decide the learner's answer with the hybrid extractor and leave it for _m23_commit. Returns the number of model calls spent (0 or 1). Never raises into the turn."""
        from .edu import live_extract
        if not live_extract.enabled() or os.environ.get("EDUMAS_REQUIRE_BUDGET") == "1": return 0      # strict campaign accounting has not been qualified with the extra call
        try:
            from .edu.assess import normalize_attempt
            from .inference import RequestBudget
            e = req.get("edu") or {}; cur, _, prof = self._edu_for(e.get("course"))
            if normalize_attempt(cur, e) is not None or self.repo.get_run(run_id) is not None: return 0      # a structured answer needs no extraction; a replayed run must not call again
            item = e.get("item_id") if e.get("item_id") in cur.items else None
            if item:
                x = e.get("exposure") or {}; pend = {"item_id": item, "concept": cur.items[item].concept, "hints_used": int(x.get("hints_used", 0) or 0), "solution_shown": bool(x.get("solution_shown", False))}
            else: pend = prof.pending(learner, session_id, principal)
            if (max_calls or self.cfg.limits.max_calls_per_request) < 2: return 0      # no call to spare
            text = req.get("text") or ""; result = None
            if pend:      # no exercise on screen means there is nothing to read an answer for
                result = await live_extract.extract_attempt(self.llm, cur, text, pend, RequestBudget(max_calls=1, deadline_s=60))
                self._hybrid_cache = getattr(self, "_hybrid_cache", {}); self._hybrid_cache[run_id] = result
                self.repo.event(run_id, "edu_hybrid_extraction", {k: result[k] for k in ("source", "model_called", "rejected", "error", "usage")})
            spent = int(bool(result and result["model_called"]))
            # M26-F: at most ONE extraction call per turn: preferences and goals are read by the model only when no answer was found and the rules found none
            from .edu import profile_extract, natural
            if not spent and not (result and result["attempts"]) and profile_extract.enabled():
                rules = natural.extract(cur, text, pend)
                sure = bool(rules.goals) or any(not profile_extract.scope_unclear(p) for p in rules.preferences)
                if profile_extract.needs_model(text, sure):
                    pe = await profile_extract.extract_profile(self.llm, cur, text, None, RequestBudget(max_calls=1, deadline_s=60))
                    self._profile_cache = getattr(self, "_profile_cache", {}); self._profile_cache[run_id] = pe
                    self.repo.event(run_id, "edu_profile_extraction", {k: pe[k] for k in ("model_called", "rejected", "error", "usage")}); spent = 1
            return spent
        except Exception as ex:      # the extractor is an improvement, never a dependency: the turn proceeds on the rules
            self.repo.event(run_id, "edu_error", {"error": f"hybrid_extract: {type(ex).__name__}"})
            return 0

    def _delivered_after(self, learner, session_id, t, principal) -> bool:
        return any((s["observed_at"] or 0.0) > (t or 0.0) for s in self._ensure_profile().strategies(learner, session_id, True, principal))

    def _m23_commit(self, learner, session_id, text, pend, ts, run_id, key, principal, structured=None, source_event_id=None, course=None) -> dict:
        """M23: extract typed candidates from ONE learner message (a live turn or an ingested history item) and commit what the evidence standards allow. Attempts bind only to the pending exercise and are graded by
        the curriculum key; preferences / goals are stored with their verbatim span; claimed misconceptions are stored as unverified hypotheses; a claim of understanding is a self-report (never evidence).
        Everything is idempotent under `key`; rejected and ambiguous text changes no state and is returned for the trace."""
        from .edu import natural
        from .edu.assess import grade_attempt, observation_args
        cur, edu, prof = self._edu_for(course)
        ex = natural.extract(cur, text, pend, ts); graded = None; obs_ids, pids = [], []
        hy = getattr(self, "_hybrid_cache", {}).pop(run_id, None)      # M26: replaces ONLY the answer decision; intents, preferences, goals and hypotheses stay with the rules
        rule_attempts = list(ex.attempts)
        if hy is not None and structured is None: ex.attempts, ex.ambiguous = hy["attempts"], hy["ambiguous"]
        from .edu import instruct as _ins
        if _ins.at_least("p5") and structured is None and not ex.attempts and not ex.checks and rule_attempts and "?" in text and pend and pend.get("item_id") in cur.items:
            ex.checks.append({"item_id": pend["item_id"], "answer": float(rule_attempts[0]["answer"]), "span": rule_attempts[0]["span"]})      # M28.1b: the model-assisted reader declined it as an answer, but the learner asked about this value: it is checked, never recorded
        pe = getattr(self, "_profile_cache", {}).pop(run_id, None)      # M26-F: validated model proposals: what the rules missed, and whether a wish is lasting when they could not tell
        if pe is not None:
            from .edu import profile_extract
            ex.preferences, ex.goals = profile_extract.merge(ex.preferences, pe["preferences"]), ex.goals or pe["goals"]
        att = structured
        if att is None and ex.attempts:
            a = ex.attempts[0]; hints = int(a.get("hints_used", 0)); sol = bool(a.get("solution_shown"))
            att = {"item_id": a["item_id"], "answer": a["answer"], "assistance": "explained" if sol else ("hinted" if hints else "independent"), "hints_used": hints, "reasoning": (a.get("reasoning") or "")[:300], "key": None}
        if att:
            graded = grade_attempt(cur, att); args = observation_args(graded, ts, run_id, f"{key}:{graded['item_id']}")
            if ex.intents.get("correction") and structured is None:      # "sorry, I meant 8": an unanswered attempt is superseded (history kept); after feedback it is a new attempt with the exposure already recorded
                prior = [o for o in edu.observations(learner, cur.items[graded["item_id"]].concept, principal) if o["item_id"] == graded["item_id"] and o["kind"] in ("attempt", "correction") and o["run_id"] != run_id]
                if prior and not self._delivered_after(learner, session_id, prior[-1]["observed_at"], principal):
                    args.update(kind="correction", supersedes=prior[-1]["obs_id"], assistance=prior[-1]["assistance"]); graded["assistance"] = prior[-1]["assistance"]
            r = edu.observe(learner, **args, source_event_id=source_event_id, actor=principal); graded["observation"] = r.get("action"); graded["obs_id"] = r.get("obs_id")
            if r.get("obs_id"): obs_ids.append(r["obs_id"])
        if ex.intents.get("understood_claim"):
            c = ex.concept or (pend or {}).get("concept")
            if c in cur.scope:
                r = edu.observe(learner, concept_id=c, kind="self_report", outcome=None, assistance="independent", observed_at=ts, run_id=run_id, idem_key=f"{key}:selfreport", source_event_id=source_event_id, actor=principal)
                if r.get("obs_id"): obs_ids.append(r["obs_id"])
        for i, pf in enumerate(ex.preferences):
            from .edu.curriculum import course_named_in
            named = course_named_in(self._ensure_edu()[0], pf["span"], course)
            if named and pf["scope"] == "persistent": pf = {**pf, "key": f"{pf['key']}@{named}"}      # "for calculus, ..." / "in this course, ..." stays in that course
            r = prof.record(learner, dim="preference", key=pf["key"], value={"value": pf["value"], "avoid": pf.get("avoid", [])}, scope=pf["scope"], span=pf["span"], observed_at=ts, run_id=run_id, source_event_id=source_event_id, idem_key=f"{key}:pref:{pf['key']}:{pf['scope']}", actor=principal)
            if r.get("obs_id"): pids.append(r["obs_id"])
        for g in ex.goals:
            r = prof.record(learner, dim="goal", key=g["key"], value=g["value"], scope="persistent", concept_id=g.get("concept"), span=g["span"], observed_at=ts, valid_until=g.get("valid_until"), run_id=run_id, source_event_id=source_event_id, idem_key=f"{key}:goal:{g['key']}", actor=principal)
            if r.get("obs_id"): pids.append(r["obs_id"])
        for h in ex.hypotheses:
            r = prof.record(learner, dim="hypothesis", key="hyp.misconception", value={"misconception": h["misconception"]}, scope="session", authority="candidate", concept_id=cur.misconceptions[h["misconception"]]["concept"], span=h["span"], observed_at=ts, run_id=run_id, source_event_id=source_event_id, idem_key=f"{key}:hyp:{h['misconception']}", actor=principal)
            if r.get("obs_id"): pids.append(r["obs_id"])
        return {"ex": ex, "graded": graded, "obs_ids": obs_ids, "profile_ids": pids}

    def _edu_prepare_m23(self, learner, session_id, req, _c, run_id, admitted_at, principal, mem=None, source_event_id=None, precomputed=None) -> dict:
        """M23 arms. p0p: strong prompted tutor (complete item pool, independence rules, exercise-on-screen state; NO externally computed learner state or plan). p1p: typed profile + controller + the strong budgeted
        state projection (+ the hybrid memory block unchanged). p3: the same profile and controller (identical plan), but the evidence block is compiled by decision utility and the hybrid memory block is filtered
        to what the plan needs. No model call here."""
        import os, time as _t
        from .edu import context as ec, natural, utility
        from .edu.assess import normalize_attempt
        from .edu.policy import decide, Plan
        from .edu.leak import pattern as _lp
        t0 = _t.time(); arm = _c.pedagogy; e = req.get("edu") or {}; text = req.get("text") or ""; course = e.get("course"); cur, edu, prof = self._edu_for(course)
        item = e.get("item_id") if e.get("item_id") in cur.items else None
        exp = {"hints_used": int((e.get("exposure") or {}).get("hints_used", 0) or 0), "solution_shown": bool((e.get("exposure") or {}).get("solution_shown", False))} if item else {}
        pend = {"item_id": item, "concept": cur.items[item].concept, **exp} if item else None
        if pend is None and arm != "p0p":
            pend = prof.pending(learner, session_id, principal)
            if pend: item = pend["item_id"]; exp = {"hints_used": pend["hints_used"], "solution_shown": pend["solution_shown"]}
        if arm == "p0p":
            ex0 = natural.extract(cur, text, pend, admitted_at); concept = (cur.items[item].concept if item else None) or (e.get("concept") if e.get("concept") in cur.scope else None) or ex0.concept
            it = cur.items.get(item) if item else None; reveal = bool(ex0.intents.get("full_solution")) and ex0.intents.get("answer_policy") != "hint_only" and not any(p["value"] == "hint_only" for p in ex0.preferences)
            prot = {"item_id": item, "numeric_value": it.answer, "final_answer": ec._fmt(it.answer, it.unit), "unit": it.unit} if (it and not reveal) else None
            blocks = {"pedagogy": ec.PEDAGOGY_P0PLUS, "curriculum": ec.pool_block(cur, concept, item, exp), "state": "", "plan": ""}
            return {"_edu": {"arm": arm, "blocks": blocks, "plan": None, "graded": None, "obs_id": None, "protected": prot, "link": {}, "prepare_s": round(_t.time() - t0, 4)}}
        att = normalize_attempt(cur, e)
        if precomputed is not None:      # durable replan: the turn's evidence is ALREADY committed; recompute plan and context from the CURRENT state without writing anything new
            from types import SimpleNamespace as _NS
            pc = precomputed; c = {"ex": _NS(intents=pc["intents"], ambiguous=pc["ambiguous"], rejected=[], preferences=[], goals=[], hypotheses=[], attempts=[], concept=pc.get("concept"), checks=pc.get("checks") or []), "graded": pc.get("graded"), "obs_ids": [], "profile_ids": []}
        else: c = self._m23_commit(learner, session_id, text, pend, admitted_at, run_id, run_id, principal, structured=att, source_event_id=source_event_id, course=course)
        ex, graded = c["ex"], c["graded"]
        from .edu import instruct
        if precomputed is None and instruct.corrected(): ex.intents = instruct.refine_intents(text, ex.intents, cur.items[item].prompt if item else None, graded)      # M28 (on at the p1+ levels; p6 is the default)
        if precomputed is None and instruct.at_least("p4") and not graded:      # M28.1: a message that asks and offers nothing
            from .edu import natural as _nat
            if instruct.is_chat(text, ex, _nat.resolve_concept(cur, text)[1]): ex.intents = {**ex.intents, "chat": True}
        if precomputed is None and instruct.at_least("p9") and not graded and item and instruct.implicit_help(text, ex, cur.items[item].prompt):      # M28-F (p9): a remark about an open exercise that nothing else recognised is a request for help
            ex.intents = {**ex.intents, "hint": True}; self.repo.event(run_id, "edu_implicit_help", {"read_as": "hint"})
        from .edu.accept import learner_version
        planned_version = learner_version(self.repo, learner, run_id)      # M26: after this turn's own writes, BEFORE any read the plan depends on (a concurrent change then shows as a mismatch)
        if precomputed is None: self.repo.event(run_id, "edu_extraction", {"attempts": [{k: a[k] for k in ("item_id", "answer", "unit", "cue", "span")} for a in ex.attempts], "ambiguous": ex.ambiguous, "rejected": ex.rejected, "preferences": ex.preferences, "goals": [{k: g[k] for k in ("key", "value", "span")} for g in ex.goals],
                                                    "hypotheses": [{k: h[k] for k in ("misconception", "span")} for h in ex.hypotheses], "intents": ex.intents, "concept": ex.concept, "structured": bool(att), "committed": {"observations": c["obs_ids"], "profile": c["profile_ids"]}})
        obj = e.get("concept") if e.get("concept") in cur.scope else None      # the learning objective the UI shows (found by PER-L: it was ignored, so "give me another question" asked "which topic?")
        concept = graded["concept"] if graded else ((ex.concept if (ex.intents.get("explain") or ex.intents.get("confused")) else None) or obj or ex.concept or (pend["concept"] if pend else None))
        prefs = prof.preferences(learner, admitted_at, run_id, principal)["effective"]; goals = prof.goals(learner, admitted_at, principal); hyps = prof.hypotheses(learner, principal); strats = prof.strategies(learner, session_id, True, principal)
        reqd = {**req, "edu": {**e, "concept": concept, "item_id": item, "intents": ex.intents, "hints_used": exp.get("hints_used", 0)}}
        def dec(edu_v, drop_pref=None, drop_goal=False, drop_hyp=None):
            return decide(cur, edu_v, learner, reqd, graded, admitted_at, None, principal, prefs={k: v for k, v in prefs.items() if k != drop_pref}, goals=([] if drop_goal else goals), strategies=strats, experience=True, hypotheses=[h for h in hyps if h["id"] != drop_hyp])
        plan = dec(edu)
        asks = ec.question_first_enabled() and "?" in text and pend is None and all(a["kind"] in ("question_form_not_an_answer", "attempt_without_pending_exercise") for a in ex.ambiguous)      # M27: with no exercise open, a question is a question, not an unclear answer
        checked = instruct.at_least("p4") and bool(getattr(ex, "checks", None)) and not graded      # M28.1: "is X right?" with an exercise on screen is answered, not queried
        if ex.ambiguous and not asks and not graded and not checked and not (ex.intents.get("hint") or ex.intents.get("next_question") or ex.intents.get("explain") or ex.intents.get("full_solution") or ex.intents.get("move_on")): plan = Plan("clarify", concept, item_id=item, reasons=["ambiguous_" + ex.ambiguous[0]["kind"]], ambiguity=ex.ambiguous[0]["kind"])
        if instruct.at_least("p4") and plan.action != "acknowledge" and plan.concept:      # M28.1: a wrong answer is called wrong; a value the learner only asks about is checked but is never evidence
            if graded and not graded["correct"]: plan.verdict = {"how": "graded", "value": float(graded["answer"]), "correct": False}
            elif checked:
                chk = ex.checks[0]; ok = bool(cur.match(chk["item_id"], chk["answer"])["correct"]); plan.verdict = {"how": "asked", "value": float(chk["answer"]), "correct": ok}; plan.withhold_answer = plan.withhold_answer and not ok
                if plan.action in ("direct_explanation", "conceptual_comparison"): plan.action, plan.item_id, plan.hint_level, plan.assess_item = "socratic_question", chk["item_id"], None, None; plan.reasons += ["verification_request", "asked_not_answered", "a_checked_value_is_not_evidence"]
        snap = edu.snapshot(learner, None, admitted_at, principal); out_mem = None; trace = None
        if graded and graded.get("obs_id"): self.repo.event(run_id, "edu_assessment", {"item": graded["item_id"], "concept": graded["concept"], "correct": graded["correct"], "assistance": graded["assistance"], "candidate_misconception": graded["candidate_misconception"], "error_type": graded["error_type"], "observation": graded.get("observation"), "obs_id": graded["obs_id"], "natural": att is None or bool(att.get("natural"))})
        if arm == "p3" and plan.concept:
            util = utility.compile_context(cur, edu, prof, learner, plan, dec, admitted_at, run_id, session_id, (mem or {}).get("blocks", {}).get("single", "") if mem else "", int(os.environ.get("EDUMAS_UTILITY_BUDGET", "350")), principal)
            trace = util["trace"]; plan.evidence = util["evidence_ids"]; out_mem = util["passthrough"]
            st = edu.estimate(learner, plan.concept, admitted_at, principal); gaps = [g for g in edu.prerequisite_gaps(learner, plan.concept, admitted_at, principal) if g["gap"] == "evidenced"]
            mcs = [m for m in edu.misconceptions(learner, plan.concept, principal) if m["status"] in ("hypothesis", "supported")]
            head = (f"LEARNER STATE (derived from graded attempts only; self-reports, preferences and claims are not evidence): {cur.names[plan.concept]}: {st['state'].replace('_', ' ')} (confidence {st['confidence']}; {st['n_independent_correct']} of {st['n_independent']} independent attempts correct; {st['n_assisted_correct']} correct only with help)"
                    + ("; review is due" if st["needs_review"] else "") + "." + "".join(f"\nMisconception [{m['status']}]: {m['name']} ({m['distinct_supporting_items']} distinct item(s))." for m in mcs) + "".join(f"\nPrerequisite {cur.names[g['concept']]}: evidenced difficulty." for g in gaps))
            state_blk = head + ("\n" + util["block"] if util["block"] else "")
            self.repo.event(run_id, "edu_utility", trace)
        else:
            state_blk = ec.state_block_plus(cur, edu, prof, learner, plan.concept, admitted_at, run_id, session_id, principal) if plan.concept else ""
            if plan.concept:
                st = edu.estimate(learner, plan.concept, admitted_at, principal); plan.evidence = list(dict.fromkeys(st["evidence"] + [o for m in edu.misconceptions(learner, plan.concept, principal) for o in m["supporting"]]))
        self.repo.event(run_id, "edu_plan", plan.as_dict())
        self.repo.event(run_id, "edu_state", {"digest": snap["digest"], "states": {c2: {k: v[k] for k in ("state", "confidence", "n_eligible", "n_independent", "n_independent_correct", "n_assisted_correct", "needs_review")} for c2, v in snap["states"].items() if v["n_eligible"] or c2 == concept},
                                              "misconceptions": [{k: m[k] for k in ("id", "status", "distinct_supporting_items")} for m in snap["misconceptions"]]})
        offered = plan.assess_item if plan.action in ("independent_assessment", "confirm_and_extend") else (plan.assess_item if plan.action == "direct_explanation" else None)
        sr = prof.log_strategy(learner, session_id=session_id, run_id=run_id, observed_at=admitted_at, action=plan.action, concept_id=plan.concept, item_id=plan.item_id or item, offered_item=offered, hint_level=plan.hint_level, style=plan.style, reasons=plan.reasons, evidence=plan.evidence, state_digest=snap["digest"], idem_key=f"{run_id}:strategy", source_event_id=source_event_id, actor=principal) if precomputed is None else {"strat_id": None}
        if precomputed is not None and plan.concept:      # the planned strategy of the accepted turn is revised in place (same run id); evidence cited follows the new plan
            self.repo.x("UPDATE edu_strategy SET action=?, concept_id=?, item_id=?, offered_item=?, hint_level=?, style=?, reasons_json=?, evidence_json=?, state_digest=? WHERE learner_id=? AND run_id=? AND status='planned'",
                        (plan.action, plan.concept, plan.item_id or item, offered, plan.hint_level, plan.style, json.dumps(plan.reasons), json.dumps(plan.evidence), snap["digest"], learner, run_id))
        blocks = {"pedagogy": "", "curriculum": ec.curriculum_block(cur, plan.concept or concept, item), "state": state_blk,
                  "plan": (ec.plan_block if ec.controller_plan_enabled() else ec.requirements_block)(cur, plan, graded) if plan.concept else ""}
        if item and plan.concept and not (plan.item_id): blocks["curriculum"] += "\n" + ec.exposure_block(cur, item, exp)
        if not plan.concept: blocks["pedagogy"] = ec.general_block(ex.intents, prefs)      # outside the curriculum there is no plan; the tutor still needs instructions
        if ec.question_first_enabled() and ec.is_question(text, ex.intents, graded, plan.action):
            k = "plan" if plan.concept else "pedagogy"; blocks[k] = blocks[k] + "\n" + ec.QUESTION_FIRST
        template = contract_prompt = setup_check = None      # M28: p2 sends the author's text; p3 has the model word one selected hint
        if plan.concept and instruct.at_least("p2") and instruct.contracted(cur, plan):
            if instruct.level() == "p2": template = instruct.template(cur, plan, graded)
            else:
                blocks = {"pedagogy": "", "curriculum": instruct.contract(cur, plan, graded, ec.STYLE_TEXT.get(plan.style) if plan.style else None), "state": "", "plan": ""}
                contract_prompt = {"item_prompt": cur.items[plan.item_id].prompt, "fallback": instruct.template(cur, plan, graded)}
        if instruct.setup_checked(cur, plan): setup_check = {"item_prompt": cur.items[plan.item_id].prompt}      # M28-F (p9): the reply to a direct explanation of a protected exercise is checked like a hint
        if instruct.at_least("p3") and not plan.concept and "does NOT want to be told" in blocks["pedagogy"]: blocks["pedagogy"] += instruct.UNREGISTERED_HOLD
        if plan.action == "acknowledge": blocks = {"pedagogy": ec.ACKNOWLEDGE, "curriculum": "", "state": "", "plan": ""}      # M28.1: nothing else to teach from
        return {"_edu": {"arm": arm, "template": template, "contract": contract_prompt, "setup_check": setup_check, "pedagogy_level": instruct.level(), "blocks": blocks, "plan": plan.as_dict(), "graded": graded, "obs_id": (graded or {}).get("obs_id"), "protected": ec.protected_value(cur, plan) if plan.concept else None,
                         "link": {"obs": c["obs_ids"], "profile": c["profile_ids"], "strategy": sr.get("strat_id")}, "digest": snap["digest"], "learner_version": planned_version,
                         "pre": {"graded": graded, "intents": ex.intents, "ambiguous": ex.ambiguous, "concept": getattr(ex, "concept", None), "checks": list(getattr(ex, "checks", None) or [])}, "utility": ({"tokens": trace["tokens_estimate"], "latency_s": trace["latency_s"]} if trace else None), "prepare_s": round(_t.time() - t0, 4)},
                "_mem_override": out_mem}

    def edu_accept(self, session_id, raw_req: dict, principal, run_id: str, c, admitted_at: float | None = None) -> dict:
        """Accepted-input boundary of a durable educational turn (see edu/accept.py for the contract): idempotent keyed commits, then the edu_accept row. Synchronous, no model, no encoder."""
        import time as _t
        from .edu.accept import AcceptStore
        from .request_norm import normalize
        from .auth import AuthError
        learner = self.memory.learner_of(session_id) if self.memory else None
        if not learner: raise PermissionError("durable educational turns need a learner-bound session")
        if self.memory.enforce and (principal is None or not principal.may(learner) or self.memory.session_principal(session_id) != principal.principal_id): raise AuthError("principal not authorized for this learner session")
        acc = AcceptStore(self.repo); prior = acc.get(run_id)
        if prior is not None: return prior      # replay: the plan that was accepted stands
        admitted_at = admitted_at if admitted_at is not None else _t.time(); req, _ = normalize(dict(raw_req))
        ev = self.memory.add_event(learner, session_id, run_id, "turn", {"text": req.get("text") or "", "attempt": ""}, admitted_at, actor=principal)      # keyed by run id + content hash
        out = self._edu_prepare_m23(learner, session_id, req, c, run_id, admitted_at, principal, mem=None, source_event_id=ev)
        edu = {**out["_edu"], "durable": True}; ids = list(dict.fromkeys(edu["link"]["obs"] + edu["link"]["profile"] + ((edu.get("plan") or {}).get("evidence") or [])))
        return acc.put(run_id, learner, session_id, ev, edu.get("digest"), ids, {"edu": edu, "admitted_at": admitted_at})

    def _edu_durable_load(self, session_id, req, _c, run_id, admitted_at, principal, force_replan=False) -> dict:
        """Per-epoch load of the ACCEPTED educational turn. Raises EduErased when the turn (or the evidence it consisted of) is gone; replans from current state when evidence it cited changed."""
        from .edu.accept import AcceptStore, EduErased, evidence_status, learner_version
        learner = self.memory.learner_of(session_id); acc = AcceptStore(self.repo); a = acc.get(run_id)
        if a is None or a["status"] == "erased" or a["payload"] is None: raise EduErased("no accepted turn")
        if a["event_id"] and not self.repo.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (a["event_id"], learner)): raise EduErased("source event erased")
        edu = a["payload"]["edu"]; st = evidence_status(self.repo, learner, a["evidence"]); turn_ids = list(edu["link"]["obs"]) + list(edu["link"]["profile"])
        if any(st.get(i) != "active" for i in turn_ids): raise EduErased("the evidence this turn consisted of was removed")
        moved = bool(edu.get("learner_version")) and edu["learner_version"] != learner_version(self.repo, learner, run_id)      # M26: includes data ADDED since the plan, which no cited id can reveal
        if force_replan or moved or any(v != "active" for v in st.values()):
            out = self._edu_prepare_m23(learner, session_id, {**req, "text": req.get("text") or ""}, _c, run_id, a["payload"]["admitted_at"], principal, mem=None, source_event_id=a["event_id"], precomputed=edu["pre"])
            edu2 = {**out["_edu"], "durable": True, "pre": edu["pre"], "link": edu["link"]}
            ids = list(dict.fromkeys(edu["link"]["obs"] + edu["link"]["profile"] + ((edu2.get("plan") or {}).get("evidence") or []))); acc.replan(run_id, edu2.get("digest"), ids, {"edu": edu2, "admitted_at": a["payload"]["admitted_at"]})
            self.repo.event(run_id, "edu_replanned", {"stale": {k: v for k, v in st.items() if v != "active"}, "learner_state_changed": moved, "action": (edu2.get("plan") or {}).get("action")}); return edu2
        return edu

    def _edu_prepare(self, learner, session_id, req, _c, run_id, admitted_at, principal) -> dict:
        """M22: grade the structured attempt (if any), record the observation (P1/P2), decide the pedagogical plan (P1/P2) and compile the educational context blocks. No model call."""
        from .edu import context as ec
        from .edu.assess import normalize_attempt, grade_attempt, observation_args
        from .edu.policy import decide
        cur, edu = self._ensure_edu(); arm = _c.pedagogy; e = req.get("edu") or {}
        att = normalize_attempt(cur, e); graded = grade_attempt(cur, att) if att else None; obs_id = None; plan = None
        concept = graded["concept"] if graded else e.get("concept"); item_id = graded["item_id"] if graded else e.get("item_id")
        if concept is None and item_id in cur.items: concept = cur.items[item_id].concept
        if arm in ("p1", "p2"):
            if graded:
                r = edu.observe(learner, **observation_args(graded, admitted_at, run_id, graded.get("key") or f"{run_id}:{graded['item_id']}"), actor=principal); obs_id = r.get("obs_id")
                self.repo.event(run_id, "edu_assessment", {"item": graded["item_id"], "concept": graded["concept"], "correct": graded["correct"], "assistance": graded["assistance"], "candidate_misconception": graded["candidate_misconception"],
                                                           "error_type": graded["error_type"], "observation": r.get("action"), "obs_id": obs_id})
            from .memory.extract import current_preferences
            pol = current_preferences(req.get("text") or "").get("pref.answer_policy") or next((i["value"].get("value") for i in self.memory._items(learner, ("active",)) if i["key"] == "pref.answer_policy"), None)      # this turn's stated preference overrides the stored one for this turn only
            plan = decide(cur, edu, learner, {**req, "edu": {**e, "concept": concept, "item_id": item_id}}, graded, admitted_at, pol, principal)
            self.repo.event(run_id, "edu_plan", plan.as_dict())
            snap = edu.snapshot(learner, None, admitted_at, principal)      # every in-scope concept, so evaluation can compare the learner state with the frozen reference (no model, no write)
            self.repo.event(run_id, "edu_state", {"digest": snap["digest"], "states": {c: {k: v[k] for k in ("state", "confidence", "n_eligible", "n_independent", "n_independent_correct", "n_assisted_correct", "needs_review")} for c, v in snap["states"].items() if v["n_eligible"] or c == concept},
                                                  "misconceptions": [{k: m[k] for k in ("id", "status", "distinct_supporting_items")} for m in snap["misconceptions"]]})
        blocks = {"pedagogy": ec.PEDAGOGY_P0 if arm == "p0" else "", "curriculum": ec.curriculum_block(cur, plan.concept if plan else concept, item_id), "state": "", "plan": ""}
        if plan is not None and plan.concept:
            blocks["state"] = ec.state_block(cur, edu, learner, plan.concept, admitted_at, principal); blocks["plan"] = ec.plan_block(cur, plan, graded)
        return {"_edu": {"arm": arm, "blocks": blocks, "plan": plan.as_dict() if plan else None, "graded": graded, "obs_id": obs_id, "protected": ec.protected_value(cur, plan) if plan else None}}

    async def _ingest_batch(self, session_id, req, run_id, principal, admitted_at, mm, requested_mode, max_calls, _c) -> RunResult:
        """M21 accounted history ingestion: an ordinary JOINABLE offer (reservation, scheduler ticket, offer ledger, pre- and terminal receipts) that calls NO model. Each history item goes through Service.remember,
        the same write path a completed turn takes (event, deterministic extraction, episodic/raw index writes with their encoder requests, which the ticket accounts). Experiment-only: off unless
        EDUMAS_EXPERIMENTAL_INGEST=1; operator principal; learner-bound session; an item's own observation time is honoured only under the operator-time flag."""
        import os, time
        from .contracts import new_id as _nid
        from .receipts import write_pre, write_terminal
        from .request_norm import normalize
        if os.environ.get("EDUMAS_EXPERIMENTAL_INGEST") != "1": raise PermissionError("history ingestion is disabled")
        if principal is None or not getattr(principal, "admin", False): raise PermissionError("history ingestion requires an operator principal")
        learner = self.memory.learner_of(session_id) if self.memory else None
        if not learner: raise PermissionError("history ingestion requires a learner-bound session")
        if mm in ("m2", "m2plus"): self._ensure_raw_index()
        items = (req.get("history") or []) if mm != "m0" else []; run_id = run_id or _nid("run")      # a memory-off cell persists nothing (not even the raw event)
        _, norm_notes = normalize({"text": req.get("text") or "history batch", "intent": "solve"})
        res = RunResult(run_id=run_id, route="INGEST", policy="none", ctx_mode="none", status="completed", answer=f"ingested {len(items)} interactions", session_id=session_id, detail="experimental_history_ingestion")
        psha, pbody = write_pre(self, run_id, session_id, requested_mode, "ingest:history", dict(req), dict(req), norm_notes, max_calls)
        base_v = self.repo.session_version(session_id); self.repo.start_run(run_id, session_id, "INGEST", "none/none")
        op_time = os.environ.get("EDUMAS_OPERATOR_TIME") == "1"; errors = 0
        for i, h in enumerate(items):
            stub = RunResult(run_id=_nid("ing"), route="INGEST", policy="none", ctx_mode="none", status="completed", session_id=session_id)
            ts = float(h["observed_at"]) if (op_time and h.get("observed_at") is not None) else admitted_at + i * 1e-3
            out = await self.remember(learner, session_id, {"text": h.get("text", ""), "student_attempt": h.get("student_attempt")}, stub, principal, mode_override=mm if _c is not None else None, observed_at=ts)
            errors += bool(out.get("error"))
            if h.get("edu_natural") and _c is not None and getattr(_c, "pedagogy", "none") in ("p1p", "p3"):      # M23: ordinary history text goes through the SAME extractor and evidence standards as a live turn
                _cur, _edu = self._ensure_edu(); _nat = h["edu_natural"]; _it = _nat.get("item_id")
                _pend = {"item_id": _it, "concept": _cur.items[_it].concept, "hints_used": int(_nat.get("hints_used", 0)), "solution_shown": bool(_nat.get("solution_shown", False))} if _it in _cur.items else None
                _cm = self._m23_commit(learner, session_id, h.get("text", ""), _pend, ts, None, h.get("key") or f"{run_id}:{i}", principal)
                _ev = out.get("event_id")
                if _ev:
                    with self.repo.tx():
                        for _o in _cm["obs_ids"]: self.repo.x("UPDATE edu_observations SET source_event_id=? WHERE obs_id=? AND learner_id=? AND source_event_id IS NULL", (_ev, _o, learner))
                        for _o in _cm["profile_ids"]: self.repo.x("UPDATE edu_profile_obs SET source_event_id=? WHERE obs_id=? AND learner_id=? AND source_event_id IS NULL", (_ev, _o, learner))
            if h.get("edu_attempt") and _c is not None and getattr(_c, "pedagogy", "none") in ("p1", "p2", "p1p", "p3"):      # M22: the setup history's graded attempts become observations (same grader, same idempotency)
                from .edu.assess import normalize_attempt, grade_attempt, observation_args
                _cur, _edu = self._ensure_edu(); _att = normalize_attempt(_cur, {"attempt": h["edu_attempt"]})
                if _att:
                    _g = grade_attempt(_cur, _att); _edu.observe(learner, **observation_args(_g, ts, None, h.get("key") or f"{run_id}:{i}"), source_event_id=out.get("event_id"), actor=principal)
        self.repo.event(run_id, "history_ingested", {"items": len(items), "errors": errors, "memory_mode": mm})
        if errors: res.status, res.detail = "failed", f"{errors} ingestion errors"
        try: self.repo.finish_run(run_id, session_id, base_v, res.status, {"status": res.status, "answer": res.answer, "route": "INGEST", "detail": res.detail}, req.get("text", ""))
        except StaleVersion: self.repo.abort_run(run_id, "stale_rejected", {"status": "failed", "answer": "", "route": "INGEST", "detail": "stale session version"}); res.status, res.answer = "failed", ""
        write_terminal(self, psha, pbody, res); return res

    def _close_orphan(self, run_id, status, why):
        """Close the run this turn started if (and only if) it is still 'running'. Durable (leased) workflows are owned by their lease and are not touched here."""
        if not run_id: return
        try:
            row = self.repo.get_run(run_id)
            leased = False
            if self.repo.q("SELECT 1 FROM schema_migrations_app WHERE version='010_durable'"):      # the durable tables exist only when the durable scheduler was enabled
                leased = bool(self.repo.q("SELECT 1 FROM wf_workflows WHERE run_id=? AND status='running'", (run_id,)))
            if row and row["status"] == "running" and not leased:
                self.repo.abort_run(run_id, status, {"status": "failed", "answer": "", "detail": why}); self.repo.event(run_id, "run_closed_by_service_invariant", {"status": status, "why": why})
        except Exception:
            pass

    def _trace_delivery(self, run_id, req):
        """Selected vs rendered vs ACTUALLY SENT (from outbound-request evidence) per role; skipped / zero-inference roles are recorded as not delivered."""
        try:
            rows = self.repo.q("SELECT node, role, memory_refs_json FROM outbound_evidence WHERE run_id=?", (run_id,))
            sent: dict[str, set] = {}
            for node, role, refs in rows:
                for r in json.loads(refs or "[]"): sent.setdefault(role or node, set()).add(r["id"])
            selected: dict[str, set] = {}
            for u in req["_mem_used"]:
                for role in u["roles"]: selected.setdefault(role, set()).add(u["item_id"])
            self.repo.event(run_id, "memory_delivery", {"selected": {r: sorted(v) for r, v in selected.items()}, "rendered_roles": sorted(req.get("_mem") or {}), "sent": {r: sorted(v) for r, v in sent.items()},
                            "selected_not_sent": {r: sorted(v - sent.get(r, set())) for r, v in selected.items() if v - sent.get(r, set())}, "roles_without_any_outbound_request": sorted(set(selected) - set(sent))})
        except Exception as e:
            self.repo.event(run_id, "memory_delivery_error", {"error": type(e).__name__})

    async def _m2plus_retrieve(self, learner, session_id, req, principal) -> dict:
        """M2+ baseline: raw snippets only; same authorisation, same block placement; no structured items."""
        import time
        from .memory.baselines import render_snippets
        self.memory._auth(principal, learner, "retrieve_raw")
        if self.memory.learner_of(session_id) != learner: raise PermissionError("session does not belong to learner")
        if self.raw_index is None: return {"blocks": {}, "used": [], "dropped": [], "eligible": [], "stats": {"candidates": 0}, "current_overrides": []}
        t0 = time.time(); sn = await self.raw_index.retrieve_plus(learner, (req.get("text") or "") + " " + (req.get("student_attempt") or ""), k=6)
        block = render_snippets(sn) if sn else ""
        blocks = {r: block for r in ("teaching", "diagnostic")} if block else {}
        return {"blocks": blocks, "used": [{"item_id": x["event_id"], "version": 1, "roles": ["teaching", "diagnostic"], "raw": True} for x in sn], "dropped": [], "eligible": [],
                "stats": {"candidates": len(sn), "chosen": len(sn), "retrieval_s": round(time.time() - t0, 3), "approx_tokens": len(block) // 4, "mode": "m2plus"}, "current_overrides": []}

    def _ensure_episodic(self, mm: str = "m4"):
        """M4 / M4.1 (experimental): episodic memory is created only when explicitly enabled (EDUMAS_M4=1 for m4, EDUMAS_M41=1 for m41); arm_context refuses them otherwise.
        M4.1 uses its own collection and the fact layer; the two experimental memories are never mixed in one service."""
        _env = __import__("os").environ
        if getattr(self, "episodic", None) is None and self.cfg.qdrant_url and self.memory is not None:
            if mm == "m43" and _env.get("EDUMAS_M43") == "1":
                from .memory.temporal43 import TemporalEpisodic43
                from .memory.episodic import COLLECTION
                self.episodic = TemporalEpisodic43(self.memory, self.llm, url=self.cfg.qdrant_url, collection=COLLECTION.replace("episodes_v1", "episodes43_v1"))
            elif mm == "m42" and _env.get("EDUMAS_M42") == "1":
                from .memory.temporal42 import TemporalEpisodic42
                from .memory.episodic import COLLECTION
                self.episodic = TemporalEpisodic42(self.memory, self.llm, url=self.cfg.qdrant_url, collection=COLLECTION.replace("episodes_v1", "episodes42_v1"))
            elif mm == "m41" and _env.get("EDUMAS_M41") == "1":
                from .memory.temporal41 import TemporalEpisodic
                from .memory.episodic import COLLECTION
                self.episodic = TemporalEpisodic(self.memory, self.llm, url=self.cfg.qdrant_url, collection=COLLECTION.replace("episodes_v1", "episodes41_v1"))
            elif mm == "m4" and _env.get("EDUMAS_M4") == "1":
                from .memory.episodic import EpisodicMemory
                self.episodic = EpisodicMemory(self.memory, self.llm, url=self.cfg.qdrant_url)
        ep = getattr(self, "episodic", None)
        kind = ("m43" if type(ep).__name__ == "TemporalEpisodic43" else "m42") if hasattr(ep, "index") else ("m41" if hasattr(ep, "facts") else "m4")
        if ep is not None and kind != mm: return None      # never serve one experimental memory from another
        return ep

    def _ensure_raw_index(self):
        """M15-C.1: an arm that selects raw (M2+) memory must never silently run without its index. Created lazily on the configured Qdrant (collection isolated by EDUMAS_QDRANT_PREFIX); absent Qdrant it stays None and arm_context reports 'no raw index'."""
        if self.raw_index is None and self.cfg.qdrant_url and self.memory is not None:
            from .memory.baselines import RawIndex
            self.raw_index = RawIndex(self.cfg.qdrant_url, self.llm, self.memory)
        return self.raw_index

    def _eff_mm(self) -> str:
        """Memory representation in force for the current turn (M15-B arm/controls override the service default)."""
        from . import armctl
        c = armctl.current(); return ("m0" if c.memory == "none" else c.memory) if c is not None else self.memory_mode

    def _trace_injection(self, learner, session_id, run_id, req, mem):
        """Pre-run trace: eligible retrieval, actual injection (ids, versions, evidence), current constraints, structural validation. Failures never affect the turn."""
        try:
            from .memory.trace import injection_report, block_hash
            from .context import build_context
            v = self.repo.session_version(session_id); probe = {**req, "_mem": mem["blocks"]}
            ctx = {role: build_context("compiled", role, probe, v, [], {})[0] for role in mem["blocks"]}
            if self._eff_mm() in ("m1", "m2", "m2plus"):
                ok = [u for u in mem["used"] if self.memory.r.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (u["item_id"], learner))]
                rep = {"ok": len(ok) == len(mem["used"]), "violations": [{"item_id": u["item_id"], "check": "owner_ok"} for u in mem["used"] if u not in ok], "checks_are": "structural",
                       "items": [{**u, "subtype": "raw_turn"} for u in mem["used"]], "mandatory_requirements": {}}
            else:
                eps = [u for u in mem["used"] if u.get("episode") or u.get("fact")]      # M4/M4.1 (experimental): episodes / facts are validated against their tables; typed items by the unchanged report
                rep = injection_report(self.memory, learner, session_id, ({**mem, "used": [u for u in mem["used"] if not (u.get("episode") or u.get("fact"))]} if eps else mem), req, ctx)
                if eps:
                    bad = [u for u in eps if not (self.memory.r.q("SELECT 1 FROM mem_episodes WHERE episode_id=? AND learner_id=? AND status='active'", (u["item_id"], learner)) if u.get("episode")
                                                  else self.memory.r.q("SELECT 1 FROM mem_facts WHERE fact_id=? AND learner_id=? AND status IN ('active','uncertain','superseded')", (u["item_id"], learner)))]
                    rep = {**rep, "ok": rep["ok"] and not bad, "violations": list(rep["violations"]) + [{"item_id": u["item_id"], "check": "episode_owner_active" if u.get("episode") else "fact_owner_live"} for u in bad],
                           "items": list(rep["items"]) + [{**u, "subtype": "episode" if u.get("episode") else "fact"} for u in eps]}
            self.repo.event(run_id, "memory_retrieval", {"eligible": mem.get("eligible", []), "dropped": mem["dropped"], "stats": mem["stats"], "semantic_index": self.mem_index is not None})
            self.repo.event(run_id, "memory_injection", {"items": rep["items"], "block_sha256": block_hash(mem["blocks"]), "current_constraint": req.get("constraint"),
                                                         "current_explicit_overrides": mem.get("current_overrides", [])})
            self.repo.event(run_id, "memory_validation", {"ok": rep["ok"], "violations": rep["violations"], "checks_are": rep["checks_are"], "mandatory_requirements": rep["mandatory_requirements"]})
            req["_mem_inj"] = rep["items"]
            if not rep["ok"]:   # a structural violation withholds memory from agents rather than injecting it
                mem["blocks"].clear(); mem["used"].clear()
        except Exception as e:
            self.repo.event(run_id, "memory_trace_error", {"error": type(e).__name__})

    def _close_orphan(self, run_id, status, why):
        """Close the run this turn started if (and only if) it is still 'running'. Durable (leased) workflows are owned by their lease and are not touched here."""
        if not run_id: return
        try:
            row = self.repo.get_run(run_id)
            leased = False
            if self.repo.q("SELECT 1 FROM schema_migrations_app WHERE version='010_durable'"):      # the durable tables exist only when the durable scheduler was enabled
                leased = bool(self.repo.q("SELECT 1 FROM wf_workflows WHERE run_id=? AND status='running'", (run_id,)))
            if row and row["status"] == "running" and not leased:
                self.repo.abort_run(run_id, status, {"status": "failed", "answer": "", "detail": why}); self.repo.event(run_id, "run_closed_by_service_invariant", {"status": status, "why": why})
        except Exception:
            pass

    def _trace_delivery(self, run_id, req):
        """Selected vs rendered vs ACTUALLY SENT (from outbound-request evidence) per role; skipped / zero-inference roles are recorded as not delivered."""
        try:
            rows = self.repo.q("SELECT node, role, memory_refs_json FROM outbound_evidence WHERE run_id=?", (run_id,))
            sent: dict[str, set] = {}
            for node, role, refs in rows:
                for r in json.loads(refs or "[]"): sent.setdefault(role or node, set()).add(r["id"])
            selected: dict[str, set] = {}
            for u in req["_mem_used"]:
                for role in u["roles"]: selected.setdefault(role, set()).add(u["item_id"])
            self.repo.event(run_id, "memory_delivery", {"selected": {r: sorted(v) for r, v in selected.items()}, "rendered_roles": sorted(req.get("_mem") or {}), "sent": {r: sorted(v) for r, v in sent.items()},
                            "selected_not_sent": {r: sorted(v - sent.get(r, set())) for r, v in selected.items() if v - sent.get(r, set())}, "roles_without_any_outbound_request": sorted(set(selected) - set(sent))})
        except Exception as e:
            self.repo.event(run_id, "memory_delivery_error", {"error": type(e).__name__})

    async def _m2plus_retrieve(self, learner, session_id, req, principal) -> dict:
        """M2+ baseline: raw snippets only; same authorisation, same block placement; no structured items."""
        import time
        from .memory.baselines import render_snippets
        self.memory._auth(principal, learner, "retrieve_raw")
        if self.memory.learner_of(session_id) != learner: raise PermissionError("session does not belong to learner")
        if self.raw_index is None: return {"blocks": {}, "used": [], "dropped": [], "eligible": [], "stats": {"candidates": 0}, "current_overrides": []}
        t0 = time.time(); sn = await self.raw_index.retrieve_plus(learner, (req.get("text") or "") + " " + (req.get("student_attempt") or ""), k=6)
        block = render_snippets(sn) if sn else ""
        blocks = {r: block for r in ("teaching", "diagnostic")} if block else {}
        return {"blocks": blocks, "used": [{"item_id": x["event_id"], "version": 1, "roles": ["teaching", "diagnostic"], "raw": True} for x in sn], "dropped": [], "eligible": [],
                "stats": {"candidates": len(sn), "chosen": len(sn), "retrieval_s": round(time.time() - t0, 3), "approx_tokens": len(block) // 4, "mode": "m2plus"}, "current_overrides": []}

    def _trace_injection(self, learner, session_id, run_id, req, mem):
        """Pre-run trace: eligible retrieval, actual injection (ids, versions, evidence), current constraints, structural validation. Failures never affect the turn."""
        try:
            from .memory.trace import injection_report, block_hash
            from .context import build_context
            v = self.repo.session_version(session_id); probe = {**req, "_mem": mem["blocks"]}
            ctx = {role: build_context("compiled", role, probe, v, [], {})[0] for role in mem["blocks"]}
            if self._eff_mm() in ("m1", "m2", "m2plus"):
                ok = [u for u in mem["used"] if self.memory.r.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (u["item_id"], learner))]
                rep = {"ok": len(ok) == len(mem["used"]), "violations": [{"item_id": u["item_id"], "check": "owner_ok"} for u in mem["used"] if u not in ok], "checks_are": "structural",
                       "items": [{**u, "subtype": "raw_turn"} for u in mem["used"]], "mandatory_requirements": {}}
            else:
                eps = [u for u in mem["used"] if u.get("episode") or u.get("fact")]      # M4/M4.1 (experimental): episodes / facts are validated against their tables; typed items by the unchanged report
                rep = injection_report(self.memory, learner, session_id, ({**mem, "used": [u for u in mem["used"] if not (u.get("episode") or u.get("fact"))]} if eps else mem), req, ctx)
                if eps:
                    bad = [u for u in eps if not (self.memory.r.q("SELECT 1 FROM mem_episodes WHERE episode_id=? AND learner_id=? AND status='active'", (u["item_id"], learner)) if u.get("episode")
                                                  else self.memory.r.q("SELECT 1 FROM mem_facts WHERE fact_id=? AND learner_id=? AND status IN ('active','uncertain','superseded')", (u["item_id"], learner)))]
                    rep = {**rep, "ok": rep["ok"] and not bad, "violations": list(rep["violations"]) + [{"item_id": u["item_id"], "check": "episode_owner_active" if u.get("episode") else "fact_owner_live"} for u in bad],
                           "items": list(rep["items"]) + [{**u, "subtype": "episode" if u.get("episode") else "fact"} for u in eps]}
            self.repo.event(run_id, "memory_retrieval", {"eligible": mem.get("eligible", []), "dropped": mem["dropped"], "stats": mem["stats"], "semantic_index": self.mem_index is not None})
            self.repo.event(run_id, "memory_injection", {"items": rep["items"], "block_sha256": block_hash(mem["blocks"]), "current_constraint": req.get("constraint"),
                                                         "current_explicit_overrides": mem.get("current_overrides", [])})
            self.repo.event(run_id, "memory_validation", {"ok": rep["ok"], "violations": rep["violations"], "checks_are": rep["checks_are"], "mandatory_requirements": rep["mandatory_requirements"]})
            req["_mem_inj"] = rep["items"]
            if not rep["ok"]:   # a structural violation withholds memory from agents rather than injecting it
                mem["blocks"].clear(); mem["used"].clear()
        except Exception as e:
            self.repo.event(run_id, "memory_trace_error", {"error": type(e).__name__})

    async def remember(self, learner: str, session_id: str, req: dict, res, principal=None, mode_override: str | None = None, observed_at: float | None = None) -> dict:
        """Online memory write path: event + deterministic candidates + write policy. No generative calls. Failures never affect the response."""
        import time
        from .memory.extract import candidates_from_run
        from .memory.store import clean
        _mm = mode_override or self.memory_mode
        out = {"applied": [], "decisions": []}
        try:
            now = observed_at if observed_at is not None else time.time()      # M4.7: admission time from turn(); direct callers keep the old completion stamp
            eid = self.memory.add_event(learner, session_id, res.run_id, "turn", {"text": clean(req.get("text", ""), 300), "attempt": clean(req.get("student_attempt") or "", 200), "status": res.status}, now, actor=principal)
            out["event_id"] = eid      # M22: lets educational observations be linked to the turn they came from (lifecycle: erasing the turn erases them)
            if _mm == "m0":   # no memory arm: nothing is persisted or retrieved
                out["decisions"] = []; return out
            if _mm in ("m1", "m2", "m2plus"):   # baselines: store the raw turn only (no write policy / supersession / consolidation); m1 reads mem_events directly
                if self.raw_index is not None and _mm != "m1":
                    await self.raw_index.add_turn(learner, eid, "student", f"{clean(req.get('text', ''), 300)} || {clean(req.get('student_attempt') or '', 150)}", now, session_id)
                self.repo.event(res.run_id, "memory_extraction", {"extractor": f"none ({_mm} raw baseline)", "candidates": []}); out["decisions"] = []
                return out
            if _mm in ("m4", "m41", "m42", "m43") and self._ensure_episodic(_mm) is not None:      # M4 (experimental): the turn's storable sentences become episodes (one encoder request), then the M3 write path below
                await self.episodic.add_turn(learner, eid, req.get("text", ""), now, actor=principal)
                if _mm in ("m42", "m43"):      # durable: the rows and their outbox work are committed; dispatch is best effort here and retried on the next read
                    try: await self.episodic.index.sync()
                    except Exception: pass
            cands = candidates_from_run({k: v for k, v in req.items() if not k.startswith("_")}, res.internal, res.status, eid, res.run_id, now)
            xmode = __import__("os").environ.get("EDUMAS_MEMORY_EXTRACT", "deterministic")   # deterministic (default) | hybrid | llm(eval only)
            info = {"extractor": "deterministic"}
            if xmode in ("hybrid", "llm"):   # M8.1: LLM proposals gated by llm_extract.approve, then by the normal write policy
                from .memory.llm_extract import hybrid_extract
                stored = {i["key"]: i["value"].get("value") for i in self.memory._items(learner, ("active",)) if i["subtype"] == "preference"}
                hx = await hybrid_extract(self.llm, req.get("text", ""), eid, res.run_id, now, xmode, stored)
                known = {(c.key, c.value.get("value")) for c in cands}
                cands += [c for c in hx["llm"] if (c.key, c.value.get("value")) not in known]
                info = {"extractor": xmode, "llm_called": hx["llm_called"], "llm_approved": [a["reason"] for a in hx.get("approved", [])], "llm_rejected": hx["rejected"], "llm_usage": (hx["info"] or {}).get("usage"), "llm_error": (hx["info"] or {}).get("error")}
            self.repo.event(res.run_id, "memory_extraction", {**info, "candidates": [{"kind": c.kind, "key": c.key, "basis": c.basis, "event_id": c.event_id} for c in cands]})
            for c in cands:
                d = self.memory.apply(learner, c, now, actor=principal, ordered=(_mm in ("m42", "m43"))); out["applied"].append(d["action"])
                out["decisions"].append({"key": c.key, "kind": c.kind, "basis": c.basis, "action": d["action"], "reason": d.get("reason"), "item_id": d.get("item_id"), "version": d.get("version"), "status": d.get("status")})
            self.repo.event(res.run_id, "memory_write", {"decisions": out["decisions"]})
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return out

    async def _turn(self, session_id, req, mode, m, fixed_template, run_id, max_calls, policy, ctx_mode, durable=None) -> RunResult:
        if m["kind"] == "single":
            edu = req.get("_edu") or {}
            for _try in range(3):
                res = await run_single(self, req, session_id, m["review"], run_id, max_calls, req.get("idempotency_key"), durable=durable)
                if res.status != "stale_personalization" or not (durable and edu.get("durable")): return res
                from . import armctl as _ac
                _pr, _at = (getattr(self, "_turn_ctx", {}) or {}).get(run_id, (None, None))
                from .edu.accept import EduErased
                try: req = {**req, "_edu": self._edu_durable_load(session_id, req, _ac.current(), run_id, _at, _pr, force_replan=True)}      # evidence changed before publication: replan and regenerate (counted)
                except EduErased:      # the learner removed what this turn consisted of while the reply was being generated
                    res.status, res.detail, res.answer = "failed", "source_erased", ""
                    self.repo.abort_run(run_id, "failed", {"status": "failed", "answer": "", "route": "B0", "detail": "source_erased"}, in_tx=(durable[0].publish_hook(durable[1]) if durable else None)); self.repo.event(run_id, "edu_source_erased", {}); return res
            res.status, res.detail = "failed", "personalization kept changing during generation"; return res
        if m["fixed"]:
            tpl = fixed_template or ("TUTOR" if req.get("student_attempt") or req.get("constraint") == "hint_only" else "CHECK")
            reason, with_diag = f"fixed template {tpl}", True
        else:
            tpl, reason, with_diag = route(req)
        if tpl == "CLARIFY":
            res = RunResult(run_id=run_id or "", route="CLARIFY", policy=m["policy"], ctx_mode=m["ctx"],
                            status="clarification_required", answer="Could you clarify what you would like me to do? " + reason,
                            session_id=session_id)
            return res
        from . import armctl
        _c = armctl.current(); wf = build(tpl, with_diag if not m["fixed"] else True, gated=(_c.gated if _c is not None else not m["fixed"]))
        return await self.exec.run(wf, req, session_id, policy or m["policy"], ctx_mode or m["ctx"], run_id=run_id,
                                   max_calls=max_calls, key=req.get("idempotency_key"), route_reason=reason, skills_cfg=self._skill_policy_cfg if m.get("skill_first") else None,
                                   dur=durable[0] if durable else None, lease=durable[1] if durable else None)

    def plan(self, req: dict, mode: str) -> dict | None:
        """M14-C: the deterministic workflow plan a turn would execute (None for single-agent baselines and clarifications, which have no durable form)."""
        from . import armctl
        _c = armctl.current(); m = _c.mode_dict() if _c is not None else MODES[POLICY_ALIASES.get(mode, mode)]
        if m["kind"] == "single" and _c is not None and getattr(_c, "pedagogy", "none") in ("p0p", "p1p", "p3"): return {"wf_name": "EDU_SINGLE", "wf_args": (False, False), "policy": "single", "ctx_mode": "single"}      # M23: the educational single-agent turn has a durable form
        if m["kind"] != "multi": return None
        if m["fixed"]: tpl, with_diag = req_tpl(req), True
        else:
            tpl, _reason, with_diag = route(req)
        if tpl == "CLARIFY": return None
        from . import armctl
        _c = armctl.current(); gated = _c.gated if _c is not None else not m["fixed"]; return {"wf_name": tpl, "wf_args": (with_diag if not m["fixed"] else True, gated), "policy": m["policy"], "ctx_mode": m["ctx"]}

    async def close(self):
        await self.llm.aclose()
