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
    {"file": "A_WHEN_AGENT_CHECKPOINTS_GO_STALE.md", "slug": "when-agent-checkpoints-go-stale", "label": "Article A", "kind": "article",
     "topic": "Durable agent execution", "metric": "56% \u2192 0%", "metric_label": "stale replies after a crash",
     "teaser": "Resume a crashed agent turn from its checkpoint and still publish an answer that matches the user's latest data: "
               "version what the plan read, re-check it in the publishing transaction, and replan on a mismatch.",
     "colors": ("#4054e0", "#18206b"), "motif": "timeline"},
    {"file": "B_THE_ECONOMICS_OF_PERSISTENT_AGENT_INTELLIGENCE.md", "slug": "economics-of-persistent-agent-intelligence", "label": "Article B", "kind": "article",
     "topic": "Long-term agent memory", "metric": "75% \u2192 0%", "metric_label": "planted false facts stored",
     "teaser": "When an explicit, typed record of a user pays off, what it costs against summaries, RAG and model-written profiles, "
               "and why a validator between the model and storage is the part that makes memory safe.",
     "colors": ("#0e8a7d", "#0b3d3a"), "motif": "records"},
    {"file": "C_WHY_CORRECT_ANSWERS_DO_NOT_MAKE_GOOD_TUTORS.md", "slug": "why-correct-answers-do-not-make-good-tutors", "label": "Article C", "kind": "article",
     "topic": "Controlling LLM behaviour", "metric": "61% \u2192 83%", "metric_label": "acceptable teaching replies",
     "teaser": "Correct answers are only half of good help. Reading the user's request before the model is called, with a deterministic "
               "controller and output checks, cut answers given away during help requests from 35% to 8%.",
     "colors": ("#7b3fe4", "#2e1065"), "motif": "dialogue"},
    {"file": "ARTICLE_EVIDENCE_INDEX.md", "slug": "evidence-index", "label": "Evidence index", "kind": "index"},
]
FIGURE_DIRS = [SRC / "figures", ROOT / "reports" / "EDUMAS3_M25" / "figures"]


# ---- article covers (deterministic SVG, used on the site and in the README) ----
COVER_W, COVER_H = 1200, 630
COVER_FONT = "Inter, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"


def wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    return lines


def motif(kind: str) -> str:
    """A quiet line drawing on the right of the cover; white at low opacity."""
    w = 'stroke="#ffffff" fill="none" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "timeline":         # checkpoints, a crash, a version check, a published reply
        return f"""<g transform="translate(770 150)" {w}>
    <path d="M0 150 H360" stroke-opacity="0.35" stroke-width="4"/>
    <circle cx="20" cy="150" r="16" fill="#ffffff" fill-opacity="0.85" stroke-width="0"/>
    <circle cx="110" cy="150" r="16" fill="#ffffff" fill-opacity="0.85" stroke-width="0"/>
    <path d="M186 134 l32 32 M218 134 l-32 32" stroke-opacity="0.9" stroke-width="6"/>
    <path d="M110 120 C 150 40, 250 40, 290 120" stroke-opacity="0.55" stroke-width="4" stroke-dasharray="2 12"/>
    <rect x="252" y="128" width="76" height="44" rx="12" fill="#ffffff" fill-opacity="0.18" stroke-opacity="0.85" stroke-width="3"/>
    <path d="M270 150 l12 12 l24 -24" stroke-opacity="0.95" stroke-width="6"/>
    <text x="20" y="215" fill="#ffffff" fill-opacity="0.6" stroke="none" font-family="{COVER_FONT}" font-size="20" text-anchor="middle">ckpt</text>
    <text x="110" y="215" fill="#ffffff" fill-opacity="0.6" stroke="none" font-family="{COVER_FONT}" font-size="20" text-anchor="middle">ckpt</text>
    <text x="202" y="215" fill="#ffffff" fill-opacity="0.6" stroke="none" font-family="{COVER_FONT}" font-size="20" text-anchor="middle">crash</text>
    <text x="290" y="215" fill="#ffffff" fill-opacity="0.6" stroke="none" font-family="{COVER_FONT}" font-size="20" text-anchor="middle">publish</text>
  </g>"""
    if kind == "records":          # a typed record, one proposed write stopped by the validator
        rows = ""
        for i, (wd, op) in enumerate([(220, 0.85), (170, 0.85), (250, 0.85), (200, 0.35)]):
            y = 30 + i * 58
            dash = ' stroke-dasharray="10 10"' if op < 0.5 else ""
            rows += (f'<rect x="0" y="{y}" width="300" height="42" rx="10" fill="#ffffff" fill-opacity="{0.16 if op > 0.5 else 0.04}" '
                     f'stroke-opacity="{op}" stroke-width="3"{dash}/>'
                     f'<rect x="16" y="{y + 15}" width="56" height="12" rx="6" fill="#ffffff" fill-opacity="{op}" stroke-width="0"/>'
                     f'<rect x="86" y="{y + 15}" width="{wd - 100}" height="12" rx="6" fill="#ffffff" fill-opacity="{op * 0.55:.2f}" stroke-width="0"/>')
        return f"""<g transform="translate(760 110)" {w}>
    {rows}
    <path d="M346 40 L392 58 V104 C392 140 370 160 346 170 C322 160 300 140 300 104 V58 Z" fill="#ffffff" fill-opacity="0.14" stroke-opacity="0.9" stroke-width="4" transform="translate(16 0)"/>
    <path d="M344 104 l16 16 l30 -32" stroke-opacity="0.95" stroke-width="6"/>
  </g>"""
    # dialogue: a question, the chosen move, a hint ladder
    return f"""<g transform="translate(770 120)" {w}>
    <path d="M0 18 a18 18 0 0 1 18 -18 h214 a18 18 0 0 1 18 18 v56 a18 18 0 0 1 -18 18 h-170 l-36 28 v-28 h-8 a18 18 0 0 1 -18 -18 z" fill="#ffffff" fill-opacity="0.14" stroke-opacity="0.85" stroke-width="3"/>
    <rect x="24" y="26" width="160" height="12" rx="6" fill="#ffffff" fill-opacity="0.8" stroke-width="0"/>
    <rect x="24" y="52" width="110" height="12" rx="6" fill="#ffffff" fill-opacity="0.45" stroke-width="0"/>
    <path d="M110 150 a18 18 0 0 1 18 -18 h214 a18 18 0 0 1 18 18 v56 a18 18 0 0 1 -18 18 h-8 v28 l-36 -28 h-170 a18 18 0 0 1 -18 -18 z" fill="#ffffff" fill-opacity="0.26" stroke-opacity="0.95" stroke-width="3"/>
    <rect x="134" y="160" width="64" height="20" rx="10" fill="#ffffff" fill-opacity="0.9" stroke-width="0"/>
    <rect x="134" y="192" width="190" height="12" rx="6" fill="#ffffff" fill-opacity="0.6" stroke-width="0"/>
    <path d="M0 330 h70 v-30 h70 v-30 h70" stroke-opacity="0.55" stroke-width="4"/>
    <circle cx="35" cy="318" r="6" fill="#ffffff" fill-opacity="0.85" stroke-width="0"/>
    <circle cx="105" cy="288" r="6" fill="#ffffff" fill-opacity="0.6" stroke-width="0"/>
    <circle cx="175" cy="258" r="6" fill="#ffffff" fill-opacity="0.35" stroke-width="0"/>
  </g>"""


def cover_svg(p: dict) -> str:
    c1, c2 = p["colors"]
    title = "".join(
        f'<text x="72" y="{190 + i * 64}" font-size="54" font-weight="700" fill="#ffffff" letter-spacing="-1">{html.escape(t)}</text>'
        for i, t in enumerate(wrap(p["title"], 21)))
    eyebrow = html.escape(f'{p["label"]} \u00b7 {p["topic"]}'.upper())
    gid = f'g{p["slug"][:6]}'
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {COVER_W} {COVER_H}" width="{COVER_W}" height="{COVER_H}" role="img" aria-label="{html.escape(p["title"], quote=True)}: {html.escape(p["metric"] + " " + p["metric_label"], quote=True)}">
  <defs>
    <linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>
    <radialGradient id="{gid}h" cx="0.85" cy="0.1" r="0.7"><stop offset="0" stop-color="#ffffff" stop-opacity="0.22"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/></radialGradient>
  </defs>
  <rect width="{COVER_W}" height="{COVER_H}" rx="28" fill="url(#{gid})"/>
  <rect width="{COVER_W}" height="{COVER_H}" rx="28" fill="url(#{gid}h)"/>
  <g font-family="{COVER_FONT}">
    <text x="72" y="104" font-size="24" font-weight="700" letter-spacing="3" fill="#ffffff" fill-opacity="0.75">{eyebrow}</text>
    {title}
    <text x="72" y="532" font-size="104" font-weight="800" fill="#ffffff" letter-spacing="-2">{html.escape(p["metric"])}</text>
    <text x="76" y="578" font-size="30" fill="#ffffff" fill-opacity="0.82">{html.escape(p["metric_label"])}</text>
    <text x="1128" y="578" font-size="22" font-weight="600" fill="#ffffff" fill-opacity="0.6" text-anchor="end">EduMAS \u00b7 engineering article</text>
  </g>
  {motif(p["motif"])}
</svg>
"""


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
    <p>EduMAS v0.1.0 is a <strong>research preview</strong>. The measurements in these articles use synthetic learners, blind review by coding agents and one local model (Qwen3.8-27B); every major claim links to its evidence.</p>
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
        meta = (f'<p class="meta"><span class="tag">{"Engineering article" if p["kind"] == "article" else "Reference"}</span>'
                f'<span>Released with v0.1.0 · {RELEASE_DATE}</span><span>{p["minutes"]} min read</span></p>')
        sub = f'<p class="subtitle">{html.escape(p["subtitle"])}</p>' if p["subtitle"] else ""
        label = f'<p class="eyebrow">{p["label"]}{" · " + p["topic"] if p.get("topic") else ""}</p>'
        src_link = f'<a href="{SRC_URL}/{p["file"]}" rel="noopener">Markdown source</a>'
        key = ""
        if p.get("metric"):
            c1, c2 = p["colors"]
            key = (f'<div class="keyresult" style="--k1:{c1};--k2:{c2}"><p class="k-eyebrow">Key result</p>'
                   f'<p class="k-num">{html.escape(p["metric"])}</p><p class="k-label">{html.escape(p["metric_label"])}</p></div>')
        page = HEAD.format(title=html.escape(p["title"] + " · EduMAS"), desc=html.escape(desc, quote=True), og="article",
                           nav=nav_html(f'{p["slug"]}.html'), repo=REPO)
        page += f"""<div class="progress" aria-hidden="true"></div>
<div class="layout">
  <aside class="toc" aria-label="On this page"><p>On this page</p>{toc_html(p["toc"])}</aside>
  <main id="main" class="article">
    <header class="article-head">{label}<h1>{html.escape(p["title"])}</h1>{sub}{key}{meta}<p class="links">{src_link} · <a href="index.html">All articles</a></p>
    <details class="toc-m"><summary>On this page</summary>{toc_html(p["toc"])}</details></header>
    <div class="prose{" has-claim" if p["kind"] == "article" else ""}">
{p["content"]}
    </div>
    <nav class="pager" aria-label="Article navigation">{pn}</nav>
  </main>
</div>
"""
        page += FOOT.format(repo=REPO, extra=MERMAID_JS if p["mermaid"] else "")
        (SITE / f'{p["slug"]}.html').write_text(page, encoding="utf-8")

    covers = SITE / "assets" / "covers"
    covers.mkdir(parents=True, exist_ok=True)
    cards = ""
    for p in arts:
        (covers / f'{p["slug"]}.svg').write_text(cover_svg(p), encoding="utf-8")
        cards += f"""    <article class="card">
      <a class="card-cover" href="{p["slug"]}.html" tabindex="-1" aria-hidden="true"><img src="assets/covers/{p["slug"]}.svg" alt="" width="1200" height="630"></a>
      <div class="card-body">
      <p class="eyebrow">{p["label"]} · {html.escape(p["topic"])}</p>
      <h2><a href="{p["slug"]}.html">{html.escape(p["title"])}</a></h2>
      <p class="card-metric"><strong>{html.escape(p["metric"])}</strong> {html.escape(p["metric_label"])}</p>
      <p>{html.escape(p["teaser"])}</p>
      <p class="meta"><span class="tag">Engineering article</span><span>{p["minutes"]} min read</span></p>
      <p class="links"><a class="btn" href="{p["slug"]}.html">Read the article</a> <a href="{SRC_URL}/{p["file"]}" rel="noopener">Markdown source</a></p>
      </div>
    </article>
"""
    ev = next(p for p in pages if p["kind"] == "index")
    index = HEAD.format(title="EduMAS engineering articles", desc="Three engineering articles from EduMAS: durable agent execution, the economics of long-term agent memory, and controlling how an LLM helps.",
                        og="website", nav=nav_html("index.html"), repo=REPO)
    index += f"""<main id="main" class="home">
  <section class="hero">
    <p class="eyebrow">EduMAS v0.1.0 · engineering articles</p>
    <h1>Building LLM agents that remember their users and stay correct</h1>
    <p class="lead">Three deep dives from EduMAS, a stateful LLM tutoring agent on FastAPI and PostgreSQL. Each takes a failure mode that every agent with user memory meets in production, measures it, and ships a fix: stale replies after a crash, the cost and safety of long-term memory, and control over how the model helps.</p>
    <ul class="hero-stats" aria-label="Headline results">
      <li><strong>56% → 0%</strong><span>stale replies after a crash</span></li>
      <li><strong>75% → 0%</strong><span>planted false facts stored</span></li>
      <li><strong>35% → 8%</strong><span>answers given away during help</span></li>
    </ul>
    <p class="hero-note">Measured with synthetic learners, blind review by coding agents and one local model (Qwen3.8-27B). Every claim links to its evidence.</p>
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
