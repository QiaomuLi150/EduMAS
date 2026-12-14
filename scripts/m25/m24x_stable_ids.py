"""M25 P0: re-account M24-X by unique case identity. Reads the preserved rows; writes a derived mapping. The original live.json is not modified.
The operator emitted rows case-major (for case in cohort: for arm in ARMS), so row block i belongs to cohort case i; the hid of every row is checked against that."""
import json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m24x as X

def main(raw_dir=str(ROOT / "data/raw/mathdial")):
    d = json.loads((ROOT / "evidence/m24/raw/m24x/live.json").read_bytes()); H = X.load("test", 24, raw_dir); n = len(X.ARMS)
    assert len(d["rows"]) == len(H) * n, (len(d["rows"]), len(H))
    mapping, per = [], defaultdict(dict)
    for i, r in enumerate(d["rows"]):
        h = H[i // n]; assert r["hid"] == h["hid"] and r["arm"] == X.ARMS[i % n], (i, r["hid"], h["hid"])
        mapping.append({"row": i, "cid": h["cid"], "legacy_hid": r["hid"], "arm": r["arm"], "acceptable": bool(r["ok"] and r["acceptable"])}); per[r["arm"]][h["cid"]] = mapping[-1]["acceptable"]
    out = {"n_cases": len({m["cid"] for m in mapping}), "n_legacy_hids": len({m["legacy_hid"] for m in mapping}),
           "deterministic_acceptable_rate": {a: round(sum(v.values()) / len(v), 4) for a, v in sorted(per.items())}, "rows": mapping}
    p = ROOT / "evidence/m24/derived/m24x_stable_ids.json"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(out, indent=1) + "\n")
    print({k: v for k, v in out.items() if k != "rows"})

if __name__ == "__main__": main(*sys.argv[1:])
