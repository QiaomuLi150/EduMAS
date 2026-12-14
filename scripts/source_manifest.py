"""Deterministic source manifest: file-level SHA-256 for application-owned files (excludes secrets, caches, gold, codex_assurance)."""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
INCL = ["src", "scripts", "tests", "benchmarks", "pyproject.toml"] + ["data/concept_graph_v1.json"]

def build():
    files = {}
    for it in INCL:
        p = ROOT / it
        for f in ([p] if p.is_file() else sorted(p.rglob("*"))):
            if f.is_file() and "__pycache__" not in f.parts and f.suffix in (".py", ".json", ".toml"):
                files[str(f.relative_to(ROOT))] = hashlib.sha256(f.read_bytes()).hexdigest()
    return {"files": files, "tree_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()}

if __name__ == "__main__":
    m = build(); out = sys.argv[1] if len(sys.argv) > 1 else None
    if out: Path(out).write_text(json.dumps(m, indent=1))
    print(m["tree_sha256"])
