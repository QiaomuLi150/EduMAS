"""Minimal adapter: EduMAS M9-B / M10 / M11 result rows -> ATG's EXISTING generic evidence envelope (record_id/status/source_format; see atg_trace_analysis/trace_analysis/normalize.py).
Not an analytics framework: field mapping only, plus a validation that imported counts, candidate attribution and failure classes equal the source rows.
  m11_export_adapter.py --kind m9b|m10|m11c2 --src rows.jsonl --candidate ID --config CFG --scope dev|infra --out out.jsonl [--validate]"""
import argparse, json, sys, subprocess
from pathlib import Path


def conv(kind, r, cand, cfg, scope, i):
    if kind == "m9b":
        st = r.get("status") or "unknown"; ok = st == "completed"
        return {"record_id": f"m9b:{r['task_id']}:{r['policy']}", "run_id": r.get("run_id") or f"m9b_{i}", "source_format": "edumas_m9b_row", "status": st, "detail": r.get("detail") or "", "policy": r["policy"], "route": r.get("route") or "unknown",
                "calls": r.get("attempts"), "prompt_tokens": r.get("prompt_tokens"), "completion_tokens": r.get("completion_tokens"), "wall_s": r.get("wall_s"), "recovery_count": r.get("recoveries") or 0,
                "unknown_usage_attempts": r.get("unknown_usage") or 0, "evidence_gaps": [] if r.get("run_id") else ["missing_run_id"], "events": [{"kind": "run_started", "data": {}}] + ([] if ok else [{"kind": "no_publication", "data": {"status": st}}])}
    if kind == "m10":
        bad = not r.get("terminal_correct")
        det = "" if not bad else ("duplicate_logical_commit" if r.get("duplicate_logical_commits") else "terminal_state_incorrect")
        return {"record_id": f"m10:{r['arm']}:{r['stage']}:{r.get('rep')}", "run_id": f"m10_{r['arm']}_{r['stage']}_{r.get('rep')}", "source_format": "edumas_m10_row", "status": "failed" if bad else "completed", "detail": det, "policy": r["arm"], "route": "TUTOR",
                "calls": r.get("provider_calls_started"), "wall_s": r.get("total_s"), "record_class": "infra_control" if not bad else "task_execution", "is_valid_control": not bad, "control": not bad, "events": [{"kind": "worker_killed", "data": {"stage": r["stage"]}}]}
    if kind == "m11c2":
        bad = not r.get("correct")
        return {"record_id": f"m11c2:{r['arm']}:{r['case']}", "run_id": r.get("run_id") or f"c2_{i}", "source_format": "edumas_m11_row", "status": r["status"] if not bad else "failed", "detail": "" if not bad else f"verdict_{r['verdict']}_expected_{r['label']}", "policy": "E2", "route": r.get("route") or "CHECK",
                "calls": r.get("attempts"), "prompt_tokens": r.get("prompt_tokens"), "completion_tokens": r.get("completion_tokens"), "wall_s": r.get("wall_s"), "events": [{"kind": "run_started", "data": {}}]}
    raise SystemExit(kind)


def main(a):
    rows = [json.loads(l) for l in open(a.src) if l.strip()]; out = [{**conv(a.kind, r, a.candidate, a.config, a.scope, i), "candidate_id": a.candidate, "config_id": a.config, "authorization_scope": a.scope, "cohort": a.cohort or a.kind} for i, r in enumerate(rows)]
    Path(a.out).write_text("\n".join(json.dumps(o) for o in out) + "\n")
    if a.validate:
        root = Path(__file__).resolve().parents[1] / "atg_trace_analysis"; sys.path.insert(0, str(root))
        from trace_analysis.normalize import load_source
        res = load_source(Path(a.out), cohort=a.cohort or a.kind, candidate_id=a.candidate, config_id=a.config, authorization_scope=a.scope)
        traces = getattr(res, "traces", None) or getattr(res, "records", None) or []
        src_bad = sum(1 for o in out if o["status"] != "completed")
        v = {"source_rows": len(rows), "imported": len(traces), "malformed": len(res.malformed_records), "candidate_ids": sorted({t.candidate_id for t in traces}), "source_non_completed": src_bad, "imported_non_completed": sum(1 for t in traces if t.status != "completed")}
        v["ok"] = v["source_rows"] == v["imported"] and v["malformed"] == 0 and v["candidate_ids"] == [a.candidate] and v["source_non_completed"] == v["imported_non_completed"]
        print(json.dumps(v)); sys.exit(0 if v["ok"] else 1)


ap = argparse.ArgumentParser()
for k in ("kind", "src", "candidate", "config", "out"): ap.add_argument("--" + k, required=True)
ap.add_argument("--scope", default="dev"); ap.add_argument("--cohort", default=""); ap.add_argument("--validate", action="store_true"); main(ap.parse_args())
