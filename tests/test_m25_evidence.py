import json, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]


def _has_m24_commits():
    runs = [json.loads((ROOT / f"evidence/m24/raw/{c}/live.json").read_text())["summary"]["commit"] for c in ("m24d", "m24l", "m24x")]
    return all(subprocess.run(["git", "cat-file", "-e", f"{c}^{{commit}}"], cwd=ROOT, capture_output=True).returncode == 0 for c in runs)


@pytest.mark.skipif(not _has_m24_commits(), reason="needs the project's git history")
def test_m24_bundle_verifies_against_manifest_and_git():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/m25/preserve_m24.py"), "--verify"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

def test_m24x_accounting_uses_unique_case_ids():
    d = json.loads((ROOT / "evidence/m24/derived/m24x_stable_ids.json").read_text())
    assert d["n_cases"] == 24 and d["n_legacy_hids"] == 21
    assert len({(r["cid"], r["arm"]) for r in d["rows"]}) == len(d["rows"]) == 96
    assert all(0 <= v <= 1 for v in d["deterministic_acceptable_rate"].values())

def test_m24_lifecycle_cost_reconciles_with_ledger():
    c = json.loads((ROOT / "evidence/m24/derived/lifecycle_cost.json").read_text())["m24l"]
    live = json.loads((ROOT / "evidence/m24/raw/m24l/live.json").read_text())
    probes = sum(r["usage"]["total_tokens"] for r in live["dev_rows"] + live["rows"])
    assert probes + c["maintenance_tokens_total"] == c["ledger_tokens"]
    assert c["maintenance_calls_total"] + len(live["rows"]) + len(live["dev_rows"]) == c["ledger_starts"]

def test_case_id_depends_on_content_not_dataset_ids():
    from edumas.bench import m24x as X
    a = X.case_id("test", "q", [("Teacher", "hi")], "my answer")
    assert a != X.case_id("test", "q", [("Teacher", "hi")], "another answer") and a == X.case_id("test", "q", [("Teacher", "hi")], "my answer")
