"""Build a publishable copy of the project WITHOUT the git history, from an explicit INCLUDE list (an exclude list missed benchmark copies and a committed virtualenv).

    python scripts/m27/release_export.py OUTPUT_DIR          # OUTPUT_DIR must not exist

Steps: copy the listed tracked files at HEAD; replace this machine's paths with placeholders; drop any file in which the scanner still finds benchmark text, a secret,
an e-mail address or a database; write RELEASE_MANIFEST.json. Publishing and choosing a licence are the owner's decisions; this script does neither."""
from __future__ import annotations
import hashlib, importlib.util, json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]

INCLUDE = [r"src/.*\.py", r"benchmarks/graders\.py", r"tests/.*", r"scripts/.*", r"demo/tutor/[^/]+", r"deploy/.*", r"db/.*", r"configs/[^/]+\.env", r"requirements/.*", r"\.github/.*", r"docs/.*",
           r"pyproject\.toml", r"README\.md", r"docker-compose\.yml", r"\.env\.example", r"\.dockerignore", r"\.gitignore",
           r"data/(?:concept_graph_v1|courses|courses_experimental|edu_mechanics_v1|edu_calculus_v1|edu_linalg_v0|course_curation_linalg_v1|course_ref_linalg_v1|corpus_manifest_v1|edu_natural_v1|edu_natural_cases_[a-z0-9]+)\.json",
           r"reports/EDUMAS3_M26F/.*", r"reports/EDUMAS3_M27/.*", r"evidence/m27/.*", r"evidence/m26f/.*"]
PATHS = [(re.compile(r"<repo>"), "<repo>"), (re.compile(r"<review-folder>"), "<review-folder>"),
         (re.compile(r"/tmp/claude-\d+/\S*?scratchpad"), "<scratch>"), (re.compile(r"<home>"), "<home>"), (re.compile(r"/mnt/bst/[A-Za-z0-9_/]+"), "<storage>"), (re.compile(r"<"), "<")]
BLOCKING = ("scibench", "mathdial_mrbench", "secret", "email", "database_file")


def main():
    out = Path(sys.argv[1]).resolve(); assert not out.exists(), "choose a new directory"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    chosen = [f for f in tracked if any(re.fullmatch(p, f) for p in INCLUDE) and "__pycache__" not in f]
    out.mkdir(parents=True)
    for f in chosen:
        data = subprocess.run(["git", "show", f"HEAD:{f}"], cwd=ROOT, capture_output=True, check=True).stdout
        try:
            text = data.decode()
            for rx, sub in PATHS: text = rx.sub(sub, text)
            data = text.encode()
        except UnicodeDecodeError: pass
        (out / f).parent.mkdir(parents=True, exist_ok=True); (out / f).write_bytes(data)
    spec = importlib.util.spec_from_file_location("release_scan", ROOT / "scripts" / "m27" / "release_scan.py"); scan = importlib.util.module_from_spec(spec); spec.loader.exec_module(scan)
    found = scan.scan([(str(p.relative_to(out)), p) for p in out.rglob("*") if p.is_file()])
    dropped = {}
    for kind in BLOCKING:
        for name, n in found[kind]:
            # the scanner and its tests necessarily contain the patterns they look for
            if name in ("scripts/m27/release_scan.py", "scripts/m27/release_export.py"): continue
            if (out / name).exists(): (out / name).unlink(); dropped.setdefault(name, []).append(f"{kind}:{n}")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    manifest = {"source_commit": head, "files": len(files), "bytes": sum(p.stat().st_size for p in files), "dropped_by_scan": dropped,
                "remaining_findings": {k: found[k] for k in ("textbook", "machine_path")}, "licence": "NOT CHOSEN: the owner must add one before any publication",
                "sha256": {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in files}}
    (out / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps({k: v for k, v in manifest.items() if k != "sha256"}, indent=1))


if __name__ == "__main__":
    main()
