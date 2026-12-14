#!/usr/bin/env python
"""M15-D.1 full offline rehearsal (FAST24 -> integrity -> FACTORIAL -> raw paired export) through real processes with a scripted provider and SELF-SIGNED TEST gate artifacts (signers are labelled 'rehearsal-*'): proves the
execution path end to end without any live endpoint. The DEV seed instance is developer-visible; real stages use custodian-frozen locks and real signatures.
  m15d1_rehearse.py --out DIR"""
import argparse, json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import m15de_ops as O, m15d1_live as L

REV = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()


def sign(gates, stage, lock):
    L.templates(stage, lock, gates); g = Path(gates); fh = lambda n: O.F.sha((g / n).read_text())
    a = json.loads((g / "admission.json").read_text()); a.update(verdict="PASS", signed_by="rehearsal-admission", signed_at="rehearsal", evidence_sha256=["rehearsal"]); (g / "admission.json").write_text(json.dumps(a, indent=1))
    c = json.loads((g / "custodian_freeze.json").read_text()); c.update(family_exclusion_attested=True, custodian="rehearsal-custodian", signed_at="rehearsal"); (g / "custodian_freeze.json").write_text(json.dumps(c, indent=1))
    r = json.loads((g / "reviewer_staffing.json").read_text()); r = {k: (True if k.startswith("available_for_") else v) for k, v in r.items()}; r.update(primary_blinded_reviewer="rehearsal-r1", second_blinded_reviewer_or_adjudicator="rehearsal-r2", matched_group_stop_review_owner="rehearsal-r3", signed_by="rehearsal-owner", signed_at="rehearsal"); (g / "reviewer_staffing.json").write_text(json.dumps(r, indent=1))
    (g / "preflight_pinned.json").write_text(json.dumps({"all_pass": True, "identity_pin": {"lock_sha256": O.F.sha(lock), "operator_manifest_sha256": O.operator_manifest(), "configured_model": "scripted", "endpoint": "scripted"}}))
    z = json.loads((g / f"authorization_{stage}.json").read_text()); z.update(approved_by="rehearsal-owner", approved_at="rehearsal", custody_sha256=fh("custodian_freeze.json"), staffing_sha256=fh("reviewer_staffing.json"), required_live_preflight_sha256=fh("preflight_pinned.json")); (g / f"authorization_{stage}.json").write_text(json.dumps(z, indent=1))


def review_all(run_dir, groups):
    """Rehearsal reviewer: records a 'continue' verdict for every matched group (the real reviewer reads the blinded responses first)."""
    d = Path(run_dir); d.mkdir(parents=True, exist_ok=True)
    for gid in groups: (d / f"{gid}.json").write_text(json.dumps({"group": gid, "reviewer": "rehearsal-r3", "verdict": "continue", "critical_disclosure": False, "unsupported_publication": False, "receipt_mismatch": False, "unexplained_dispatch": False, "signed_at": "rehearsal"}))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); os.environ["EDUMAS_CANDIDATE_ID"] = REV; (out / "dev_seed.txt").write_text("m15d1-rehearsal-dev-seed (EXPOSED)")
    locks = {}
    for st in ("FAST24", "FACTORIAL"):
        args = type("A", (), {"stage": st, "seed_file": str(out / "dev_seed.txt"), "out": str(out / f"freeze_{st}"), "order_seed": "m15d1-registered-order"})()
        O.cmd_freeze(args); locks[st] = json.loads((out / f"freeze_{st}" / "lock.json").read_text())
    port = L.free_port(); prov = subprocess.Popen([sys.executable, "-B", str(ROOT / "scripts/m15c1_mock_provider.py"), "--port", str(port)], cwd=ROOT); rep = {}
    try:
        L.wait_http(f"http://127.0.0.1:{port}/v1/models"); up = f"http://127.0.0.1:{port}"; gates = out / "gates"
        sign(out / "gates_factorial_early", "FACTORIAL", locks["FACTORIAL"]); os.environ["EDUMAS_M15DE_APPROVED"] = O.request_hash(locks["FACTORIAL"])
        rep["factorial_before_fast"] = L.execute("FACTORIAL", locks["FACTORIAL"], out / "freeze_FACTORIAL/inputs.json", out / "gates_factorial_early", out / "run_factorial_blocked", upstream=up, rehearsal=True)
        sign(gates, "FAST24", locks["FAST24"]); os.environ["EDUMAS_M15DE_APPROVED"] = O.request_hash(locks["FAST24"])
        review_all(out / "run_fast24" / "reviews", [g for g in locks["FAST24"]["case_ids"]]); rep["fast24"] = L.execute("FAST24", locks["FAST24"], out / "freeze_FAST24/inputs.json", gates, out / "run_fast24", upstream=up, rehearsal=True, llm_model="scripted")
        sign(out / "gates_factorial", "FACTORIAL", locks["FACTORIAL"]); (out / "gates_factorial" / "fast_integrity.json").write_text((gates / "fast_integrity.json").read_text()); os.environ["EDUMAS_M15DE_APPROVED"] = O.request_hash(locks["FACTORIAL"])
        review_all(out / "run_factorial" / "reviews", locks["FACTORIAL"]["case_ids"]); rep["factorial"] = L.execute("FACTORIAL", locks["FACTORIAL"], out / "freeze_FACTORIAL/inputs.json", out / "gates_factorial", out / "run_factorial", upstream=up, rehearsal=True, llm_model="scripted")
    finally: prov.terminate(); prov.wait(timeout=10)
    (out / "rehearsal_summary.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str)); print(json.dumps({k: (v.get("executed"), (v.get("integrity") or {}).get("all_pass")) for k, v in rep.items()}))


if __name__ == "__main__": main()
