"""Is the current source behaviourally the same as a sealed candidate, at the levels the candidate has? (scripted model: no provider is called; about 2 minutes)

    python scripts/m28/sealed_diff.py [--tag candidate-edumas3-m28.1] [--now-rev REV]

--now-rev builds the "current" tree from a git revision instead of the working tree: a negative control (qualification of this script itself) is `--now-rev c564375`, the commit with the depth-preference regression, which must FAIL.

Builds two source trees (the tag's `src`, and a copy of the working tree's `src`), runs scripts/m28/sealed_diff_probe.py in each, and compares what the system decided and what it sent the model in
110 scenario/level pairs. Passes when prompts, extraction, template, contract, guard and reply are identical in every pair and the recorded plans differ only by keys the newer code adds with value null.
Each tree gets its own COPY of tests/ because tests/conftest.py puts <its own parent>/src first on sys.path (a symlink would resolve back to this repository).
Exit status 0 = same behaviour, 1 = a difference (printed)."""
from __future__ import annotations
import argparse, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def build(tree: Path, rev: str | None) -> None:      # rev None = a copy of this working tree's src
    tree.mkdir(parents=True)
    if rev: subprocess.run(f"git -C {ROOT} archive {rev} src | tar -x -C {tree}", shell=True, check=True)
    else: shutil.copytree(ROOT / "src", tree / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("data", "configs"): (tree / d).symlink_to(ROOT / d)
    shutil.copytree(ROOT / "tests", tree / "tests", ignore=shutil.ignore_patterns("__pycache__"))


def run(tree: Path, out: Path) -> dict:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(tree / "src"), str(tree / "tests"), str(ROOT / ".deps-m24"), str(ROOT / ".deps-streamlit")]), "EDUMAS_SOURCE_REVISION": "sealed-diff"}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "m28" / "sealed_diff_probe.py"), str(out)], cwd=tree, env=env, check=True)
    return json.loads(out.read_text())


EXPECTED_P9 = {"difficulty_remark_1", "difficulty_remark_2", "concept_with_exercise"}      # the scenarios p9 is meant to change: a statement of difficulty about an open exercise, and a direct explanation of a protected exercise


def level_effect(now: dict) -> tuple[list[str], list[str]]:
    """p6 against p9 inside the tree under test: which scenarios differ (in what is sent, understood, published, or the chosen action), and which of those p9 was not meant to change."""
    changed, unexpected = [], []
    for k in sorted(x for x in now if x.startswith("p9/")):
        name = k.split("/", 1)[1]; a, b = now["p6/" + name], now[k]
        if any(a[f] != b[f] for f in ("prompts", "extraction", "template", "contract", "guard", "reply")) or (a["plan"] or {}).get("action") != (b["plan"] or {}).get("action"):
            changed.append(name)
            if name not in EXPECTED_P9: unexpected.append(name)
    return changed, unexpected


def compare(sealed: dict, now: dict) -> list[str]:
    problems = []
    for k in sorted(x for x in sealed if not x.startswith("__") and x in now):      # the levels both trees have
        a, b = sealed[k], now[k]
        for f in a:
            if f == "plan": continue
            if a[f] != b[f]: problems.append(f"{k}: {f} differs")
        pa, pb = a["plan"] or {}, b["plan"] or {}
        added = {x for x in set(pb) - set(pa) if pb[x] is None}
        if {x: v for x, v in pb.items() if x not in added} != pa: problems.append(f"{k}: plan differs beyond keys added as null ({sorted(added)})")
    return problems


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="candidate-edumas3-m28.1"); ap.add_argument("--now-rev", default=None); A = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="sealed_diff_trees_"))
    try:
        build(work / "sealed", A.tag); build(work / "now", A.now_rev)
        sealed = run(work / "sealed", work / "sealed.json"); now = run(work / "now", work / "now.json")
        assert "/sealed/src/" in sealed["__policy_file__"] and "/now/src/" in now["__policy_file__"], "each run must import its own tree"
        problems = compare(sealed, now); common = [k for k in sealed if not k.startswith("__") and k in now]
        print(f"compared {len(common)} scenario/level pairs ({A.now_rev or 'working tree'}) against {A.tag}: {'IDENTICAL behaviour' if not problems else str(len(problems)) + ' DIFFERENCES'}")
        for p in problems[:40]: print("  ", p)
        if any(k.startswith("p9/") for k in now):
            changed, unexpected = level_effect(now)
            print(f"p9 against p6 inside the tree under test: {len(changed)} scenarios differ {changed}; not meant to change: {unexpected}")
            problems += [f"p9 changed a scenario it was not meant to: {u}" for u in unexpected]
        sys.exit(1 if problems else 0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
