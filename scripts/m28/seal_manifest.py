"""Write reports/EDUMAS3_M28/SEAL_MANIFEST.json: the identity of the final candidate (code commit, src tree, hashes of the evidence its decisions rest on).

    seal_manifest.py CODE_COMMIT TESTED_COMMIT FULL_PASSED FULL_SKIPPED FULL_DESELECTED [CLEAN_PASSED CLEAN_SKIPPED CLEAN_DESELECTED CLEAN_COMMIT]
TESTED_COMMIT is the commit the full run (with PostgreSQL) was made on; its `src` tree must equal CODE_COMMIT's.
The manifest is committed after CODE_COMMIT; the tag points at the commit that adds it."""
from __future__ import annotations
import hashlib, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sh = lambda *a: subprocess.run(a, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
code, tested, fp, fs, fd = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
assert sh("git", "rev-parse", f"{tested}:src") == sh("git", "rev-parse", f"{code}:src"), "the tested commit and the code commit have different src trees"
FILES = ["configs/release.env", "data/courses.json", "data/edu_mechanics_v1.json", "data/edu_calculus_v1.json", "src/edumas/edu/instruct.py", "src/edumas/bench/m28i.py", "src/edumas/bench/m28p.py",
         "evidence/m28/p/analysis.json", "evidence/m28/p/judgments_redacted.json", "evidence/m28/i/analysis.json", "evidence/m28/i/judgments.json", "evidence/m28/i/blind_key.json",
         "evidence/m28/i/rows_redacted.jsonl", "evidence/m28/r/browser_real.json", "evidence/m28/r/transcript.json", "evidence/m28/d/recovery.json", "reports/EDUMAS3_M28/PROTOCOL_M28P.md", "reports/EDUMAS3_M28/PROTOCOL_M28I.md",
         "reports/EDUMAS3_M28/OWNER_AUTHORIZATION.md"]
out = {"candidate": "candidate-edumas3-m28", "branch": "edumas3-m28", "reference": {"tag": "candidate-edumas3-m27", "commit": sh("git", "rev-parse", "candidate-edumas3-m27^{commit}")},
       "code_commit": sh("git", "rev-parse", code), "src_tree": sh("git", "rev-parse", f"{code}:src"),
       "defaults": {"EDUMAS_PEDAGOGY": "p3", "EDUMAS_ACADEMIC": "k0", "EDUMAS_ASSURANCE": "off", "EDUMAS_QUESTION_FIRST": "follows EDUMAS_PEDAGOGY", "courses": "data/courses.json"},
       "model_used_in_evaluation": "Qwen/Qwen3.8-27B-INT4",
       "tests": {"full_with_postgres": {"commit": sh("git", "rev-parse", "--short", tested), "src_tree_equals_code_commit": True, "passed": fp, "skipped": fs, "deselected": fd}},
       "heldout_messages_sha256": "1a9c910993b94ad3f03114c34e793012b19691ff1085b598e7e28d3e42894e84",
       "decisions": {"selection_P": "P3 selected by the preregistered rule", "confirmation_I": "all eight gates passed; E (p3) is the default", "browser_R": "22/22 mechanics", "recovery_D": "4/4 real-model cases at the default", "open_weaknesses": "chat, wrong-answer feedback and style following, causes in FINAL_EDUCATIONAL_EVALUATION.md; not fixed"},
       "sha256": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in FILES}}
if len(sys.argv) > 6: out["tests"]["exported_copy_no_databases"] = {"commit": sys.argv[9][:7], "passed": int(sys.argv[6]), "skipped": int(sys.argv[7]), "deselected": int(sys.argv[8])}
(ROOT / "reports/EDUMAS3_M28/SEAL_MANIFEST.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1)[:600])
