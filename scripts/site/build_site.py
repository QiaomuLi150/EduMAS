#!/usr/bin/env python3
"""Build the GitHub Pages site (site/) from the article Markdown in reports/EDUMAS3_M28/articles/.

The article text is rendered as written: this script never edits, summarises or reorders it. It only
  * takes the first `# ` line as the page title and the first italic paragraph as the subtitle (both verbatim),
  * renders the rest with Python-Markdown (tables, fenced code) and highlights code with Pygments at build time,
  * turns ```mermaid fences into <pre class="mermaid"> blocks (rendered in the browser; the source stays readable if scripts are off),
  * copies the figures the articles reference into site/assets/figures/ and rewrites those image paths.

Usage (from the repository root):   python scripts/site/build_site.py
Pinned dependencies: see .github/workflows/pages.yml (markdown==3.5.2, Pygments==2.17.2).
"""
from __future__ import annotations

import html
import math
import re
import shutil
import sys
from pathlib import Path

import markdown
from pygments.formatters import HtmlFormatter

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "reports" / "EDUMAS3_M28" / "articles"
SITE = ROOT / "site"
REPO = "https://github.com/QiaomuLi150/EduMAS"
SRC_URL = f"{REPO}/blob/main/reports/EDUMAS3_M28/articles"
RELEASE_DATE = "14 December 2026"      # date of the v0.1.0 pre-release that published the articles
MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs"
WORDS_PER_MIN = 225

ARTICLES = [
    {"file": "A_WHEN_AGENT_CHECKPOINTS_GO_STALE.md", "slug": "when-agent-checkpoints-go-stale", "label": "Article A", "kind": "article"},
    {"file": "B_THE_ECONOMICS_OF_PERSISTENT_AGENT_INTELLIGENCE.md", "slug": "economics-of-persistent-agent-intelligence", "label": "Article B", "kind": "article"},
    {"file": "C_WHY_CORRECT_ANSWERS_DO_NOT_MAKE_GOOD_TUTORS.md", "slug": "why-correct-answers-do-not-make-good-tutors", "label": "Article C", "kind": "article"},
    {"file": "ARTICLE_EVIDENCE_INDEX.md", "slug": "evidence-index", "label": "Evidence index", "kind": "index"},
]
FIGURE_DIRS = [SRC / "figures", ROOT / "reports" / "EDUMAS3_M25" / "figures"]


def split_front(md_text: str) -> tuple[str, str | None, str]:
    """Return (title, subtitle, body) with the title line and the italic subtitle paragraph removed from the body."""
    lines = md_text.split("\n")
    if not lines[0].startswith("# "):
        sys.exit("article must start with a '# ' title line")
    title = lines[0][2:].strip()
    rest = lines[1:]
    i = 0
    while i < len(rest) and not rest[i].strip():
        i += 1
    subtitle = None
    if i < len(rest) and rest[i].startswith("*") and rest[i].rstrip().endswith("*") and not rest[i].startswith("**"):
        subtitle = rest[i].strip().strip("*").strip()
        rest = rest[i + 1:]
    else:
        rest = rest[i:]
    return title, subtitle, "\n".join(rest).lstrip("\n")


def stash_mermaid(body: str) -> tuple[str, list[str]]:
    blocks: list[str] = []

    def repl(m: re.Match) -> str:
        blocks.append(m.group(1).rstrip("\n"))
        return f"\n\nMERMAIDBLOCK{len(blocks) - 1}END\n\n"

    return re.sub(r"```mermaid\n(.*?)```", repl, body, flags=re.S), blocks


def render(body: str) -> tuple[str, list[dict], bool]:
    body, blocks = stash_mermaid(body)
    md = markdown.Markdown(
        extensions=["fenced_code", "tables", "toc", "codehilite"],
        extension_configs={
            "codehilite": {"css_class": "highlight", "guess_lang": False},
            "toc": {"toc_depth": "2-3"},
        },
    )
    out = md.convert(body)
    for n, src in enumerate(blocks):
        out = out.replace(f"<p>MERMAIDBLOCK{n}END</p>", f'<pre class="mermaid">{html.escape(src)}</pre>')
    # figures: copy what the articles reference and point the images at the site's own copy
    def img(m: re.Match) -> str:
        name = Path(m.group(2)).name
        found = next((d / name for d in FIGURE_DIRS if (d / name).exists()), None)
        if found is None:
            sys.exit(f"figure not found: {m.group(2)}")
        dst = SITE / "assets" / "figures"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(found, dst / name)
        alt = m.group(1)
        return f'<figure><img src="assets/figures/{name}" alt="{alt}" loading="lazy"><figcaption>{alt}</figcaption></figure>'

    out = re.sub(r'<img alt="([^"]*)" src="([^"]+)" ?/?>', img, out)
    out = re.sub(r"<p>((?:<figure>.*?</figure>\s*)+)</p>", r"\1", out, flags=re.S)      # consecutive images share one <p>
    out = re.sub(r"<table>", '<div class="table-wrap"><table>', out)
    out = out.replace("</table>", "</table></div>")
    out = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" rel="noopener"', out)
    return out, md.toc_tokens, bool(blocks)


def toc_html(tokens: list[dict]) -> str:
    def walk(items: list[dict]) -> str:
        if not items:
            return ""
        lis = "".join(f'<li><a href="#{t["id"]}">{t["name"]}</a>{walk(t["children"])}</li>' for t in items)
        return f"<ul>{lis}</ul>"

    flat: list[dict] = []
    for t in tokens:
        flat.append(t)
    return walk(flat)


def read_minutes(md_text: str) -> int:
    return max(1, math.ceil(len(re.findall(r"\S+", md_text)) / WORDS_PER_MIN))


HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="{og}">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%233b4fd8'/%3E%3Ctext x='16' y='23' font-size='19' font-family='sans-serif' font-weight='700' text-anchor='middle' fill='white'%3EE%3C/text%3E%3C/svg%3E">
<link rel="stylesheet" href="assets/style.css">
<link rel="stylesheet" href="assets/pygments.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="bar">
    <a class="brand" href="index.html"><span class="mark">E</span> EduMAS <span class="muted">engineering articles</span></a>
    <nav aria-label="Primary">{nav}<a class="gh" href="{repo}" rel="noopener">GitHub</a></nav>
  </div>
</header>
"""

FOOT = """<footer class="site-footer">
  <div class="wrap">
    <p>EduMAS v0.1.0 is a <strong>research preview</strong>: synthetic learners, coding-agent reviewers, one model, no human outcome. These are draft technical reports; standalone publication awaits further editorial review.</p>
    <p><a href="{repo}" rel="noopener">Repository</a> · <a href="{repo}/releases/tag/v0.1.0" rel="noopener">v0.1.0 release</a> · <a href="{repo}/blob/main/LICENSE" rel="noopener">Apache-2.0</a></p>
  </div>
</footer>
{extra}
</body>
</html>
"""

MERMAID_JS = f"""<script type="module">
  const dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  try {{
    const {{ default: mermaid }} = await import('{MERMAID}');
    mermaid.initialize({{ startOnLoad: false, theme: dark ? 'dark' : 'neutral', securityLevel: 'strict' }});
    await mermaid.run({{ querySelector: 'pre.mermaid' }});
  }} catch (e) {{ /* the diagram source stays visible */ }}
</script>"""


def nav_html(current: str) -> str:
    items = [("index.html", "Articles")] + [(f"{a['slug']}.html", a["label"]) for a in ARTICLES]
    out = []
    for href, label in items:
        cur = ' aria-current="page"' if href == current else ""
        out.append(f'<a href="{href}"{cur}>{label}</a>')
    return "".join(out)


def build() -> None:
    SITE.mkdir(exist_ok=True)
    (SITE / "assets").mkdir(exist_ok=True)
    (SITE / ".nojekyll").write_text("")
    css = HtmlFormatter(style="friendly").get_style_defs(".highlight")
    dark = HtmlFormatter(style="monokai").get_style_defs(".highlight")
    (SITE / "assets" / "pygments.css").write_text(
        "/* generated by scripts/site/build_site.py */\n" + css + "\n@media (prefers-color-scheme: dark) {\n" + dark + "\n}\n")

    pages = []
    for a in ARTICLES:
        text = (SRC / a["file"]).read_text(encoding="utf-8")
        title, subtitle, body = split_front(text)
        content, toc_tokens, has_mermaid = render(body)
        pages.append({**a, "title": title, "subtitle": subtitle, "content": content, "toc": toc_tokens,
                      "mermaid": has_mermaid, "minutes": read_minutes(text)})

    arts = [p for p in pages if p["kind"] == "article"]
    order = [p for p in pages]
    for i, p in enumerate(order):
        prev = order[i - 1] if i > 0 else None
        nxt = order[i + 1] if i + 1 < len(order) else None
        pn = ""
        if prev:
            pn += f'<a class="prev" href="{prev["slug"]}.html"><span>Previous</span>{html.escape(prev["title"])}</a>'
        if nxt:
            pn += f'<a class="next" href="{nxt["slug"]}.html"><span>Next</span>{html.escape(nxt["title"])}</a>'
        desc = p["subtitle"] or p["title"]
        meta = (f'<p class="meta"><span class="tag">{"Draft technical report" if p["kind"] == "article" else "Reference"}</span>'
                f'<span>Released with v0.1.0 · {RELEASE_DATE}</span><span>{p["minutes"]} min read</span></p>')
        sub = f'<p class="subtitle">{html.escape(p["subtitle"])}</p>' if p["subtitle"] else ""
        label = f'<p class="eyebrow">{p["label"]}</p>'
        src_link = f'<a href="{SRC_URL}/{p["file"]}" rel="noopener">Markdown source</a>'
        page = HEAD.format(title=html.escape(p["title"] + " · EduMAS"), desc=html.escape(desc, quote=True), og="article",
                           nav=nav_html(f'{p["slug"]}.html'), repo=REPO)
        page += f"""<div class="layout">
  <aside class="toc" aria-label="On this page"><p>On this page</p>{toc_html(p["toc"])}</aside>
  <main id="main" class="article">
    <header class="article-head">{label}<h1>{html.escape(p["title"])}</h1>{sub}{meta}<p class="links">{src_link} · <a href="index.html">All articles</a></p>
    <details class="toc-m"><summary>On this page</summary>{toc_html(p["toc"])}</details></header>
    <div class="prose">
{p["content"]}
    </div>
    <nav class="pager" aria-label="Article navigation">{pn}</nav>
  </main>
</div>
"""
        page += FOOT.format(repo=REPO, extra=MERMAID_JS if p["mermaid"] else "")
        (SITE / f'{p["slug"]}.html').write_text(page, encoding="utf-8")

    cards = ""
    for p in arts:
        cards += f"""    <article class="card">
      <p class="eyebrow">{p["label"]}</p>
      <h2><a href="{p["slug"]}.html">{html.escape(p["title"])}</a></h2>
      <p>{html.escape(p["subtitle"] or "")}</p>
      <p class="meta"><span class="tag">Draft technical report</span><span>{p["minutes"]} min read</span></p>
      <p class="links"><a class="btn" href="{p["slug"]}.html">Read the article</a> <a href="{SRC_URL}/{p["file"]}" rel="noopener">Markdown source</a></p>
    </article>
"""
    ev = next(p for p in pages if p["kind"] == "index")
    index = HEAD.format(title="EduMAS engineering articles", desc="Three draft engineering articles from the EduMAS research preview: durable agent execution, the economics of persistent agent memory, and teaching quality.",
                        og="website", nav=nav_html("index.html"), repo=REPO)
    index += f"""<main id="main" class="home">
  <section class="hero">
    <p class="eyebrow">EduMAS v0.1.0 · research preview</p>
    <h1>Engineering articles</h1>
    <p class="lead">Three draft technical reports from the EduMAS project, a tutor for introductory mechanics and calculus. Each reports its measurements, including the results that went against the authors, and states its limits. Everything is synthetic learners, a coding-agent reviewer and one local model; none of it shows that students learn more.</p>
  </section>
  <section class="cards" aria-label="Articles">
{cards}  </section>
  <section class="reference">
    <h2>Evidence</h2>
    <p>Every major claim of the three articles, the section that makes it, and where its evidence is: <a href="{ev["slug"]}.html">{html.escape(ev["title"])}</a>. The project's claim-by-claim grading is in the <a href="{REPO}/blob/main/reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md" rel="noopener">claim–evidence matrix</a>.</p>
  </section>
</main>
"""
    index += FOOT.format(repo=REPO, extra="")
    (SITE / "index.html").write_text(index, encoding="utf-8")
    print(f"built {len(pages) + 1} pages into {SITE.relative_to(ROOT)}/")


if __name__ == "__main__":
    build()
