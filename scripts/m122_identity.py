"""Canonical source/evidence identity (M12.2). Scheme `edumas-src-tree-sha256-v1` (receipts.source_digest_v1) is THE source digest; legacy schemes are reported under their own names.
  m122_identity.py <git-rev> -> JSON {scheme digests for that revision}"""
import hashlib, json, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.receipts import source_digest_v1, SRC_DIGEST_SCHEME


def identity(rev):
    commit = subprocess.run(["git", "rev-parse", rev], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    with tempfile.TemporaryDirectory() as d:
        a = subprocess.Popen(["git", "archive", commit, "src"], stdout=subprocess.PIPE, cwd=ROOT); subprocess.run(["tar", "-x", "-C", d], stdin=a.stdout, check=True); a.wait()
        dig, n, _ = source_digest_v1(Path(d))
    ls = subprocess.run(["git", "ls-tree", "-r", commit, "src"], capture_output=True, text=True, cwd=ROOT).stdout.split("\n")
    return {"commit": commit, "schemes": {SRC_DIGEST_SCHEME: {"digest": dig, "files": n, "role": "canonical; equals receipts bindings.source_manifest_sha256 / src_tree_sha256"},
            "legacy-git-ls-tree-lines-sha256": {"digest": hashlib.sha256("\n".join(sorted(ls)).encode()).hexdigest(), "role": "used by the M12/M12.1 candidate_manifest.json 'src_tree_sha256' field (mislabelled); NOT comparable with receipts"},
            "git-tree-oid-src": {"digest": subprocess.run(["git", "rev-parse", f"{commit}:src"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "role": "git object id of the src tree"}}}


if __name__ == "__main__": print(json.dumps(identity(sys.argv[1]), indent=1))
