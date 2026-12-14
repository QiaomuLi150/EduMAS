"""Verify that every code excerpt in the engineering articles is an EXACT slice of the source it names.

    python scripts/m28/verify_excerpts.py [--root DIR] [--fill]

An excerpt is a fenced block directly preceded by a marker line:   <!-- excerpt: src/edumas/durable.py#177-183 -->
The block must equal lines 177 to 183 of that file under DIR (default: this repository's root), compared line by line with trailing blanks ignored. If the source moves, the check fails and says where.
--fill rewrites the blocks from the files, for use after the source changed; read the diff, because a moved excerpt may no longer show what the sentence around it says.
Run it against an exported release copy too: `--root` is all it needs (no git history). Exit status 0 = every excerpt is exact."""
from __future__ import annotations
import argparse, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCERPT = re.compile(r"(<!--\s*excerpt:\s*(?P<path>\S+?)#(?P<a>\d+)-(?P<b>\d+)\s*-->\s*\n```(?P<lang>\w*)\n)(?P<body>.*?)(\n```)", re.S)


def check(article: Path, root: Path, fill: bool) -> tuple[int, list[str], str]:
    text = article.read_text(); problems: list[str] = []; n = 0; out = []; last = 0
    for m in EXCERPT.finditer(text):
        n += 1; src = root / m["path"]; a, b = int(m["a"]), int(m["b"]); where = f"{article.name}: {m['path']}#{a}-{b}"
        if not src.is_file(): problems.append(f"{where}: no such file"); continue
        lines = src.read_text().split("\n"); real = [l.rstrip() for l in lines[a - 1:b]]
        if b > len(lines) or not real or any(l.strip() for l in [""]) and False: problems.append(f"{where}: range is outside the file ({len(lines)} lines)"); continue
        shown = [l.rstrip() for l in m["body"].split("\n")]
        if shown != real:
            first = next((i for i, (x, y) in enumerate(zip(shown, real)) if x != y), min(len(shown), len(real)))
            problems.append(f"{where}: differs from the source at excerpt line {first + 1} (excerpt has {len(shown)} lines, source range {len(real)})")
            if fill: out.append(text[last:m.start("body")]); out.append("\n".join(real)); last = m.end("body")
    if fill and out: out.append(text[last:]); article.write_text("".join(out))
    return n, problems, text


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--root", default=str(ROOT)); ap.add_argument("--fill", action="store_true"); A = ap.parse_args(); root = Path(A.root)
    total = 0; bad: list[str] = []
    for art in sorted((root / "reports" / "EDUMAS3_M28" / "articles").glob("*.md")):
        n, problems, _ = check(art, root, A.fill); total += n; bad += problems; print(f"{art.name}: {n} excerpts, {len(problems)} not exact")
    for p in bad: print("  ", p)
    print(f"{total} excerpts checked; {'ALL EXACT' if not bad else str(len(bad)) + ' NOT EXACT' + (' (rewritten from the source)' if A.fill else '')}")
    return 1 if bad and not A.fill else 0


if __name__ == "__main__":
    sys.exit(main())
