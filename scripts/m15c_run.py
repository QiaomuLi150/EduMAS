#!/usr/bin/env python
"""M15-C.1 operator CLI for a Stage Q / Stage R campaign (the same Runner the dry runs use). Re-running the SAME command resumes (campaign, lease and config lock live in the state file).
  m15c_run.py --stage Q --api URL --inputs INPUTS.json --out DIR --capture CAPTURE.jsonl --key RUNNER_KEY [--batch OPERATIONAL_BATCH.json] [--seed S] [--ttl-s N] [--offer-deadline-s 150]
              [--stop-after N] [--no-release-on-stop] [--protected-refs FILE]
Environment (same as the API process): EDUMAS_STATE_BACKEND/EDUMAS_POSTGRES_DSN/EDUMAS_PG_SCHEMA (the evaluation database), EDUMAS_CANDIDATE_ID or EDUMAS_SOURCE_REVISION (locked candidate identity).
Prints a JSON summary; exit code 0 = ran to completion or a recorded stop, 2 = configuration error."""
import argparse, json, os, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--stage", required=True, choices=["Q", "R"]); ap.add_argument("--api", required=True); ap.add_argument("--inputs", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--capture", required=True); ap.add_argument("--key", required=True); ap.add_argument("--batch", default=str(ROOT / "codex_assurance/reports/m15a2/OPERATIONAL_BATCH.json")); ap.add_argument("--seed", default="m15c-seed")
    ap.add_argument("--ttl-s", type=float, default=6 * 3600.0); ap.add_argument("--offer-deadline-s", type=float, default=150.0); ap.add_argument("--stop-after", type=int); ap.add_argument("--no-release-on-stop", action="store_true"); ap.add_argument("--protected-refs")
    ap.add_argument("--candidate-tag", default="candidate-edumas3-m15c"); ap.add_argument("--groups", nargs="*", help="restrict to these registered group ids (rehearsals; ceilings are recomputed for the subset)"); a = ap.parse_args()
    from edumas import armctl
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.evalharness import FileCapture, PER_OFFER, Runner, State, load_batch, plan, sha
    from edumas.storage import Repo
    revision = os.environ.get("EDUMAS_CANDIDATE_ID") or os.environ.get("EDUMAS_SOURCE_REVISION")
    if not revision: print("EDUMAS_CANDIDATE_ID or EDUMAS_SOURCE_REVISION required", file=sys.stderr); return 2
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); cfg = Config.load(); repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn); gov = Governor(repo, running_candidate=revision)
    batch = load_batch(a.batch); inputs = json.loads(Path(a.inputs).read_text()); pl = plan(batch, inputs, a.stage); state = State(out / "state.sqlite")
    if a.groups:
        from edumas.evalharness import ARMS, STARTUP_ENCODER_PROBES_Q, stage_ceilings
        pl["groups"] = [g for g in pl["groups"] if g["id"] in a.groups]; pl["ceilings"] = stage_ceilings({x: sum(len(g["turns"]) for g in pl["groups"]) for x in ARMS}, STARTUP_ENCODER_PROBES_Q if a.stage == "Q" else 0)
    cid, lease = state.meta("campaign"), state.meta("lease")
    if not cid:
        c = pl["ceilings"]; cid = f"m15c_{a.stage}_{uuid.uuid4().hex[:8]}"
        gov.create_campaign(cid, revision, c["generation_starts"], c["generation_tokens"], c["encoder_requests"], 2, PER_OFFER["generation_starts"], PER_OFFER["tokens"]); lease = gov.acquire_lease(cid, revision, "m15c-runner", ttl_s=10**6); state.set_meta("campaign", cid); state.set_meta("lease", lease)
    lock = {"schema": "m15c.lock.v1", "candidate_revision": revision, "candidate_tag": a.candidate_tag, "stage": a.stage, "ceilings": pl["ceilings"], "per_offer": PER_OFFER, "seed": a.seed, "arms": armctl.manifest()["arms"], "batch_sha256": sha(batch), "inputs_sha256": sha(pl["groups"]),
            "encoder_input_cap_env": os.environ.get("EDUMAS_ENCODER_INPUT_CAP"), "state_namespace": getattr(repo, "schema", None) or cfg.sqlite_path, "process_controls": {k: os.environ.get(k) for k in ("EDUMAS_SCALE_INDEXES", "EDUMAS_RETRIEVE_PUSHDOWN", "EDUMAS_SCHEDULING")}}
    refs = json.loads(Path(a.protected_refs).read_text()) if a.protected_refs else None
    r = Runner(api=a.api, gov=gov, repo=repo, campaign=cid, lease=lease, state=state, out=out, capture=FileCapture(a.capture), lock=lock, key=a.key, seed=a.seed, ticket_ttl_s=a.ttl_s, offer_deadline_s=a.offer_deadline_s,
               protected_refs=refs, stop_after_offers=a.stop_after, release_on_stop=not a.no_release_on_stop)
    (out / "config_lock.json").write_text(json.dumps(lock, indent=1, sort_keys=True)); summ = r.run(a.stage, pl["groups"]); (out / "summary.json").write_text(json.dumps(summ, indent=1, sort_keys=True, default=str)); print(json.dumps(summ, sort_keys=True, default=str)[:3000]); return 0


if __name__ == "__main__": sys.exit(main())
