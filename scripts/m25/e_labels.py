"""Parse labels_raw.txt (index-based, written by hand) into labels.json keyed by case id. Run once, before any extractor."""
import json, re
from fractions import Fraction
from pathlib import Path
D = Path(__file__).resolve().parents[2] / "data/edupersonal/m25e"
cases = json.loads((D / "local/cases.json").read_text()); lab = {c["id"]: {"attempt": [], "unsure": [], "confusion": False, "understood": False, "help": False, "preference": False} for c in cases}
F = {"C": "confusion", "U": "understood", "H": "help", "P": "preference"}; seen = set()
for line in (D / "labels_raw.txt").read_text().splitlines():
    if not line.strip() or line.startswith("#"): continue
    idx, *parts = line.split(); i = int(idx); assert i not in seen, i; seen.add(i); L = lab[cases[i]["id"]]
    for p in parts:
        if p in F: L[F[p]] = True
        else:
            k, v = p.split(":"); L["attempt" if k == "a" else "unsure"] = [round(float(Fraction(x)), 6) for x in v.split(",")]
(D / "labels.json").write_text(json.dumps(lab, indent=0) + "\n")
from collections import Counter
for split in ("dev", "test"):
    ids = [c["id"] for c in cases if c["split"] == split]
    print(split, len(ids), "messages with attempt:", sum(bool(lab[i]["attempt"]) for i in ids), "values:", sum(len(lab[i]["attempt"]) for i in ids), {k: sum(lab[i][k] for i in ids) for k in F.values()})
