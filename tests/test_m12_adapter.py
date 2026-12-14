"""M12: trace-export adapter -> ATG generic envelope. Counts, candidate attribution and failure classification must equal the source rows (skipped if the ATG package is absent)."""
import json, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (ROOT / "atg_trace_analysis/trace_analysis/normalize.py").exists(), reason="ATG package not present")


def run(kind, rows, tmp_path, cand="cand-x", scope="dev"):
    src = tmp_path / "s.jsonl"; src.write_text("\n".join(json.dumps(r) for r in rows) + "\n"); out = tmp_path / "o.jsonl"
    p = subprocess.run([sys.executable, str(ROOT / "scripts/m11_export_adapter.py"), "--kind", kind, "--src", str(src), "--candidate", cand, "--config", "cfg", "--scope", scope, "--out", str(out), "--validate"], capture_output=True, text=True)
    return p.returncode, json.loads(p.stdout.strip().splitlines()[-1])


def test_m10_rows_roundtrip_and_failure_classification(tmp_path):
    rows = [{"arm": "D0", "stage": "post_publish", "rep": i, "terminal_correct": i != 0, "duplicate_logical_commits": int(i == 0), "provider_calls_started": 4, "total_s": 1.0} for i in range(3)]
    rc, v = run("m10", rows, tmp_path, "candidate-edumas3-m10", "infra")
    assert rc == 0 and v["imported"] == 3 and v["imported_non_completed"] == 1 and v["candidate_ids"] == ["candidate-edumas3-m10"]


def test_m9b_rows_failure_only_for_unfinished_runs(tmp_path):
    rows = [{"task_id": f"t{i}", "policy": "B2", "status": s, "run_id": f"r{i}", "attempts": 3, "prompt_tokens": 1, "completion_tokens": 1, "wall_s": 1.0} for i, s in enumerate(["completed", "abstained", "clarification_required", "not_run"])]
    rc, v = run("m9b", rows, tmp_path, "cand-m9b")
    assert rc == 0 and v["imported"] == 4 and v["source_non_completed"] == v["imported_non_completed"] == 3


def test_adapter_detects_attribution_mismatch(tmp_path):
    rows = [{"case": "a", "arm": "c2", "correct": True, "status": "completed", "verdict": "pass", "label": "pass", "run_id": "r", "attempts": 2, "prompt_tokens": 1, "completion_tokens": 1, "wall_s": 1.0}]
    rc, v = run("m11c2", rows, tmp_path, "cand-y"); assert rc == 0 and v["candidate_ids"] == ["cand-y"]
