"""M17-A: the explicitly bound Codex DEV fixture bundle matches its manifest, and (when the Codex workspace is present) the originals are byte-identical."""
import hashlib, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def test_bound_bundle_matches_manifest_and_originals():
    man = json.loads((ROOT / "tests/fixtures/codex_bound/MANIFEST.json").read_text())["files"]
    for rel, m in man.items():
        assert hashlib.sha256((ROOT / "tests/fixtures/codex_bound" / rel).read_bytes()).hexdigest() == m["sha256"]
        orig = ROOT / m["source"]
        if orig.exists(): assert hashlib.sha256(orig.read_bytes()).hexdigest() == m["sha256"]
