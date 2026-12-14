"""M25 P0: copy the raw M24 evidence into a release-compatible bundle (evidence/m24/) with hashes. Never regenerates a result: it only copies bytes.
Build:  python scripts/m25/preserve_m24.py --atg-dir <dir holding the ATG review outputs>
Verify: python scripts/m25/preserve_m24.py --verify
Local absolute paths are replaced by <LOCAL>/ in the bundled copy; MANIFEST.json records the SHA-256 of both the original and the bundled bytes."""
import argparse, hashlib, json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = ROOT / "evidence/m24"
sha = lambda b: hashlib.sha256(b).hexdigest()
PATH_RE = re.compile(rb"(file://)?/mnt/bst/[A-Za-z0-9_./-]*?/My___Proj/")
ATG = ["M24C_REVIEW_RESPONSE.md", "M24L_BLIND_REVIEW_SUMMARY.md", "M24L_V2_BLIND_REVIEW_SUMMARY.md", "M24X_BLIND_REVIEW_SUMMARY.md", "M24X_REVIEW_RESPONSE.md", "M24_PROTOCOL_REVIEW.md",
       "M24_FINAL_ASSESSMENT.md", "M24_FINAL_INDEPENDENT_ASSESSMENT.md", "M24_FOLLOWUP_AUDIT_RESPONSE.md", "blind_review_judgments.json", "blind_review_v2_judgments.json", "blind_review_m24x_judgments.json"]
IDENT = {"m24d": ("scripts/m24d_live.py", None), "m24l": ("scripts/m24l_live.py", "data/edupersonal/m24l_frozen_params.json"), "m24x": ("scripts/m24x_live.py", "data/edupersonal/m24x_frozen_params.json")}

def identities():
    out = {}
    for camp, (script, frozen) in IDENT.items():
        s = json.loads((OUT / f"raw/{camp}/live.json").read_bytes())["summary"]; c = s["commit"]
        blob = lambda p: subprocess.run(["git", "show", f"{c}:{p}"], cwd=ROOT, capture_output=True, check=True).stdout
        rec = {"commit": c, "script": script, "script_sha256": s["script_sha256"], "script_matches_commit": sha(blob(script)) == s["script_sha256"], "model": s["model"]}
        if frozen: rec.update(frozen_params=frozen, frozen_params_sha256=s["frozen_params_sha256"], frozen_matches_commit=sha(blob(frozen)) == s["frozen_params_sha256"])
        out[camp] = rec
    return out

def build(atg_dir):
    files = []
    src = [(p, Path("raw") / p.relative_to(ROOT / "results/m24")) for p in sorted((ROOT / "results/m24").rglob("*")) if p.is_file() and p.suffix != ".lock"]
    src += [(Path(atg_dir) / n, Path("reviews") / n) for n in ATG]
    for s, rel in src:
        if not s.exists(): files.append({"path": str(rel), "status": "MISSING"}); continue
        raw = s.read_bytes(); pub = PATH_RE.sub(b"<LOCAL>/", raw); d = OUT / rel; d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists() and d.read_bytes() != pub: sys.exit(f"refusing to overwrite differing evidence: {rel}")
        d.write_bytes(pub); files.append({"path": str(rel), "bytes": len(pub), "sha256": sha(pub), "original_sha256": sha(raw), "redacted_paths": pub != raw})
    man = {"bundle": "m24-evidence", "identities": identities(), "files": files}
    (OUT / "MANIFEST.json").write_text(json.dumps(man, indent=1) + "\n"); return man

def verify():
    man = json.loads((OUT / "MANIFEST.json").read_text()); bad = []
    for f in man["files"]:
        p = OUT / f["path"]
        if f.get("status") == "MISSING": bad.append(("missing-at-build", f["path"]))
        elif not p.exists(): bad.append(("absent", f["path"]))
        elif sha(p.read_bytes()) != f["sha256"]: bad.append(("hash", f["path"]))
    if identities() != man["identities"]: bad.append(("identity", "identities"))
    bad += [("identity-mismatch", c) for c, r in man["identities"].items() if not r["script_matches_commit"] or r.get("frozen_matches_commit") is False]
    return man, bad

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--atg-dir"); ap.add_argument("--verify", action="store_true"); a = ap.parse_args()
    if not a.verify: build(a.atg_dir)
    man, bad = verify(); print(f"{len(man['files'])} files, {len(bad)} problems", bad[:10]); sys.exit(1 if bad else 0)
