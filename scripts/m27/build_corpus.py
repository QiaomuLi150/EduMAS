"""Turn the downloaded textbook LaTeX into citable passages for the M27 reference library.

    python -I scripts/m27/build_corpus.py        # writes data/corpus/passages_v1.jsonl and data/corpus_manifest_v1.json

Only main-chapter PROSE is kept. Homework, exercises, solutions and answer sections are removed, so no answer key can reach the tutor through retrieval.
The passages file is git-ignored (CC BY-SA text, rebuilt from pinned sources); the manifest with per-passage hashes is committed."""
from __future__ import annotations
import hashlib, json, re, tarfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "corpus"
OUT = ROOT / "data" / "corpus" / "passages_v1.jsonl"
MANIFEST = ROOT / "data" / "corpus_manifest_v1.json"
TARGET_WORDS, MIN_WORDS = 170, 40

SOURCES = {
    "fund": {"title": "Fundamentals of Calculus", "authors": "B. Crowell, J. Robbin, S. Angenent", "license": "CC BY-SA", "license_note": "repository LICENSE: 'available under the CC-BY-SA license'; the book page links BY-SA 3.0 US, the archive.org record BY-SA 4.0",
             "url": "https://bitbucket.org/ben-crowell/fundamentals-of-calculus", "version": "304a4b72dc19", "domain": "calc101"},
    "lm": {"title": "Light and Matter (mechanics chapters)", "authors": "B. Crowell", "license": "CC BY-SA 3.0", "license_note": "lm/LICENSE in the source archive; photographs excluded (text only)",
           "url": "https://archive.org/details/light_and_matter_source_code", "version": "lm.tar.gz sha256 34231d81b865", "domain": "phys101"},
    "hef": {"title": "Linear Algebra", "authors": "J. Hefferon", "license": "CC BY-SA 2.5 or GFDL", "license_note": "repository LICENSE, at the user's discretion",
            "url": "https://gitlab.com/jim.hefferon/linear-algebra", "version": "18ef721b76c6", "domain": "linalg"},
}
LM_CHAPTERS = {"n1a": "Velocity and relative motion (introduction to motion)", "n1b": "Acceleration and free fall", "n1c": "Force and motion", "n1d": "Analysis of forces",
               "n3a": "Newton's laws in three dimensions", "n3b": "Vectors", "n3c": "Vectors and motion", "n3d": "Circular motion", "n3e": "Gravity",
               "cla": "Conservation of energy", "clb": "Simplifying the energy zoo", "clc": "Work", "cld": "Momentum"}
LM_TITLES = {"n1a": "Velocity and relative motion", "n1b": "Acceleration and free fall", "n1c": "Force and motion", "n1d": "Newton's third law and analysis of forces",
             "n3a": "Motion in three dimensions", "n3b": "Vectors", "n3c": "Vectors and motion", "n3d": "Circular motion", "n3e": "Gravity",
             "cla": "Conservation of energy", "clb": "Forms of energy", "clc": "Work", "cld": "Momentum"}
FUND_CHAPTERS = {"ch01": "An informal introduction to the derivative", "ch02": "Limits; techniques of differentiation", "ch03": "The second derivative", "ch04": "More about limits; curve sketching",
                 "ch05": "More derivatives", "ch06": "Indeterminate forms and L'Hopital's rule", "ch07": "From functions to relations", "ch08": "The integral", "ch09": "Basic techniques of integration", "ch10": "Applications of the integral"}
HEF_FILES = {"gr1": "Solving linear systems", "gr2": "Linear geometry", "vs1": "Vector spaces", "vs2": "Linear independence", "map3": "Computing linear maps", "map4": "Matrix operations", "det1": "Determinants"}

DROP_ENVS = ("exercises", "exercise", "answer", "ans", "hwquestions", "dqquestions", "homework", "verbatim", "listing", "mp", "tikzpicture", "figure")


def balanced(s: str, i: int) -> int:
    """Index just past the brace group that opens at s[i]."""
    d = 0
    for j in range(i, len(s)):
        if s[j] == "{" and (j == 0 or s[j - 1] != "\\"): d += 1
        elif s[j] == "}" and s[j - 1] != "\\":
            d -= 1
            if d == 0: return j + 1
    return len(s)


def drop_command(s: str, name: str, keep_arg: bool = False) -> str:
    pat = re.compile(r"\\" + name + r"\*?(?:\[[^\]]*\])?\{")
    while True:
        m = pat.search(s)
        if not m: return s
        end = balanced(s, m.end() - 1)
        s = s[:m.start()] + (s[m.end():end - 1] if keep_arg else "") + s[end:]


def clean(t: str) -> str:
    t = re.sub(r"(?<!\\)%(?![^<\n]*%>)(?![^\n]*%>).*", "", t) if "<%" not in t else t
    t = re.sub(r"(?s)<%.*?%>", " ", t)
    t = re.sub(r"(?m)^\s*%.*$", "", t)
    for env in DROP_ENVS: t = re.sub(r"(?s)\\begin\{" + env + r"\*?\}.*?\\end\{" + env + r"\*?\}", " ", t)
    t = re.sub(r"m4_ifelse\(__\w+,\d,\[:|:\],\[:|:\]\)|\[:|:\]|__\w+\([^)]*\)|__\w+", " ", t)
    for c in ("index", "label", "ref", "pageref", "figref", "eqref", "cite", "vspace", "hspace", "setlength", "addtocounter", "definecolor", "includegraphics", "marginpar"): t = drop_command(t, c)
    for c in ("emph", "textbf", "textit", "text", "mbox", "concept", "definend", "term", "lstinline", "url", "footnote"): t = drop_command(t, c, keep_arg=True)
    t = t.replace(r"\vc{", r"\mathbf{").replace(r"\der", "d").replace(r"\unit{", r"\mathrm{")
    t = re.sub(r"\\begin\{[^}]*\}(?:\[[^\]]*\])?(?:\{[^}]*\})?|\\end\{[^}]*\}", " ", t)
    t = re.sub(r"\\(?:eqquad|quad|qquad|hfill|noindent|par|medskip|bigskip|smallskip|pagebreak|vfill|nonumber|shoveright|centering|small|footnotesize|item)\b(?:\[\d\])?", " ", t)
    t = t.replace("~", " ").replace("``", '"').replace("''", '"').replace("\\$", "$").replace("\\%", "%").replace("\\\\", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n\s*(?:\n\s*)*", "\n\n", t).strip()


def chunk(text: str) -> list[str]:
    out, cur, n = [], [], 0
    for para in text.split("\n\n"):
        para = " ".join(para.split())
        w = len(para.split())
        if w < 6: continue
        if w > TARGET_WORDS * 1.8:
            sents = re.split(r"(?<=[.!?])\s+", para); piece, k = [], 0
            for s in sents:
                piece.append(s); k += len(s.split())
                if k >= TARGET_WORDS: cur.append(" ".join(piece)); out.append("\n\n".join(cur)); cur, n, piece, k = [], 0, [], 0
            if piece: para, w = " ".join(piece), k
            else: continue
        cur.append(para); n += w
        if n >= TARGET_WORDS: out.append("\n\n".join(cur)); cur, n = [], 0
    if cur:
        if out and n < MIN_WORDS: out[-1] += "\n\n" + "\n\n".join(cur)
        elif n >= MIN_WORDS: out.append("\n\n".join(cur))
    return out


def sections_eruby(raw: str, chapter: str) -> list[tuple[str, str]]:
    raw = re.split(r"<%\s*begin_hw_sec", raw)[0]
    parts = re.split(r"<%\s*begin_sec\(\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')[^%]*%>", raw)
    out = [(chapter, parts[0])]
    for i in range(1, len(parts), 2): out.append((parts[i][1:-1].replace("\\\\", "\\"), parts[i + 1]))
    return out


def sections_latex(raw: str, chapter: str) -> list[tuple[str, str]]:
    for env in DROP_ENVS: raw = re.sub(r"(?s)\\begin\{" + env + r"\*?\}.*?\\end\{" + env + r"\*?\}", " ", raw)
    out, name, last = [], chapter, 0
    for m in re.finditer(r"\\(?:sub)*section\*?(?:\[[^\]]*\])?\{", raw):
        end = balanced(raw, m.end() - 1); out.append((name, raw[last:m.start()]))
        name = raw[m.end():end - 1]; last = end
    out.append((name, raw[last:])); return out


def title_text(s: str) -> str:
    s = drop_command(s, "texorpdfstring", keep_arg=True)
    return " ".join(re.sub(r"\\[a-zA-Z]+|[{}$\\]", " ", s).split())[:90]


def documents():
    z = zipfile.ZipFile(RAW / "fund_src" / "fund_304a4b72.zip"); root = z.namelist()[0].split("/")[0]
    for ch, title in FUND_CHAPTERS.items():
        yield "fund", ch, title, sections_eruby(z.read(f"{root}/{ch}/{ch}.rbtex").decode("utf-8", "replace"), title)
    with tarfile.open(RAW / "lm_src" / "lm.tar.gz") as t:
        for ch, title in LM_TITLES.items():
            raw = t.extractfile(f"lm/share/mechanics/text/{ch}.tex").read().decode("utf-8", "replace")
            yield "lm", ch, title, sections_eruby(raw, title)
    for f, title in HEF_FILES.items():
        yield "hef", f, title, sections_latex((RAW / "hefferon" / f"{f}.tex").read_text(errors="replace"), title)


def main():
    rows = []
    for src, ch, title, secs in documents():
        for si, (section, body) in enumerate(secs):
            for ci, text in enumerate(chunk(clean(body))):
                rows.append({"id": f"{src}.{ch}.{si:02d}.{ci:02d}", "source": src, "domain": SOURCES[src]["domain"], "chapter": title, "section": title_text(section) or title, "text": text})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    man = {"version": "corpus-v1", "sources": SOURCES, "passages": len(rows), "by_domain": {d: sum(r["domain"] == d for r in rows) for d in ("calc101", "phys101", "linalg")},
           "words": sum(len(r["text"].split()) for r in rows), "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
           "excluded": ["homework, exercise, answer and solution sections", "figures", "all benchmark files"],
           "passage_hashes": {r["id"]: hashlib.sha256(r["text"].encode()).hexdigest()[:12] for r in rows}}
    MANIFEST.write_text(json.dumps(man, indent=1, sort_keys=True) + "\n")
    print({k: man[k] for k in ("passages", "by_domain", "words", "sha256")})


if __name__ == "__main__":
    main()
