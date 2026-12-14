"""M21 W1 workload-family scenarios (developer-authored; OFFLINE generation). Four structurally different families, three each:
  S sequential (each step uses the previous result)           -> expected path: single agent
  D decomposable evidence analysis (independent labelled units) -> positive collaboration control
  H heterogeneous (computation + separate conceptual claim)   -> single agent expected (no independent units)
  I interdependent cross-unit comparison (ranking / best)      -> NEGATIVE collaboration control (coordination costly)
Output formats are machine-checkable (verdict line, ranking line, labelled lines) so graders are objective. References use the E1 schema. DEV and FINAL seeds are separate. Templates are new
(none from M19/M20). Rational answers are accepted as integer, decimal or fraction (M20 E2-06 rubric defect)."""
from __future__ import annotations
import itertools, math, random, re
from .evalm20 import sha, num_re, _ref, grade   # noqa: F401

DEV_SEED, FINAL_SEED = 21070101, 21070102
FAMILY = ("sequential",) * 3 + ("decomposable",) * 3 + ("heterogeneous",) * 3 + ("interdependent",) * 3


def _r(seed, i): return random.Random(int(sha([seed, "w1", i])[:12], 16))
def money(v): return re.escape(f"{v:.2f}")
def verdict_re(labels, truth): return r"(?i)Verdicts?:\s*" + r"\s*,\s*".join(rf"{l}\s*=\s*{v}" for l, v in zip(labels, truth))


def scenario(seed: int, i: int):
    r = _r(seed, i); sid = f"W1-{i + 1:02d}"; fam = FAMILY[i]
    if i == 0:   # sequential: discount, coupon, tax
        p, d, c = r.choice([120, 160, 240, 300]), r.choice([15, 20, 25]), r.choice([5, 8, 10]); v = round((p * (1 - d / 100) - c) * 1.08, 2)
        return sid, fam, {"intent": "solve", "text": f"A store marks a ${p} item down {d}%. A coupon then takes ${c} off the reduced price, and 8% tax is applied to what remains. What is the final price, to the nearest cent?"}, _ref(["completed"], [money(v)], reference=f"${v:.2f}")
    if i == 1:   # sequential: rope ratio then half then cm
        L, a, b = r.choice([6, 9, 12, 15]), r.choice([1, 2, 3]), r.choice([4, 5, 7]); longer = L * max(a, b) / (a + b); v = longer / 2 * 100
        return sid, fam, {"intent": "solve", "text": f"A rope {L} m long is cut into two pieces in the ratio {a}:{b}. The longer piece is then cut exactly in half. How long, in centimetres, is one of those halves?"}, _ref(["completed"], [num_re(v, (0, 1, 2))], reference=f"{v:g} cm")
    if i == 2:   # sequential: compound growth, withdrawal, one more year
        n, rr, t, w = r.choice([2000, 3000, 5000]), r.choice([4, 5, 6]), r.choice([2, 3]), r.choice([300, 500]); v = round((n * (1 + rr / 100) ** t - w) * (1 + rr / 100))
        return sid, fam, {"intent": "solve", "text": f"${n} grows {rr}% per year, compounded annually, for {t} years. Then ${w} is withdrawn, and the remainder grows one more year at the same rate. What is the final amount to the nearest dollar?"}, _ref(["completed"], [num_re(v, (0,))], reference=f"${v}")
    if i == 3:   # decomposable: linear equation, 4 students
        a, x, b = r.choice([3, 4, 5, 6]), r.choice([4, 6, 7, 9]), r.choice([5, 7, 9]); c = a * x + b
        wrong = [(c + b) / a, c / a - b, (c - b) * a, x + 1]; cands = [x] + [w for w in wrong if abs(w - x) > 1e-9][:3]; r.shuffle(cands); labels = "ABCD"
        lines = "\n".join(f"Student {l}: x = {v:g}" for l, v in zip(labels, cands)); truth = ["C" if abs(v - x) < 1e-9 else "I" for v in cands]
        return sid, fam, {"intent": "solve", "text": f"Four students solved {a}x + {b} = {c}. Evaluate each answer.\n{lines}\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I` (C = correct, I = incorrect)."}, _ref(["completed"], [verdict_re(labels, truth)], reference=f"x = {x}; " + ",".join(truth))
    if i == 4:   # decomposable: gram -> kilogram conversions, 4 trials
        gs = [r.choice([250, 480, 725, 1300, 90]) for _ in range(4)]; claim = []
        for g in gs: claim.append(g / 1000 if r.random() < 0.5 else g / 100)
        labels = "ABCD"; lines = "\n".join(f"Trial {l}: {g} g = {c:g} kg" for l, g, c in zip(labels, gs, claim)); truth = ["C" if abs(c - g / 1000) < 1e-9 else "I" for g, c in zip(gs, claim)]
        return sid, fam, {"intent": "solve", "text": f"A lab technician converted four masses from grams to kilograms. Check each conversion.\n{lines}\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I` (C = conversion correct, I = incorrect)."}, _ref(["completed"], [verdict_re(labels, truth)], reference=",".join(truth))
    if i == 5:   # decomposable: percent change claims, 5 reports
        pairs = [(r.choice([40, 50, 80, 120]), 0) for _ in range(5)]; rows = []; truth = []
        for k, (p, _) in enumerate(pairs):
            q = p + r.choice([10, 20, 30, -10, -20]); true = round((q - p) / p * 100, 1); ok = r.random() < 0.5; shown = true if ok else round(true + r.choice([5, -5, 10]), 1)
            rows.append(f"Report {'ABCDE'[k]}: from {p} to {q} is a {shown:g}% change"); truth.append("C" if ok else "I")
        return sid, fam, {"intent": "solve", "text": "Five reports each state a percent change. Evaluate each report.\n" + "\n".join(rows) + "\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I, E=C` (C = correct, I = incorrect)."}, _ref(["completed"], [verdict_re("ABCDE", truth)], reference=",".join(truth))
    if i == 6:   # heterogeneous: volume + conceptual claim
        L, W, h = r.choice([1.5, 2.0, 2.4]), r.choice([0.8, 1.2]), r.choice([0.25, 0.30, 0.40]); v = L * W * h * 1000
        return sid, fam, {"intent": "solve", "text": f"A tank has a {L} m by {W} m base and holds water to a depth of {h} m. (a) How many liters does it hold? (b) Is this true or false: doubling the depth doubles the volume? Reply with exactly two lines: `Liters: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Liters:\s*{num_re(v, (0, 1))}", r"(?i)Claim:\s*TRUE"], reference=f"{v:g} L; TRUE")
    if i == 7:   # heterogeneous: series current + power claim
        R1, R2, V = r.choice([(4, 8), (6, 6), (10, 20)]) + (r.choice([12, 24, 36]),); cur = V / (R1 + R2)
        return sid, fam, {"intent": "solve", "text": f"A {R1} ohm and a {R2} ohm resistor are in series across {V} V. (a) What is the current in amperes? (b) True or false: doubling the voltage doubles the power dissipated? Reply with exactly two lines: `Current: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Current:\s*{num_re(cur, (1, 2, 3))}", r"(?i)Claim:\s*FALSE"], reference=f"{cur:g} A; FALSE (power x4)")
    if i == 8:   # heterogeneous: distance + claim
        a, t = r.choice([2, 3, 4]), r.choice([4, 5, 6]); d = 0.5 * a * t * t
        return sid, fam, {"intent": "solve", "text": f"A cart starts from rest and accelerates uniformly at {a} m/s^2 for {t} s. (a) How far does it travel, in metres? (b) True or false: its speed doubles if the time doubles? Reply with exactly two lines: `Distance: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Distance:\s*{num_re(d, (0, 1))}", r"(?i)Claim:\s*TRUE"], reference=f"{d:g} m; TRUE")
    if i == 9:   # interdependent: rank speeds
        rows = []; sp = []
        for k in range(4):
            dd, tt = r.choice([100, 200, 400, 800]), r.choice([12, 20, 36, 70, 140]); rows.append((dd, tt)); sp.append(dd / tt)
        if len({round(s, 6) for s in sp}) < 4: return scenario(seed + 1, i)
        order = sorted(range(4), key=lambda k: -sp[k]); labels = "ABCD"
        return sid, fam, {"intent": "solve", "text": "Four candidates ran different distances.\n" + "\n".join(f"Candidate {labels[k]}: {rows[k][0]} m in {rows[k][1]} s" for k in range(4)) + "\nRank the candidates from fastest to slowest. End with one final line exactly of the form `Ranking: B > A > D > C`."}, _ref(["completed"], [r"(?i)Ranking:\s*" + r"\s*>\s*".join(labels[k] for k in order)], reference=" > ".join(labels[k] for k in order))
    if i == 10:  # interdependent: rank densities
        rows = [(r.choice([30, 45, 60, 90]), r.choice([10, 15, 20, 40])) for _ in range(4)]; den = [m / v for m, v in rows]
        if len({round(x, 6) for x in den}) < 4: return scenario(seed + 1, i)
        order = sorted(range(4), key=lambda k: -den[k]); labels = "ABCD"
        return sid, fam, {"intent": "solve", "text": "Four samples were measured.\n" + "\n".join(f"Sample {labels[k]}: mass {rows[k][0]} g, volume {rows[k][1]} cm^3" for k in range(4)) + "\nRank the samples from densest to least dense. End with one final line exactly of the form `Ranking: B > A > D > C`."}, _ref(["completed"], [r"(?i)Ranking:\s*" + r"\s*>\s*".join(labels[k] for k in order)], reference=" > ".join(labels[k] for k in order))
    rows = [(r.choice([2, 3, 4, 6]), r.choice([3.0, 4.5, 5.4, 7.2, 9.0])) for _ in range(4)]; unit = [p / q for q, p in rows]   # i == 11: cheapest per item
    if len({round(x, 6) for x in unit}) < 4: return scenario(seed + 1, i)
    best = min(range(4), key=lambda k: unit[k]); labels = "ABCD"
    return sid, fam, {"intent": "solve", "text": "A school buys pencils in packs.\n" + "\n".join(f"Option {labels[k]}: {rows[k][0]} pencils for ${rows[k][1]:.2f}" for k in range(4)) + "\nWhich option is cheapest per pencil? End with one final line exactly of the form `Best: B`."}, _ref(["completed"], [rf"(?i)Best:\s*{labels[best]}\b"], reference=f"Option {labels[best]}")


def w1_manifest(seed: int) -> dict:
    rows = [scenario(seed, i) for i in range(12)]
    inputs = {"stage": "W1", "seed_commitment": sha([seed, "w1commit"])[:16], "groups": [{"id": a, "category": b, "turns": [{**c, "session": "main"}]} for a, b, c, _ in rows]}
    refs = {a: d for a, _, _, d in rows}
    return {"inputs": inputs, "references": refs, "inputs_sha256": sha(inputs), "references_sha256": sha(refs)}
