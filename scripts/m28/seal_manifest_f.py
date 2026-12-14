"""Write reports/EDUMAS3_M28/SEAL_MANIFEST_M28F.json: the identity of the final M28-F candidate and the evidence it rests on.

    seal_manifest_f.py CODE_COMMIT TESTED_COMMIT TESTS.json --tag NAME --default p6|p9 [--dry] [--final]

CODE_COMMIT is the commit the manifest describes (the manifest is committed after it; the tag points at the commit that adds it, as for M28.1). TESTED_COMMIT is the revision the full test runs were made on.
Everything that can change behaviour (src, tests, scripts, configs, deploy, requirements, data, .github, pyproject.toml, docker-compose.yml) must be IDENTICAL between the two: only reports, evidence and
documentation may differ, so the test results describe the sealed code and not a neighbour of it. TESTS.json holds the recorded results, e.g.
  {"full_with_postgres_qdrant": {"commit": "...", "passed": 0, "skipped": 0, "deselected": 0, "xfailed": 0, "failed": 0, "log": "evidence/m28/f/ci_<rev>.txt", "run_by": "developer"},
   "clean_room_no_databases": {...}, "container": {"commit": "...", "result": "...", "evidence": "..."}}
--final refuses to write while an expected evidence file is missing; --dry prints and writes nothing. The historical seals are never touched."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sh = lambda *a: subprocess.run(a, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
CODE_PATHS = ["src", "tests", "scripts", "configs", "deploy", "requirements", "data", ".github", "pyproject.toml", "docker-compose.yml", ".dockerignore"]
CODE_FILES = ["configs/release.env", "data/courses.json", "src/edumas/edu/instruct.py", "src/edumas/edu/natural.py", "src/edumas/edu/policy.py", "src/edumas/edu/context.py", "src/edumas/service.py",
              "src/edumas/baselines.py", "src/edumas/bench/m28q.py", "scripts/m28/analyze_q.py", "scripts/m28/analyze_fd.py", "scripts/m28/run_q.py", "scripts/m28/q_blind_packet.py", "scripts/m28/meter.py"]
EVIDENCE = ["evidence/m28/fd/rows.jsonl", "evidence/m28/fd/analysis.json", "evidence/m28/fd/run_summary.json", "evidence/m28/fd/cases.json",
            "evidence/m28/q/rows.jsonl", "evidence/m28/q/judgments.json", "evidence/m28/q/blind_key.json", "evidence/m28/q/analysis.json", "evidence/m28/q/cases.json", "evidence/m28/q/run_summary.json",
            "evidence/m28/fr/browser.json", "evidence/m28/fr/recovery.json", "evidence/m28/fr/meter.json"]
DOCS = ["reports/EDUMAS3_M28/PROTOCOL_M28F.md", "reports/EDUMAS3_M28/OWNER_AUTHORIZATION_M28F.md", "reports/EDUMAS3_M28/DIRECT_EXPLANATION_DEFECT_REPORT.md", "reports/EDUMAS3_M28/FINAL_DEFECT_QUALIFICATION_RESULTS.md",
        "reports/EDUMAS3_M28/EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md", "reports/EDUMAS3_M28/M28F_FINAL_OWNER_REPORT.md", "reports/EDUMAS3_M28/FINAL_RELEASE_HANDOFF.md", "reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md"]


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("code"); ap.add_argument("tested"); ap.add_argument("tests"); ap.add_argument("--tag", required=True); ap.add_argument("--default", required=True, choices=["p6", "p9"])
    ap.add_argument("--dry", action="store_true"); ap.add_argument("--final", action="store_true"); A = ap.parse_args()
    code, tested = sh("git", "rev-parse", A.code), sh("git", "rev-parse", A.tested)
    changed = sh("git", "diff", "--name-only", tested, code, "--", *CODE_PATHS)
    assert not changed, f"the tested revision and the sealed code differ in files that can change behaviour:\n{changed}"
    assert sh("git", "status", "--porcelain", "--untracked-files=no") == "", "the tracked tree is not clean"
    tests = json.loads(Path(A.tests).read_text())
    files = CODE_FILES + EVIDENCE + DOCS + [str(p.relative_to(ROOT)) for p in sorted((ROOT / "evidence" / "m28" / "f").rglob("*")) if p.is_file()]
    missing = [f for f in files if not (ROOT / f).exists()]
    if A.final: assert not missing, f"expected files are missing: {missing}"
    tracked = set(sh("git", "ls-files").splitlines()); untracked = [f for f in files if (ROOT / f).exists() and f not in tracked]
    assert not untracked, f"listed files are not tracked: {untracked}"
    sys.path.insert(0, str(ROOT / "src")); from edumas.bench import m28q
    out = {"candidate": A.tag, "branch": sh("git", "rev-parse", "--abbrev-ref", "HEAD"), "base": {"tag": "candidate-edumas3-m28.1", "commit": sh("git", "rev-parse", "candidate-edumas3-m28.1^{commit}")},
           "also_preserved": {"candidate-edumas3-m28": sh("git", "rev-parse", "candidate-edumas3-m28^{commit}")},
           "code_commit": code, "src_tree": sh("git", "rev-parse", f"{code}:src"), "tested_commit": tested, "code_identical_to_tested": True,
           "defaults": {"EDUMAS_PEDAGOGY": A.default, "EDUMAS_ACADEMIC": "k0", "EDUMAS_ASSURANCE": "off", "courses": "data/courses.json"},
           "model_used_in_evaluation": "Qwen/Qwen3.8-27B-INT4", "tests": tests, "heldout_messages_sha256": {"Q": m28q.HELDOUT_SHA256, "FD_development_set": m28q.DIAG_SHA256},
           "missing_when_written": missing, "sha256": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in files if (ROOT / f).exists()}}
    text = json.dumps(out, indent=1) + "\n"
    if A.dry: print(text); return 0
    (ROOT / "reports" / "EDUMAS3_M28" / "SEAL_MANIFEST_M28F.json").write_text(text); print(f"wrote SEAL_MANIFEST_M28F.json: {len(out['sha256'])} files hashed, {len(missing)} missing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
