"""Write reports/EDUMAS3_M28/SEAL_MANIFEST_M281.json: the identity of the M28.1 candidate (p6 default).

    seal_manifest_m281.py CODE_COMMIT TESTED_COMMIT FULL_PASSED FULL_SKIPPED FULL_DESELECTED [CLEAN_PASSED CLEAN_SKIPPED CLEAN_DESELECTED CLEAN_COMMIT]
TESTED_COMMIT's `src` tree must equal CODE_COMMIT's. The manifest is committed after CODE_COMMIT; the tag points at the commit that adds it."""
from __future__ import annotations
import hashlib, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sh = lambda *a: subprocess.run(a, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
code, tested, fp, fs, fd = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
assert sh("git", "rev-parse", f"{tested}:src") == sh("git", "rev-parse", f"{code}:src"), "the tested commit and the code commit have different src trees"
FILES = ["configs/release.env", "data/courses.json", "src/edumas/edu/instruct.py", "src/edumas/edu/natural.py", "src/edumas/edu/policy.py", "src/edumas/edu/context.py", "src/edumas/service.py",
         "src/edumas/bench/m28k.py", "src/edumas/bench/m28l.py", "src/edumas/bench/m28m.py"]
for x in "klm": FILES += [f"evidence/m28/{x}/analysis.json", f"evidence/m28/{x}/judgments.json", f"evidence/m28/{x}/blind_key.json", f"evidence/m28/{x}/rows.jsonl", f"reports/EDUMAS3_M28/PROTOCOL_M28{x.upper()}.md"]
FILES += ["reports/EDUMAS3_M28/OWNER_AUTHORIZATION_M281.md", "reports/EDUMAS3_M28/OWNER_AUTHORIZATION_M281B.md", "reports/EDUMAS3_M28/OWNER_AUTHORIZATION_M281C.md", "reports/EDUMAS3_M28/M28_1_OWNER_REPORT.md"]
out = {"candidate": "candidate-edumas3-m28.1", "branch": "edumas3-m28-1", "reference": {"tag": "candidate-edumas3-m28", "commit": sh("git", "rev-parse", "candidate-edumas3-m28^{commit}")},
       "code_commit": sh("git", "rev-parse", code), "src_tree": sh("git", "rev-parse", f"{code}:src"),
       "defaults": {"EDUMAS_PEDAGOGY": "p6", "EDUMAS_ACADEMIC": "k0", "EDUMAS_ASSURANCE": "off", "EDUMAS_QUESTION_FIRST": "follows EDUMAS_PEDAGOGY", "courses": "data/courses.json"},
       "model_used_in_evaluation": "Qwen/Qwen3.8-27B-INT4",
       "tests": {"full_with_postgres": {"commit": sh("git", "rev-parse", "--short", tested), "src_tree_equals_code_commit": True, "passed": fp, "skipped": fs, "deselected": fd}},
       "heldout_messages_sha256": {"K": "1e199144625dcb810e951f32c209e76e6517568dbcddf2e9039ed488b8c027f6", "L": "f4fa5caa6107aad3f559500700677db5823569a002ed4b31a8702f2aa544f660", "M": "cfd45adf73e86ff9854deca5ae02c5b735e0121638b1d6f85fd8ecef3ea6fbb3"},
       "decisions": {"K_p4": "failed the wrong-answer gate (13/24, bar 18); not adopted", "L_p5": "failed the regression gate (24 vs 27); not adopted", "M_p6": "all seven gates passed; adopted as the default",
                     "open_weaknesses": "style following (25/50 vs 35/50 in M28-I, cause not established); 4/24 chat and 4/24 wrong-answer messages in M still not handled as intended; one help message taken for chat"},
       "sha256": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in FILES}}
if len(sys.argv) > 6: out["tests"]["exported_copy_no_databases"] = {"commit": sys.argv[9][:7], "passed": int(sys.argv[6]), "skipped": int(sys.argv[7]), "deselected": int(sys.argv[8])}
(ROOT / "reports/EDUMAS3_M28/SEAL_MANIFEST_M281.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1)[:500])
