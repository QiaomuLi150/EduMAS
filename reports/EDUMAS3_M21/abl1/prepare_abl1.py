"""Build the ABL1 packet. usage: prepare_abl1.py --seed dev|final --candidate SHA --tag TAG [--final-freeze]. Providers/environment from the retained M1 v5 lock (same serving identity)."""
import argparse, hashlib, json, random, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas import armctl, evalabl1 as E
M1_LOCK = ROOT.parent / "EduMAS_m43wt/reports/EDUMAS3_M19B/m1_v5/M1_LOCK.json"
NOMEM = {"memory": "none", "personalization": False}
CELLS = {"a4_skill": ("A4", {**NOMEM, "skills": True}), "a4_noskill": ("A4", {**NOMEM, "skills": False}), "a5": ("A5", {}), "a6": ("A6", {}),
         "rv_on": ("A5", {"memory": "m43", "semantic_index": False}), "rv_off": ("A5", {"memory": "m43", "semantic_index": False, "escalation": "selective_nr"})}
STARTS, TOKENS = 8, 12000
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
ap = argparse.ArgumentParser(); ap.add_argument("--seed", choices=["dev", "final"], required=True); ap.add_argument("--candidate", required=True); ap.add_argument("--tag", required=True); ap.add_argument("--final-freeze", action="store_true"); a = ap.parse_args()
seed = E.DEV_SEED if a.seed == "dev" else E.FINAL_SEED; m = E.abl1_manifest(seed); groups = m["inputs"]["groups"]
(HERE / "ABL1_INPUTS.json").write_text(json.dumps(m["inputs"], indent=2, sort_keys=True) + "\n"); (HERE / "ABL1_REFERENCES.json").write_text(json.dumps(m["references"], indent=2, sort_keys=True) + "\n")
l1 = json.loads(M1_LOCK.read_text()); rnd = random.Random(seed + 2); orders = {}; k = 0
for g in groups:
    gid = g["id"]
    if gid.endswith("i"): orders[gid] = ["rv_on"]; continue
    arms = ["rv_on", "rv_off"] if gid.startswith("ABL-R") else (["a4_skill", "a4_noskill"] if gid.startswith("ABL-S") else ["a5", "a6"])
    rnd.shuffle(arms); orders[gid] = arms[k % 2:] + arms[:k % 2]; k += 1
turns = {c: sum(len(g["turns"]) for g in groups if c in orders[g["id"]]) for c in CELLS}
targets = {c: sum(1 for g in groups if c in orders[g["id"]] and not g["id"].endswith("i")) for c in CELLS}; n_offers = sum(turns.values()); setup = sum(1 for g in groups if g["id"].endswith("i"))
assert n_offers <= 24, n_offers
ENC = {"rv_on": (50, 12000), "rv_off": (14, 4000)}
per_turn = {c: {"generation_starts": STARTS, "generation_tokens": TOKENS, "encoder_requests": 12 if c.startswith("rv") else 0} for c in CELLS}
per_arm = {c: {"generation_starts": STARTS * max(1, targets[c]), "generation_tokens": TOKENS * max(1, targets[c]), "encoder_requests": ENC.get(c, (0, 0))[0], "encoder_input_tokens": ENC.get(c, (0, 0))[1]} for c in CELLS}
ceil = {"encoder_input_tokens": 16000, "encoder_requests": 64, "generation_starts": 192, "generation_tokens": 288000, "grading_calls": 0, "groups": len(groups), "joint_in_flight": 1, "offered_turns": n_offers, "offers": n_offers,
        "per_workflow_generation_starts": 8, "per_workflow_generation_tokens": 12000}
assert sum(v["generation_starts"] for v in per_arm.values()) <= ceil["generation_starts"] and sum(v["generation_tokens"] for v in per_arm.values()) <= ceil["generation_tokens"]
assert sum(v["encoder_requests"] for v in per_arm.values()) <= ceil["encoder_requests"] and sum(v["encoder_input_tokens"] for v in per_arm.values()) <= ceil["encoder_input_tokens"]
ns = {g.get("ns_key") or (g["id"], c) for g in groups for c in orders[g["id"]]}
req_env = dict(l1["required_environment"]); req_env.update({"EDUMAS_M415": "1", "EDUMAS_M416": "1", "EDUMAS_M417": "1", "EDUMAS_M420": "1", "EDUMAS_M421": "1", "EDUMAS_EXPERIMENTAL_INGEST": "1"})
lock = {"schema": "edumas.abl1-frozen.v1", "stage": "ABL1", "status": "FROZEN" if a.final_freeze else "REHEARSAL_ONLY", "seed_class": a.seed, "candidate_revision": a.candidate, "source_tag": a.tag, "case_ids": [g["id"] for g in groups],
        "order_seed": seed + 2, "offer_orders": orders, "probe_turns": {g["id"]: ([] if g["id"].endswith("i") else [len(g["turns"])]) for g in groups}, "expected_namespaces": len(ns),
        "cells": {c: {"arm": arm, "controls": ctl, "effective": armctl.resolve(arm, **ctl).record()} for c, (arm, ctl) in CELLS.items()}, "per_turn": per_turn, "per_arm": per_arm, "ceilings": ceil,
        "providers": l1["providers"], "encoder_max_input_per_request": l1["encoder_max_input_per_request"], "generation_max_output": l1["generation_max_output"], "required_environment": req_env, "shared_lock": l1["shared_lock"],
        "stop_rules": l1["stop_rules"], "inputs_sha256": m["inputs_sha256"], "references_sha256": m["references_sha256"], "authorization_provenance": "owner M21-A assignment message, ABL1 envelope; user instruction 'try to finish all you could'; no per-hash signature exists",
        "setup_offers": setup, "scored_target_offers": sum(targets.values())}
names = ("ABL1_INPUTS.json", "ABL1_REFERENCES.json", "run_abl1.py", "relay.py", "scripted_provider.py", "local_denials.py", "prepare_abl1.py", "abl1_grade.py")
lock["file_sha256"] = {n: digest(HERE / n) for n in names}
lock["packet_sha256"] = hashlib.sha256(json.dumps({k_: v for k_, v in lock.items() if k_ != "packet_sha256"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
(HERE / ("ABL1_LOCK.json" if a.final_freeze else "REHEARSAL_LOCK.json")).write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
print(lock["status"], a.seed, lock["packet_sha256"], a.candidate[:8], n_offers, "offers;", lock["scored_target_offers"], "targets;", setup, "setup; ns", len(ns))
