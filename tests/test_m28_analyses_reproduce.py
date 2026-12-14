"""The numbers in the M28 reports follow from the recorded evidence: every analysis, re-run on the committed rows and judgments, equals the committed analysis.json.

A round whose input is not in this copy (the release scanner drops rows that quote benchmark text; two analyses need a public benchmark file that is not distributed) is skipped with the reason,
never passed."""
import importlib, importlib.util, json, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "m28"))
spec = importlib.util.spec_from_file_location("reproduce_analyses", ROOT / "scripts" / "m28" / "reproduce_analyses.py"); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)


@pytest.mark.parametrize("name", list(mod.ROUNDS))
def test_analysis_reproduces_from_the_committed_evidence(name):
    status, why = mod.reproduce(name)
    if status == "SKIPPED": pytest.skip(why)
    assert status == "REPRODUCED", why


def test_a_changed_judgment_changes_the_analysis(tmp_path):
    """The comparison is not vacuous: change one recorded judgment and the round no longer reproduces."""
    import json, shutil
    src = ROOT / "evidence" / "m28" / "n"
    if not (src / "judgments.json").exists(): pytest.skip("round N evidence not in this copy")
    dst = tmp_path / "evidence" / "m28" / "n"; shutil.copytree(src, dst); (tmp_path / "scripts" / "m28").mkdir(parents=True)
    for f in (ROOT / "scripts" / "m28").glob("analyze_*.py"): shutil.copy(f, tmp_path / "scripts" / "m28" / f.name)
    for d in ("src", "data"): (tmp_path / d).symlink_to(ROOT / d)            # the analyzers import the package and read the course data from their own root
    J = json.loads((dst / "judgments.json").read_text()); k = next(k for k in ("acceptable", "reveals_answer") if k in J[0])
    J[0][k] = not J[0][k]; (dst / "judgments.json").write_text(json.dumps(J))
    status, why = mod.reproduce("n", root=tmp_path)
    assert status == "DIFFERENT" and why.startswith("output differs"), (status, why)      # not "the analyzer failed": the analysis ran and gave another answer


LABELLED = ("k", "l", "m", "n", "o", "fd", "q")      # rounds whose case list comes from the reviewer's message files, which are not distributed


@pytest.mark.parametrize("name", LABELLED)
def test_the_label_table_gives_the_same_analysis_as_the_reviewer_files(name, monkeypatch, tmp_path):
    """Make the reviewer's file 'missing' and the analysis must still equal the committed one, through evidence/m28/<round>/cases.json, which holds labels and no message text."""
    d = ROOT / "evidence" / "m28" / name; script, rows, judg, key, _ = mod.ROUNDS[name]
    need = [d / rows, d / "analysis.json", d / "cases.json"] + ([d / judg, d / key] if judg else [])
    if any(not p.exists() for p in need): pytest.skip("not in this copy: " + ", ".join(str(p.relative_to(ROOT)) for p in need if not p.exists()))
    an = importlib.import_module(script[:-3]); bench = importlib.import_module("edumas.bench." + ("m28q" if name == "fd" else "m28" + name))
    monkeypatch.setattr(bench, "DIAG_HELDOUT" if name == "fd" else "HELDOUT", tmp_path / "missing.json")
    table = an.case_table(bench, name, "build_diag" if name == "fd" else "build")
    assert table == json.loads((d / "cases.json").read_text()) and not any("message" in c for c in table.values()), "the label table was not the one used"
    R = [json.loads(l) for l in (d / rows).read_text().splitlines()]
    out = an.analyze(R, *[json.loads((d / f).read_text()) for f in (judg, key) if f])
    assert out == json.loads((d / "analysis.json").read_text())


def test_a_present_but_altered_message_file_is_not_replaced_by_the_label_table(monkeypatch, tmp_path):
    """Only a MISSING file falls back; a file with the wrong content must still fail, so the tables can never hide a changed reviewer file."""
    bench = importlib.import_module("edumas.bench.m28n"); an = importlib.import_module("analyze_n")
    f = tmp_path / "HELDOUT_M282.json"; f.write_text("{}"); monkeypatch.setattr(bench, "HELDOUT", f)
    with pytest.raises(Exception) as e: an.case_table(bench, "n")
    assert not isinstance(e.value, FileNotFoundError)


@pytest.mark.parametrize("name", LABELLED)
def test_the_label_tables_hold_labels_only(name):
    p = ROOT / "evidence" / "m28" / name / "cases.json"
    if not p.exists(): pytest.skip("not in this copy")
    from analyze_i import CASE_META_KEYS
    for cid, c in json.loads(p.read_text()).items():
        assert set(c) == {"group", "check"} and set(c["check"]) <= set(CASE_META_KEYS), (cid, c)
        assert all(isinstance(v, (bool, str)) and (not isinstance(v, str) or len(v.split()) <= 3) for v in c["check"].values()), (cid, c)


@pytest.mark.parametrize("name", LABELLED)
def test_the_label_table_is_what_the_reviewer_files_produce(name):
    """Development machine only: the committed table equals one freshly built from the reviewer's file, and holds none of its messages."""
    spec = importlib.util.spec_from_file_location("case_meta", ROOT / "scripts" / "m28" / "case_meta.py"); cm = importlib.util.module_from_spec(spec); spec.loader.exec_module(cm)
    p = ROOT / "evidence" / "m28" / name / "cases.json"
    if not p.exists(): pytest.skip("not in this copy")
    try: fresh = cm.table(name)
    except FileNotFoundError: pytest.skip("the reviewer's message file is not on this machine")
    assert fresh == json.loads(p.read_text())
