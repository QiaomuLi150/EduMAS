"""Build runtime/evaluator-separated DEV and frozen task files with pinned revisions and hashed manifests."""
import hashlib, json, random, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from benchmarks.graders import nums

SEED = 20261126
RAW = ROOT / "data/raw"; OUT = ROOT / "data/eval"
REV = {"scibench": "93931252bc1b71d495e67390235940643d926958", "mathdial": "acc3878459e0bd8c04ab840056572f0b8b1abe1f"}
LIC = {"scibench": "MIT (dataset card)", "mathdial": "CC-BY-4.0 (dataset card)"}
sh = lambda s: hashlib.sha256(s.encode()).hexdigest()[:16]

def scibench():
    rows = []
    for f in ["fund", "class", "diff", "atkins", "calculus"]:
        p = RAW / "scibench" / f"{f}.json"
        if not p.exists(): continue
        for i, r in enumerate(json.load(open(p))):
            try: gold = float(str(r["answer_number"]).replace(",", ""))
            except Exception: continue
            t = r["problem_text"].strip()
            if re.search(r"fig(ure|\.)|\\includegraphics|table|http", t, re.I) or len(t) > 900 or len(t) < 40: continue
            unit = (r.get("unit") or "").strip()
            text = t + (f" Give the final numeric answer in {unit}." if unit and unit != "$" else " Give the final numeric answer.")
            rows.append({"task_id": f"sci_{f}_{i}", "group": sh(t), "source": f"scibench/{f}", "text": text, "gold": gold, "unit": unit})
    return rows

def mathdial(split):
    rows, seen = [], set()
    for line in open(RAW / "mathdial" / f"{split}.jsonl"):
        r = json.loads(line)
        if r["qid"] in seen: continue
        gt = nums(r["ground_truth"].split("\n")[-1]) or nums(r["ground_truth"])
        stu = nums(r["student_incorrect_solution"].split("\n")[-1])
        if not gt or not stu or abs(gt[-1] - stu[-1]) < 1e-9: continue
        seen.add(r["qid"])
        rows.append({"task_id": f"md_{r['qid']}", "group": str(r["qid"]), "source": "mathdial/" + split,
                     "text": r["question"].strip(), "attempt": r["student_incorrect_solution"].strip(), "gold": gt[-1],
                     "label": r.get("teacher_described_confusion"), "profile": r.get("student_profile")})
    return rows

def split(rows, n, rng, strat=None):
    rows = sorted(rows, key=lambda r: r["task_id"]); rng.shuffle(rows)
    if strat:
        by = {}
        for r in rows: by.setdefault(r["source"], []).append(r)
        out, k = [], 0
        keys = sorted(by)
        while len(out) < n and any(by.values()):
            s = keys[k % len(keys)]; k += 1
            if by[s]: out.append(by[s].pop())
        return out
    return rows[:n]

def main():
    rng = random.Random(SEED)
    sci = scibench()
    sci_dev = split(sci, 12, rng, True)
    used = {r["group"] for r in sci_dev}
    sci_fro = split([r for r in sci if r["group"] not in used], 24, rng, True)
    md_train = mathdial("train"); md_test = mathdial("test")
    md_dev = split(md_train, 12, rng); md_fro = split(md_test, 24, rng)
    sets = {"dev": sci_dev + md_dev, "frozen": sci_fro + md_fro}
    manifest = {"seed": SEED, "revisions": REV, "licenses": LIC, "eligible": {"scibench": len(sci), "mathdial_train": len(md_train), "mathdial_test": len(md_test)}, "files": {}}
    for name, rows in sets.items():
        rt, gd = [], []
        for r in rows:
            if r["source"].startswith("scibench"):
                rt.append({"task_id": r["task_id"], "family": "solve", "text": r["text"], "student_attempt": None, "intent": "solve", "constraint": "none"})
            else:
                rt.append({"task_id": r["task_id"], "family": "tutor", "text": r["text"], "student_attempt": r["attempt"],
                           "intent": "hint", "constraint": "hint_only", "derived": "hint request derived from MathDial problem + visible incorrect solution"})
            gd.append({"task_id": r["task_id"], "group": r["group"], "source": r["source"], "gold_number": r["gold"], "label": r.get("label"), "unit": r.get("unit")})
        for kind, data in (("runtime", rt), ("gold", gd)):
            p = OUT / f"{name}_{kind}.jsonl"
            p.write_text("\n".join(json.dumps(x, sort_keys=True) for x in data) + "\n")
            manifest["files"][p.name] = {"n": len(data), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    manifest["task_ids"] = {k: [r["task_id"] for r in v] for k, v in sets.items()}
    manifest["groups_disjoint"] = not ({r["group"] for r in sets["dev"]} & {r["group"] for r in sets["frozen"]})
    manifest["exclusions"] = "SciBench: non-numeric answers, figure/table/url refs, length<40 or >900 chars; MathDial: duplicate qid, no parsable numeric answer, or student solution already correct"
    (OUT / "dataset_manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps({k: v for k, v in manifest.items() if k != "task_ids"}, indent=1))
main()
