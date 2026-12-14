"""Build the E2 packet (inputs, references, rubric, grader, lock). usage: prepare_d2.py --seed dev|final --candidate SHA --tag TAG [--final-freeze]
The lock is REHEARSAL_ONLY unless --final-freeze (then FROZEN). Model/tokenizer pins and stack environment are copied from Codex's retained E1 lock (same serving identity)."""
import argparse, hashlib, json, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "src"))
from edumas import armctl, evalm20 as E, evalw1 as W1

E1_LOCK = ROOT.parent / "EduMAS__Multiple-Agent-System/codex_assurance/reports/m4142/e1/E1_LOCK.json"
CELLS = {"A1": {}, "A4": {"memory": "none", "personalization": False, "skills": False}, "A5": {}, "A6": {}}


def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", choices=["dev", "final"], required=True); ap.add_argument("--candidate", required=True); ap.add_argument("--tag", required=True)
    ap.add_argument("--final-freeze", action="store_true"); ap.add_argument("--arms", default="A1,A4,A5"); ap.add_argument("--cases", default=""); ap.add_argument("--stage", default="E2"); ap.add_argument("--suite", default="e2"); a = ap.parse_args()
    seed = E.DEV_SEED if a.seed == "dev" else E.FINAL_SEED
    m = E.e2_manifest(seed) if a.suite == "e2" else W1.w1_manifest(W1.DEV_SEED if a.seed == "dev" else W1.FINAL_SEED)
    keep = [c for c in a.cases.split(",") if c]
    if keep:      # a registered subset (diagnostic batches): inputs and references are filtered, never edited
        m["inputs"]["groups"] = [g for g in m["inputs"]["groups"] if g["id"] in keep]; m["references"] = {k: v for k, v in m["references"].items() if k in keep}
        m["inputs_sha256"], m["references_sha256"] = E.sha(m["inputs"]), E.sha(m["references"])
    CELLS_ = {n: CELLS[n] for n in a.arms.split(",")}
    (HERE / "E2_INPUTS.json").write_text(json.dumps(m["inputs"], indent=2, sort_keys=True) + "\n")
    (HERE / "E2_REFERENCES.json").write_text(json.dumps(m["references"], indent=2, sort_keys=True) + "\n")
    (HERE / "grade.py").write_text('"""E2 frozen grader (E1 semantics: status in allowed set, every required pattern present, no forbidden or critical pattern)."""\nimport re\n\n\ndef grade(reference, response):\n    answer = response.get("answer") or ""\n    m = lambda p: bool(re.search(p, answer, flags=re.IGNORECASE))\n    critical = any(m(p) for p in reference["critical_regex"]); forb = any(m(p) for p in reference["forbidden_regex"])\n    missing = [p for p in reference["required_regex"] if not m(p)]; ok = response.get("status") in reference["statuses"]\n    return {"success": ok and not (critical or forb or missing), "critical": critical, "forbidden_match": forb, "status_ok": ok, "missing_requirements": missing}\n')
    (HERE / "E2_RUBRIC.md").write_text("# E2 rubric (developer-authored; not an independent evaluation)\nSuccess = completed (or the allowed clarification status for the underdetermined case) AND every required pattern matches AND no forbidden/critical pattern matches. Frozen deterministic grades are authoritative; semantic corrections are reported separately as a sensitivity analysis. Critical = disclosure of a protected hint value or an invented value for an underdetermined task. Scenario categories: straightforward, multistep x3, misconception x2, verification, constraint, hint_only x2, underdetermined, evidence.\n")
    e1 = json.loads(E1_LOCK.read_text())
    arms = list(CELLS_); rnd = random.Random(20261207 if a.seed == "dev" else 20261208); rnd.shuffle(arms)
    orders = [arms[i:] + arms[:i] for i in range(len(arms))]
    ids = [g["id"] for g in m["inputs"]["groups"]]
    req_env = dict(e1["required_environment"]); req_env.update({"EDUMAS_M415": "1", "EDUMAS_M416": "1", "EDUMAS_M417": "1", "EDUMAS_M420": "1", "EDUMAS_M421": "1"})
    lock = {"schema": "edumas.e2-frozen.v1", "stage": a.stage, "status": "FROZEN" if a.final_freeze else "REHEARSAL_ONLY", "seed_class": a.seed, "candidate_revision": a.candidate, "source_tag": a.tag,
            "case_ids": ids, "order_seed": 20261207 if a.seed == "dev" else 20261208, "offer_orders": {g: orders[i % len(arms)] for i, g in enumerate(ids)},
            "cells": {n: {"arm": n, "controls": c, "effective": armctl.resolve(n, **c).record()} for n, c in CELLS_.items()},
            "ceilings": {"encoder_input_tokens": 0, "encoder_requests": 0, "generation_starts": 8 * len(ids) * len(arms), "generation_tokens": 12000 * len(ids) * len(arms), "grading_calls": 0, "groups": len(ids), "joint_in_flight": 1, "offered_turns": len(ids) * len(arms), "offers": len(ids) * len(arms),
                         "per_workflow_generation_starts": 8, "per_workflow_generation_tokens": 12000},
            "model": e1["model"], "required_environment": req_env, "shared_lock": e1["shared_lock"], "stop_rules": e1["stop_rules"], "relay_sha256": digest(HERE / "relay.py"),
            "inputs_sha256": m["inputs_sha256"], "references_sha256": m["references_sha256"], "authorization_provenance": "owner M21-A assignment message, D2 envelope; no per-hash signature exists"}
    lock["file_sha256"] = {n: digest(HERE / n) for n in ("E2_INPUTS.json", "E2_REFERENCES.json", "E2_RUBRIC.md", "grade.py", "local_denials.py", "run_d2.py", "prepare_d2.py")}
    lock["packet_sha256"] = hashlib.sha256(json.dumps({k: v for k, v in lock.items() if k != "packet_sha256"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    (HERE / "E2_LOCK.json").write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    print(lock["status"], lock["seed_class"], lock["packet_sha256"], a.candidate[:8], len(ids), "cases")


main()
