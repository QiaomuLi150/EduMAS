"""M27: the two hooks the single-agent educational turn calls. Both are inert at the defaults (EDUMAS_ACADEMIC=k0, EDUMAS_ASSURANCE=off), so M26 behaviour is unchanged.
  evidence()  before the draft: the bounded academic evidence package
  check()     after the draft and every M26 guard, before publication: verify the exact learner-facing text; repair once or fall back"""
from __future__ import annotations
import json

from . import academic, assure


def _where(svc, req: dict, edu: dict):
    """(curriculum view, concept id, registered item) the turn is about."""
    e = req.get("edu") or {}; cur = svc._edu_for(e.get("course"))[0]
    plan = edu.get("plan") or {}; prot = edu.get("protected") or {}
    concept = plan.get("concept") if edu.get("plan") else (e.get("concept") if e.get("concept") in cur.scope else None)      # a tutor without a controller plan still knows the topic on screen
    item_id = prot.get("item_id") or ((plan.get("item_id") or e.get("item_id")) if concept else None)
    return cur, concept, cur.items.get(item_id) if item_id else None


def evidence(svc, req: dict, edu: dict, repo, run_id: str) -> dict | None:
    m = academic.mode()
    if m == "k0": return None
    try:
        cur, concept, item = _where(svc, req, edu); cfg = svc.cfg
        embedder = (lambda texts: academic.embed(texts, cfg.embed_base_url, cfg.embed_model, meter=getattr(svc, "encoder_meter", None))) if cfg.embed_base_url else None
        gap = "prerequisite" in str((edu.get("plan") or {}).get("action", ""))
        pkg = academic.retrieve(academic.library(), m, req.get("text") or "", (req.get("edu") or {}).get("course"), cur, concept, item, embedder, gap)
        repo.event(run_id, "academic_evidence", {"mode": m, "ids": [p["id"] for p in pkg["passages"]], "expanded": pkg["expanded"], "dense": pkg["dense"], "library": pkg["library"],
                                                  "sources": [{"book": p["book"], "section": p["section"], "text": p["text"]} for p in pkg["passages"]]})
        return pkg
    except Exception as e:      # reference material is optional context: its failure never fails the turn, and is recorded
        repo.event(run_id, "academic_error", {"error": f"{type(e).__name__}: {str(e)[:150]}"})
        return None


def build_case(svc, req: dict, edu: dict, package: dict | None, tool_values: list) -> assure.Case:
    cur, concept, item = _where(svc, req, edu); prot = edu.get("protected")
    intents = (edu.get("pre") or {}).get("intents") or {}
    msg = req.get("text") or ""
    hold = assure.wants_hold(msg, prot) or intents.get("answer_policy") == "hint_only"
    return assure.Case(message=msg, item=item, protected=prot, hold_answer=bool(hold), graded=edu.get("graded"), passages=(package or {}).get("passages", []),
                       tool_values=tool_values, curriculum_version=f"{cur.version}|{(package or {}).get('library', '')}")


async def check(svc, req: dict, edu: dict, ar, ctx: str, package, llm, budget, cfg, repo, run_id: str, name: str) -> dict | None:
    """Returns the assurance report (report['text'] is what may be published), or None when assurance is off."""
    run_mode = assure.mode()
    if run_mode == "off": return None
    from .. import validators as V
    from ..agents import run_agent
    from ..baselines import SINGLE_SCHEMA, SingleOut
    from ..inference import BudgetExceeded, Deadline
    from . import respond as er
    from .policy import Plan
    case = build_case(svc, req, edu, package, V.tool_values(ar.tool_log))
    draft = ar.payload.get("response_text") or ""

    async def model_check(messages):
        if budget.calls >= budget.max_calls: return None
        try:
            r = await llm.chat(messages, budget, max_tokens=500, temperature=0.0, tag=f"{run_id}:{name}:assure_check", json_mode=True, meta={"run_id": run_id, "node": "assure_check", "node_attempt_id": f"{run_id}:ac{budget.calls}"})
            return r["text"]
        except (BudgetExceeded, Deadline):
            return None

    async def regenerate(instruction):
        if budget.calls >= budget.max_calls: return None
        r = await run_agent("single", "Solution", ctx + "\n\nYOUR DRAFT REPLY:\n" + json.dumps(draft) + "\n\n" + instruction, llm, budget, max_tokens=cfg.limits.solver_max_tokens,
                            schema=SINGLE_SCHEMA, payload_model=SingleOut, tag=f"{run_id}:{name}:assure_repair", meta={"run_id": run_id, "node": "assure_repair", "node_attempt_id": run_id + ":ar"})
        if r.kind != "complete": return None
        text = r.payload["response_text"]
        if edu.get("protected"):      # the repaired text passes the same M26 answer guard as the first draft
            cur = svc._edu_for((req.get("edu") or {}).get("course"))[0]; prot = edu["protected"]; item = cur.items.get(prot.get("item_id"))
            plan = Plan(**edu["plan"]) if edu.get("plan") else Plan("progressive_hint", item.concept if item else None, item_id=prot.get("item_id"), hint_level=1)
            text, _ = await er.guard_text(text, plan, prot, cur)
        return text

    try:
        report = await assure.run(draft, case, run_mode, model_check, regenerate)
    except (BudgetExceeded, Deadline):      # never publish an unchecked draft because the budget ran out during repair
        first = assure.deterministic(draft, case); bad = assure.failed(first)
        text = assure.fallback(bad, case) if bad else draft
        report = {"text": text, "action": "fallback" if bad else "accepted", "receipts": [vars(r) for r in first], "summary": assure.summary(first, "fallback"), "model_checks": 0, "signals": [], "first_pass": [vars(r) for r in first], "seconds": 0.0, "mode": run_mode, "version": assure.VERSION}
    repo.event(run_id, "edu_assurance", {**{k: v for k, v in report.items() if k != "text"}, "draft": draft})
    return report
