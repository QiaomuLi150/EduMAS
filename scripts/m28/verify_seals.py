"""Verify the historical seals: each candidate tag still points at the recorded commit, its src tree matches its manifest, and every file the manifest lists, read FROM THE TAG, has the recorded SHA-256.

    python scripts/m28/verify_seals.py

The tags are immutable evidence: this reads them, never moves or rewrites them. Exit status 0 = all seals intact."""
from __future__ import annotations
import hashlib, json, subprocess, sys

SEALS = (("candidate-edumas3-m28", "SEAL_MANIFEST.json", "139562907f427eceb5ffff23ccafc87e0f30564d"),
         ("candidate-edumas3-m28.1", "SEAL_MANIFEST_M281.json", "17058b7a0e54fef62cfc9b56ff9bffd6b6006af7"),
         ("candidate-edumas3-m28f", "SEAL_MANIFEST_M28F.json", "5e84f22ce65a262bd258b3eee047eb144183f0a6"))


def git(*a: str, binary: bool = False):
    out = subprocess.check_output(["git", *a]); return out if binary else out.decode().strip()


def main() -> int:
    bad = 0
    for tag, manifest, commit in SEALS:
        got = git("rev-parse", tag + "^{commit}"); manifest_json = json.loads(git("show", f"{tag}:reports/EDUMAS3_M28/{manifest}"))
        differ = [f for f, h in manifest_json["sha256"].items() if hashlib.sha256(git("show", f"{tag}:{f}", binary=True)).hexdigest() != h]
        src_ok = git("rev-parse", tag + ":src") == manifest_json["src_tree"]
        ok = got == commit and src_ok and not differ; bad += not ok
        print(f"{tag}: commit {got[:7]} ({'as recorded' if got == commit else 'MOVED, recorded ' + commit[:7]}); src tree {'matches' if src_ok else 'DIFFERS from'} the manifest; {len(manifest_json['sha256'])} manifest files, {len(differ)} differ {differ} -> {'INTACT' if ok else 'BROKEN'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
