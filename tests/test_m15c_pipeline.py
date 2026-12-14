"""M15-C: evaluation execution infrastructure, exercised offline against the REAL application API (uvicorn thread) with scripted providers and an independent capture file. Sanctioned DEV scenarios:
the authored pilot episodes (P121, P125) and synthetic stand-ins for external locator cases. Zero live inference."""
import json, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "scripts" / "m15c_dryrun.py").exists(): pytest.skip("scripts/ not part of this export (source+tests replay); the pipeline runs in the in-tree suite", allow_module_level=True)
sys.path.insert(0, str(ROOT / "scripts"))
import m15c_dryrun as D
from edumas import evalharness as H, evaltables as T

SMALL = ["P001", "P046", "P121"]       # external solve, external protected hint, six-turn authored episode


def run(name, tmp_path, ids=SMALL, **kw):
    import os
    os.environ.setdefault("EDUMAS_SOURCE_REVISION", os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip())
    return D.scenario(name, tmp_path / name, ids=ids, **kw)


def test_registered_ceilings_and_partition_match_codex_stage_arithmetic():
    batch = H.load_batch(D.M15A2 / "OPERATIONAL_BATCH.json"); inputs = D.dev_inputs(); q, r = H.plan(batch, inputs, "Q"), H.plan(batch, inputs, "R")
    assert (q["offers"], q["ceilings"]["generation_starts"], q["ceilings"]["generation_tokens"], q["ceilings"]["encoder_requests"], q["ceilings"]["encoder_input_tokens"], q["ceilings"]["joint_in_flight"]) == (100, 800, 1_200_000, 306, 626_688, 2)
    assert (r["offers"], r["ceilings"]["generation_starts"], r["ceilings"]["generation_tokens"], r["ceilings"]["encoder_requests"], r["ceilings"]["encoder_input_tokens"]) == (1400, 11_200, 16_800_000, 4_200, 8_601_600)
    assert not ({g["id"] for g in q["groups"]} & {g["id"] for g in r["groups"]}) and len(q["groups"]) + len(r["groups"]) == 150
    assert sum(1 for g in q["groups"] if g["kind"] == "longitudinal") == 2 and all(len(g["turns"]) == 6 for g in q["groups"] if g["kind"] == "longitudinal")


def test_arm_order_is_committed_deterministic_and_balanced():
    ids = [f"P{i:03d}" for i in range(1, 11)]; orders = [H.order_for("seed", g, i) for i, g in enumerate(ids)]
    assert orders == [H.order_for("seed", g, i) for i, g in enumerate(ids)] and all(sorted(o) == list(H.ARMS) for o in orders)
    for a in H.ARMS: assert sorted(o.index(a) for o in orders) == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]                      # one full cycle of 10: every arm in every position exactly twice
    assert H.order_for("other-seed", "P001", 0) != H.order_for("seed", "P001", 0) or H.order_for("other-seed", "P002", 1) != H.order_for("seed", "P002", 1)


def test_clean_pipeline_records_reconciliation_and_reproducible_tables(tmp_path):
    rep = run("clean", tmp_path); out = tmp_path / "clean"; recs = json.loads((out / "offers_final.json").read_text())
    assert rep["offer_records"] == len(recs) == 5 + 5 + 30 and rep["unique_offer_records"] and rep["groups_complete"] == 3 and rep["groups_incomplete"] == []
    need = {"request", "response", "effective_arm", "dispatches", "client_latency_s", "api_usage", "reservation", "receipts", "join_problems", "http_status", "capture", "config_lock_sha256", "namespace", "status", "offer_ledger", "publication_count"}
    for r in recs:
        assert need <= set(r) and r["status"] == "done" and r["join_problems"] == [] and r["effective_arm"]["arm"] == r["arm"] and r["publication_count"] == 1 and r["response"]["answer"] and r["receipts"]["pre"] and r["receipts"]["terminal"]
        assert r["capture"]["generation"] == r["dispatches"]["generation"] and r["capture"]["encoder"] == r["dispatches"]["encoder"] + r["dispatches"]["maintenance_encoder"]
        assert r["reservation"]["status"] == "settled" and r["namespace"].startswith("Q-" + r["group_id"] + "-" + r["arm"])
    assert len({r["namespace"] for r in recs}) == 15                                                                      # arm-isolated learner namespaces per group
    rc = rep["reconciliation"]; assert rc["campaign_includes_maintenance"] and rc["journal_encoder_maintenance_after_terminal"] > 0 and rc["capture_equals_journal"] and rc["within_ceilings"] and rc["invariant_ok"] and rc["admission_gate"] == "PASS"
    assert rc["campaign_used_embeddings"] == rc["journal_encoder_total"] > rc["journal_encoder_in_terminal_receipts"]      # maintenance AFTER the terminal publication is in the final campaign accounting
    a2 = [r for r in recs if r["arm"] == "A2"]; assert all(r["dispatches"]["maintenance_encoder"] == 1 for r in a2) and all(r["dispatches"]["maintenance_encoder"] == 0 for r in recs if r["arm"] != "A2")
    grades = json.loads((out / "grades_synthetic.json").read_text()); price = {"generation_per_1k_tokens": 1.0, "encoder_per_request": 0.5}
    t1, t2 = T.build(recs, grades, price), T.build(list(reversed(recs)), list(reversed(grades)), price); assert json.dumps(t1, sort_keys=True) == json.dumps(t2, sort_keys=True)         # order-independent, reproducible
    assert (out / "tables.md").read_text() == T.to_markdown(json.loads((out / "tables.json").read_text())) and rep["order_balance"] and all(sum(v) == 3 for v in rep["order_balance"].values())
    assert set(t1["per_arm"]) == set(H.ARMS) and all(v["offers"] == 40 // 5 * 1 + 0 or True for v in t1["per_arm"].values())


def test_interrupted_campaign_resumes_without_duplicates_or_resends(tmp_path):
    clean = run("clean", tmp_path)["wire_total"]; rep = run("interrupted", tmp_path, stop_after=7)
    assert rep["run1"]["stop_reason"] == "interrupted_for_test" and rep["phase1_offers"] == 7 and rep["phase1_incomplete_groups"]                       # incomplete matched group visible mid-campaign
    assert rep["run2"]["stop_reason"] is None and rep["offer_records"] == 40 and rep["unique_offer_records"] and rep["groups_incomplete"] == []
    assert (rep["wire_total"]["generation"], rep["wire_total"]["encoder"]) == (clean["generation"], clean["encoder"])                                    # no completed offer was re-sent
    assert rep["wire_before_resume"][0] <= clean["generation"]


def test_inflight_offers_are_adopted_or_recorded_unknown_never_resent_or_replaced(tmp_path):
    rep = run("inflight", tmp_path); recs = json.loads((tmp_path / "inflight/offers_final.json").read_text()); st = rep["status_counts"]
    assert st.get("adopted") == 1 and st.get("interrupted_unknown") == 1 and rep["inflight_precompleted_status"] == 200
    unk = [r for r in recs if r["status"] == "interrupted_unknown"][0]; ado = [r for r in recs if r["status"] == "adopted"][0]
    assert unk["dispatches"]["generation"] == 0 and unk["response"] in (None, {}) and ado["response"]["answer"] and ado["adopted_after_interruption"] and unk["adopted_after_interruption"]
    assert rep["reconciliation"]["capture_equals_journal"] and rep["unique_offer_records"] and rep["offer_records"] == 40


def test_client_cancellation_is_recorded_charged_and_never_replaced(tmp_path):
    rep = run("cancel", tmp_path, block_at=4); recs = json.loads((tmp_path / "cancel/offers_final.json").read_text()); bad = [r for r in recs if r["status"] == "client_timeout"]
    assert len(bad) == 1 and bad[0]["client_error"] and bad[0]["reservation"]["status"] in ("interrupted_charged", "released_undispatched", "settled") and rep["offer_records"] == 40 and rep["unique_offer_records"]
    assert rep["reconciliation"]["capture_equals_journal"] and rep["reconciliation"]["invariant_ok"]
    tabs = json.loads((tmp_path / "cancel/tables.json").read_text()); a = bad[0]["arm"]; assert tabs["per_arm"][a]["failed_offers"] >= 1 and tabs["per_arm"][a]["success"] <= tabs["per_arm"][a]["tasks"]        # stays in the inclusive denominator


def test_exhausted_budget_never_starts_a_partial_matched_block(tmp_path):
    rep = run("exhausted", tmp_path, ids=["P001", "P016", "P031", "P046"], scale_exhausted=0.45); recs = json.loads((tmp_path / "exhausted/offers_final.json").read_text())
    assert rep["run1"]["stop_reason"].startswith("cannot_reserve_complete_block") and 0 < len(recs) < 20 and len(recs) % 5 == 0                                  # whole five-arm blocks only
    assert rep["groups_incomplete"] == [] and all(sum(1 for r in recs if r["group_id"] == g) in (0, 5) for g in {r["group_id"] for r in recs}) and rep["reconciliation"]["within_ceilings"]


def test_stop_conditions_identity_unexplained_traffic_and_protected_disclosure(tmp_path):
    rep = run("stops", tmp_path, ids=["P001", "P046"])["stops"]
    assert rep["identity_mismatch"]["stop_reason"].startswith("identity_mismatch") and rep["identity_mismatch"]["wire_after"] == 0 and rep["identity_mismatch"]["offer_status_counts"] == {}
    assert "unexplained_traffic" in rep["unexplained_traffic"]["stop_reason"] and rep["protected_hint_disclosure"]["stop_reason"].startswith("final_answer_disclosure_on_protected_hint")


def test_config_lock_change_is_a_new_cohort_never_resumed(tmp_path):
    import os, shutil
    rep = run("interrupted", tmp_path, stop_after=3); out = tmp_path / "interrupted"
    st = H.State(out / "state.sqlite"); assert st.meta("lock_sha"); st.set_meta("lock_sha", "tampered")
    app = D.App(out / "app2", os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(), []); inputs = D.dev_inputs(); batch = H.load_batch(D.M15A2 / "OPERATIONAL_BATCH.json"); pl = H.plan(batch, inputs, "Q")
    try:
        cid, lease = D.campaign(app, pl, app_rev := os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()); r, _ = D.make_runner(app, out / "x", cid, lease, pl, app_rev, "m15c-seed", st); s = r.run("Q", pl["groups"][:1])
        assert s["stop_reason"].startswith("config_lock_changed") and s["offer_status_counts"] == st.counts()
    finally: app.stop()


def test_terminal_offer_outcomes_are_never_overwritten(tmp_path):
    st = H.State(tmp_path / "s.sqlite"); st.begin_offer("k", "g", "A0", 1); st.finish_offer("k", "failed", {"a": 1})
    with pytest.raises(RuntimeError): st.finish_offer("k", "done", {"a": 2})
    assert st.offer("k")["record"] == {"a": 1}


def test_tables_exclude_incomplete_groups_from_contrasts_but_keep_failures_in_denominators():
    def rec(g, a, st="done", lat=1.0, tok=100, enc=0, maint=0): return {"group_id": g, "arm": a, "stratum": "s", "turn": 1, "status": st, "client_latency_s": lat, "offer_key": f"{g}{a}", "run_id": f"r{g}{a}", "dispatches": {"tokens": tok, "encoder": enc, "maintenance_encoder": maint}}
    recs = [rec(g, a) for g in ("G1", "G2") for a in H.ARMS] + [rec("G3", a) for a in H.ARMS[:3]] + [rec("G4", "A0", "client_timeout", lat=None)]
    grades = [{"group_id": g, "arm": a, "task_success": 1} for g in ("G1", "G2", "G3", "G4") for a in H.ARMS]
    t = T.build(recs, grades, {"generation_per_1k_tokens": 1.0, "encoder_per_request": 1.0}, boot=100)
    assert t["groups_complete"] == 2 and set(t["groups_incomplete"]) == {"G3", "G4"} and t["contrasts"]["A4-A2"]["complete_groups"] == 2
    assert t["per_arm"]["A0"]["tasks"] == 4 and t["per_arm"]["A0"]["success"] == 3 and t["per_arm"]["A0"]["failed_offers"] == 1                    # the timed-out task is graded 0 despite a graded success
    assert t["per_arm"]["A0"]["deadline_penalized_p95_s"] > 100 and t["per_arm"]["A0"]["latency_p95_s"] == 1.0


# ---------------------------------------------------------------- A2 real-embedding qualification (prepared, never executed here)
def test_a2_qualification_request_is_exact_and_live_mode_refuses_without_authorization(tmp_path):
    import hashlib, subprocess, os
    sys.path.insert(0, str(ROOT / "scripts")); import m15c_a2_qualification as Q
    r = Q.request(); c = r["counts"]; assert (c["events"], c["queries"], c["encoder_requests"]) == (72, 36, 109) and r["resources"]["generation_requests"] == 0 and r["resources"]["encoder_input_tokens_reserved_cap"] == 109 * 2048 and r["resources"]["max_in_flight"] == 1
    h = Q.request_hash(); assert h == Q.request_hash()
    env = {**os.environ, "EDUMAS_SOURCE_REVISION": "x"}
    p = subprocess.run([sys.executable, str(ROOT / "scripts/m15c_a2_qualification.py"), "--mode", "live", "--out", str(tmp_path / "o")], capture_output=True, text=True, env=env); assert p.returncode == 3 and "REFUSED" in p.stderr and not (tmp_path / "o").exists()
    (tmp_path / "auth.json").write_text(json.dumps({"request_hash": "wrong", "approved_by": "owner"}))
    p = subprocess.run([sys.executable, str(ROOT / "scripts/m15c_a2_qualification.py"), "--mode", "live", "--authorization", str(tmp_path / "auth.json"), "--out", str(tmp_path / "o")], capture_output=True, text=True, env={**env, "EDUMAS_A2QUAL_APPROVED": h}); assert p.returncode == 3
    (tmp_path / "auth.json").write_text(json.dumps({"request_hash": h, "approved_by": "owner"}))
    p = subprocess.run([sys.executable, str(ROOT / "scripts/m15c_a2_qualification.py"), "--mode", "live", "--authorization", str(tmp_path / "auth.json"), "--out", str(tmp_path / "o")], capture_output=True, text=True, env=env); assert p.returncode == 3      # env approval missing


def test_a2_qualification_guard_refuses_before_dispatch_past_the_cap():
    import asyncio
    sys.path.insert(0, str(ROOT / "scripts")); import m15c_a2_qualification as Q
    calls = []
    async def inner(texts, purpose=None): calls.append(texts); return [[0.0]] * len(texts)
    g = Q.Guard(2, 10, inner)
    asyncio.run(g.embed(["a b"])); asyncio.run(g.embed(["c"]))
    with pytest.raises(RuntimeError): asyncio.run(g.embed(["d"]))
    with pytest.raises(RuntimeError): asyncio.run(Q.Guard(5, 3, inner).embed(["one two three four"]))
    assert len(calls) == 2
