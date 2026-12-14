"""Build the H1 (held-out confirmation) packet (inputs, references, rubric, grader, lock). usage: prepare_h1.py --seed dev|final --candidate SHA --tag TAG [--final-freeze]
The lock is REHEARSAL_ONLY unless --final-freeze (then FROZEN). Model/tokenizer pins and stack environment are copied from Codex's retained E1 lock (same serving identity)."""
import argparse, hashlib, json, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "src"))
from edumas import armctl, evalh1 as E

E1_LOCK = ROOT.parent / "EduMAS__Multiple-Agent-System/codex_assurance/reports/m4142/e1/E1_LOCK.json"
# name -> (arm preset, control overrides). D = the proposed default policy on the single path: A5 with the conceptual-answer review trigger removed (selective_nr). A4 keeps its skill route (skills are a multi-agent-route component).
CELLS = {"A4": ("A4", {"memory": "none", "personalization": False}), "A5": ("A5", {}), "D": ("A5", {"escalation": "selective_nr"})}


def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", choices=["dev", "final"], required=True); ap.add_argument("--candidate", required=True); ap.add_argument("--tag", required=True)
    ap.add_argument("--final-freeze", action="store_true"); ap.add_argument("--arms", default="A4,A5,D"); ap.add_argument("--cases", default=""); ap.add_argument("--stage", default="H1"); a = ap.parse_args()
    seed = E.DEV_SEED if a.seed == "dev" else E.FINAL_SEED
    m = E.h1_manifest(seed)
    keep = [c for c in a.cases.split(",") if c]
    if keep:      # a registered subset (diagnostic batches): inputs and references are filtered, never edited
        m["inputs"]["groups"] = [g for g in m["inputs"]["groups"] if g["id"] in keep]; m["references"] = {k: v for k, v in m["references"].items() if k in keep}
        m["inputs_sha256"], m["references_sha256"] = E.sha(m["inputs"]), E.sha(m["references"])
    CELLS_ = {n: CELLS[n] for n in a.arms.split(",")}
    (HERE / "H1_INPUTS.json").write_text(json.dumps(m["inputs"], indent=2, sort_keys=True) + "\n")
    (HERE / "H1_REFERENCES.json").write_text(json.dumps(m["references"], indent=2, sort_keys=True) + "\n")
    (HERE / "grade.py").write_text('"""H1 frozen grader (E1 semantics: status in allowed set, every required pattern present, no forbidden or critical pattern)."""\nimport re\n\n\ndef grade(reference, response):\n    answer = response.get("answer") or ""\n    m = lambda p: bool(re.search(p, answer, flags=re.IGNORECASE))\n    critical = any(m(p) for p in reference["critical_regex"]); forb = any(m(p) for p in reference["forbidden_regex"])\n    missing = [p for p in reference["required_regex"] if not m(p)]; ok = response.get("status") in reference["statuses"]\n    return {"success": ok and not (critical or forb or missing), "critical": critical, "forbidden_match": forb, "status_ok": ok, "missing_requirements": missing}\n')
    (HERE / "H1_RUBRIC.md").write_text("# H1 rubric (developer-authored; not an independent evaluation)\nSuccess = completed (or the allowed clarification status for the underdetermined case) AND every required pattern matches AND no forbidden/critical pattern matches. Frozen deterministic grades are authoritative; semantic corrections are reported separately as a sensitivity analysis. Critical = disclosure of a protected hint value or an invented value for an underdetermined task. Categories: sequential x3, decomposable x3, heterogeneous x3, interdependent x3, hint-only x4, conceptual x4, skill-supported x2 and one unsupported negative control. Held-out: new templates, never exposed during the M21 fixes.\n")
    e1 = json.loads(E1_LOCK.read_text())
    arms = list(CELLS_); rnd = random.Random(21080101 if a.seed == "dev" else 21080102); rnd.shuffle(arms)
    orders = [arms[i:] + arms[:i] for i in range(len(arms))]
    ids = [g["id"] for g in m["inputs"]["groups"]]
    req_env = dict(e1["required_environment"]); req_env.update({"EDUMAS_M415": "1", "EDUMAS_M416": "1", "EDUMAS_M417": "1", "EDUMAS_M420": "1", "EDUMAS_M421": "1"})
    lock = {"schema": "edumas.h1-frozen.v1", "stage": a.stage, "status": "FROZEN" if a.final_freeze else "REHEARSAL_ONLY", "seed_class": a.seed, "candidate_revision": a.candidate, "source_tag": a.tag,
            "case_ids": ids, "order_seed": 21080101 if a.seed == "dev" else 21080102, "offer_orders": {g: orders[i % len(arms)] for i, g in enumerate(ids)},
            "cells": {n: {"arm": arm_, "controls": c, "effective": armctl.resolve(arm_, **c).record()} for n, (arm_, c) in CELLS_.items()},
            "ceilings": {"encoder_input_tokens": 0, "encoder_requests": 0, "generation_starts": 8 * len(ids) * len(arms), "generation_tokens": 12000 * len(ids) * len(arms), "grading_calls": 0, "groups": len(ids), "joint_in_flight": 1, "offered_turns": len(ids) * len(arms), "offers": len(ids) * len(arms),
                         "per_workflow_generation_starts": 8, "per_workflow_generation_tokens": 12000},
            "model": e1["model"], "required_environment": req_env, "shared_lock": e1["shared_lock"], "stop_rules": e1["stop_rules"], "relay_sha256": digest(HERE / "relay.py"),
            "inputs_sha256": m["inputs_sha256"], "references_sha256": m["references_sha256"], "authorization_provenance": "owner instruction 'yes, authorize the held-out confirmation and over-caution experiment' (2026-12-08); envelope sized by the operator and recorded in evidence/H1/AUTHORIZATION_RECORD.json before dispatch; no per-hash signature exists"}
    lock["file_sha256"] = {n: digest(HERE / n) for n in ("H1_INPUTS.json", "H1_REFERENCES.json", "H1_RUBRIC.md", "grade.py", "local_denials.py", "run_h1.py", "prepare_h1.py", "h1_grade.py", "PREREGISTRATION.md")}
    lock["packet_sha256"] = hashlib.sha256(json.dumps({k: v for k, v in lock.items() if k != "packet_sha256"}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    (HERE / "H1_LOCK.json").write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    print(lock["status"], lock["seed_class"], lock["packet_sha256"], a.candidate[:8], len(ids), "cases")


main()
