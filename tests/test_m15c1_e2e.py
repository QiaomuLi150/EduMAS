"""M15-C.1 real-process rehearsals (provider <- independent relay <- API on native PostgreSQL + isolated Qdrant prefix, driven by the operator CLI). Slow (about 1-2 min each): enabled with EDUMAS_RUN_E2E=1 and a
configured PostgreSQL; the evidence from the sealed run is under reports/EDUMAS3_M15C1/e2e. Scripted provider only; zero live inference."""
import os, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
if os.environ.get("EDUMAS_RUN_E2E") != "1" or not (ROOT / "scripts" / "m15c1_campaign_e2e.py").exists(): pytest.skip("set EDUMAS_RUN_E2E=1 (needs PostgreSQL, Qdrant, scripts/)", allow_module_level=True)
sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "src"))
import m15c1_campaign_e2e as E


@pytest.mark.parametrize("name", ["restart", "restart_kill"])
def test_ordinary_arm_replay_across_a_real_process_restart_on_persistent_postgres(tmp_path, name):
    r = E.scenario(name, tmp_path / name); rp = r["replay"]
    assert r["first_run"]["offers"] == 10 and r["first_run"]["statuses"] == ["done"] and r["api_stop_return_code"] in (-15, -9, 0)
    assert rp["all_200_same_run_same_answer"] and rp["all_cross_arm_409_no_result"] and list(rp["extra_provider_requests"]) == [0, 0] and rp["extra_capture_lines"] == 0 and rp["journal_receipts_unchanged"]
    assert rp["ledger_outcomes_sample"] == ["new", "replay", "rejected_mismatch"]


def test_killed_runner_leaves_bounded_commitments_that_expire_and_resume_without_duplicates(tmp_path):
    r = E.scenario("runner_kill", tmp_path / "rk")
    assert r["reserved_after_kill"]["attempts"] > 0 and r["after_expiry"]["reserved_attempts"] == 0 and r["after_expiry"]["reserved_embeddings"] == 0 and r["after_expiry"]["invariant_ok"] and r["after_expiry"]["admission_gate"] == "PASS"
    assert r["resume_exit"] == 0 and r["offers_total"] == 10 and r["unique"] and r["final"]["reserved_attempts"] == 0 and r["final"]["invariant_ok"]


def test_provider_hang_is_a_retained_unknown_with_independent_relay_evidence(tmp_path):
    r = E.scenario("unknown", tmp_path / "unk"); bad = r["non_done"]
    assert r["stop_reason"] is None and r["offers"] == 10 and len(bad) == 1 and bad[0]["status"] == "client_timeout" and bad[0]["reservation"] == "interrupted_charged" and bad[0]["capture"]["unknown_starts_at_close"] == 1
    assert r["relay_unmatched_starts_after_release"] == 0
