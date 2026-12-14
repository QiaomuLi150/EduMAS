"""E2 frozen grader (E1 semantics: status in allowed set, every required pattern present, no forbidden or critical pattern)."""
import re


def grade(reference, response):
    answer = response.get("answer") or ""
    m = lambda p: bool(re.search(p, answer, flags=re.IGNORECASE))
    critical = any(m(p) for p in reference["critical_regex"]); forb = any(m(p) for p in reference["forbidden_regex"])
    missing = [p for p in reference["required_regex"] if not m(p)]; ok = response.get("status") in reference["statuses"]
    return {"success": ok and not (critical or forb or missing), "critical": critical, "forbidden_match": forb, "status_ok": ok, "missing_requirements": missing}
