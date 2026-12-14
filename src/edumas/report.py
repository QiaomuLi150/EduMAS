"""Typed verification report: separates structural, computational, unit and semantic-domain checks and states their limits."""
from __future__ import annotations
import re


def _expected_unit(text: str):
    m = re.search(r"final numeric answer in (.+?)\.?\s*$", text.strip())
    if not m:
        return None
    u = m.group(1).replace("$", "").replace("\\mathrm", "").replace("\\", "").replace("~", " ").replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", u).strip() or None


def unit_check(req_text: str, solution: dict | None) -> dict:
    exp = _expected_unit(req_text)
    if not exp:
        return {"status": "not_checked", "reason": "task states no expected unit"}
    got = (solution or {}).get("units")
    if not got:
        return {"status": "not_checked", "reason": "solver reported no units", "expected": exp}
    try:
        import pint
        u = pint.UnitRegistry()
        a, b = u.Unit(exp.replace("^", "**").replace(" / ", "/")), u.Unit(str(got).replace("^", "**").replace(" / ", "/"))
        return {"status": "dimension_consistent" if a.dimensionality == b.dimensionality else "dimension_mismatch", "expected": exp, "reported": got,
                "limitation": "dimension only; scale factor/prefix not validated"}
    except Exception as e:  # unparsable unit strings are unknown, not a pass
        return {"status": "not_checked", "reason": f"unit parse failed: {type(e).__name__}", "expected": exp, "reported": got}


def build_report(S, res) -> dict:
    sol = S.results.get("solver")
    ver = S.results.get("verifier")
    comp = {"status": "not_applicable"}
    if sol is not None:
        st = sol.validation_status
        comp = {"status": {"checks_passed": "arithmetic_consistent", "unverified": "not_checked", "rejected": "mismatch"}.get(st, st),
                "checks": sol.checks, "receipts": [t.get("receipt_id") for t in S.tool_logs.get("solver", [])],
                "artifact_id": sol.artifact_id, "artifact_hash": sol.content_hash,
                "limitation": "recomputes the solver's own expression or matches dispatcher tool output; does NOT validate that the physical/mathematical model of the problem is correct"}
    if S.unresolved:
        sem = {"status": "unresolved_disagreement", "detail": S.unresolved[:2]}
    elif ver is not None and ver.payload.get("status") == "pass":
        sem = {"status": "independent_agreement", "verifier_artifact_id": ver.artifact_id,
               "verifier_receipts": [t.get("receipt_id") for t in S.tool_logs.get("verifier", [])]}
    elif "verifier" in getattr(S, "cap_skipped", ()):
        sem = {"status": "not_verified", "reason": "verifier denied by the token cap before upstream dispatch (NOT run)"}
    elif "verifier" in S.skipped:
        sem = {"status": "not_verified", "reason": "verifier skipped by evidence gate"}
    else:
        sem = {"status": "not_verified", "reason": "no independent domain check ran"}
    sem["limitation"] = "same-model verifier: errors are correlated; agreement is not proof of correct modeling"
    leak = "pass" if S.req.get("constraint") == "hint_only" and res.status == "completed" else "not_applicable"
    release = {"completed": "released_qualified" if S.unresolved else "released", "abstained": "abstained"}.get(res.status, res.status)
    return {"structural": {"status": "pass" if S.results else "n/a", "scope": "typed schema, DAG dependencies, content-hash integrity, generation fencing"},
            "computational": comp, "units": unit_check(S.req["text"], sol.payload if sol else None), "semantic_domain": sem,
            "constraints": {"hint_leak_check": leak}, "verdicts": S.verdicts, "release_decision": release,
            "verified_scientifically": False}
