"""Generate every M25 figure from evidence/ (dependency-free SVG). Tables with the same numbers are in the reports."""
import json
from html import escape
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; E = ROOT / "evidence/m25"; OUT = ROOT / "reports/EDUMAS3_M25/figures"
J = lambda p: json.loads((E / p).read_text())
INK, INK2, GRID, ACCENT, MUTED, SURF = "#191919", "#666666", "#e6e6e6", "#257de0", "#b6b6b6", "#ffffff"
FONT = "font-family='system-ui, sans-serif'"

def text(x, y, s, size=13, fill=INK, anchor="start", weight="normal"):
    return f"<text x='{x}' y='{y}' font-size='{size}' fill='{fill}' text-anchor='{anchor}' font-weight='{weight}' {FONT}>{escape(str(s))}</text>"

def svg(w, h, body, title, sub):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}' role='img' aria-label='{escape(title)}'><rect width='{w}' height='{h}' fill='{SURF}'/>"
            + text(16, 26, title, 15, weight="600") + text(16, 45, sub, 12, INK2) + body + "</svg>\n")

def bars(name, title, sub, items, fmt, vmax=None):
    """items = [(label, value, highlighted)]"""
    w, left, top, row = 720, 230, 62, 30; vmax = vmax or max(v for _, v, _ in items) or 1; span = w - left - 90; body = ""
    for i, (lab, v, hi) in enumerate(items):
        y = top + i * row; bw = max(0, span * v / vmax); r = min(4, bw)
        body += text(left - 10, y + 15, lab, anchor="end")
        if bw: body += f"<path d='M{left},{y + 3} h{bw - r} q{r},0 {r},{r} v{16 - 2 * r} q0,{r} -{r},{r} h-{bw - r} z' fill='{ACCENT if hi else MUTED}'/>"
        body += text(left + bw + 8, y + 15, fmt(v))
    body += f"<line x1='{left}' y1='{top}' x2='{left}' y2='{top + row * len(items)}' stroke='{INK2}'/>"
    (OUT / name).write_text(svg(w, top + row * len(items) + 16, body, title, sub))

def lines(name, title, sub, xs, series, ylab):
    w, h, l, t, r, b = 720, 400, 70, 70, 130, 50; ymax = max(max(v) for _, v, _ in series) * 1.05; pw, ph = w - l - r, h - t - b
    X = lambda i: l + pw * i / (len(xs) - 1); Y = lambda v: t + ph * (1 - v / ymax); body = ""
    for k in range(5):
        v = ymax * k / 4; body += f"<line x1='{l}' y1='{Y(v)}' x2='{l + pw}' y2='{Y(v)}' stroke='{GRID}'/>" + text(l - 8, Y(v) + 4, f"{v / 1000:.0f}k", 11, INK2, "end")
    for i, x in enumerate(xs): body += text(X(i), t + ph + 18, x, 11, INK2, "middle")
    body += text(l + pw / 2, h - 10, "interactions in the learner's history", 12, INK2, "middle") + text(16, t - 8, ylab, 11, INK2)
    ends = sorted(((Y(v[-1]), n, c) for n, v, c in series)); placed = []
    for n, v, c in series:
        body += f"<polyline fill='none' stroke='{c}' stroke-width='2' points='" + " ".join(f"{X(i)},{Y(y)}" for i, y in enumerate(v)) + "'/>"
        body += "".join(f"<circle cx='{X(i)}' cy='{Y(y)}' r='4' fill='{c}' stroke='{SURF}' stroke-width='2'><title>{escape(n)}: {y:,.0f} tokens at {xs[i]} interactions</title></circle>" for i, y in enumerate(v))
    for y, n, c in ends:
        while any(abs(y - p) < 15 for p in placed): y -= 15
        placed.append(y); body += f"<rect x='{l + pw + 10}' y='{y - 5}' width='10' height='10' rx='2' fill='{c}'/>" + text(l + pw + 26, y + 4, n, 12)
    (OUT / name).write_text(svg(w, h, body, title, sub))

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    L = J("l/analysis.json"); B = J("l/blind_analysis.json")
    names = {"L1": "L1 recent window", "L2": "L2 retrieval", "L3": "L3 LLM summary", "L4": "L4 LLM profile", "L5": "L5 EduMAS", "L5s": "L5s EduMAS, no controller"}
    bars("l_quality.svg", "Acceptable replies out of 24, after blind review", "12 synthetic histories. EduMAS highlighted. No difference from L5 is statistically established.",
         [(names[a], B["arms"][a]["blind_adjusted_acceptable"], a.startswith("L5")) for a in names], lambda v: f"{v}/24", 24)
    bars("l_tokens.svg", "Lifecycle tokens for the same 24 replies", "Maintenance plus replies, provider-reported tokens (not money).",
         [(names[a], L["arms"][a]["lifecycle_tokens"], a.startswith("L5")) for a in names], lambda v: f"{v:,.0f}")
    by = L["by_length"]; k = 10
    series = [(lab, [row[a]["maintenance_tokens_per_history"] + k * row[a]["probe_tokens"] for row in by], c) for a, lab, c in (("L1", "L1 window", "#257de0"), ("L3", "L3 summary", "#f47230"), ("L4", "L4 profile", "#00b894"), ("L5", "L5 EduMAS", "#f2a600"))]
    lines("l_breakeven.svg", f"Tokens to maintain state and answer {k} questions", "Modelled from measured per-reply and per-history maintenance tokens in campaign L.", [str(r["interactions"]) for r in by], series, "tokens")
    X = J("e/analysis.json")["arms"]
    ex = {"X0": "X0 current rules", "X0n": "X0n + number words", "X1": "X1 model, validated", "X2": "X2 hybrid, validated", "X3": "X3 model, unvalidated"}
    bars("e_f1.svg", "Finding the student's answers: F1 on 96 messages", "Adopted arm highlighted.", [(ex[a], X[a]["f1"], a == "X2") for a in ex], lambda v: f"{v:.2f}", 1.0)
    bars("e_controls.svg", "Planted ineligible statements accepted as the student's answer (of 20)", "Quotes, others' answers, hypotheticals, injected text. X1 and X3 differ only by the validator.",
         [(ex[a], X[a]["false_observations_on_controls"], a == "X3") for a in ex], lambda v: f"{v}", 20)
    R = J("reliability/recovery.json")["summary"]
    rn = {"R0": "R0 naive retry", "R1": "R1 full restart", "R2": "R2 checkpoint resume", "R3": "R3 versioned resume"}
    bars("r_stale.svg", "Replies built from outdated learner data (of 27 crashes with a correction)", "Native PostgreSQL, SIGKILL, scripted model.", [(rn[p], int(R[p]["stale_publication_of_corrected_trials"].split("/")[0]), p == "R2") for p in rn], lambda v: f"{v}/27", 27)
    bars("r_calls.svg", "Extra model calls per recovery (mean)", "An undisturbed run makes 3 calls.", [(rn[p], R[p]["mean_redundant_calls"], p == "R3") for p in rn], lambda v: f"{v:.2f}")
    print(sorted(p.name for p in OUT.glob("*.svg")))

if __name__ == "__main__": main()
