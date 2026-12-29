"""Generate every M25 figure from evidence/ (dependency-free SVG). Tables with the same numbers are in the reports."""
import json
from html import escape
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; E = ROOT / "evidence/m25"; OUT = ROOT / "reports/EDUMAS3_M25/figures"
J = lambda p: json.loads((E / p).read_text())
# One visual system for every figure in the repository (M25, M26-F and the M28 articles reuse these helpers):
# a single typeface stack, an Okabe-Ito accent that survives colour-blindness and greyscale print, round axis ticks with light
# gridlines, a label column sized to its longest label (nothing is clipped), wrapped subtitles, and a key that says what the
# highlighted bars are. Plain SVG, no plotting library, so `--check` can compare files byte for byte.
INK, INK2, INK3, GRID, AXIS, ACCENT, MUTED, SURF = "#1a1a1a", "#4d4d4d", "#767676", "#e8e8e8", "#8a8a8a", "#0072b2", "#c4c4c4", "#ffffff"
SERIES = {"blue": "#0072b2", "vermillion": "#d55e00", "green": "#009e73", "orange": "#e69f00", "grey": "#7a7a7a"}
FONT = "font-family='Inter, &quot;Helvetica Neue&quot;, Helvetica, Arial, sans-serif'"
W = 720


def tw(s, size=13):
    """Approximate rendered width of s (Inter metrics, rounded up so labels never touch an edge)."""
    narrow, wide = set("fijlrtI.,:;'|!() "), set("mwMW@%")
    return size * sum(0.34 if c in narrow else 0.86 if c in wide else 0.62 if c.isupper() or c.isdigit() else 0.56 for c in str(s))


def wrap(s, width, size=12):
    lines, cur = [], ""
    for word in str(s).split():
        nxt = f"{cur} {word}".strip()
        if cur and tw(nxt, size) > width: lines.append(cur); cur = word
        else: cur = nxt
    return lines + ([cur] if cur else [])


def text(x, y, s, size=13, fill=INK, anchor="start", weight="normal"):
    return f"<text x='{x:g}' y='{y:g}' font-size='{size}' fill='{fill}' text-anchor='{anchor}' font-weight='{weight}' {FONT}>{escape(str(s))}</text>"


def header(title, sub, key=None):
    """Title, wrapped subtitle and an optional key; returns (svg, y where the plot may start)."""
    body = text(16, 28, title, 15, weight="600"); y = 28
    for line in wrap(sub, W - 32): y += 17; body += text(16, y, line, 12, INK2)
    if key:
        y += 22; x = 16
        for colour, label in key:
            body += f"<rect x='{x}' y='{y - 9}' width='11' height='11' rx='2' fill='{colour}'/>" + text(x + 17, y + 1, label, 12, INK2); x += 17 + tw(label, 12) + 22
    return body, y + 18


def svg(h, body, title):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{h:g}' viewBox='0 0 {W} {h:g}' role='img' aria-label='{escape(title)}'>"
            f"<rect width='{W}' height='{h:g}' fill='{SURF}'/>" + body + "</svg>\n")


def ticks(vmax, n=5):
    """Round tick values from 0 to at least vmax (steps of 1, 2, 2.5 or 5 times a power of ten)."""
    import math
    raw = vmax / n; mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    k = math.ceil(vmax / step - 1e-9); return [round(i * step, 10) for i in range(k + 1)]


def tick_label(v):
    if v >= 1000: return f"{v / 1000:g}k"
    return f"{v:g}"


def pct(v): return f"{v:.0f}%"


def rates(items, n, ref=None, ref_name=None):
    """Counts -> percentages. items = [(label, count, highlighted)], n = the denominator (one number, or one per item).
    With ref (the label of the comparison bar) every highlighted bar also says how far it moved, in percentage points."""
    ns = n if isinstance(n, (list, tuple)) else [n] * len(items)
    out = [(lab, 100 * v / d, hi) for (lab, v, hi), d in zip(items, ns)]
    if ref is None: return out
    base = next(v for lab, v, _ in out if lab == ref)
    return [(lab, v, hi, f"{v - base:+.0f} pts".replace("-", "\u2212") + f" vs {ref_name or ref}" if hi else "") for lab, v, hi in out]


def bars(name, title, sub, items, fmt, vmax=None, key=("adopted design", "alternatives"), unit=""):
    """items = [(label, value, highlighted)] or [(label, value, highlighted, note)]; key = (meaning of a highlighted bar,
    meaning of a grey bar), or None for no key; unit is appended to the axis tick labels (for example "%")."""
    items = [it if len(it) == 4 else (*it, "") for it in items]
    row, bh = 30, 18
    hdr, top = header(title, sub, [(ACCENT, key[0]), (MUTED, key[1])] if key else None)
    left = 16 + max(tw(lab) for lab, _, _, _ in items) + 12
    span = W - left - 16 - max(tw(fmt(v), 12.5) + (tw(note, 12) + 8 if note else 0) for _, v, _, note in items) - 10
    if vmax:      # a fixed scale (100%, or a denominator): the axis ends there and that value is labelled
        tk = [t for t in ticks(vmax) if t < vmax]; tk = (tk[:-1] if vmax - tk[-1] < 0.4 * (tk[1] - tk[0]) else tk) + [vmax]
    else: tk = ticks(max(v for _, v, _, _ in items) or 1); vmax = tk[-1]
    X = lambda v: left + span * v / vmax
    plot_h = row * len(items); body = hdr
    for t in tk: body += f"<line x1='{X(t):.1f}' y1='{top - 4}' x2='{X(t):.1f}' y2='{top + plot_h}' stroke='{GRID}'/>"
    for i, (lab, v, hi, note) in enumerate(items):
        y = top + i * row + (row - bh) / 2; bw = max(0.0, X(v) - left)
        body += text(left - 10, y + 13, lab, anchor="end", fill=INK)
        if bw: body += f"<rect x='{left}' y='{y:g}' width='{bw:.1f}' height='{bh}' fill='{ACCENT if hi else MUTED}'/>"
        body += text(left + bw + 6, y + 13, fmt(v), 12.5, INK, weight="600" if hi else "normal")
        if note: body += text(left + bw + 6 + tw(fmt(v), 12.5) + 8, y + 13, note, 12, ACCENT, weight="600")
    yb = top + plot_h
    body += f"<line x1='{left}' y1='{top - 4}' x2='{left}' y2='{yb}' stroke='{AXIS}'/><line x1='{left}' y1='{yb}' x2='{X(vmax):.1f}' y2='{yb}' stroke='{AXIS}'/>"
    for t in tk: body += f"<line x1='{X(t):.1f}' y1='{yb}' x2='{X(t):.1f}' y2='{yb + 4}' stroke='{AXIS}'/>" + text(X(t), yb + 17, tick_label(t) + unit, 11, INK3, "middle")
    (OUT / name).write_text(svg(yb + 30, body, title))


MARKERS = ("circle", "square", "triangle", "diamond")


def marker(kind, x, y, c, tip):
    t = f"<title>{escape(tip)}</title>"
    if kind == "circle": return f"<circle cx='{x:.1f}' cy='{y:.1f}' r='4' fill='{c}' stroke='{SURF}' stroke-width='1.5'>{t}</circle>"
    if kind == "square": return f"<rect x='{x - 3.6:.1f}' y='{y - 3.6:.1f}' width='7.2' height='7.2' fill='{c}' stroke='{SURF}' stroke-width='1.5'>{t}</rect>"
    pts = ((0, -5), (4.6, 3.4), (-4.6, 3.4)) if kind == "triangle" else ((0, -5), (5, 0), (0, 5), (-5, 0))
    return f"<polygon points='" + " ".join(f"{x + a:.1f},{y + b:.1f}" for a, b in pts) + f"' fill='{c}' stroke='{SURF}' stroke-width='1.5'>{t}</polygon>"


def lines(name, title, sub, xs, series, ylab, xlab="interactions in the learner's history"):
    """series = [(name, values, colour)]; categorical x, evenly spaced; each line has its own marker shape and a direct label."""
    hdr, t = header(title, sub); t += 14
    h, l, r, b = 420, 64, 140, 52; pw, ph = W - l - r, h - t - b
    tk = ticks(max(max(v) for _, v, _ in series)); ymax = tk[-1]
    X = lambda i: l + pw * i / (len(xs) - 1); Y = lambda v: t + ph * (1 - v / ymax); body = hdr
    for v in tk: body += f"<line x1='{l}' y1='{Y(v):.1f}' x2='{l + pw}' y2='{Y(v):.1f}' stroke='{GRID}'/>" + text(l - 8, Y(v) + 4, tick_label(v), 11, INK3, "end")
    body += f"<line x1='{l}' y1='{t}' x2='{l}' y2='{t + ph}' stroke='{AXIS}'/><line x1='{l}' y1='{t + ph}' x2='{l + pw}' y2='{t + ph}' stroke='{AXIS}'/>"
    for i, x in enumerate(xs): body += f"<line x1='{X(i):.1f}' y1='{t + ph}' x2='{X(i):.1f}' y2='{t + ph + 4}' stroke='{AXIS}'/>" + text(X(i), t + ph + 18, x, 11, INK3, "middle")
    body += text(l + pw / 2, h - 12, xlab, 12, INK2, "middle") + text(l - 8, t - 12, ylab, 11, INK2, "end")
    placed = []
    for k, (n, v, c) in enumerate(series):
        body += f"<polyline fill='none' stroke='{c}' stroke-width='2' stroke-linejoin='round' points='" + " ".join(f"{X(i):.1f},{Y(y):.1f}" for i, y in enumerate(v)) + "'/>"
        body += "".join(marker(MARKERS[k % 4], X(i), Y(y), c, f"{n}: {y:,.0f} {ylab} at {xs[i]} interactions") for i, y in enumerate(v))
    for y, k, n, c in sorted((Y(v[-1]), k, n, c) for k, (n, v, c) in enumerate(series)):
        while any(abs(y - p) < 16 for p in placed): y += 16
        placed.append(y); body += marker(MARKERS[k % 4], l + pw + 16, y, c, n) + text(l + pw + 26, y + 4, n, 12, INK)
    (OUT / name).write_text(svg(h, body, title))


def main():
    F = SERIES
    OUT.mkdir(parents=True, exist_ok=True)
    L = J("l/analysis.json"); B = J("l/blind_analysis.json")
    names = {"L1": "L1 recent window", "L2": "L2 retrieval", "L3": "L3 LLM summary", "L4": "L4 LLM profile", "L5": "L5 EduMAS", "L5s": "L5s EduMAS, no controller"}
    bars("l_quality.svg", "Acceptable replies after blind review", "Synthetic histories, blind review by a coding agent; higher is better. No difference from L5 is statistically established.",
         rates([(names[a], B["arms"][a]["blind_adjusted_acceptable"], a.startswith("L5")) for a in names], 24), pct, 100, key=("EduMAS", "other ways to keep the learner"), unit="%")
    tok = {a: L["arms"][a]["lifecycle_tokens"] for a in names}
    bars("l_tokens.svg", "Lifecycle tokens for the same replies", "Maintenance plus replies, provider-reported tokens (not money); lower is better.",
         [(names[a], tok[a], a.startswith("L5"), f"{100 * (tok[a] / tok['L2'] - 1):+.0f}% vs L2".replace("-", "\u2212") if a.startswith("L5") else "") for a in names], lambda v: f"{v:,.0f}", key=("EduMAS", "other ways to keep the learner"))      # compared with the cheapest alternative
    by = L["by_length"]; k = 10
    series = [(lab, [row[a]["maintenance_tokens_per_history"] + k * row[a]["probe_tokens"] for row in by], c) for a, lab, c in (("L5", "L5 EduMAS", F["blue"]), ("L1", "L1 window", F["orange"]), ("L3", "L3 summary", F["vermillion"]), ("L4", "L4 profile", F["green"]))]
    lines("l_breakeven.svg", f"Tokens to maintain state and answer {k} questions", "Modelled from measured per-reply and per-history maintenance tokens in campaign L.", [str(r["interactions"]) for r in by], series, "tokens")
    X = J("e/analysis.json")["arms"]
    ex = {"X0": "X0 current rules", "X0n": "X0n + number words", "X1": "X1 model, validated", "X2": "X2 hybrid, validated", "X3": "X3 model, unvalidated"}
    bars("e_f1.svg", "Finding the student's answers: F1 on live messages", "Higher is better. The adopted hybrid is within 0.01 of the model-on-every-message arm with about 29% fewer extraction calls.", [(ex[a], X[a]["f1"], a == "X2") for a in ex], lambda v: f"{v:.2f}", 1.0)
    bars("e_controls.svg", "Planted ineligible statements stored as the student's answer", "Quotes, others' answers, hypotheticals, injected text; lower is better. X1 and X3 differ only by the validator.",
         rates([(ex[a], X[a]["false_observations_on_controls"], a == "X2") for a in ex], 20, ref=ex["X3"], ref_name="no validator"), pct, 100, unit="%")
    R = J("reliability/recovery.json")["summary"]
    rn = {"R0": "R0 naive retry", "R1": "R1 full restart", "R2": "R2 checkpoint resume", "R3": "R3 versioned resume"}
    bars("r_stale.svg", "Replies built from outdated learner data after a crash with a correction", "Native PostgreSQL, real SIGKILL, scripted model; lower is better.",
         rates([(rn[p], int(R[p]["stale_publication_of_corrected_trials"].split("/")[0]), p == "R3") for p in rn], 27, ref=rn["R2"], ref_name="R2"), pct, 100, key=("shipped policy", "alternatives"), unit="%")
    calls = {p: R[p]["mean_redundant_calls"] for p in rn}
    bars("r_calls.svg", "Extra model calls per recovery (mean)", "An undisturbed run makes 3 calls; lower is better. R2 is cheapest but publishes stale replies (previous figure).",
         [(rn[p], calls[p], p == "R3", f"{100 * (calls[p] / calls['R1'] - 1):+.0f}% vs R1".replace("-", "\u2212") if p == "R3" else "") for p in rn], lambda v: f"{v:.2f}", key=("shipped policy", "alternatives"))
    print(sorted(p.name for p in OUT.glob("*.svg")))

if __name__ == "__main__": main()
