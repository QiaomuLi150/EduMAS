"""Rules-only check of the M26 value fix, no model. 'unused' = test messages not in the M25-E live sample or the M26 live check, plus the dev split; 'used' = the 137 the errors were found on (not independent)."""
import json, subprocess, sys, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/m26")]
from edumas.bench import m25e as E
from edumas.edu import extract_hybrid as H, live_extract as NEW
import extract_check as X
OLD = types.ModuleType("edumas.edu.live_extract_old"); OLD.__package__ = "edumas.edu"; sys.modules[OLD.__name__] = OLD
exec(subprocess.run(["git", "show", "c720393:src/edumas/edu/live_extract.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout, OLD.__dict__)

test = E.load("test"); ran = {json.loads(l)["case"] for l in (ROOT / "results/m26/extract_check/rows.jsonl").read_text().splitlines()}; used = [c for c in test if c["id"] in ran]; assert len(used) == 137; skip = {c["id"] for c in used} | {c["id"] for c in E.live_sample(test)}
sets = {"unused": [c for c in test if c["id"] not in skip] + E.load("dev"), "used": used}
out = {}
for name, cases in sets.items():
    out[name] = {"messages": len(cases)}
    for label, mod in (("before", OLD), ("after", NEW)):
        ss = []
        for c in cases:
            got, _ = mod._from_rules(H._curriculum_with_external_exercise(c["context"]), c["message"], X.pend, [])
            ss.append(E.score_one({**H.empty(), "attempts": [a["answer"] for a in got]}, c["label"]))
        m = E.aggregate(ss); out[name][label] = {"correct": m["tp"], "wrong": m["fp"], "missed": m["fn"], "precision": m["precision"], "recall": m["recall"]}
(ROOT / "evidence/m26/rules_fix_check.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1))
