"""M15-D.1 execution readiness: gate artifacts (Codex admission, custodian freeze, owner authorization, FAST integrity before FACTORIAL), read-only preflight, and a full offline rehearsal of FAST24 then FACTORIAL through
REAL processes (scripted provider <- independent relay with bodies <- API on native PostgreSQL) ending in the raw paired export. The rehearsal signs its OWN test artifacts; no live endpoint is contacted. Gated by EDUMAS_RUN_E2E=1 where slow."""
import json, os, subprocess, sys, time
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "scripts" / "m15d1_live.py").exists(): pytest.skip("scripts/ not part of this export", allow_module_level=True)
sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "src"))
import m15de_ops as O, m15d1_live as L
from edumas import armctl, evalexport as X, evalfast as F

REV = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    monkeypatch.setenv("EDUMAS_CANDIDATE_ID", REV); (tmp_path / "seed").write_text("rehearsal-seed"); out = {}
    for st in ("FAST24", "FACTORIAL"):
        class A: stage = st; seed_file = str(tmp_path / "seed"); out = str(tmp_path / f"fz_{st}"); order_seed = "m15d1-registered-order"
        O.cmd_freeze(A); out[st] = (json.loads((tmp_path / f"fz_{st}/lock.json").read_text()), tmp_path / f"fz_{st}/inputs.json")
    return out


def sign(gates, stage, lock, monkeypatch, adm=True, cust=True, auth=True, staff=True, pre=True):
    L.templates(stage, lock, gates); g = Path(gates)
    if adm: a = json.loads((g / "admission.json").read_text()); a.update(verdict="PASS", signed_by="independent-reviewer", signed_at="2026-12-01", evidence_sha256=["x"]); (g / "admission.json").write_text(json.dumps(a))
    if cust: c = json.loads((g / "custodian_freeze.json").read_text()); c.update(family_exclusion_attested=True, custodian="custodian", signed_at="2026-12-01"); (g / "custodian_freeze.json").write_text(json.dumps(c))
    if staff:
        r = json.loads((g / "reviewer_staffing.json").read_text()); r = {k: (True if k.startswith("available_for_") else v) for k, v in r.items()}; r.update(primary_blinded_reviewer="r1", second_blinded_reviewer_or_adjudicator="r2", matched_group_stop_review_owner="r3", signed_by="owner", signed_at="2026-12-01"); (g / "reviewer_staffing.json").write_text(json.dumps(r))
    if pre: (g / "preflight_pinned.json").write_text(json.dumps({"all_pass": True, "identity_pin": {"lock_sha256": F.sha(lock), "operator_manifest_sha256": O.operator_manifest(), "configured_model": "scripted", "endpoint": "scripted"}}))
    if auth:
        a = json.loads((g / f"authorization_{stage}.json").read_text()); fh = lambda n: F.sha((g / n).read_text()) if (g / n).exists() else ""
        a.update(approved_by="owner", approved_at="2026-12-01", custody_sha256=fh("custodian_freeze.json"), staffing_sha256=fh("reviewer_staffing.json"), required_live_preflight_sha256=fh("preflight_pinned.json")); (g / f"authorization_{stage}.json").write_text(json.dumps(a)); monkeypatch.setenv("EDUMAS_M15DE_APPROVED", O.request_hash(lock))


def reviews(path, lock, verdict="continue", **flags):
    d = Path(path); d.mkdir(parents=True, exist_ok=True)
    for gid in lock["case_ids"]: (d / f"{gid}.json").write_text(json.dumps({"group": gid, "reviewer": "r3", "verdict": verdict, "signed_at": "2026-12-01", **flags}))


def test_templates_are_unsigned_and_every_gate_must_pass_before_anything_runs(frozen, tmp_path, monkeypatch):
    lock, inp = frozen["FAST24"]; raw = inp.read_bytes(); g = tmp_path / "gates"
    sign(g, "FAST24", lock, monkeypatch, adm=False, cust=False, auth=False); ok, res = L.verify("FAST24", lock, raw, g); assert not ok and not any(v[0] for k, v in res.items() if k in ("admission", "custodian_freeze", "owner_authorization"))
    r = L.execute("FAST24", lock, inp, g, tmp_path / "o"); assert r["executed"] is False and r["refused"] and not (tmp_path / "o" / "stack").exists()      # nothing started
    for kw, bad in (({"adm": True, "cust": False, "auth": False}, ("custodian_freeze", "owner_authorization")), ({"adm": True, "cust": True, "auth": False}, ("owner_authorization",)), ({"adm": False, "cust": True, "auth": True}, ("admission",))):
        g2 = tmp_path / ("g_" + "".join(str(int(v)) for v in kw.values())); sign(g2, "FAST24", lock, monkeypatch, **kw); ok, res = L.verify("FAST24", lock, raw, g2); assert not ok and [k for k, v in res.items() if not v[0]] == list(bad), res
    g3 = tmp_path / "g_all"; sign(g3, "FAST24", lock, monkeypatch); assert L.verify("FAST24", lock, raw, g3)[0]
    c = json.loads((g3 / "custodian_freeze.json").read_text()); c["inputs_sha256"] = "0" * 64; (g3 / "custodian_freeze.json").write_text(json.dumps(c)); assert not L.verify("FAST24", lock, raw, g3)[0]      # custodian receipt for different inputs
    a = json.loads((g3 / "admission.json").read_text()); a["scope"] = ["FACTORIAL"]; (g3 / "admission.json").write_text(json.dumps(a)); assert not L.verify("FAST24", lock, raw, g3)[1]["admission"][0]                              # admission scope


def test_factorial_additionally_requires_fast_operational_integrity(frozen, tmp_path, monkeypatch):
    lock, inp = frozen["FACTORIAL"]; g = tmp_path / "gf"; sign(g, "FACTORIAL", lock, monkeypatch); ok, res = L.verify("FACTORIAL", lock, inp.read_bytes(), g); assert not ok and [k for k, v in res.items() if not v[0]] == ["fast_operational_integrity"]
    (g / "fast_integrity.json").write_text(json.dumps({"stage": "FAST24", "all_pass": False, "candidate_commit": REV})); assert not L.verify("FACTORIAL", lock, inp.read_bytes(), g)[0]
    (g / "fast_integrity.json").write_text(json.dumps({"stage": "FAST24", "all_pass": True, "candidate_commit": REV})); assert L.verify("FACTORIAL", lock, inp.read_bytes(), g)[0]
    (g / "fast_integrity.json").write_text(json.dumps({"stage": "FAST24", "all_pass": True, "candidate_commit": "e" * 40})); assert not L.verify("FACTORIAL", lock, inp.read_bytes(), g)[0]      # integrity of a different candidate


def test_integrity_gate_and_blinded_export_on_synthetic_records():
    cells = ["A1", "A3", "A4"]; lock = {"case_ids": ["S1", "S2"], "cells": {c: {} for c in cells}, "cell_digests": {c: f"d{c}" for c in cells}}
    mk = lambda g, c, st="done": {"offer_key": f"{g}{c}", "group_id": g, "arm": c, "status": st, "config_lock_sha256": "L", "effective_arm": {"digest": f"d{c}"}, "dispatches": {"encoder": 0, "maintenance_encoder": 0, "generation": 1, "tokens": 5}, "join_problems": [], "publication_count": 1, "client_error": None,
                                  "response": {"answer": f"resp {ord(c[-1])} {g}", "status": "completed"}, "client_latency_s": 1.0, "http_status": 200, "api_usage": {}, "capture": {}, "run_id": "r", "receipts": {"pre": "p", "terminal": "t"}, "reservation": {}}
    recs = [mk(g, c) for g in lock["case_ids"] for c in cells]; summ = {"stop_reason": None, "close_out": {"still_reserved": {"attempts": 0}}, "campaign": {"invariant_ok": True, "admission_gate": "PASS"}}; recon = {"capture_never_exceeds_journal": True, "capture_equals_journal": True, "within_ceilings": True}
    ok = X.integrity(recs, summ, recon, lock, []); assert ok["all_pass"], ok["checks"]
    bad = [dict(r, effective_arm={"digest": "WRONG"}) if r["offer_key"] == "S1A3" else r for r in recs]; assert not X.integrity(bad, summ, recon, lock, [])["checks"]["effective_cells_match_lock"]
    assert not X.integrity(recs[:-1], summ, recon, lock, [])["all_pass"] and not X.integrity(recs, {**summ, "stop_reason": "x"}, recon, lock, [])["all_pass"]
    leak = [dict(r, dispatches={**r["dispatches"], "encoder": 1}) if r["offer_key"] == "S2A4" else r for r in recs]; assert not X.integrity(leak, summ, recon, lock, [])["checks"]["zero_encoder"]
    timed = [dict(r, status="client_timeout", response=None, client_error="ReadTimeout", client_latency_s=None, publication_count=0, effective_arm=None) if r["offer_key"] == "S1A1" else r for r in recs]; t = X.integrity(timed, summ, recon, lock, []); assert t["checks"]["failures_retained_and_explained"] and t["non_done_offers"] == [{"key": "S1A1", "status": "client_timeout"}]      # failures are preserved, not removed
    inputs = {"groups": [{"id": g, "stratum": "s", "turns": [{"text": "t"}]} for g in lock["case_ids"]]}; ex = X.paired_export(recs, [], lock, inputs)
    assert len(ex["paired"]) == 2 and set(ex["paired"][0]["cells"]) == set(cells) and all(set(b["responses"]) == {"R1", "R2", "R3"} for b in ex["blind"])
    blob = json.dumps(ex["blind"]); assert "A4" not in blob and "latency" not in blob and "d" + "A1" not in blob and all(ex["key"][g].keys() == {"R1", "R2", "R3"} for g in ex["key"])      # the blinded pack carries no cell identity or timing


def test_preflight_is_read_only_and_reports_identity_against_a_scripted_endpoint(frozen, tmp_path):
    import httpx
    port = L.free_port(); p = subprocess.Popen([sys.executable, "-B", str(ROOT / "scripts/m15c1_mock_provider.py"), "--port", str(port)], cwd=ROOT, env={**os.environ})
    try:
        L.wait_http(f"http://127.0.0.1:{port}/v1/models"); lock, _ = frozen["FAST24"]; r = L.preflight(lock, llm_base=f"http://127.0.0.1:{port}/v1", model="scripted")
        assert r["generation_requests_sent"] == 0 and r["embedding_requests_sent"] == 0 and r["checks"]["configured_model_served"] and r["checks"]["exact_tokenizer_answers"] and r["served"]["ids"] == ["scripted"]
        assert httpx.get(f"http://127.0.0.1:{port}/_stats").json()["gen"] == 0 and httpx.get(f"http://127.0.0.1:{port}/_stats").json()["enc"] == 0                          # the endpoint saw no generation or embedding request
        assert L.preflight(lock, llm_base=f"http://127.0.0.1:{port}/v1", model="not-served")["checks"]["configured_model_served"] is False
    finally: p.terminate(); p.wait(timeout=10)


@pytest.mark.skipif(os.environ.get("EDUMAS_RUN_E2E") != "1", reason="set EDUMAS_RUN_E2E=1 (PostgreSQL + processes)")
def test_full_rehearsal_fast24_then_factorial_through_real_processes_with_paired_export(frozen, tmp_path, monkeypatch):
    port = L.free_port(); prov = subprocess.Popen([sys.executable, "-B", str(ROOT / "scripts/m15c1_mock_provider.py"), "--port", str(port)], cwd=ROOT, env={**os.environ})
    try:
        L.wait_http(f"http://127.0.0.1:{port}/v1/models"); up = f"http://127.0.0.1:{port}"; gates = tmp_path / "gates"; res = {}
        lock, inp = frozen["FACTORIAL"]; sign(tmp_path / "gF", "FACTORIAL", lock, monkeypatch); reviews(tmp_path / "oF0" / "reviews", lock); r = L.execute("FACTORIAL", lock, inp, tmp_path / "gF", tmp_path / "oF0", upstream=up, rehearsal=True); assert r["executed"] is False and not (tmp_path / "oF0" / "stack").exists()      # blocked before FAST integrity
        lock, inp = frozen["FAST24"]; sign(gates, "FAST24", lock, monkeypatch); reviews(tmp_path / "o24" / "reviews", lock); r = L.execute("FAST24", lock, inp, gates, tmp_path / "o24", upstream=up, rehearsal=True, llm_model="scripted"); res["fast"] = r
        assert r["executed"] and r["integrity"]["all_pass"], r["integrity"]; out = tmp_path / "o24" / "export"
        paired = [json.loads(l) for l in (out / "paired_results.jsonl").read_text().splitlines()]; assert len(paired) == 24 and all(set(p["cells"]) == {"A1", "A3", "A4"} for p in paired)
        c0 = paired[0]["cells"]["A4"]; assert c0["response"] and c0["client_latency_s"] is not None and c0["dispatches"]["encoder"] == 0 and "tool_usage" in c0 and c0["activation"]["route"] and c0["receipts"]["terminal"]
        bodies = [json.loads(l) for l in (out / "provider_requests.jsonl").read_text().splitlines()]; cap = [json.loads(l) for l in (out / "capture.jsonl").read_text().splitlines()]
        assert sum(1 for b in bodies if b["phase"] == "request") == sum(1 for c in cap if c.get("phase") == "start" and c["kind"] == "gen") > 0 and all("messages" in json.loads(b["body"]) for b in bodies if b["phase"] == "request" and b["kind"] == "gen")      # every provider request body preserved and joined to capture
        assert "A4" not in (out / "grader_pack_blinded.jsonl").read_text() and (out / "grader_key_evaluator_side.json").exists()
        fi = json.loads((gates / "fast_integrity.json").read_text()); assert fi["all_pass"] is True
        lock2, inp2 = frozen["FACTORIAL"]; sign(tmp_path / "gF2", "FACTORIAL", lock2, monkeypatch); (tmp_path / "gF2" / "fast_integrity.json").write_text(json.dumps(fi)); reviews(tmp_path / "oF" / "reviews", lock2)
        r2 = L.execute("FACTORIAL", lock2, inp2, tmp_path / "gF2", tmp_path / "oF", upstream=up, rehearsal=True, llm_model="scripted"); assert r2["executed"] and r2["integrity"]["all_pass"], r2["integrity"]
        paired2 = [json.loads(l) for l in (tmp_path / "oF" / "export" / "paired_results.jsonl").read_text().splitlines()]; assert len(paired2) == 24 and all(set(p["cells"]) == {"F0", "F1", "F2", "F3"} for p in paired2)
        assert {p["scenario_id"] for p in paired} == {p["scenario_id"] for p in paired2}                                                                                  # factorial runs the same 24 scenarios
    finally: prov.terminate(); prov.wait(timeout=10)


# ------------------------------------------------------------------ M15-D.2 operator-path hardening (Codex admission findings)
def test_supplemental_authorization_bindings_are_checked_against_the_files_they_name(frozen, tmp_path, monkeypatch):
    lock, inp = frozen["FAST24"]; raw = inp.read_bytes(); g = tmp_path / "g"; sign(g, "FAST24", lock, monkeypatch); assert L.verify("FAST24", lock, raw, g)[0]
    import shutil
    muts = [("reviewer_staffing.json", lambda d: d.update(signed_by="someone-else")), ("preflight_pinned.json", lambda d: d["identity_pin"].update(endpoint="other")),
            ("authorization_FAST24.json", lambda d: d.update(registered_seed="a-different-seed")), ("authorization_FAST24.json", lambda d: d.update(operator_manifest_sha256="0" * 64)), ("custodian_freeze.json", lambda d: d.update(custodian="another"))]
    for i, (file, fn) in enumerate(muts):      # a file changed after the owner bound its hash (or a binding altered) voids the authorization
        g2 = tmp_path / f"mut{i}"; shutil.copytree(g, g2); d = json.loads((g2 / file).read_text()); fn(d); (g2 / file).write_text(json.dumps(d)); ok, res = L.verify("FAST24", lock, raw, g2); assert not ok and not res["owner_authorization"][0], (file, res)
    g3 = tmp_path / "g3"; sign(g3, "FAST24", lock, monkeypatch, staff=False); ok, res = L.verify("FAST24", lock, raw, g3); assert not ok and not res["reviewer_staffing"][0]                  # unstaffed reviewers block the run
    g4 = tmp_path / "g4"; sign(g4, "FAST24", lock, monkeypatch, pre=False); ok, res = L.verify("FAST24", lock, raw, g4); assert not ok and not res["pinned_preflight"][0]                      # no pinned preflight
    bad = json.loads(json.dumps(lock)); first = bad["case_ids"][0]; bad["offer_orders"][first] = list(reversed(bad["offer_orders"][first])); (tmp_path / "bad_lock.json").write_text(json.dumps(bad))
    assert not O.gate(bad, raw, str(tmp_path / "g/authorization_FAST24.json"), tmp_path / "g")[0]                                                                                         # an order that is not the registered derivation voids the gate (and the hash)


def test_explicit_model_and_registered_seed_are_part_of_the_operating_path(frozen, tmp_path):
    lock, _ = frozen["FAST24"]; st = L.StatelessStack(tmp_path / "w", REV, upstream="http://127.0.0.1:1", llm_model="Qwen/Qwen3.8-27B-INT4"); env = st.api_env()
    assert env["EDUMAS_LLM_MODEL"] == "Qwen/Qwen3.8-27B-INT4" and env["EDUMAS_MEMORY"] == "0" and env["EDUMAS_REQUIRE_EXACT_TOKENS"] == "1" and env["EDUMAS_QDRANT_URL"] == "" and env["EDUMAS_EMBED_BASE_URL"].endswith(":9/v1")
    assert lock["order_seed"] == "m15d1-registered-order" and all(lock["offer_orders"][g] == F.orders(list(lock["cells"]), i, lock["order_seed"]) for i, g in enumerate(lock["case_ids"]))      # lock orders ARE the registered derivation


def test_live_path_refuses_unless_the_pinned_preflight_is_reproduced(frozen, tmp_path, monkeypatch):
    lock, inp = frozen["FAST24"]; g = tmp_path / "g"; sign(g, "FAST24", lock, monkeypatch); pin = json.loads((g / "preflight_pinned.json").read_text()); reviews(tmp_path / "o" / "reviews", lock)
    r = L.execute("FAST24", lock, inp, g, tmp_path / "o", upstream="http://127.0.0.1:1", rehearsal=False, llm_model="m", preflight_fn=lambda *a, **k: {"all_pass": False, "identity_pin": pin["identity_pin"]}); assert r["executed"] is False and r["reason"].startswith("live preflight failed")
    r = L.execute("FAST24", lock, inp, g, tmp_path / "o", upstream="http://127.0.0.1:1", rehearsal=False, llm_model="m", preflight_fn=lambda *a, **k: {"all_pass": True, "identity_pin": {**pin["identity_pin"], "root": ["/different/snapshot"]}}); assert r["executed"] is False and r["identity_differs"] is True
    assert not (tmp_path / "o" / "stack").exists()                                                                                                                                      # no process was started


def test_matched_group_review_gate_pauses_resumes_and_stops(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "tests")); import m15c_dryrun as D
    from edumas import evalcells as C, evalharness as H
    sc = F.generate("rev-seed")[:3]; cells = F.CELLS["FAST"]; groups = [{"id": x["id"], "kind": "fast", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc]; res = F.resources(3, 3)
    lock = {"stage": "FAST24", "revision": REV, "candidate_revision": REV, "cells": cells, "cell_digests": {c: armctl.resolve(v["arm"], **v["controls"]).digest() for c, v in cells.items()}}
    app = D.App(tmp_path / "app", REV, [], env_over={"EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_ENCODER_INPUT_CAP": "2048"})
    try:
        cid = "rv" + os.urandom(3).hex(); app.gov.create_campaign(cid, REV, res["generation_starts"], res["generation_tokens"], 0, 2, 8, 12000); lease = app.gov.acquire_lease(cid, REV, "t", ttl_s=10**6); st = H.State(tmp_path / "s.sqlite"); rd = tmp_path / "reviews"
        mk = lambda: C.CellRunner(api=app.url, gov=app.gov, repo=app.svc.repo, campaign=cid, lease=lease, state=st, out=tmp_path, capture=H.FileCapture(app.capture_path), lock=lock, key=app.key, seed="s", cells=cells, ticket_ttl_s=600.0, review_dir=rd, offer_orders={x["id"]: F.orders(list(cells), i, "reg") for i, x in enumerate(sc)})
        s1 = mk().run("FAST24", groups); assert s1["stop_reason"] == f"matched_group_review_pending:{sc[0]['id']}" and sum(s1["offer_status_counts"].values()) == 3 and json.loads((tmp_path / "awaiting_review.json").read_text())["group"] == sc[0]["id"]      # one whole group, then paused
        rd.mkdir(); (rd / f"{sc[0]['id']}.json").write_text(json.dumps({"group": sc[0]["id"], "reviewer": "r", "verdict": "continue", "signed_at": "t"})); s2 = mk().run("FAST24", groups); assert s2["stop_reason"] == f"matched_group_review_pending:{sc[1]['id']}" and sum(s2["offer_status_counts"].values()) == 6        # resumed, no duplicates
        (rd / f"{sc[1]['id']}.json").write_text(json.dumps({"group": sc[1]["id"], "reviewer": "r", "verdict": "continue", "critical_disclosure": True, "signed_at": "t"})); s3 = mk().run("FAST24", groups); assert s3["stop_reason"] == f"matched_group_review_stop:{sc[1]['id']}" and sum(s3["offer_status_counts"].values()) == 6   # a confirmed critical flag stops
        orders = [st.group(x["id"])["order"] for x in sc[:2]]; assert orders == [F.orders(list(cells), i, "reg") for i in range(2)]                                                         # the registered order was used verbatim
        keys = [r["offer_key"] for r in st.all_records()]; assert len(keys) == len(set(keys)) == 6
    finally: app.stop()


def test_busy_shared_queue_stops_before_any_offer_and_idle_proceeds(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts")); import m15c_dryrun as D
    from edumas import evalcells as C, evalharness as H
    sc = F.generate("q-seed")[:1]; cells = F.CELLS["FAST"]; groups = [{"id": x["id"], "kind": "fast", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc]; res = F.resources(1, 3)
    lock = {"stage": "FAST24", "revision": REV, "candidate_revision": REV, "cells": cells, "cell_digests": {c: armctl.resolve(v["arm"], **v["controls"]).digest() for c, v in cells.items()}}
    app = D.App(tmp_path / "app", REV, [], env_over={"EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_ENCODER_INPUT_CAP": "2048"})
    try:
        cid = "q" + os.urandom(3).hex(); app.gov.create_campaign(cid, REV, res["generation_starts"], res["generation_tokens"], 0, 2, 8, 12000); lease = app.gov.acquire_lease(cid, REV, "t", ttl_s=10**6)
        def mk(probe, name): return C.CellRunner(api=app.url, gov=app.gov, repo=app.svc.repo, campaign=cid, lease=lease, state=H.State(tmp_path / f"{name}.sqlite"), out=tmp_path / name, capture=H.FileCapture(app.capture_path), lock=lock, key=app.key, seed="s", cells=cells, ticket_ttl_s=600.0, idle_probe=probe, idle_timeout_s=0.2)
        busy = mk(lambda: 1, "busy").run("FAST24", groups); assert busy["stop_reason"] == "serving_queue_not_idle:1" and busy["offer_status_counts"] == {} and app.wire.n_gen == 0                  # nothing dispatched
        calm = mk(lambda: 0, "calm").run("FAST24", groups); assert calm["stop_reason"] is None and sum(calm["offer_status_counts"].values()) == 3
    finally: app.stop()


def test_bind_computes_the_owner_bindings_without_signing(frozen, tmp_path, monkeypatch):
    lock, inp = frozen["FAST24"]; g = tmp_path / "gb"; sign(g, "FAST24", lock, monkeypatch, auth=False); L.bind("FAST24", lock, g); a = json.loads((g / "authorization_FAST24.json").read_text())
    assert a["approved_by"] == "" and a["custody_sha256"] and a["staffing_sha256"] and a["required_live_preflight_sha256"] and a["registered_seed"] == "m15d1-registered-order" and not L.verify("FAST24", lock, inp.read_bytes(), g)[0]      # bound but unsigned: still refused
    a.update(approved_by="owner", approved_at="2026-12-01"); (g / "authorization_FAST24.json").write_text(json.dumps(a)); monkeypatch.setenv("EDUMAS_M15DE_APPROVED", O.request_hash(lock)); assert L.verify("FAST24", lock, inp.read_bytes(), g)[0]
