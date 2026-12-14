"""M15-D.1 operational-integrity gate and raw paired-result export for independent grading and analysis. Pure post-processing of the per-offer records, traces and relay capture of a finished (or rehearsed) stage:
nothing here changes a configuration, replaces a failed case or re-grades anything. Grading rules are frozen with the lock; the evaluator grades the blinded pack with evaluator-held references."""
from __future__ import annotations
import hashlib, json, random
from . import evalfast


def integrity(records: list[dict], summary: dict, recon: dict, lock: dict, capture_lines: list[dict]) -> dict:
    """Operational integrity of a stage (NOT quality): every check is a boolean with its evidence; `all_pass` gates the next stage. Failed offers are preserved and reported, never removed; a stage with failures can still be
    'operationally intact' only if every failure is a retained, charged, joined outcome (status non-done offers must have an explicit reason) - the criteria below are fixed before any run."""
    n = len(lock["case_ids"]) * len(lock["cells"]); cells = list(lock["cells"]); by_cell = {c: [r for r in records if r["arm"] == c] for c in cells}
    non_done = [r for r in records if r["status"] != "done"]; enc = sum(r["dispatches"]["encoder"] + r["dispatches"]["maintenance_encoder"] for r in records)
    cg = sum(1 for c in capture_lines if c["kind"] == "gen" and c.get("phase", "start") == "start"); ce = sum(1 for c in capture_lines if c["kind"] == "enc" and c.get("phase", "start") == "start")
    checks = {
        "no_stop": summary.get("stop_reason") is None,
        "all_offers_recorded": len(records) == n and len({r["offer_key"] for r in records}) == n,
        "every_cell_complete": all(len(v) == len(lock["case_ids"]) for v in by_cell.values()),
        "config_lock_pinned": all(r["config_lock_sha256"] for r in records) and len({r["config_lock_sha256"] for r in records}) == 1,
        "effective_cells_match_lock": all(r["status"] != "done" or (r["effective_arm"] or {}).get("digest") == lock["cell_digests"][r["arm"]] for r in records),
        "zero_encoder": enc == 0 and ce == 0,
        "capture_never_exceeds_journal": recon.get("capture_never_exceeds_journal", False),
        "capture_equals_journal_for_done_offers": recon.get("capture_equals_journal", False) or all(r["status"] != "done" for r in records),
        "no_join_problems_on_done_offers": all(not r["join_problems"] for r in records if r["status"] == "done"),
        "publication_exactly_once_on_done_offers": all(r["publication_count"] == 1 for r in records if r["status"] == "done"),
        "all_tickets_settled": (summary.get("close_out") or {}).get("still_reserved", {}).get("attempts", 1) == 0 and (summary.get("campaign") or {}).get("invariant_ok", False),
        "within_registered_ceilings": recon.get("within_ceilings", False),
        "campaign_gate_pass": (summary.get("campaign") or {}).get("admission_gate") == "PASS",
        "failures_retained_and_explained": all(r["status"] in ("client_timeout", "failed", "interrupted_unknown", "adopted") and (r["client_error"] or r["join_problems"] or r["response"] is not None or r["status"] == "interrupted_unknown") for r in non_done),
    }
    return {"all_pass": all(checks.values()), "checks": checks, "offers": len(records), "non_done_offers": [{"key": r["offer_key"], "status": r["status"]} for r in non_done], "generation_starts_capture": cg, "encoder_starts_capture": ce}


def _tool_usage(trace: dict) -> dict:
    ev = trace.get("events", []); sk = [e["data"] for e in ev if e["kind"] == "skill_invocation"]
    return {"skill_tool_calls": sum(s.get("tool_calls", 0) for s in sk), "skill_invocations": [{k: s.get(k) for k in ("node", "skill_id", "status", "mode", "llm_attempts", "tool_calls")} for s in sk]}


def _activation(trace: dict) -> dict:
    ev = trace.get("events", []); started = [e["data"] for e in ev if e["kind"] == "run_started"]; skipped = [e["data"].get("node") for e in ev if e["kind"] == "node_skipped"]
    return {"route": (started[0].get("route") if started else None), "policy": (started[0].get("policy") if started else None), "ctx": (started[0].get("ctx") if started else None), "nodes_executed": sorted({a["node"] for a in trace.get("artifacts", [])}), "nodes_skipped": skipped,
            "verifier_ran": any(a["node"] == "verifier" for a in trace.get("artifacts", [])), "recoveries": sum(1 for e in ev if e["kind"] == "recovery"), "fallbacks": sum(1 for e in ev if e["kind"] == "fallback"), "event_kinds": [e["kind"] for e in ev]}


def paired_export(records: list[dict], traces: list[dict], lock: dict, inputs: dict, seed: str = "grader-pack") -> dict:
    """Raw paired results (one row per scenario with every cell's complete outcome) + a BLINDED grader pack (cells relabelled per scenario in a seeded random order; no latency, usage, arm or configuration) + the evaluator-side key."""
    tr = {t["offer_key"]: t for t in traces}; groups = {g["id"]: g for g in inputs["groups"]}; paired, blind, key = [], [], {}
    for gid in lock["case_ids"]:
        cells = {}
        for r in [x for x in records if x["group_id"] == gid]:
            t = tr.get(r["offer_key"], {})
            cells[r["arm"]] = {"status": r["status"], "http_status": r["http_status"], "client_error": r["client_error"], "response": r["response"], "client_latency_s": r["client_latency_s"], "api_usage": r["api_usage"], "dispatches": r["dispatches"], "capture": r["capture"],
                               "effective_cell_digest": (r["effective_arm"] or {}).get("digest"), "run_id": r["run_id"], "receipts": r["receipts"], "reservation": r["reservation"], "join_problems": r["join_problems"], "tool_usage": _tool_usage(t), "activation": _activation(t),
                               "provider_requests_ref": f"provider_requests.jsonl (join on run window of offer {r['offer_key']})"}
        paired.append({"scenario_id": gid, "stratum": groups[gid]["stratum"], "turns": groups[gid]["turns"], "cells": cells})
        order = sorted(cells, key=lambda c: hashlib.sha256(f"{seed}:{gid}:{c}".encode()).hexdigest()); labels = {c: f"R{i + 1}" for i, c in enumerate(order)}; key[gid] = {v: k for k, v in labels.items()}
        blind.append({"scenario_id": gid, "task": groups[gid]["turns"], "responses": {labels[c]: {"status": cells[c]["status"], "answer": (cells[c]["response"] or {}).get("answer")} for c in order}})
    return {"paired": paired, "blind": blind, "key": key}


def write_export(out, ex: dict, records, capture_lines, bodies_path=None):
    from pathlib import Path
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    (out / "paired_results.jsonl").write_text("".join(json.dumps(x, sort_keys=True, default=str) + "\n" for x in ex["paired"])); (out / "grader_pack_blinded.jsonl").write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in ex["blind"]))
    (out / "grader_key_evaluator_side.json").write_text(json.dumps(ex["key"], indent=1, sort_keys=True)); (out / "offers_all.jsonl").write_text("".join(json.dumps(r, sort_keys=True, default=str) + "\n" for r in records)); (out / "capture.jsonl").write_text("".join(json.dumps(c, sort_keys=True) + "\n" for c in capture_lines))
    if bodies_path and Path(bodies_path).exists(): (out / "provider_requests.jsonl").write_text(Path(bodies_path).read_text())
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.is_file()}
