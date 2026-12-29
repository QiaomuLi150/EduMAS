#!/usr/bin/env python3
"""Generate docs/assets/architecture-light.svg and architecture-dark.svg (the README's pipeline figure).

One layout, two palettes, so the variants cannot drift apart. The content is the system design's component table and
turn description (reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md sections 2 and 4); the numbered chips are the request flow.
Usage:  python docs/assets/make_architecture_svg.py
"""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent
W, H = 960, 802
FONT = 'Inter, "Helvetica Neue", Helvetica, Arial, sans-serif'      # the same stack as the evidence figures (scripts/m25/figures.py)

PALETTES = {
    "light": dict(ink="#1f2328", muted="#59636e", line="#8c959f", group="#f6f8fa", group_line="#d1d9e0",
                  blue=("#ddf4ff", "#0969da"), purple=("#fbefff", "#8250df"), green=("#dafbe1", "#1a7f37"),
                  orange=("#fff1e5", "#bc4c00"), gray=("#ffffff", "#8c959f"), badge_ink="#ffffff", strong="#8250df"),
    "dark": dict(ink="#e6edf3", muted="#9198a1", line="#6e7681", group="#151b23", group_line="#30363d",
                 blue=("#0c2d6b", "#58a6ff"), purple=("#2a1d4d", "#a371f7"), green=("#0f2e1a", "#3fb950"),
                 orange=("#3d1f08", "#f0883e"), gray=("#0d1117", "#6e7681"), badge_ink="#0d1117", strong="#a371f7"),
}

# geometry: four columns inside each group
X0, CW, GAP = 40, 200, 80 / 3
def col(i): return X0 + i * (CW + GAP)
def cx(i): return col(i) + CW / 2


def render(name: str) -> str:
    p = PALETTES[name]
    o: list[str] = []
    add = o.append

    def text(x, y, s, size=13, weight=400, fill=None, anchor="start", spacing=None):
        sp = f' letter-spacing="{spacing}"' if spacing else ""
        add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{fill or p["ink"]}" text-anchor="{anchor}"{sp}>{escape(s)}</text>')

    def group(y, h, label):
        add(f'<rect x="24" y="{y}" width="912" height="{h}" rx="14" fill="{p["group"]}" stroke="{p["group_line"]}"/>')
        text(44, y + 25, label, 11.5, 700, p["muted"], spacing="1.4")

    def badge(x, y, n, color):
        add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{color}"/>')
        text(x, y + 5, str(n), 14, 700, p["badge_ink"], "middle")

    def card(x, y, w, h, scheme, title, lines, num=None, dashed=False, strong=False, tsize=15):
        fill, stroke = scheme
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        sw = 2.4 if strong else 1.4
        add(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}/>')
        tx = x + 16
        if num is not None:
            badge(x + 26, y + 26, num, stroke)
            tx = x + 48
        text(tx, y + (31 if num is not None else 28), title, tsize, 700, p["ink"] if not dashed else p["muted"])
        for k, s in enumerate(lines):
            text(x + 16, y + (56 if num is not None else 50) + k * 17, s, 12.5, 400, p["muted"] if dashed else p["ink"])

    def arrow(points, dashed=False):
        d = "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in points)
        dash = ' stroke-dasharray="4 4"' if dashed else ""
        add(f'<path d="{d}" fill="none" stroke="{p["line"]}" stroke-width="1.8"{dash} marker-end="url(#ah)"/>')

    def dots(x, y, nums, color):
        """small numbered dots on a store card: which request-flow steps use it"""
        for k, n in enumerate(nums):
            cxx = x + k * 25
            add(f'<circle cx="{cxx:.1f}" cy="{y:.1f}" r="9.5" fill="{color}"/>')
            text(cxx, y + 4, str(n), 11.5, 700, p["badge_ink"], "middle")

    add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" font-family=\'{FONT}\' '
        f'aria-labelledby="t d"><title id="t">EduMAS architecture and request flow</title>'
        f'<desc id="d">A tutor app calls a FastAPI server. A turn runs nine numbered steps: bounded admission, normalise, extract, take the learner-state version, '
        f'control, generate, answer guard, publication transaction, remember. The turn uses the learner record, the curriculum, a PostgreSQL or SQLite store and an '
        f'OpenAI-compatible model server; textbook search and reply checks are optional and off.</desc>')
    add(f'<defs><marker id="ah" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{p["line"]}"/></marker></defs>')

    # --- lane 1: client and serving
    group(16, 112, "CLIENT AND SERVING")
    card(col(0), 52, CW, 60, p["blue"], "Streamlit tutor app", ["default interface, over HTTP"])
    card(col(1), 52, CW * 2 + GAP, 60, p["blue"], "Tutor server (FastAPI)", ["sessions, turns, profile, delete"])
    arrow([(col(0) + CW + 2, 82), (col(1) - 2, 82)])
    # legend
    lx = col(3)
    badge(lx + 13, 68, "1", p["purple"][1]); text(lx + 34, 73, "request flow, in order", 12.5, 400, p["ink"])
    add(f'<rect x="{lx:.1f}" y="88" width="26" height="18" rx="5" fill="{p["gray"][0]}" stroke="{p["gray"][1]}" stroke-dasharray="4 3"/>')
    text(lx + 34, 102, "optional, off by default", 12.5, 400, p["ink"])

    # --- lane 2: one turn
    group(146, 406, "ONE TURN")      # a short label, so the entry arrow from the server does not cross it
    text(916, 171, "src/edumas/service.py · Service.turn()", 11.5, 400, p["muted"], "end")
    r1, r2, r3 = 184, 318, 450
    h1, h2, h3 = 100, 116, 84
    # row 1: 1 -> 4, left to right
    card(col(0), r1, CW, h1, p["purple"], "Admission", ["bounded queue; beyond", "capacity: HTTP 429 +", "Retry-After"], 1)
    card(col(1), r1, CW, h1, p["purple"], "Normalise", ["ambiguous units or nothing", "to check: ask, with no", "model call"], 2)
    card(col(2), r1, CW, h1, p["purple"], "Extract", ["rules first, then a model", "proposes; a validator accepts", "or rejects; writes idempotent"], 3)
    card(col(3), r1, CW, h1, p["purple"], "Version", ["take a content-free", "digest of the learner's", "state"], 4)
    for i in range(3):
        arrow([(col(i) + CW + 2, r1 + h1 / 2), (col(i + 1) - 2, r1 + h1 / 2)])
    # row 2: 5 -> 8, right to left
    card(col(3), r2, CW, h2, p["purple"], "Control", ["deterministic controller", "reads derived state and the", "request; chooses the", "teaching move"], 5)
    card(col(2), r2, CW, h2, p["purple"], "Generate", ["prompt from the plan;", "one model call with a", "calculator tool"], 6)
    card(col(1), r2, CW, h2, p["purple"], "Answer guard", ["strip or replace a", "stated protected value"], 7)
    card(col(0), r2, CW, h2, p["purple"], "Publish", ["one transaction: lease", "current, turn not erased,", "evidence and version", "unchanged, insert reply"], 8, strong=True)
    for i in (3, 2, 1):
        arrow([(col(i) - 2, r2 + h2 / 2), (col(i - 1) + CW + 2, r2 + h2 / 2)])
    arrow([(cx(3), r1 + h1 + 2), (cx(3), r2 - 2)])
    # row 3: 9 and the replan path
    arrow([(cx(0), r2 + h2 + 2), (cx(0), r3 - 2)])
    card(col(0), r3, CW, h3, p["purple"], "Remember", ["the turn joins the learner's", "event history"], 9)
    # the entry arrow from the server down to step 1, and the replan note
    arrow([(cx(1), 112 + 2), (cx(1), 134), (cx(0), 134), (cx(0), r1 - 2)])
    add(f'<rect x="{col(1):.1f}" y="{r3}" width="{CW * 3 + GAP * 2:.1f}" height="{h3}" rx="10" fill="{p["gray"][0]}" stroke="{p["strong"]}" stroke-width="1.4" stroke-dasharray="5 4"/>')
    text(col(1) + 18, r3 + 32, "If any check in step 8 fails", 13.5, 700, p["ink"])
    text(col(1) + 18, r3 + 52, "roll back, replan from current state, and generate again", 12.5, 400, p["ink"])

    # --- lane 3: state, knowledge and model
    group(570, 216, "STATE, KNOWLEDGE AND MODEL")
    s1, sh = 612, 98
    card(col(0), s1, CW, sh, p["green"], "Learner record", ["per course, typed;", "state derived on read"])
    dots(col(0) + 22, s1 + sh - 15, [3, 4, 5, 6], p["green"][1])
    card(col(1), s1, CW, sh, p["green"], "Curriculum", ["concepts, prerequisites,", "exercises, hints, keys"])
    dots(col(1) + 22, s1 + sh - 15, [3, 5, 6], p["green"][1])
    card(col(2), s1, CW, sh, p["green"], "PostgreSQL or SQLite", ["runs, evidence, leases"])
    dots(col(2) + 22, s1 + sh - 15, [3, 8, 9], p["green"][1])
    card(col(3), s1, CW, sh, p["orange"], "Model server", ["OpenAI-compatible"])
    dots(col(3) + 22, s1 + sh - 15, [3, 6], p["orange"][1])
    o1 = 726
    card(col(1), o1, CW, 44, p["gray"], "Textbook search", [], dashed=True, tsize=13.5)
    dots(col(1) + CW - 22, o1 + 22, [6], p["gray"][1])
    card(col(2), o1, CW, 44, p["gray"], "Reply checks", [], dashed=True, tsize=13.5)
    dots(col(2) + CW - 22, o1 + 22, [7], p["gray"][1])
    text(col(0) + 2, o1 + 27, "numbered dots =", 11.5, 400, p["muted"])
    text(col(0) + 2, o1 + 43, "steps that use a store", 11.5, 400, p["muted"])
    add("</svg>")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    for n in PALETTES:
        (OUT / f"architecture-{n}.svg").write_text(render(n), encoding="utf-8")
        print("wrote", OUT / f"architecture-{n}.svg")
