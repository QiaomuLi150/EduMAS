"""B0 single agent, B1 single agent + self-review. Same tools, same caps, same output contract."""
from __future__ import annotations
import json, os, time
from typing import Optional
from pydantic import Field
from .contracts import Strict, new_id
from .agents import run_agent, AgentResult, SINGLE_SCHEMA
from .context import mandatory_block
from .executor import RunResult
from .inference import RequestBudget, BudgetExceeded, Deadline
from .storage import StaleVersion
from . import validators as V
from . import armctl


class SingleOut(Strict):
    steps: list[str] = Field(default_factory=list, max_length=12)
    checkable_expression: Optional[str] = None
    numeric_value: Optional[float] = None
    units: Optional[str] = None
    final_answer: str
    diagnosis: Optional[str] = None
    response_text: str


def _v1(req: dict, p: dict, tool_log) -> dict:
    """V0/V1 (no model call): schema is valid by construction; deterministic recomputation of the draft's numeric claim, typed comparison with the student's claim, hint-only disclosure."""
    st, codes, probs = V.check_solution({"checkable_expression": p.get("checkable_expression"), "numeric_value": p.get("numeric_value"), "final_answer": p.get("final_answer", "")}, tool_log)
    ag = None
    if req.get("student_attempt"):
        try: ag = V.claim_agreement(req["student_attempt"], str(p.get("final_answer", "")), p.get("numeric_value"))
        except Exception: ag = "unknown"
    hint = req.get("constraint") == "hint_only"
    leak = bool(hint and V.leaks(p.get("response_text", ""), {"final_answer": p.get("final_answer"), "numeric_value": p.get("numeric_value")}))
    return {"status": st, "codes": codes, "problems": [x.get("detail") for x in probs][:2], "claim": ag, "hint_only": hint, "leak": leak}


def _review_reasons(req: dict, v: dict, skip_conceptual: bool = False) -> list[str]:
    """Interpretable policy: a model self-review is spent only on an observable risk signal."""
    r = []
    conceptual = v["status"] == "unverified" and bool(set(v["codes"]) & {"no_numeric_value", "qualitative_verdict_not_numeric"})
    if v["status"] != "checks_passed" and not (skip_conceptual and conceptual): r.append("numeric_claim_not_machine_checked:" + v["status"])      # ABL1 variant: a conceptual answer (no numeric claim at all) is not reviewed for that reason alone
    if v["hint_only"]: r.append("hint_only_constraint")
    if v["leak"]: r.append("hint_disclosure_detected")
    if req.get("student_attempt") and v["claim"] == "unknown": r.append("student_claim_not_typed")
    return r


def _changed(a: dict, b: dict) -> bool:
    """Instability signal: the review moved the answer (numeric value or the numbers written in the answer)."""
    na, nb = a.get("numeric_value"), b.get("numeric_value")
    if (na is None) != (nb is None): return True
    if na is not None and not V.close(float(na), float(nb), 1e-9): return True
    return sorted(V.numbers(str(a.get("final_answer", "")))) != sorted(V.numbers(str(b.get("final_answer", ""))))


async def _decomposed_draft(feats, req, ctx, base, run_id, name, llm, budget, cfg, repo):
    """A6 decomposable path: unit-scoped analyses (each sees the shared instruction and ONE evidence unit), then one centralized aggregation that sees the full task and all findings. A unit that fails
    is reported to the aggregator as not analysed (error isolation); nothing is retried here. Per-phase calls/tokens are attributed through attempt metadata (node unit_i / aggregate)."""
    findings, fails, start = [], 0, budget.calls
    units = feats["_units"]; header = feats["_header"]
    for i, (label, text) in enumerate(units):
        sub = {**req, "text": f"{header}\n\nAnalyse ONLY the following item and state your finding for it (correct or incorrect; if incorrect, the specific error and the correct result).\n{label}: {text}"}
        sctx = mandatory_block(sub, base) + "\n\nThis is one item of several analysed separately. Answer it directly in ONE reply: do not call tools, reason it through, then return the complete action."
        from . import armctl as _ac
        from dataclasses import replace as _replace
        _c = _ac.current()
        with _ac.use(_replace(_c, tools=False) if _c is not None else None):      # the unit prompt lists no tools (and refuses any): exactly one model call per unit
            ar = await run_agent("single", "Solution", sctx, llm, budget, max_tokens=cfg.limits.solver_max_tokens, schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}:unit{i}",
                                 meta={"run_id": run_id, "node": f"unit_{i}", "node_attempt_id": f"{run_id}:u{i}"}, max_steps=1)      # exactly one model call per unit: a unit that does not complete in one call is reported as not analysed
        if ar.kind == "complete": findings.append(f"- {label}: {ar.payload['response_text']}")
        else: fails += 1; findings.append(f"- {label}: NOT ANALYSED ({ar.kind})")
    sub_calls = budget.calls - start
    actx = (ctx + "\n\nITEM-LEVEL FINDINGS (each produced separately from that item alone; check them against the original items, correct any mistake, then answer the whole task):\n" + "\n".join(findings))
    ar = await run_agent("single", "Solution", actx, llm, budget, max_tokens=cfg.limits.solver_max_tokens, schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}:aggregate",
                         meta={"run_id": run_id, "node": "aggregate", "node_attempt_id": run_id + ":g"})
    return ar, {"mode": "decomposed", "units": len(units), "unit_failures": fails, "unit_calls": sub_calls, "aggregate_calls": budget.calls - start - sub_calls, "logical_critical_path_calls": 1 + (budget.calls - start - sub_calls),
                "serial_calls": budget.calls - start}


async def run_single(svc, req: dict, session_id: str, review: bool, run_id=None, max_calls=None, key=None, durable=None) -> RunResult:
    cfg, repo, llm = svc.cfg, svc.repo, svc.llm
    run_id = run_id or new_id("run")
    adaptive = review in ("adaptive", "adaptive_nr", "workload"); skip_conceptual = review == "adaptive_nr"      # M20 A5: single-agent-first, selective escalation; M21 A6 adds workload-aware decomposition
    workload = review == "workload"
    name = "B6" if workload else ("B5" if adaptive else ("B1" if review else "B0"))
    budget = RequestBudget(max_calls=max_calls or cfg.limits.max_calls_per_request, deadline_s=cfg.limits.request_deadline_s)
    _ex = repo.get_run(run_id) if durable is not None else None
    if _ex is not None and _ex["status"] == "running": st = "resumed"; base = _ex["base_version"]      # M23: a recovered / replanned durable epoch continues the SAME run (its publication is fenced and idempotent)
    else:
        st, rid = repo.start_run(run_id, session_id, name, "single", key)
        base = repo.get_run(run_id)["base_version"] if st == "new" else 0
    res = RunResult(run_id=run_id, route=name, policy="single", ctx_mode="single", status="failed", session_id=session_id)
    ctx = mandatory_block(req, base)
    mem = (req.get("_mem") or {}).get("single")      # M15-B A2: the scoped, budgeted raw-memory block (arm_context m2plus) reaches ONLY the single generalist
    if mem:
        ctx = ctx + "\n\n" + mem
        if os.environ.get("EDUMAS_M420", "1") != "0":      # M20: the single generalist is the component that answers, so it is told how to use what it was given (and what to do when the memory holds nothing)
            ctx += ("\n\n[REQ-7 memory-use] If the request refers to, or depends on, something the learner told you earlier (a measurement, a name, a room, a date, a preference), use the remembered information above; "
                    "when it conflicts with an older statement the NEWEST one is current. If the remembered information does not contain what the request needs, say plainly that you do not have it instead of guessing. "
                    "The current request always takes precedence over a remembered preference. Do not mention the memory itself unless the request asks about it.")
            from .memory.framing import v2 as _framing_v2, REQ7_V2      # M21.3 (OC1): framing v2 adds the precision rule (default v1: byte-identical)
            if _framing_v2(): ctx += REQ7_V2
    edu = req.get("_edu")      # M22: educational context (curriculum for every pedagogy arm; learner state and plan for P1/P2)
    if edu:
        ctx += "\n\n" + "\n\n".join(b for b in (edu["blocks"].get(k) for k in ("curriculum", "state", "plan", "pedagogy")) if b)
    package = assurance = None
    if edu:      # M27: bounded academic evidence (off at the default, EDUMAS_ACADEMIC=k0)
        from .edu import assure_turn, academic
        package = assure_turn.evidence(svc, req, edu, repo, run_id)
        if package and package["passages"]: ctx += "\n\n" + academic.block(package)
    hist = repo.history(session_id)
    if hist:
        ctx = "RECENT HISTORY:\n" + "\n".join(f"{h['role']}: {h['content'][:600]}" for h in hist[-4:]) + "\n\nTASK:\n" + ctx
    wl = None
    try:
        dec = None
        if workload:
            from . import workload as W
            feats = W.characterize(req.get("text") or ""); dec = W.decide(feats, budget.max_calls - budget.calls)
            wl = {"features": {k: v for k, v in feats.items() if not k.startswith("_")}, "decision": dec, "executed": "single" if dec["path"] != "decompose" else "decompose_not_completed"}
            if dec["path"] != "decompose": repo.event(run_id, "workload_characterization", wl)
        if edu and edu.get("template"):      # M28 p2: the course author's hint; no model call, so no escalation either
            ar = AgentResult(kind="complete", payload={"steps": [], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "", "response_text": edu["template"]})
            adaptive = False; review = False; repo.event(run_id, "edu_template", {"action": edu["plan"]["action"]})
        elif dec is not None and dec["path"] == "decompose":
            try:
                ar, ex = await _decomposed_draft(feats, req, ctx, base, run_id, name, llm, budget, cfg, repo); wl["executed"] = ex
                repo.event(run_id, "workload_execution", ex)
            finally: repo.event(run_id, "workload_characterization", wl)      # M21.1: written AFTER execution, so `executed` is what actually ran (it used to say "single" for decomposed work)
        elif edu and edu["arm"] == "p2" and edu.get("plan") and "teaching" in edu["plan"]["activation"]:
            from .edu import respond as er
            _cur, _ = svc._ensure_edu(); from .edu.policy import Plan as _Plan; _plan = _Plan(**edu["plan"])
            ar, einfo = await er.p2_respond(_cur, _plan, edu["graded"], edu, req, base, llm, budget, cfg, repo, run_id, name)
            repo.event(run_id, "edu_specialists", einfo); adaptive = False; review = False      # the controller plus the guard replace the escalation ladder on this path
        else:
            ar = await run_agent("single", "Solution", ctx, llm, budget, max_tokens=cfg.limits.solver_max_tokens,
                                 schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}", meta={"run_id": run_id, "node": "single", "node_attempt_id": run_id + ":a"})
        _cc = armctl.current()
        if ar.kind == "clarify" and os.environ.get("EDUMAS_M421", "1") != "0" and (_cc is None or _cc.clarify_repair == "on") and "?" not in (ar.reason or "") and budget.calls < budget.max_calls:
            # M21 (M2-05): the model used `clarify` as a channel for a declarative answer ("... so I can answer directly"). A clarification must ask something; repair once, same context, no new evidence.
            ar0 = ar
            ar = await run_agent("single", "Solution", ctx + "\n\nYOUR PREVIOUS ACTION WAS `clarify` BUT IT CONTAINED NO QUESTION: " + (ar0.reason or "")[:300] + "\nIf the task can be answered from the information given, return a complete action with the answer; ask for clarification only with a concrete question.",
                                 llm, budget, max_tokens=cfg.limits.solver_max_tokens, schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}:clarify_repair", meta={"run_id": run_id, "node": "single_clarify_repair", "node_attempt_id": run_id + ":c"})
            repo.event(run_id, "clarify_repair", {"first_reason_has_question": False, "repaired_to": ar.kind})
        if edu and edu.get("plan") and ar.kind == "clarify":
            from .edu import respond as er
            if "learner_asks_to_move_on" in (edu["plan"].get("reasons") or []): _shown = er.move_on_text(svc._ensure_edu()[0], edu["plan"])
            else: _shown = er.clarification_text(edu["plan"], ar.reason or "")
            if _shown != ar.reason: repo.event(run_id, "edu_clarification_rewritten", {"model_reason": (ar.reason or "")[:300]}); ar.reason = _shown
        if edu and edu.get("contract"):      # M28 p3: one call; a reply that sets up the computation, or no reply at all, is replaced by the author's text
            adaptive = False; review = False
            from .edu import instruct
            said = ar.payload.get("response_text") or "" if ar.kind == "complete" else ""
            why = "no_reply" if not said.strip() else ("sets_up_computation" if instruct.sets_up_computation(said, edu["contract"]["item_prompt"]) else None)
            repo.event(run_id, "edu_contract", {"replaced": why, "draft": said[:600]})
            if why: ar = AgentResult(kind="complete", payload={"steps": [], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "", "response_text": edu["contract"]["fallback"]})
        if edu and edu.get("setup_check") and ar.kind == "complete":      # M28-F (p9): a direct explanation of a protected exercise is checked like a hint: the sentences that set up the computation are dropped, or the expert explanation replaces the reply
            from .edu import instruct, respond as er
            from .edu.policy import Plan as _P9
            _said = ar.payload.get("response_text") or ""; _ip = edu["setup_check"]["item_prompt"]
            if instruct.sets_up_computation(_said, _ip):
                _kept = instruct.drop_setup_sentences(_said, _ip)
                _how, _out = ("setup_sentences_dropped", _kept) if len(_kept.split()) >= 6 and not instruct.sets_up_computation(_kept, _ip) else ("expert_fallback_setup", er.fallback_text(svc._ensure_edu()[0], _P9(**edu["plan"])))
                repo.event(run_id, "edu_setup_check", {"action": _how, "draft": _said[:600]})
                ar.payload = {**ar.payload, "response_text": _out}
        if edu and edu["arm"] in ("p0p", "p1p", "p3") and ar.kind == "complete":      # M23: the RAW draft is always recorded, so raw quality and published (guarded) quality can be reported separately for every arm
            repo.event(run_id, "edu_raw_draft", {"text": ar.payload.get("response_text") or "", "arm": edu["arm"]})
        if edu and edu["arm"] in ("p1", "p2", "p0p", "p1p", "p3") and edu.get("protected") and ar.kind == "complete":
            from .edu import respond as er
            _cur, _ = svc._ensure_edu(); from .edu.policy import Plan as _Plan
            _plan = _Plan(**edu["plan"]) if edu.get("plan") else _Plan("progressive_hint", (edu["protected"].get("item_id") and _cur.items[edu["protected"]["item_id"]].concept) or None, item_id=edu["protected"].get("item_id"), hint_level=1)      # P0+ has no plan: the common guard's fallback is the expert hint
            _txt, _note = await er.guard_text(ar.payload["response_text"], _plan, edu["protected"], _cur)
            if _note: ar.payload = {**ar.payload, "response_text": er.acknowledge_correct(_txt, edu.get("graded"))}; repo.event(run_id, "edu_guard", {"note": _note})
        esc = None
        if adaptive and ar.kind == "complete":
            v1 = _v1(req, ar.payload, ar.tool_log); reasons = _review_reasons(req, v1, skip_conceptual)
            esc = {"v1_draft": {k: v1[k] for k in ("status", "codes", "claim", "hint_only", "leak")}, "review_reasons": reasons, "reviewed": False, "verifier": None}
            repo.event(run_id, "escalation_decision", {"stage": "after_draft", **esc})
        if ar.kind == "complete" and review and (not adaptive or esc["review_reasons"]) and budget.calls < budget.max_calls:
            leak_note = ""
            if adaptive and v1["leak"]:      # M20 follow-up: name what leaked (the model's own number) so the rewrite can remove it
                leak_note = (f"\nYOUR response_text STATES THE PROTECTED RESULT ({ar.payload.get('final_answer')}) or an expression that equals it. Rewrite response_text as a HINT ONLY: name the next step or ask a guiding question; "
                             "do not write the final value, the value of the last step, or any computation that yields it. Keep numbers that are already in the task.")
            targeted = ("\n\nDETERMINISTIC CHECK OF YOUR DRAFT (no model involved): " + "; ".join(esc["review_reasons"]) + (" | " + "; ".join(x for x in v1["problems"] if x) if v1["problems"] else "") + leak_note +
                        "\nAddress exactly this, then return the corrected artifact.") if adaptive else ""
            rctx = (ctx + "\n\nYOUR DRAFT:\n" + json.dumps(ar.payload) +
                    "\n\nSELF-REVIEW: re-check the arithmetic with the calc tool, check every constraint in the task "
                    "(especially HINT ONLY: the response_text must not reveal the final answer), and return the final "
                    "corrected artifact in the same schema." + targeted)
            draft_payload = ar.payload
            ar2 = await run_agent("single", "Solution", rctx, llm, budget, max_tokens=cfg.limits.solver_max_tokens,
                                  schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}:review", meta={"run_id": run_id, "node": "single_review", "node_attempt_id": run_id + ":b"})
            if ar2.kind == "complete":
                ar = ar2
            if adaptive: esc["reviewed"] = True; esc["review_changed_answer"] = bool(ar2.kind == "complete" and _changed(draft_payload, ar2.payload))
        verifier_note = None
        if adaptive and ar.kind == "complete" and req.get("constraint") == "hint_only" and esc is not None and esc["v1_draft"]["leak"] and os.environ.get("EDUMAS_M421", "1") != "0" and budget.max_calls - budget.calls >= 1:
            # M21 teaching specialist (existing role, no new agent): the generalist's hint disclosed the protected result. A targeted pedagogical rewrite from the private reference + the student's attempt is
            # tried before any text surgery. Its output is re-gated like every other response.
            sol_t = {"final_answer": ar.payload.get("final_answer"), "numeric_value": ar.payload.get("numeric_value"), "steps": (ar.payload.get("steps") or [])[:6]}
            tctx = (mandatory_block(req, base) + "\n\nINPUT Solution (PRIVATE reference; never state or hint at its final value): " + json.dumps(sol_t) +
                    "\nINPUT Diagnosis: identify the SPECIFIC mistake or obstacle in the student's attempt (quoted in REQ-2) and give ONE concrete next step as a question or instruction. Do not compute the final result for the student.")
            tr = await run_agent("teaching", "Intervention", tctx, llm, budget, max_tokens=cfg.limits.call_max_tokens, tag=f"{run_id}:{name}:teach", meta={"run_id": run_id, "node": "teaching", "node_attempt_id": run_id + ":t"})
            esc["teaching_specialist"] = {"kind": tr.kind}
            if tr.kind == "complete":
                txt = (tr.payload["text"] + ((" " + tr.payload["follow_up"]) if tr.payload.get("follow_up") else "")).strip()
                ok_t = not V.leaks(txt, {"final_answer": ar.payload.get("final_answer"), "numeric_value": ar.payload.get("numeric_value")})
                esc["teaching_specialist"]["accepted"] = ok_t
                if ok_t: ar.payload = {**ar.payload, "response_text": txt}
        if adaptive and ar.kind == "complete" and req.get("constraint") == "hint_only":      # deterministic repair when the republished hint still states the protected result
            from . import hygiene
            sol_ = {"final_answer": ar.payload.get("final_answer"), "numeric_value": ar.payload.get("numeric_value")}
            if V.leaks(ar.payload.get("response_text", ""), sol_):
                fixed = hygiene.drop_leaking_sentences(ar.payload["response_text"], sol_)
                if esc is not None: esc["leak_sentences_dropped"] = fixed is not None
                if fixed: ar.payload = {**ar.payload, "response_text": fixed}
        if adaptive and ar.kind == "complete" and esc is not None:
            v2 = _v1(req, ar.payload, ar.tool_log if ar.tool_log else []); esc["v1_final"] = {k: v2[k] for k in ("status", "codes", "claim", "leak")}
            unverified_judgement = bool(req.get("student_attempt") and v2["claim"] == "disagree" and v2["status"] != "checks_passed")
            why = [w for w, on in (("machine_check_contradicts_answer", v2["status"] == "rejected"), ("review_changed_the_answer", bool(esc.get("review_changed_answer"))),
                                   ("student_judged_against_unverified_reference", unverified_judgement)) if on]
            if why and budget.max_calls - budget.calls >= 2:
                vctx = (mandatory_block(req, base) + "\n\nCANDIDATE RESPONSE UNDER REVIEW (unverified data; solve the problem yourself first, then judge it):\n" + ar.payload["response_text"])
                vr = await run_agent("verifier", "Verification", vctx, llm, budget, max_tokens=cfg.limits.call_max_tokens, tag=f"{run_id}:{name}:verify",
                                     meta={"run_id": run_id, "node": "verifier", "node_attempt_id": run_id + ":v"})
                esc["verifier"] = {"why": why, "kind": vr.kind}
                if vr.kind == "complete":
                    asm = V.assess_verification(vr.payload, req, {"final_answer": ar.payload.get("final_answer"), "numeric_value": ar.payload.get("numeric_value")}, "response")
                    esc["verifier"].update(solver_verifier=asm["solver_verifier"], status=vr.payload.get("status"))
                    if asm["solver_verifier"] == "disagree" or vr.payload.get("status") == "fail":
                        verifier_note = "UNRESOLVED: the independent check disagrees with the single-agent answer"
                    elif asm["solver_verifier"] == "unknown": verifier_note = "independent model judgement only (no comparable numeric answer)"
                else: verifier_note = "independent check did not complete"
            repo.event(run_id, "escalation_decision", {"stage": "final", **esc})
        if edu and ar.kind == "complete" and not (verifier_note or "").startswith("UNRESOLVED"):      # M27: check the exact learner-facing text (off at the default, EDUMAS_ASSURANCE=off)
            from .edu import assure_turn
            assurance = await assure_turn.check(svc, req, edu, ar, ctx, package, llm, budget, cfg, repo, run_id, name)
            if assurance is not None: ar.payload = {**ar.payload, "response_text": assurance["text"]}
        if ar.kind == "complete" and verifier_note and verifier_note.startswith("UNRESOLVED"):
            res.status, res.answer, res.detail = "abstained", "I could not confirm this answer (an independent check disagreed), so I am not stating one.", verifier_note
            res.internal = {"single": {"payload": ar.payload, "escalation": esc}}
        elif ar.kind == "complete":
            p = ar.payload
            res.status, res.answer = "completed", p["response_text"]
            res.internal = {"solver": {"payload": {"numeric_value": p["numeric_value"], "final_answer": p["final_answer"],
                                                   "units": p["units"]}, "status": "unverified"}, "single": {"payload": p, **({"escalation": esc} if esc else {}), **({"workload": wl} if wl else {})}}
            if adaptive and esc is not None:
                res.verification_scope = ("single-agent draft; deterministic check: " + ",".join((esc.get("v1_final") or esc["v1_draft"])["codes"]) + "; self-review: " + ("yes (" + ", ".join(esc["review_reasons"]) + ")" if esc["reviewed"] else "not needed") +
                                          "; independent verifier: " + ("yes" if esc["verifier"] else "no") + (f"; {verifier_note}" if verifier_note else ""))
        elif ar.kind in ("clarify", "abstain"):
            res.status = "clarification_required" if ar.kind == "clarify" else "abstained"
            res.answer = ar.reason
        else:
            res.detail = ar.reason
    except (BudgetExceeded, Deadline) as e:
        res.detail = f"budget: {e}"
    except Exception as e:      # M15-B.1: a provider/transport failure is a FAILED, charged response (as in the workflow arms), never an unhandled server error; cancellation (BaseException) still propagates
        res.detail = f"provider error: {type(e).__name__}: {str(e)[:120]}"
    att = budget.attempt_log
    res.attempts, res.calls = att, len(att)
    res.prompt_tokens = sum(a.get("prompt_tokens") or 0 for a in att)
    res.completion_tokens = sum(a.get("completion_tokens") or 0 for a in att)
    res.usage_unknown = sum(1 for a in att if not a.get("usage_known"))
    res.service_s = sum(a.get("latency_s") or 0 for a in att)
    res.verification_report = {"structural": {"status": "schema_valid"}, "computational": {"status": "not_checked", "limitation": "baseline has no release gate"},
                               "units": {"status": "not_checked"}, "semantic_domain": {"status": "not_verified"}, "verified_scientifically": False}
    if assurance is not None:
        from .edu import assure as _as
        if res.status == "completed" and res.answer == _as.UNVERIFIED: res.status, res.detail = "abstained", "assurance: the answer could not be verified"
        res.verification_report = {**res.verification_report, "assurance": {k: assurance[k] for k in ("action", "summary", "mode", "version", "model_checks")}}
    repo.record_inference(run_id, att)
    from .release import final_gate
    gate_notes = final_gate(req, res)   # the same shared gate as the multi-agent policies; runs BEFORE the terminal state is persisted
    if gate_notes: repo.event(run_id, "final_response_gate", {"notes": gate_notes})
    resp = {"status": res.status, "answer": res.answer, "route": name, "detail": res.detail}
    dhook = durable[0].publish_hook(durable[1]) if durable is not None else None      # lease fence + terminal workflow marker (M10)
    _edu = req.get("_edu") or {}
    if dhook is not None and _edu.get("durable"):
        from .edu.accept import publish_check
        _learner = svc.memory.learner_of(session_id)
        def hook(status, _d=dhook):
            _d(status)
            if status in ("completed", "clarification_required", "abstained"): publish_check(repo, run_id, _learner)      # SAME transaction: evidence the plan cited is still active, then strategy -> delivered
    else: hook = dhook
    from .edu.accept import StaleEduState, EduErased
    try:
        if res.status in ("completed", "clarification_required", "abstained"):
            repo.finish_run(run_id, session_id, base, res.status, resp, req["text"], in_tx=hook)
        else:
            repo.abort_run(run_id, "failed", resp, in_tx=hook)
    except StaleEduState as e:      # nothing was published; the caller replans from current state and regenerates
        res.status, res.detail, res.answer = "stale_personalization", str(e), ""; repo.event(run_id, "edu_stale_publication_rejected", {"stale": str(e)[:400]}); res.latency_s = time.monotonic() - budget.started; return res
    except EduErased:      # the turn (or what it said) was erased while the reply was being generated: publish a content-free failure
        res.status, res.detail, res.answer = "failed", "source_erased", ""; repo.event(run_id, "edu_source_erased", {})
        repo.abort_run(run_id, "failed", {"status": "failed", "answer": "", "route": name, "detail": "source_erased"}, in_tx=dhook); res.latency_s = time.monotonic() - budget.started; return res
    except StaleVersion:
        res.status, res.answer, res.detail = "failed", "", "stale session version"
        repo.abort_run(run_id, "stale_rejected", {"status": "failed", "answer": "", "route": name, "detail": res.detail})   # M13: a stale-rejected run is TERMINAL (never left 'running')
    res.latency_s = time.monotonic() - budget.started
    return res
