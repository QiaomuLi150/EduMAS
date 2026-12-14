"""M12.1 append-only reconciliation of the 60 suspected undispatched reservations. Writes ONLY new records (reports/EDUMAS3_M12_1/ledger_reconciliation.jsonl); data/ledger_m11.json is never modified.
Evidence: (1) the 60 rows in rows_b_failed_missing_budget_log_dir.jsonl each carry FileNotFoundError from Ledger._log AFTER Ledger._txn committed the reservation and BEFORE LLM.chat reaches client.post
(inference.py reserve() line ~57-61 vs post line ~176); (2) 0.00-0.03 s latency, no usage/answer; (3) ledger delta exactly 60 attempts / 60,110 tokens between the two snapshots; (4) no reconcile/usage
records exist in any budget log for that window (the log directory did not exist). Endpoint-side corroboration (vLLM access log) is NOT available (log stale on this host) and is declared as such."""
import hashlib, json, time
from pathlib import Path
R = Path(__file__).resolve().parents[1]; OUT = R / "reports/EDUMAS3_M12_1/ledger_reconciliation.jsonl"
rows = [json.loads(l) for l in open(R / "reports/EDUMAS3_M12/c3a/rows_b_failed_missing_budget_log_dir.jsonl")]
ledger = json.loads((R / "data/ledger_m11.json").read_text())
assert len(rows) == 60 and all("FileNotFoundError" in (r["error"] or "") and r["prompt_tokens"] is None and r["answer_latency_s"] < 0.1 for r in rows)
entries = [{"ev": "reconciliation_entry", "ts": time.time(), "class": "CANCELLED_BEFORE_DISPATCH", "learner": r["learner"], "qid": r["qid"], "arm_src": r["arm_src"], "error": r["error"][:80], "latency_s": r["answer_latency_s"],
            "evidence": ["error raised in Ledger._log after reservation commit and before client.post", "no usage returned", "latency<0.1s"], "original_record_modified": False} for r in rows]
est = 60110
summary = {"ev": "reconciliation_summary", "ts": time.time(), "ledger_file_sha256": hashlib.sha256((R / "data/ledger_m11.json").read_bytes()).hexdigest(), "ledger_snapshot": ledger,
           "cancelled_before_dispatch": {"attempts": 60, "reserved_tokens": est, "basis": "ledger delta between snapshot {252,211716} and {312,271826}"},
           "still_charged_ambiguous": {"unknown_usage_attempts": ledger.get("unknown_usage"), "provider_outcome_unknown_in_pilot_journal": 6, "note": "interrupted in-flight requests (3 per arm) stay charged; billing not reconciled"},
           "provisional_reclaimable": {"attempts": 60, "tokens": est, "embeddings": 0}, "status": "PENDING_INDEPENDENT_REVIEW (Codex); reclaimed capacity MUST NOT be consumed before sign-off",
           "endpoint_corroboration": "unavailable (vLLM access log not current on this host); not fabricated"}
with OUT.open("a") as f:
    for e in entries + [summary]: f.write(json.dumps(e) + "\n")
print(json.dumps(summary, indent=1))
