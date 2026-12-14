"""Build the C1 packet. usage: prepare_c1.py --seed dev|final --candidate SHA --tag TAG [--final-freeze]. Providers/environment come from the retained M1 v5 lock (same serving identity)."""
import argparse, hashlib, json, random, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas import armctl, evalc1 as E
M1_LOCK = ROOT.parent / "EduMAS_m43wt/reports/EDUMAS3_M19B/m1_v5/M1_LOCK.json"
CELLS = {"m1": ("A5", {"memory": "m1", "semantic_index": False}), "m2plus": ("A5", {"memory": "m2plus", "semantic_index": True}), "m43": ("A5", {"memory": "m43", "semantic_index": False}),
         "ma": ("A5", {"memory": "ma", "semantic_index": False}), "none": ("A5", {"memory": "none"})}
STARTS, TOKENS, ENC_TURN = 8, 12000, 8
ENC_ARMS = {"m2plus", "m43", "ma"}
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
ap = argparse.ArgumentParser(); ap.add_argument("--seed", choices=["dev", "final"], required=True); ap.add_argument("--candidate", required=True); ap.add_argument("--tag", required=True); ap.add_argument("--final-freeze", action="store_true"); a = ap.parse_args()
seed = E.DEV_SEED if a.seed == "dev" else E.FINAL_SEED; m = E.c1_manifest(seed); groups = m["inputs"]["groups"]
(HERE / "C1_INPUTS.json").write_text(json.dumps(m["inputs"], indent=2, sort_keys=True) + "\n"); (HERE / "C1_REFERENCES.json").write_text(json.dumps(m["references"], indent=2, sort_keys=True) + "\n")
l1 = json.loads(M1_LOCK.read_text()); rnd = random.Random(seed + 2); prim = ["m1", "m2plus", "m43", "ma"]; orders = {}
for i, g in enumerate(groups):
    gid = g["id"]
    if gid == "C1-09": arms = ["m2plus", "m43"]
    elif gid == "C1-10": arms = ["m43"]
    else: arms = prim + (["none"] if gid == "C1-02" else [])
    rnd.shuffle(arms); k = i % len(arms); orders[gid] = arms[k:] + arms[:k]
turns = {c: sum(len(g["turns"]) for g in groups if c in orders[g["id"]]) for c in CELLS}
targets = {c: sum(1 for g in groups if c in orders[g["id"]]) for c in CELLS}; n_offers = sum(turns.values()); setup = n_offers - sum(targets.values())
items = sum(len(t.get("history") or []) for g in groups for c in orders[g["id"]] if c != "none" for t in g["turns"])
assert n_offers <= 108 and setup <= 72 and items <= 1000 and sum(targets.values()) <= 36, (n_offers, setup, items)
per_turn = {c: {"generation_starts": STARTS, "generation_tokens": TOKENS, "encoder_requests": ENC_TURN if c in ENC_ARMS else 0} for c in CELLS}
ENC_ARM = {"m2plus": 120, "m43": 135, "ma": 110}; ENC_TOK = {"m2plus": 28000, "m43": 32000, "ma": 28000}
per_arm = {c: {"generation_starts": STARTS * targets[c], "generation_tokens": TOKENS * targets[c], "encoder_requests": ENC_ARM.get(c, 0), "encoder_input_tokens": ENC_TOK.get(c, 0)} for c in CELLS}
ceil = {"encoder_input_tokens": 96000, "encoder_requests": 384, "generation_starts": 512, "generation_tokens": 768000, "grading_calls": 0, "groups": len(groups), "joint_in_flight": 1, "offered_turns": n_offers, "offers": n_offers,
        "per_workflow_generation_starts": 8, "per_workflow_generation_tokens": 12000, "ingested_interactions": 1000}
assert sum(v["generation_starts"] for v in per_arm.values()) <= ceil["generation_starts"] and sum(v["generation_tokens"] for v in per_arm.values()) <= ceil["generation_tokens"]
assert sum(v["encoder_requests"] for v in per_arm.values()) <= ceil["encoder_requests"] and sum(v["encoder_input_tokens"] for v in per_arm.values()) <= ceil["encoder_input_tokens"]
req_env = dict(l1["required_environment"]); req_env.update({"EDUMAS_M415": "1", "EDUMAS_M416": "1", "EDUMAS_M417": "1", "EDUMAS_M420": "1", "EDUMAS_M421": "1", "EDUMAS_EXPERIMENTAL_INGEST": "1"})
lock = {"schema": "edumas.c1-frozen.v1", "stage": "C1", "status": "FROZEN" if a.final_freeze else "REHEARSAL_ONLY", "seed_class": a.seed, "candidate_revision": a.candidate, "source_tag": a.tag, "case_ids": [g["id"] for g in groups],
        "order_seed": seed + 2, "offer_orders": orders, "probe_turns": {g["id"]: [len(g["turns"])] for g in groups}, "expected_namespaces": sum(len({t.get("lane", "main") for t in g["turns"]}) * len(orders[g["id"]]) for g in groups),
        "cells": {c: {"arm": arm, "controls": ctl, "effective": armctl.resolve(arm, **ctl).record()} for c, (arm, ctl) in CELLS.items()}, "per_turn": per_turn, "per_arm": per_arm, "ceilings": ceil,
        "providers": l1["providers"], "encoder_max_input_per_request": l1["encoder_max_input_per_request"], "generation_max_output": l1["generation_max_output"], "required_environment": req_env, "shared_lock": l1["shared_lock"],
        "stop_rules": l1["stop_rules"], "inputs_sha256": m["inputs_sha256"], "references_sha256": m["references_sha256"], "authorization_provenance": "owner M21-A assignment message, C1 envelope; no per-hash signature exists",
        "setup_offers": setup, "scored_target_offers": sum(targets.values()), "ingested_interactions": items}
lock["file_sha256"] = {n: digest(HERE / n) for n in ("C1_INPUTS.json", "C1_REFERENCES.json", "run_c1.py", "relay.py", "scripted_provider.py", "local_denials.py", "prepare_c1.py", "c1_grade.py", "audit_long_history.py")} if (HERE / "audit_long_history.py").exists() else {n: digest(HERE / n) for n in ("C1_INPUTS.json", "C1_REFERENCES.json", "run_c1.py", "relay.py", "scripted_provider.py", "local_denials.py", "prepare_c1.py", "c1_grade.py")}
lock["packet_sha256"] = hashlib.sha256(json.dumps({k: v for k, v in lock.items() if k != "packet_sha256"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
(HERE / ("C1_LOCK.json" if a.final_freeze else "REHEARSAL_LOCK.json")).write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
print(lock["status"], a.seed, lock["packet_sha256"], a.candidate[:8], n_offers, "offers;", lock["scored_target_offers"], "targets;", setup, "setup;", items, "ingested; ns", lock["expected_namespaces"])
