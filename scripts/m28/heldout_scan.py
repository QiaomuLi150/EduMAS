"""Fail if an exported copy contains wording from the independent reviewer's message files (development machine only: they are not distributed).

    python scripts/m28/heldout_scan.py EXPORT_DIR [--files DIR] [--k 8]

Every reviewer file in DIR (default: the review folder next to this repository, HELDOUT_*.json) is cut into k-word windows (default 8); any file under EXPORT_DIR that shares a window is reported.
A hit that was read by a person and judged to be generic subject matter (a physics or calculus sentence that a textbook, a tutor reply and a student message can all contain) may be listed in
scripts/m28/heldout_scan_allow.json as a phrase (file + the reviewed phrase); a window that lies inside a reviewed phrase of that file is allowed, anything else fails.
Exit status 0 = no unreviewed overlap. The windows themselves are printed, so run it where the output is private."""
from __future__ import annotations
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FILES = ROOT.parent / "EduMAS__Multiple-Agent-System" / "atg_m28_eval"
words = lambda s: re.findall(r"[a-z0-9']+", s.lower())


def strings(x):
    if isinstance(x, str): yield x
    elif isinstance(x, dict):
        for v in x.values(): yield from strings(v)
    elif isinstance(x, list):
        for v in x: yield from strings(v)


def main() -> int:
    a = sys.argv[1:]; k = int(a[a.index("--k") + 1]) if "--k" in a else 8; src = Path(a[a.index("--files") + 1]) if "--files" in a else DEFAULT_FILES; export = Path(a[0])
    files = sorted(src.glob("HELDOUT_*.json")); assert files, f"no reviewer files in {src}"
    windows: dict = {}
    for f in files:
        for m in strings(json.loads(f.read_text())):
            w = words(m)
            for i in range(len(w) - k + 1): windows.setdefault(tuple(w[i:i + k]), f.name)
    allow: dict = {}
    for e in json.loads((ROOT / "scripts/m28/heldout_scan_allow.json").read_text())["reviewed_generic"]:
        allow.setdefault(e["file"], []).append(" ".join(words(e["phrase"])))
    bad, allowed = [], 0
    for p in sorted(export.rglob("*")):
        if not p.is_file() or p.stat().st_size > 20_000_000: continue
        try: t = p.read_text()
        except (UnicodeDecodeError, OSError): continue
        w = words(t)
        for win in sorted({" ".join(w[i:i + k]) for i in range(len(w) - k + 1) if tuple(w[i:i + k]) in windows}):
            rel = str(p.relative_to(export))
            if rel == "scripts/m28/heldout_scan_allow.json": continue  # the reviewed list necessarily contains the phrases it lists
            if any(win in ph for ph in allow.get(rel, ())): allowed += 1
            else: bad.append((rel, win))
    print(f"{len(files)} reviewer files, {len(windows)} windows of {k} words; {allowed} reviewed-generic overlaps allowed; {len(bad)} unreviewed")
    for rel, win in bad[:30]: print("  ", rel, "|", win)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
