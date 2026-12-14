"""M15-C.1 operational readiness: exact encoder-input commitments, joint generation/encoder enforcement under concurrency, explicit stop-time settlement and bounded expiry, resume after release. Scripted providers only."""
import asyncio, json, os, sys, threading, time
from pathlib import Path
import httpx, pytest
ROOT = Path(__file__).resolve().parents[1]
from test_m15b1_integrity import stack, HINT, offers   # noqa: F401  (fixture reuse)
from edumas.inference import BudgetExceeded, TURN_ACCOUNT, TurnAccount


def ticketed_embed(st, texts, emb=10):
    rid = st.reserve(attempts=1, tokens=100, emb=emb); tk = st.gov.open_turn(rid, st.lid, ttl_s=3600)
    acct = TurnAccount(max_calls=tk.max_calls, max_tokens=tk.max_tokens, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: st.gov.mark_dispatched(rid, att), on_result=lambda att, u: st.gov.record_result(att, u)); acct.resv_id, acct.campaign_id = rid, tk.campaign_id; acct.on_check = lambda: st.gov.assert_active(rid)
    async def go():
        TURN_ACCOUNT.set(acct); out = []
        for t in texts:
            try: await st.svc.llm.embed([t]); out.append("ok")
            except BudgetExceeded as e: out.append("refused")
        return out
    try: return asyncio.run(go()), rid
    finally: st.gov.settle(rid, acct.attempts(), acct.tokens_committed(), acct.dispatched, "completed", acct.embeddings_used)


def test_encoder_input_cap_is_enforced_before_dispatch_with_an_exact_commitment(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); monkeypatch.setenv("EDUMAS_ENCODER_TOKENIZER", "/nonexistent/tokenizer.json"); w0 = stack.wire.n_enc      # M15-MEM: tokenizer unavailable => labelled byte-bound fallback (exact mode: test_m15mem_encoder)
    res, rid = ticketed_embed(stack, ["a" * 2046, "a" * 2047, "é" * 1024, "short text"])        # bound = utf8 bytes + 2: 2048 (accepted at the boundary), 2049 (refused), 2050 (refused: 2 bytes per char), 12
    assert res == ["ok", "refused", "refused", "ok"] and stack.wire.n_enc - w0 == 2                                                       # refused requests never reached the wire
    rows = stack.repo.q("SELECT kind, est_tokens FROM res_dispatches WHERE resv_id=? ORDER BY created_at, dispatch_id", (rid,)); assert [(k, e) for k, e in rows] == [("encoder", 2048), ("encoder", 12)]      # the journal commits the exact bound of each dispatched request
    assert stack.gov.journal(rid)["encoder"] == 2 and stack.gov.status(stack.cid)["invariant_ok"]
    assert sum(e for _, e in rows) <= 2 * 2048                                                                                             # aggregate commitment <= requests x cap by construction


def test_without_the_cap_encoder_rows_keep_the_sealed_zero_estimate(stack, monkeypatch):
    monkeypatch.delenv("EDUMAS_ENCODER_INPUT_CAP", raising=False); res, rid = ticketed_embed(stack, ["a" * 5000])
    assert res == ["ok"] and [e for _, e in stack.repo.q("SELECT kind, est_tokens FROM res_dispatches WHERE resv_id=?", (rid,))] == [0]      # default behaviour unchanged


def test_oversized_a2_query_is_refused_pre_dispatch_and_the_turn_still_completes(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); sid = stack.session(); w0 = stack.wire.n_enc; long_body = {**HINT, "text": HINT["text"] + " " + "x" * 3000}
    r = stack.offer(sid, "A2", "cap-long", body=long_body, emb=4); assert r.status_code == 200 and r.json()["status"] in ("completed", "abstained", "failed")
    j = offers.export_join(stack.repo, stack.gov, "cap-long"); enc = [x for x in j["dispatch_journal"] + j["maintenance_dispatches"] if x[0] == "encoder"]
    assert all(x[1] <= 2048 for x in enc) and stack.wire.n_enc - w0 == len(enc) and offers.verify_join(j) == []                          # nothing over the cap was sent; accounting equals the wire


def test_mixed_generation_and_encoder_traffic_never_exceeds_two_in_flight_and_stays_reconciled(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); sids = [stack.session() for _ in range(5)]; arms = ["A2", "A3", "A4", "A2", "A3"]; res = {}
    def go(i): res[i] = stack.offer(sids[i], arms[i], f"mix-{i}", emb=4)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(5)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert all(r.status_code == 200 for r in res.values()), {i: (r.status_code, r.text[:120]) for i, r in res.items()}
    assert stack.wire.peak <= 2                                                       # joint generation+encoder limiter under saturation
    joins = [offers.export_join(stack.repo, stack.gov, f"mix-{i}") for i in range(5)]; assert all(offers.verify_join(j) == [] for j in joins)
    gen = sum(sum(1 for x in j["dispatch_journal"] if x[0] != "encoder") for j in joins); enc = sum(len(j["dispatch_journal"]) + len(j["maintenance_dispatches"]) - sum(1 for x in j["dispatch_journal"] if x[0] != "encoder") for j in joins)
    assert gen == stack.wire.n_gen and enc == stack.wire.n_enc and stack.gov.status(stack.cid)["invariant_ok"]


# ------------------------------------------------------------------ stop-time settlement, bounded expiry, resume
def _app_runner(tmp_path, ids, **kw):
    if not (ROOT / "scripts" / "m15c_dryrun.py").exists(): pytest.skip("scripts/ not part of this export (source+tests replay)")
    sys.path.insert(0, str(ROOT / "scripts")); import m15c_dryrun as D
    from edumas import evalharness as H
    rev = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(); os.environ.setdefault("EDUMAS_SOURCE_REVISION", rev)
    inputs = D.dev_inputs(); batch = H.load_batch(D.M15A2 / "OPERATIONAL_BATCH.json"); pl = H.plan(batch, inputs, "Q"); pl["groups"] = [g for g in pl["groups"] if g["id"] in ids]; pl["ceilings"] = H.stage_ceilings({a: sum(len(g["turns"]) for g in pl["groups"]) for a in H.ARMS}, 6)
    app = D.App(tmp_path / "app", rev, [f"Q-{g['id']}-{a}" for g in pl["groups"] for a in H.ARMS]); cid, lease = D.campaign(app, pl, rev); st = H.State(tmp_path / "state.sqlite")
    r, lock = D.make_runner(app, tmp_path, cid, lease, pl, rev, "seed", st, **kw); return D, H, app, pl, cid, lease, st, r


def test_stop_releases_unused_reservations_explicitly_and_resume_rereserves_atomically(tmp_path):
    D, H, app, pl, cid, lease, st, r = _app_runner(tmp_path, ["P001", "P046"], stop_after_offers=3)
    try:
        s1 = r.run("Q", pl["groups"]); co = s1["close_out"]; assert s1["stop_reason"] == "interrupted_for_test"
        assert co["released_unused"] == 2 and co["kept_open"] == 0 and co["still_reserved"]["attempts"] == 0 and co["still_reserved"]["embeddings"] == 0 and co["invariant_ok"]      # explicit settlement: nothing left reserved
        assert co["consumed"]["attempts"] > 0                                                                                              # consumed and committed are reported separately
        r2, _ = D.make_runner(app, tmp_path, cid, lease, pl, app.revision if hasattr(app, "revision") else os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(), "seed", H.State(tmp_path / "state.sqlite"))
        s2 = r2.run("Q", pl["groups"]); assert s2["stop_reason"] is None and sum(s2["offer_status_counts"].values()) == 10 and set(s2["offer_status_counts"]) == {"done"}
        assert st.meta("rereserve:P001", 0) + st.meta("rereserve:P046", 0) >= 1 and s2["campaign"]["reserved_attempts"] == 0 and s2["close_out"]["released_unused"] == 0        # remaining offers were re-reserved atomically, then consumed
        keys = [x["offer_key"] for x in st.all_records()]; assert len(keys) == len(set(keys)) == 10
    finally: app.stop()


def test_unreleased_reservations_are_bounded_by_ttl_and_reaped(tmp_path):
    D, H, app, pl, cid, lease, st, r = _app_runner(tmp_path, ["P001", "P046"], stop_after_offers=3, ticket_ttl_s=2.0, release_on_stop=False)
    try:
        s1 = r.run("Q", pl["groups"]); co = s1["close_out"]
        assert co["kept_open"] == 2 and co["latest_expiry"] and co["still_reserved"]["attempts"] > 0 and co["ttl_s"] == 2.0                    # reported, with its expiry bound
        time.sleep(2.5); reaped = app.gov.reap(); st2 = app.gov.status(cid)
        assert reaped["released"] >= 2 and st2["reserved_attempts"] == 0 and st2["reserved_embeddings"] == 0 and st2["invariant_ok"] and st2["admission_gate"] == "PASS"
        r2, _ = D.make_runner(app, tmp_path, cid, lease, pl, os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(), "seed", H.State(tmp_path / "state.sqlite")); s2 = r2.run("Q", pl["groups"])
        assert s2["stop_reason"] is None and sum(s2["offer_status_counts"].values()) == 10                                                # expired reservations are replaced for the remaining offers, nothing duplicated
    finally: app.stop()


def test_reconcile_checks_the_aggregate_encoder_commitment_against_the_registered_ceiling():
    from edumas import evalharness as H
    recs = [{"dispatches": {"generation": 1, "encoder": 1, "maintenance_encoder": 1, "encoder_input_commit_tokens": 4096, "encoder_input_commit_max_single": 2048}}]
    st = {"used_attempts": 1, "used_embeddings": 2, "used_tokens": 1, "reserved_attempts": 0, "invariant_ok": True, "admission_gate": "PASS"}; cap = [{"kind": "gen", "phase": "start"}, {"kind": "enc", "phase": "start"}, {"kind": "enc", "phase": "start"}]
    ok = H.reconcile(recs, st, cap, {"generation_starts": 8, "encoder_requests": 306, "generation_tokens": 10, "encoder_input_tokens": 626_688}); assert ok["within_ceilings"] and ok["encoder_input_commit_total"] == 4096
    assert not H.reconcile(recs, st, cap, {"generation_starts": 8, "encoder_requests": 306, "generation_tokens": 10, "encoder_input_tokens": 4000})["within_ceilings"]


def test_concurrent_first_requests_in_one_process_all_claim_the_campaign(tmp_path):
    """Regression (found by the saturated mixed-traffic rehearsal): racing first claims inside one process must all succeed; a second PROCESS must still be refused."""
    import subprocess
    from edumas.admission import Governor
    Governor._claims.pop("race-camp", None); res = []
    ts = [threading.Thread(target=lambda: res.append(Governor.claim_process(None, "race-camp", str(tmp_path)) if False else Governor.__dict__["claim_process"](Governor.__new__(Governor), "race-camp", str(tmp_path)))) for _ in range(12)]
    [t.start() for t in ts]; [t.join() for t in ts]; assert res == [True] * 12
    code = "import sys; sys.path.insert(0,'%s/src'); from edumas.admission import Governor; print(Governor.__new__(Governor).claim_process('race-camp','%s'))" % (ROOT, tmp_path)
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "False"                # another process on the host is still refused
