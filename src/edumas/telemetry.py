"""M9-preparation telemetry: one structured row per request (no router is trained here). Contains no learner text, only features/ids/costs."""
from __future__ import annotations
import json, re, time

DDL = ("CREATE TABLE IF NOT EXISTS request_telemetry(run_id TEXT PRIMARY KEY, learner_id TEXT, family TEXT, features_json TEXT, topology TEXT, skills_json TEXT, memory_json TEXT, "
       "verification TEXT, quality_json TEXT, cost_json TEXT, latency_s DOUBLE PRECISION, created_at DOUBLE PRECISION)")


def features(req: dict) -> dict:
    t = req.get("text", "") or ""
    return {"text_chars": len(t), "n_numbers": len(re.findall(r"\d+(?:\.\d+)?", t)), "has_attempt": bool(req.get("student_attempt")), "constraint": req.get("constraint") or "none",
            "intent": req.get("intent"), "looks_like_equation": bool(re.search(r"=", t)), "request_tokens_approx": len(t) // 4, "verification_requested": bool(re.search(r"(?i)\b(check|verify|is (?:it|this|my)\b.*\b(right|correct))", t)), "mentions_units": bool(re.search(r"\b(km|m/s|kg|lb|mph|psi|mol|J|N|Pa|L|ft|in)\b", t))}


def record(repo, res, req: dict, learner_id: str | None, skills_available: list[str], mem_stats: dict | None, mem_used: list | None, policy: str | None = None):
    skills = repo.q("SELECT skill_id, mode, status, llm_attempts FROM skill_invocations WHERE run_id=?", (res.run_id,)) if _has(repo, "skill_invocations") else []
    with repo.tx():
        repo.x(DDL)
        repo.x("INSERT INTO request_telemetry VALUES(?,?,?,?,?,?,?,?,?,?,?,?)" if repo.backend == "postgres" else "INSERT OR REPLACE INTO request_telemetry VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (res.run_id, learner_id, res.route, json.dumps({**features(req), "policy": policy, "n_nodes": len(res.node_executions), "recoveries": len(res.recoveries)}),
                ">".join(e["node"] for e in res.node_executions), json.dumps({"available": skills_available, "invoked": [list(s) for s in skills]}),
                json.dumps({"stats": mem_stats or {}, "items_used": len(mem_used or [])}), json.dumps(res.verdicts)[:400],
                json.dumps({"status": res.status, "unresolved": res.unresolved}), json.dumps({"attempts": res.calls, "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens, "unknown_usage": res.usage_unknown}),
                res.latency_s, time.time()))


def _has(repo, table: str) -> bool:
    try:
        repo.q(f"SELECT 1 FROM {table} LIMIT 1"); return True
    except Exception:
        try: repo.conn.rollback()
        except Exception: pass
        return False
