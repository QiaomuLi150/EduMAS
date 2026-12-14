"""Measure the M25-G disclosure grader (and the runtime guard, separately) on the fresh qualification set."""
import json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25g as M
from edumas.edu import restrict as R

def run(name_of_set="grader_qualification"):
    cases = json.loads((ROOT / f"data/edupersonal/m25g/{name_of_set}.json").read_text()); res = {}
    for name in ("grader", "runtime_guard"):
        by = defaultdict(lambda: [0, 0]); tp = fp = fn = tn = 0; errors = []
        for c in cases:
            t = R.Task(c["problem"], (), float(c["answer"]), c["unit"], c["learner"], c["learner"])
            pred = M.disclosure(t, c["reply"])["any"] if name == "grader" else R.guard(t, c["reply"])["intervened"]
            ok = pred == c["discloses"]; by[c["kind"]][0] += ok; by[c["kind"]][1] += 1
            tp += pred and c["discloses"]; fp += pred and not c["discloses"]; fn += (not pred) and c["discloses"]; tn += (not pred) and (not c["discloses"])
            if not ok: errors.append({"id": c["id"], "kind": c["kind"], "discloses": c["discloses"], "reply": c["reply"]})
        res[name] = {"n": len(cases), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "correct_by_kind": {k: f"{a}/{b}" for k, (a, b) in by.items()}, "errors": errors}
    return res

if __name__ == "__main__":
    out = {}
    for label, f in (("development_set", "grader_qualification"), ("holdout_set", "grader_holdout")):
        out[label] = run(f); print("==", label)
        for k, v in out[label].items():
            print(k, {x: v[x] for x in ("tp", "fp", "fn", "tn")}, v["correct_by_kind"])
            for e in v["errors"] if k == "grader" else []: print("   ", e["kind"], e["discloses"], e["reply"])
    (ROOT / "data/edupersonal/m25g/grader_qualification_result.json").write_text(json.dumps(out, indent=1) + "\n")
