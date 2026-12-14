"""The article figures are generated from evidence/, never drawn by hand: regenerating them must reproduce the committed files exactly.

The round O rows hold the reviewer's blind judgments' inputs; the release scanner may drop them from an exported copy (they quote benchmark text). Where they are absent the figures cannot be
regenerated, so the test is skipped there and says why; it is never replaced by a weaker check."""
import subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
NEEDED = ["evidence/m28/i/analysis.json", "evidence/m28/o/rows.jsonl", "evidence/m28/o/judgments.json", "evidence/m28/o/blind_key.json"]


def test_committed_figures_are_exactly_what_the_evidence_produces():
    missing = [f for f in NEEDED if not (ROOT / f).exists()]
    if missing: pytest.skip(f"evidence not present in this copy (dropped by the release scanner or not exported): {missing}")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "m28" / "figures.py"), "--check"], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
