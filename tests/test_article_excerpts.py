"""Every code excerpt in the engineering articles must be an exact slice of the source it names (scripts/m28/verify_excerpts.py), and the verifier must be able to fail."""
import shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "scripts" / "m28")]
import verify_excerpts as V


def test_every_article_excerpt_is_an_exact_slice_of_its_source():
    arts = sorted((ROOT / "reports" / "EDUMAS3_M28" / "articles").glob("*.md")); assert arts
    bad, n = [], 0
    for a in arts:
        k, problems, _ = V.check(a, ROOT, fill=False); n += k; bad += problems
    assert n >= 6 and not bad, bad


def test_the_verifier_catches_a_changed_excerpt_and_a_moved_range(tmp_path):
    art = tmp_path / "reports" / "EDUMAS3_M28" / "articles"; art.mkdir(parents=True)
    src = ROOT / "src" / "edumas" / "edu" / "accept.py"; (tmp_path / "src" / "edumas" / "edu").mkdir(parents=True); shutil.copy(src, tmp_path / "src" / "edumas" / "edu" / "accept.py")
    good = "\n".join(l.rstrip() for l in src.read_text().split("\n")[83:87])
    ok = f"<!-- excerpt: src/edumas/edu/accept.py#84-87 -->\n```python\n{good}\n```\n"
    (art / "t.md").write_text(ok); assert V.check(art / "t.md", tmp_path, False)[1] == []
    (art / "t.md").write_text(ok.replace("StaleEduState", "StaleEduStatf", 1)); assert V.check(art / "t.md", tmp_path, False)[1]      # one changed word
    (art / "t.md").write_text(ok.replace("#84-87", "#85-88")); assert V.check(art / "t.md", tmp_path, False)[1]      # the right text at the wrong lines
    (art / "t.md").write_text(ok.replace("accept.py#", "missing.py#")); assert "no such file" in V.check(art / "t.md", tmp_path, False)[1][0]
