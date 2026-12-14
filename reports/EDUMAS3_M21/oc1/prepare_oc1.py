"""Build the OC1 packet. usage: prepare_oc1.py --seed dev|final --candidate SHA --tag TAG [--final-freeze]. Providers/environment come from the retained M1 v5 lock (same serving identity)."""
import argparse, hashlib, json, random, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas import armctl, evaloc1 as E
M1_LOCK = ROOT.parent / "EduMAS_m43wt/reports/EDUMAS3_M19B/m1_v5/M1_LOCK.json"
# The proposed default policy on the single path (A5 with the conceptual-answer review trigger removed) + always-on hybrid memory, in a 2 x 2: clarify repair on/off x memory framing v1/v2.
_B = {"memory": "m43", "semantic_index": False, "escalation": "selective_nr"}
CELLS = {"oc_t0": ("A5", dict(_B)), "oc_t1": ("A5", {**_B, "clarify_repair": "off"}), "oc_t2": ("A5", {**_B, "clarify_repair": "off", "framing": "v2"}), "oc_t3": ("A5", {**_B, "framing": "v2"})}
STARTS, TOKENS, ENC_TURN = 8, 12000, 8
ENC_ARMS = set(CELLS)
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
ap = argparse.ArgumentParser(); ap.add_argument("--seed", choices=["dev", "final"], required=True); ap.add_argument("--candidate", required=True); ap.add_argument("--tag", required=True); ap.add_argument("--final-freeze", action="store_true"); a = ap.parse_args()
seed = E.DEV_SEED if a.seed == "dev" else E.FINAL_SEED; m = E.oc1_manifest(seed); groups = m["inputs"]["groups"]
(HERE / "OC1_INPUTS.json").write_text(json.dumps(m["inputs"], indent=2, sort_keys=True) + "\n"); (HERE / "OC1_REFERENCES.json").write_text(json.dumps(m["references"], indent=2, sort_keys=True) + "\n")
l1 = json.loads(M1_LOCK.read_text()); rnd = random.Random(seed + 2); prim = list(CELLS); orders = {}
for i, g in enumerate(groups):
    gid = g["id"]
    arms = list(CELLS)      # matched design: every treatment runs every episode and both controls
    rnd.shuffle(arms); k = i % len(arms); orders[gid] = arms[k:] + arms[:k]
turns = {c: sum(len(g["turns"]) for g in groups if c in orders[g["id"]]) for c in CELLS}
targets = {c: sum(1 for g in groups if c in orders[g["id"]]) for c in CELLS}; n_offers = sum(turns.values()); setup = n_offers - sum(targets.values())
items = sum(len(t.get("history") or []) for g in groups for c in orders[g["id"]] for t in g["turns"])
assert n_offers <= 120 and setup <= 80 and items <= 1000 and sum(targets.values()) <= 40, (n_offers, setup, items)
per_turn = {c: {"generation_starts": STARTS, "generation_tokens": TOKENS, "encoder_requests": ENC_TURN if c in ENC_ARMS else 0} for c in CELLS}
ENC_ARM = {c: 140 for c in CELLS}; ENC_TOK = {c: 30000 for c in CELLS}
per_arm = {c: {"generation_starts": STARTS * targets[c], "generation_tokens": TOKENS * targets[c], "encoder_requests": ENC_ARM.get(c, 0), "encoder_input_tokens": ENC_TOK.get(c, 0)} for c in CELLS}
ceil = {"encoder_input_tokens": 120000, "encoder_requests": 560, "generation_starts": 384, "generation_tokens": 576000, "grading_calls": 0, "groups": len(groups), "joint_in_flight": 1, "offered_turns": n_offers, "offers": n_offers,
        "per_workflow_generation_starts": 8, "per_workflow_generation_tokens": 12000, "ingested_interactions": 1000}
assert sum(v["generation_starts"] for v in per_arm.values()) <= ceil["generation_starts"] and sum(v["generation_tokens"] for v in per_arm.values()) <= ceil["generation_tokens"]
assert sum(v["encoder_requests"] for v in per_arm.values()) <= ceil["encoder_requests"] and sum(v["encoder_input_tokens"] for v in per_arm.values()) <= ceil["encoder_input_tokens"]
req_env = dict(l1["required_environment"]); req_env.update({"EDUMAS_M415": "1", "EDUMAS_M416": "1", "EDUMAS_M417": "1", "EDUMAS_M420": "1", "EDUMAS_M421": "1", "EDUMAS_EXPERIMENTAL_INGEST": "1"})
lock = {"schema": "edumas.oc1-frozen.v1", "stage": "OC1", "status": "FROZEN" if a.final_freeze else "REHEARSAL_ONLY", "seed_class": a.seed, "candidate_revision": a.candidate, "source_tag": a.tag, "case_ids": [g["id"] for g in groups],
        "order_seed": seed + 2, "offer_orders": orders, "probe_turns": {g["id"]: [len(g["turns"])] for g in groups}, "expected_namespaces": sum(len({t.get("lane", "main") for t in g["turns"]}) * len(orders[g["id"]]) for g in groups),
        "cells": {c: {"arm": arm, "controls": ctl, "effective": armctl.resolve(arm, **ctl).record()} for c, (arm, ctl) in CELLS.items()}, "per_turn": per_turn, "per_arm": per_arm, "ceilings": ceil,
        "providers": l1["providers"], "encoder_max_input_per_request": l1["encoder_max_input_per_request"], "generation_max_output": l1["generation_max_output"], "required_environment": req_env, "shared_lock": l1["shared_lock"],
        "stop_rules": l1["stop_rules"], "inputs_sha256": m["inputs_sha256"], "references_sha256": m["references_sha256"], "authorization_provenance": "owner instruction 'yes, authorize the held-out confirmation and over-caution experiment' (2026-12-08); envelope sized by the operator and recorded in evidence/OC1/AUTHORIZATION_RECORD.json before dispatch; no per-hash signature exists",
        "setup_offers": setup, "scored_target_offers": sum(targets.values()), "ingested_interactions": items}
lock["file_sha256"] = {n: digest(HERE / n) for n in ("OC1_INPUTS.json", "OC1_REFERENCES.json", "run_oc1.py", "relay.py", "scripted_provider.py", "local_denials.py", "prepare_oc1.py", "oc1_grade.py", "audit_long_history.py", "oc1_analyze.py", "PREREGISTRATION.md")}
lock["packet_sha256"] = hashlib.sha256(json.dumps({k: v for k, v in lock.items() if k != "packet_sha256"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
(HERE / ("OC1_LOCK.json" if a.final_freeze else "REHEARSAL_LOCK.json")).write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
print(lock["status"], a.seed, lock["packet_sha256"], a.candidate[:8], n_offers, "offers;", lock["scored_target_offers"], "targets;", setup, "setup;", items, "ingested; ns", lock["expected_namespaces"])
