"""Evidence export: full run provenance reconstructable from persisted records (no model output needed)."""
from __future__ import annotations
import json


def export_run(repo, run_id: str) -> dict:
    run = repo.get_run(run_id)
    arts = {}
    for r in repo.q("SELECT artifact_id,node,role,artifact_type,status,generation,content_hash,meta_json,created_at FROM artifacts WHERE run_id=? ORDER BY created_at", (run_id,)):
        meta = json.loads(r[7])
        arts[r[0]] = {"artifact_id": r[0], "node": r[1], "role": r[2], "type": r[3], "status": r[4], "generation": r[5], "content_hash": r[6],
                      "input_artifact_ids": meta.get("input_artifact_ids", []), "input_hashes": meta.get("input_hashes", []),
                      "context_hash": meta.get("context_hash"), "attempt_id": meta.get("attempt_id"), "checks": meta.get("checks", []), "created_at": r[8]}
    edges = []
    for a in arts.values():
        for pid, ph in zip(a["input_artifact_ids"], a["input_hashes"]):
            edges.append({"parent_id": pid, "parent_hash": ph, "child_id": a["artifact_id"], "child_node": a["node"],
                          "parent_node": arts.get(pid, {}).get("node"), "parent_generation": arts.get(pid, {}).get("generation"),
                          "hash_matches_parent_content": arts.get(pid, {}).get("content_hash") == ph})
    ev = repo.events(run_id)
    infer = [dict(zip(["attempt_id", "node", "node_attempt_id", "role", "generation", "step", "purpose", "status", "reserved", "prompt_tokens",
                       "completion_tokens", "total_tokens", "usage_known", "latency_s", "t_start", "t_end", "error"], r))
             for r in repo.q("SELECT attempt_id,node,node_attempt_id,role,generation,step,purpose,status,reserved,prompt_tokens,completion_tokens,total_tokens,usage_known,latency_s,t_start,t_end,error FROM inference_attempts WHERE run_id=? ORDER BY t_start", (run_id,))]
    node_attempts = [dict(zip(["attempt_id", "node", "role", "generation", "status", "calls", "started", "finished", "error"], r))
                     for r in repo.q("SELECT attempt_id,node,role,generation,status,calls,started,finished,error FROM attempts WHERE run_id=? ORDER BY started", (run_id,))]
    pub = [e for e in ev if e["kind"] in ("publication_committed", "no_publication", "stale_commit_rejected", "publication_blocked")]
    active = {a["artifact_id"] for a in arts.values() if a["status"] not in ("superseded", "rejected")}
    refs = pub[-1]["data"].get("artifact_refs", []) if pub else []
    return {"run": run, "artifacts": list(arts.values()), "edges": edges, "events": ev, "inference_attempts": infer, "node_attempts": node_attempts,
            "publication": pub[-1] if pub else None,
            "invariants": {"published_refs_all_active": all(r["artifact_id"] in active for r in refs) if refs else None,
                           "edges_resolve": all(e["parent_id"] in arts for e in edges),
                           "edge_hashes_match": all(e["hash_matches_parent_content"] for e in edges),
                           "attempt_count_reconciles": len(infer) == sum(n["calls"] for n in node_attempts) if node_attempts else None,
                           "attempt_ids_unique": len({i["attempt_id"] for i in infer}) == len(infer)}}


def readback(sqlite_path: str, session_id: str, run_id: str) -> dict:
    """Durable readback through a NEW connection (not the writer's)."""
    from .storage import Repo
    r = Repo("sqlite", sqlite_path)
    return {"session_version": r.session_version(session_id), "messages": len(r.history(session_id, 100)),
            "run_status": (r.get_run(run_id) or {}).get("status")}
