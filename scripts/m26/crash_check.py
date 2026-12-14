"""M26 crash recovery with the REAL model: a worker process is SIGKILLed at a given stage and a second process resumes the same workflow.
PASS per stage (fixed before the run): the worker really died; the workflow ends 'succeeded'; exactly one reply is published; the session advances exactly once;
no step that had committed before the crash is computed again.  usage: crash_check.py OUT.json"""
import json, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import m10_failure_injection as F
F.W = str(ROOT / "scripts/m26/crash_worker.py")
STAGES = ["none", "post_diagnostic_commit", "mid_solver_call", "post_teaching_commit", "pre_publish", "post_publish"]
rows = []
for stage in STAGES:
    d = Path(tempfile.mkdtemp(prefix="m26crash_"))
    r, pre, post = F.one("D1", stage, d, lease=6.0)
    good = {"succeeded"}
    row = {"stage": stage, "worker_killed": r["killed_rc"] == -9, "workflow": r["wf_status"], "replies": r["assistant_messages"], "session_version": r["session_version"],
           "steps_committed_before_crash": r["artifacts_committed_before_death"], "steps_recomputed": r["recomputed_nodes"], "model_calls": r["provider_calls_started"],
           "recovery_s": r["recovery_latency_s"] if stage != "none" else None, "reply_chars": len(r["final_answer"]), "stderr_tail": r.get("recovery_stderr", "")[-200:]}
    row["passed"] = (row["worker_killed"] == (stage != "none")) and row["workflow"] in good and row["replies"] == 1 and row["session_version"] == 1 and row["steps_recomputed"] == 0
    rows.append(row); print(json.dumps(row), flush=True); shutil.rmtree(d)
    if stage == "none" and not row["passed"]: break      # do not spend requests on crash stages if the uncrashed run fails
Path(sys.argv[1]).write_text(json.dumps({"rows": rows, "passed": len(rows) == len(STAGES) and all(r["passed"] for r in rows)}, indent=1) + "\n")
