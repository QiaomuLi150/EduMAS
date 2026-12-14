#!/usr/bin/env python
"""M15-D/E offline rehearsal of the matched-cell campaigns (FAST 48 / fallback 24 / orchestration x skills 24) through the REAL API with scripted providers, an independent capture file, the sealed zero-encoder
contract and the objective grader. Scripted answers are NOT task solutions: outcomes demonstrate plumbing, negative-outcome preservation and table generation only.
  m15de_rehearse.py --stage FAST|FAST24|FACTORIAL --out DIR [--seed DEV_SEED] [--limit N]"""
import argparse, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests")]
import m15c_dryrun as D
from edumas import armctl, evalcells as C, evalfast as F, evalharness as H, evaltables as T

DEV_SEED = "m15de-dev-instance-1"       # developer-visible instance (rehearsal only); the frozen instance uses a custodian-held seed


def rehearse(stage: str, out: Path, seed: str = DEV_SEED, limit: int | None = None):
    from edumas import evalworkloads as W
    rev = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(); out.mkdir(parents=True, exist_ok=True); multi = stage in ("MEMORY", "CONTEXT"); grade_fn = F.grade; bound = multi
    if stage in ("FAST", "FAST24", "FACTORIAL"):
        sc = F.generate(seed); sc = F.fallback(sc) if stage in ("FAST24", "FACTORIAL") else sc; sc = sc[:limit] if limit else sc
        cells = F.CELLS["FACTORIAL" if stage == "FACTORIAL" else "FAST"]; groups = [{"id": x["id"], "kind": "fast", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc]; refs = F.references(sc); res = F.resources(len(sc), len(cells)); contrasts = (("A4", "A1"), ("A4", "A3")) if stage != "FACTORIAL" else (("F3", "F0"), ("F1", "F0"), ("F2", "F0")); enc = 0
    elif stage == "VERIFY":
        sc = W.verify_pack(seed); sc = sc[:limit] if limit else sc; cells = W.VERIFY_CELLS; groups = [{"id": x["id"], "kind": "verify", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc]; refs = {x["id"]: x["ref"] for x in sc}; res = F.resources(len(sc), len(cells)); contrasts = (("V_gated", "V_forced"),); enc = 0
    else:
        fam = W.memory_families(seed); fam = fam[:limit] if limit else fam; cells = W.MEMORY_CELLS if stage == "MEMORY" else W.CONTEXT_CELLS; groups = [{"id": f["id"], "kind": "memory", "stratum": f["pref"], "turns": f["turns"]} for f in fam]
        refs = {f["id"]: f["refs"] for f in fam}; grade_fn = W.grade_memory; res = W.memory_resources(len(fam), cells); contrasts = (("M3P", "M3"), ("M3", "M0"), ("M2", "M0"), ("M1", "M0")) if stage == "MEMORY" else (("C0", "C1"),); enc = W.MEMORY_ENCODER_PER_OFFER
    lock = {"schema": "m15de.lock.v1", "stage": stage, "revision": rev, "candidate_revision": rev, "source_tag": "candidate-edumas3-m15c1", "inputs_sha256": F.sha(groups), "reference_sha256": F.sha(refs), "seed_commitment_sha256": F.sha(seed), "case_ids": [g["id"] for g in groups],
            "cells": cells, "cell_digests": {c: armctl.resolve(v["arm"], **v["controls"]).digest() for c, v in cells.items()}, "per_offer": F.PER_OFFER, "required_environment": F.REQUIRED_ENV, "ceilings": res}
    for name, obj in (("lock", lock), ("inputs", {"groups": groups}), ("references_evaluator_side", refs)): (out / f"{name}.json").write_text(json.dumps(obj, indent=1, sort_keys=True))
    env = {"EDUMAS_MEMORY": "1", "EDUMAS_SKILLS": "0"} if multi else {"EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0"}; env.update({"EDUMAS_SKILL_ROUTING": "normalized", "EDUMAS_ENCODER_INPUT_CAP": "2048"})
    app = D.App(out / "app", rev, [f"{stage}-{g['id']}-{c}" for g in groups for c in cells] if bound else [], env_over=env)
    try:
        cid = "m15de_" + stage.lower() + "_" + os.urandom(3).hex(); app.gov.create_campaign(cid, rev, res["generation_starts"], res["generation_tokens"], res["encoder_requests"], 2, 8, 12000); lease = app.gov.acquire_lease(cid, rev, "m15de", ttl_s=10**6)
        st = H.State(out / "state.sqlite"); r = C.CellRunner(api=app.url, gov=app.gov, repo=app.svc.repo, campaign=cid, lease=lease, state=st, out=out, capture=H.FileCapture(app.capture_path), lock=lock, key=app.key, seed=seed, cells=cells, ticket_ttl_s=600.0, encoder_per_offer=enc, bound_sessions=bound)
        summ = r.run(stage, groups); recs = st.all_records(); grades = C.grade_turn_records(recs, refs, grade_fn) if multi else C.grade_records(recs, refs, grade_fn)
        tabs = T.build(recs, grades, {"generation_per_1k_tokens": 1.0, "encoder_per_request": 0.5}, boot=500, cells=tuple(cells), contrasts=contrasts)
        rec = H.reconcile(recs, app.gov.status(cid), H.FileCapture(app.capture_path).since(0), {"generation_starts": res["generation_starts"], "encoder_requests": res["encoder_requests"], "generation_tokens": res["generation_tokens"], "encoder_input_tokens": res["encoder_input_tokens"]})
        rep = {"stage": stage, "seed": seed, "revision": rev, "groups": len(groups), "cells": list(cells), "ceilings": res, "summary": {k: summ[k] for k in ("stop_reason", "offer_status_counts", "close_out")}, "reconciliation": rec, "completeness": C.completeness(recs),
               "encoder_by_cell": {k: sum(x["dispatches"]["encoder"] + x["dispatches"]["maintenance_encoder"] for x in recs if x["arm"] == k) for k in cells}, "grades_by_cell": {k: {"success": sum(g["task_success"] for g in grades if g["arm"] == k), "critical": sum(g["critical"] for g in grades if g["arm"] == k), "n": sum(1 for g in grades if g["arm"] == k)} for k in cells}}
        (out / "offers_final.json").write_text(json.dumps(recs, indent=1, sort_keys=True)); (out / "grades_objective.json").write_text(json.dumps(grades, indent=1, sort_keys=True, default=str)); (out / "tables.json").write_text(json.dumps(tabs, indent=1, sort_keys=True)); (out / "tables.md").write_text(T.to_markdown(tabs))
        (out / "report.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str)); return rep
    finally: app.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--stage", required=True, choices=["FAST", "FAST24", "FACTORIAL", "MEMORY", "CONTEXT", "VERIFY"]); ap.add_argument("--out", required=True); ap.add_argument("--seed", default=DEV_SEED); ap.add_argument("--limit", type=int); a = ap.parse_args()
    r = rehearse(a.stage, Path(a.out) / a.stage, a.seed, a.limit); print(json.dumps({k: r[k] for k in ("stage", "groups", "summary", "encoder_by_cell", "grades_by_cell", "completeness")}, indent=1, default=str)[:2500])
