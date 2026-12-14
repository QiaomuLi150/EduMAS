#!/usr/bin/env python
"""M15-D/E operator tool: freeze -> request -> (owner signs) -> run. Offline preparation; `run` refuses to contact any endpoint unless the signed authorization binds the exact lock, inputs, references, ceilings and identities.
  m15de_ops.py freeze  --stage FAST|FAST24|FACTORIAL|MEMORY|CONTEXT|VERIFY --seed-file F --out DIR            (custodian: the seed never leaves custody; DIR/inputs.json is the runtime input, references_evaluator_side.json stays with the evaluator)
  m15de_ops.py request --lock DIR/lock.json                         prints the exact resource request + request hash
  m15de_ops.py template --lock DIR/lock.json --out authorization.json    identity-bound template (owner fills approved_by / approved_at)
  m15de_ops.py run     --lock L --inputs I --authorization A --api URL --key K --capture C --out DIR [--stop-after N]
Environment for `run`: EDUMAS_STATE_BACKEND/DSN/PG_SCHEMA of the evaluation database, EDUMAS_CANDIDATE_ID (locked candidate); `EDUMAS_M15DE_APPROVED=<request hash>` must equal the authorization."""
import argparse, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src")]
from edumas import armctl, evalfast as F, evalworkloads as W


def build_stage(stage, seed):
    """Returns (groups, cells, refs, ceilings, encoder_per_offer, bound_sessions, grade_kind)."""
    if stage in ("FAST", "FAST24", "FACTORIAL"):
        sc = F.generate(seed); sc = F.fallback(sc) if stage in ("FAST24", "FACTORIAL") else sc; cells = F.CELLS["FACTORIAL" if stage == "FACTORIAL" else "FAST"]
        return [{"id": x["id"], "kind": "fast", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc], cells, F.references(sc), F.resources(len(sc), len(cells)), 0, False, "task"
    if stage == "VERIFY":
        sc = W.verify_pack(seed); return [{"id": x["id"], "kind": "verify", "stratum": x["stratum"], "turns": [x["turn"]]} for x in sc], W.VERIFY_CELLS, {x["id"]: x["ref"] for x in sc}, F.resources(len(sc), len(W.VERIFY_CELLS)), 0, False, "task"
    if stage in ("MEMORY", "CONTEXT"):
        fam = W.memory_families(seed); cells = W.MEMORY_CELLS if stage == "MEMORY" else W.CONTEXT_CELLS
        return [{"id": f["id"], "kind": "memory", "stratum": f["pref"], "turns": f["turns"]} for f in fam], cells, {f["id"]: f["refs"] for f in fam}, W.memory_resources(len(fam), cells), W.MEMORY_ENCODER_PER_OFFER, True, "turns"
    raise SystemExit(f"unknown stage {stage}")


OPERATOR_FILES = ("scripts/m15de_ops.py", "scripts/m15d1_live.py", "scripts/m15c1_relay.py", "scripts/m15c1_stack.py", "src/edumas/evalexport.py", "src/edumas/evalcells.py", "src/edumas/evalharness.py")


def operator_manifest() -> str:
    """Digest of the operator code that will drive the live run (bound by the signed authorization)."""
    return F.sha({f: F.sha((ROOT / f).read_text()) for f in OPERATOR_FILES})


def identity(lock=None):
    head = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()
    return {"candidate_commit": os.environ.get("EDUMAS_CANDIDATE_ID") or os.environ.get("EDUMAS_SOURCE_REVISION") or head, "git_head": head, "source_tag": (lock or {}).get("source_tag", "candidate-edumas3-m15de"), "ops_script_sha256": F.sha(Path(__file__).read_text())}


def make_lock(stage, seed, revision, order_seed="m15de-order"):
    groups, cells, refs, res, enc, bound, _ = build_stage(stage, seed)
    orders = {g["id"]: F.orders(list(cells), i, order_seed) for i, g in enumerate(groups)}
    return groups, refs, {"order_seed": order_seed, "offer_orders": orders, "schema": "m15de.lock.v1", "stage": stage, "revision": revision, "candidate_revision": revision, "source_tag": "candidate-edumas3-m15de", "inputs_sha256": F.sha(groups), "reference_sha256": F.sha(refs), "seed_commitment_sha256": F.sha(seed), "case_ids": [g["id"] for g in groups],
                          "cells": cells, "cell_digests": {c: armctl.resolve(v["arm"], **v["controls"]).digest() for c, v in cells.items()}, "per_offer": F.PER_OFFER, "required_environment": F.REQUIRED_ENV, "ceilings": res, "encoder_per_offer": enc, "bound_sessions": bound}


def request(lock) -> dict:
    return {"schema": "m15de.request.v1", "stage": lock["stage"], "purpose": f"Matched-cell evaluation {lock['stage']}: {len(lock['case_ids'])} groups x {len(lock['cells'])} cells", "candidate": lock["candidate_revision"], "lock_sha256": F.sha(lock), "inputs_sha256": lock["inputs_sha256"], "reference_sha256": lock["reference_sha256"],
            "ceilings": lock["ceilings"], "per_offer": lock["per_offer"], "required_environment": lock["required_environment"], "cells": {c: {"arm": v["arm"], "controls": v["controls"], "digest": lock["cell_digests"][c]} for c, v in lock["cells"].items()},
            "stop_rules": ["identity or lock mismatch", "unexplained traffic (relay capture above journal)", "unbound or ungradeable record", "encoder allowance violated", "final-answer disclosure on a protected hint", "inability to reserve the next whole group", "loss of isolation"],
            "isolation": "unbound stateless sessions (memory stages: one learner namespace per group x cell); isolated state store; new namespace for every scenario x cell; atomic whole-group reservation; 600 s ticket expiry; explicit stop-time settlement",
            "excluded": "any other ablation, pilot stage, qualification or confirmatory data; automated grading; the frozen references are evaluator-side"}


def request_hash(lock) -> str: return F.sha(request(lock))


def cmd_freeze(a):
    seed = Path(a.seed_file).read_text().strip(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); groups, refs, lock = make_lock(a.stage, seed, identity()["candidate_commit"], getattr(a, "order_seed", None) or "m15de-order")
    (out / "inputs.json").write_text(json.dumps({"groups": groups}, indent=1, sort_keys=True)); (out / "references_evaluator_side.json").write_text(json.dumps(refs, indent=1, sort_keys=True)); (out / "lock.json").write_text(json.dumps(lock, indent=1, sort_keys=True))
    print(json.dumps({"stage": a.stage, "inputs_sha256": lock["inputs_sha256"], "reference_sha256": lock["reference_sha256"], "seed_commitment_sha256": lock["seed_commitment_sha256"], "ceilings": lock["ceilings"], "request_hash": request_hash(lock)}, indent=1))


def cmd_template(a):
    lock = json.loads(Path(a.lock).read_text()); Path(a.out).write_text(json.dumps({"request_hash": request_hash(lock), "lock_sha256": F.sha(lock), "identity": identity(lock), "registered_seed": lock.get("order_seed"), "operator_manifest_sha256": operator_manifest(), "custody_sha256": "", "staffing_sha256": "", "required_live_preflight_sha256": "", "approved_by": "", "approved_at": "", "scope": f"{lock['stage']} only; ceilings as requested; no other stage", "valid_for_single_run": True}, indent=1, sort_keys=True)); print("wrote", a.out)


def gate(lock, inputs_bytes, auth_path, gates_dir=None):
    """gates_dir (live runs): the supplemental bindings must ALSO match the files they name: custody receipt, reviewer staffing, pinned live preflight, operator manifest, registered order seed and the explicit per-scenario orders."""
    h = request_hash(lock)
    try: auth = json.loads(Path(auth_path).read_text()) if auth_path else {}
    except Exception: auth = {}
    ident = identity(lock); bound = auth.get("identity", {}); inputs = json.loads(inputs_bytes)
    if gates_dir is not None:
        g = Path(gates_dir); fh = lambda n: F.sha((g / n).read_text()) if (g / n).exists() else None
        orders_ok = all(lock.get("offer_orders", {}).get(x["id"]) == F.orders(list(lock["cells"]), i, lock.get("order_seed", "")) for i, x in enumerate(inputs["groups"]))
        st = json.loads((g / "reviewer_staffing.json").read_text()) if (g / "reviewer_staffing.json").exists() else {}
        avail = [v for k, v in st.items() if k.startswith("available_for_")]; staffed = bool(avail and all(avail) and st.get("primary_blinded_reviewer") and st.get("second_blinded_reviewer_or_adjudicator") and st.get("matched_group_stop_review_owner") and st.get("signed_by") and st.get("signed_at") and st.get("grading_analysis_sha256") == lock.get("grading_analysis_sha256"))
        extra = bool(auth.get("registered_seed") == lock.get("order_seed") and orders_ok and auth.get("operator_manifest_sha256") == operator_manifest() and auth.get("custody_sha256") and auth.get("custody_sha256") == fh("custodian_freeze.json")
                     and auth.get("staffing_sha256") and auth.get("staffing_sha256") == fh("reviewer_staffing.json") and staffed and auth.get("required_live_preflight_sha256") and auth.get("required_live_preflight_sha256") == fh("preflight_pinned.json"))
    else: extra = True
    ok = bool(extra and auth.get("request_hash") == h and auth.get("lock_sha256") == F.sha(lock) and auth.get("approved_by") and auth.get("approved_at") and os.environ.get("EDUMAS_M15DE_APPROVED") == h and F.sha(inputs["groups"]) == lock["inputs_sha256"]
          and all(bound.get(k) == ident[k] for k in ("candidate_commit", "source_tag", "ops_script_sha256")) and lock["candidate_revision"] == ident["candidate_commit"])
    return ok, h


def cmd_run(a):
    lock = json.loads(Path(a.lock).read_text()); raw = Path(a.inputs).read_bytes(); gd = getattr(a, "gates", None) or str(Path(a.authorization).parent); ok, h = gate(lock, raw, a.authorization, gd if getattr(a, "strict", True) else None)
    if not ok: print("REFUSED: the run requires a signed authorization binding the request hash, lock, inputs, candidate and tool identity, and EDUMAS_M15DE_APPROVED set to the request hash. Nothing was contacted.", file=sys.stderr); return 3
    from edumas import evalcells as C, evalharness as H
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.storage import Repo
    cfg = Config.load(); repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn); gov = Governor(repo, running_candidate=lock["candidate_revision"]); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); state = H.State(out / "state.sqlite"); c = lock["ceilings"]
    cid, lease = state.meta("campaign"), state.meta("lease")
    if not cid:
        import uuid
        cid = f"m15de_{lock['stage'].lower()}_{uuid.uuid4().hex[:8]}"; gov.create_campaign(cid, lock["candidate_revision"], c["generation_starts"], c["generation_tokens"], c["encoder_requests"], 2, 8, 12000); lease = gov.acquire_lease(cid, lock["candidate_revision"], "m15de-runner", ttl_s=10**6); state.set_meta("campaign", cid); state.set_meta("lease", lease)
    groups = json.loads(raw)["groups"]; r = C.CellRunner(api=a.api, gov=gov, repo=repo, campaign=cid, lease=lease, state=state, out=out, capture=H.FileCapture(a.capture), lock=lock, key=a.key, seed=lock.get("order_seed") or a.seed or "m15de-order", cells=lock["cells"], ticket_ttl_s=600.0, offer_orders=lock.get("offer_orders"),
                                                           encoder_per_offer=lock["encoder_per_offer"], bound_sessions=lock["bound_sessions"], stop_after_offers=a.stop_after, review_dir=getattr(a, "review_dir", None), idle_probe=getattr(a, "idle_probe", None))
    summ = r.run(lock["stage"], groups); (out / "summary.json").write_text(json.dumps(summ, indent=1, sort_keys=True, default=str)); print(json.dumps(summ, sort_keys=True, default=str)[:2500]); return 0


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("freeze"); f.add_argument("--stage", required=True); f.add_argument("--seed-file", required=True); f.add_argument("--out", required=True); f.add_argument("--order-seed")
    q = sp.add_parser("request"); q.add_argument("--lock", required=True)
    t = sp.add_parser("template"); t.add_argument("--lock", required=True); t.add_argument("--out", required=True)
    r = sp.add_parser("run"); [r.add_argument(x, required=True) for x in ("--lock", "--inputs", "--authorization", "--api", "--key", "--capture", "--out")]; r.add_argument("--seed"); r.add_argument("--stop-after", type=int); r.add_argument("--gates"); r.add_argument("--review-dir")
    a = ap.parse_args()
    if a.cmd == "freeze": cmd_freeze(a)
    elif a.cmd == "request": lock = json.loads(Path(a.lock).read_text()); print(json.dumps({**request(lock), "request_hash": request_hash(lock)}, indent=1, sort_keys=True))
    elif a.cmd == "template": cmd_template(a)
    else: return cmd_run(a)
    return 0


if __name__ == "__main__": sys.exit(main())
