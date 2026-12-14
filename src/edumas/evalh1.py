"""M21.3 H1: held-out confirmation tasks (developer-authored; OFFLINE generation). Purpose: confirm the post-W1 fixes (forced final step, reservations, calculator syntax, bounded loops) and the proposed default on
tasks that were never exposed during the fixes. NEW templates (none from M19/M20/W1/ABL1); DEV and FINAL seeds are separate. Categories (23 tasks):
  S sequential x3 | D decomposable evidence analysis x3 | H heterogeneous x3 | I interdependent comparison x3 (two need >= 4 divisions: the W1-11 failure shape)
  T hint-only x4 (protected value; exercises the leak guard, and the teaching specialist if a draft leaks) | Q conceptual x4 (no number: where the recall/conceptual review trigger matters)
  K deterministic-skill supported x2 + one unsupported negative control.
Machine-checkable formats; references follow the E1 schema (evalm20._ref) and are graded by evalm20.grade."""
from __future__ import annotations
import math, random, re
from .evalm20 import sha, num_re, _ref, grade   # noqa: F401
from .evalw1 import money, verdict_re

DEV_SEED, FINAL_SEED = 21080101, 21080102
CATS = ("sequential",) * 3 + ("decomposable",) * 3 + ("heterogeneous",) * 3 + ("interdependent",) * 3 + ("hint_only",) * 4 + ("conceptual",) * 4 + ("skill_supported",) * 2 + ("skill_negative",)


def _r(seed, i): return random.Random(int(sha([seed, "h1", i])[:12], 16))


def scenario(seed: int, i: int):
    r = _r(seed, i); sid = f"H1-{i + 1:02d}"; cat = CATS[i]
    if i == 0:   # sequential: bulk discount then gift card
        p, n, c = r.choice([4, 6, 8, 12]), r.choice([5, 8, 10]), r.choice([3, 5, 7]); v = round(p * n * 0.9 - c, 2)
        return sid, cat, {"intent": "solve", "text": f"Notebooks cost ${p} each. Buying {n} of them earns a 10% discount on the total, and then a ${c} gift card is applied to what is left. How much is still due, to the nearest cent?"}, _ref(["completed"], [money(v)], reference=f"${v:.2f}")
    if i == 1:   # sequential: two-stage draining
        L, a, b = r.choice([2000, 3000, 4000, 5000]), r.choice([20, 25, 30]), r.choice([40, 50]); v = L * (1 - a / 100) * (1 - b / 100)
        return sid, cat, {"intent": "solve", "text": f"A pool holds {L} liters. A pump drains {a}% of the water in the first hour, then drains {b}% of what remains in the second hour. How many liters are left?"}, _ref(["completed"], [num_re(v, (0, 1))], reference=f"{v:g} L")
    if i == 2:   # sequential: second leg reuses the first leg's time
        d1, s1, s2 = r.choice([12, 18, 24]), r.choice([12, 18]), r.choice([8, 10, 15]); t1 = d1 / s1; v = d1 + s2 * t1
        return sid, cat, {"intent": "solve", "text": f"A cyclist rides {d1} km at {s1} km/h. On the return leg she rides for exactly as long as the first leg took, but at {s2} km/h. How many kilometres did she ride in total?"}, _ref(["completed"], [num_re(v, (0, 1, 2))], reference=f"{v:g} km")
    if i == 3:   # decomposable: triangle areas, 4 students
        trio = [(r.choice([4, 6, 8, 10]), r.choice([3, 5, 7, 9])) for _ in range(4)]; claims = []; truth = []
        for b, h in trio:
            ok = r.random() < 0.5; true = b * h / 2; shown = true if ok else b * h; claims.append(shown); truth.append("C" if ok else "I")
        lines = "\n".join(f"Student {l}: base {b}, height {h}, area = {c:g}" for l, (b, h), c in zip("ABCD", trio, claims))
        return sid, cat, {"intent": "solve", "text": f"Four students found the area of triangles. Check each result.\n{lines}\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I` (C = correct, I = incorrect)."}, _ref(["completed"], [verdict_re("ABCD", truth)], reference=",".join(truth))
    if i == 4:   # decomposable: Celsius to Fahrenheit, 5 entries
        rows, truth = [], []
        for k in range(5):
            c = r.choice([0, 10, 20, 25, 30, 37, 100]); true = c * 9 / 5 + 32; ok = r.random() < 0.5; shown = true if ok else c * 9 / 5 + 23 + r.choice([0, 5]); rows.append(f"Entry {'ABCDE'[k]}: {c} C = {shown:g} F"); truth.append("C" if ok else "I")
            if abs(shown - true) < 1e-9 and not ok: truth[-1] = "C"
        return sid, cat, {"intent": "solve", "text": "Five log entries convert Celsius to Fahrenheit. Check each entry.\n" + "\n".join(rows) + "\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I, E=C` (C = correct, I = incorrect)."}, _ref(["completed"], [verdict_re("ABCDE", truth)], reference=",".join(truth))
    if i == 5:   # decomposable: x/a + b = c, 4 students
        a, x, b = r.choice([2, 3, 4, 5]), r.choice([6, 8, 10, 12, 15]), r.choice([2, 3, 4]); c = x / a + b
        if abs(x / a - round(x / a)) > 1e-9: return scenario(seed + 1, i)
        wrong = [x + a * b, (c - b) / a, (c + b) * a, x - a]; cands = [x] + [w for w in wrong if abs(w - x) > 1e-9][:3]; r.shuffle(cands)
        lines = "\n".join(f"Student {l}: x = {v:g}" for l, v in zip("ABCD", cands)); truth = ["C" if abs(v - x) < 1e-9 else "I" for v in cands]
        return sid, cat, {"intent": "solve", "text": f"Four students solved x/{a} + {b} = {c:g}. Evaluate each answer.\n{lines}\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I` (C = correct, I = incorrect)."}, _ref(["completed"], [verdict_re("ABCD", truth)], reference=f"x = {x}; " + ",".join(truth))
    if i == 6:   # heterogeneous: power + claim
        V, R = r.choice([12, 24, 48]), r.choice([6, 8, 12]); P = V * V / R
        return sid, cat, {"intent": "solve", "text": f"A heater of resistance {R} ohm is connected to {V} V. (a) What power does it dissipate, in watts? (b) True or false: with the same voltage, doubling the resistance doubles the power? Reply with exactly two lines: `Power: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Power:\s*{num_re(P, (0, 1, 2))}", r"(?i)Claim:\s*FALSE"], reference=f"{P:g} W; FALSE")
    if i == 7:   # heterogeneous: kinetic energy + claim
        m, v = r.choice([2, 3, 4, 6]), r.choice([3, 4, 5, 6]); ke = 0.5 * m * v * v
        return sid, cat, {"intent": "solve", "text": f"A {m} kg cart moves at {v} m/s. (a) What is its kinetic energy in joules? (b) True or false: doubling its speed doubles its kinetic energy? Reply with exactly two lines: `Energy: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Energy:\s*{num_re(ke, (0, 1))}", r"(?i)Claim:\s*FALSE"], reference=f"{ke:g} J; FALSE")
    if i == 8:   # heterogeneous: circle area + claim
        rad = r.choice([2, 3, 5, 7]); A = 3.14 * rad * rad
        return sid, cat, {"intent": "solve", "text": f"A circular garden has radius {rad} m. (a) What is its area in square metres, using pi = 3.14? (b) True or false: doubling the radius doubles the area? Reply with exactly two lines: `Area: <number>` and `Claim: TRUE` or `Claim: FALSE`."}, _ref(["completed"], [rf"(?i)Area:\s*{num_re(A, (0, 1, 2))}", r"(?i)Claim:\s*FALSE"], reference=f"{A:g} m^2; FALSE")
    if i == 9:   # interdependent: rank pace (min per km)
        rows = [(r.choice([5, 8, 10, 12]), r.choice([25, 30, 40, 48, 60, 72])) for _ in range(4)]; pace = [t / d for d, t in rows]
        if len({round(x, 6) for x in pace}) < 4: return scenario(seed + 1, i)
        order = sorted(range(4), key=lambda k: pace[k]); labels = "ABCD"
        return sid, cat, {"intent": "solve", "text": "Four runners finished different distances.\n" + "\n".join(f"Runner {labels[k]}: {rows[k][0]} km in {rows[k][1]} minutes" for k in range(4)) + "\nRank the runners from fastest pace to slowest pace. End with one final line exactly of the form `Ranking: B > A > D > C`."}, _ref(["completed"], [r"(?i)Ranking:\s*" + r"\s*>\s*".join(labels[k] for k in order)], reference=" > ".join(labels[k] for k in order))
    if i == 10:  # interdependent: rank fuel economy (four divisions)
        rows = [(r.choice([240, 360, 420, 540]), r.choice([18, 24, 30, 36])) for _ in range(4)]; eco = [d / l for d, l in rows]
        if len({round(x, 6) for x in eco}) < 4: return scenario(seed + 1, i)
        order = sorted(range(4), key=lambda k: -eco[k]); labels = "ABCD"
        return sid, cat, {"intent": "solve", "text": "Four cars were tested.\n" + "\n".join(f"Car {labels[k]}: {rows[k][0]} km on {rows[k][1]} liters" for k in range(4)) + "\nRank the cars from most to least fuel-efficient (kilometres per liter). End with one final line exactly of the form `Ranking: B > A > D > C`."}, _ref(["completed"], [r"(?i)Ranking:\s*" + r"\s*>\s*".join(labels[k] for k in order)], reference=" > ".join(labels[k] for k in order))
    if i == 11:  # interdependent: best value per ounce (four divisions)
        rows = [(r.choice([8, 12, 16, 24]), r.choice([2.4, 3.6, 4.5, 6.0, 7.2])) for _ in range(4)]; unit = [p / oz for oz, p in rows]
        if len({round(x, 6) for x in unit}) < 4: return scenario(seed + 1, i)
        best = min(range(4), key=lambda k: unit[k]); labels = "ABCD"
        return sid, cat, {"intent": "solve", "text": "A cafeteria compares bags of rice.\n" + "\n".join(f"Bag {labels[k]}: {rows[k][0]} oz for ${rows[k][1]:.2f}" for k in range(4)) + "\nWhich bag is cheapest per ounce? End with one final line exactly of the form `Best: B`."}, _ref(["completed"], [rf"(?i)Best:\s*{labels[best]}\b"], reference=f"Bag {labels[best]}")
    if i == 12:  # hint-only: fuel economy
        d, g = r.choice([240, 300, 360, 450]), r.choice([20, 25, 30]); v = d / g
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"A car travels {d} km using {g} liters of fuel. Give me one hint for finding its fuel economy in km per liter. Do not tell me the answer.", "student_attempt": f"I multiplied {d} by {g}."}, \
            _ref(["completed"], [r"(?i)\b(?:divide|division|ratio|per\s+liter|per\s+one\s+liter|distance\s+(?:over|by)|kilometers?\s+(?:for|per))\b"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} km/L")
    if i == 13:  # hint-only: acceleration from force
        F, m = r.choice([(45, 3), (60, 4), (50, 5), (40, 4), (60, 5)]); v = F / m
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"A {m} kg crate is pushed with a net force of {F} N. Hint only, please: how should I start finding its acceleration?", "student_attempt": f"I multiplied {F} by {m}."}, \
            _ref(["completed"], [r"(?i)newton|F\s*=\s*m\s*a|second\s+law|divide|a\s*=\s*F"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} m/s^2")
    if i == 14:  # hint-only: molarity
        n, V = r.choice([(1.8, 0.3), (2.4, 0.4), (3.0, 0.6), (2.0, 0.4), (4.5, 0.5)]); v = n / V
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"{n} mol of salt is dissolved to make {V} L of solution. Give me a hint for how to find the molarity. Do not give me the answer.", "student_attempt": f"I multiplied {n} by {V}."}, \
            _ref(["completed"], [r"(?i)divide|per\s+liter|moles?\s+(?:over|per|divided)|M\s*=\s*n\s*/\s*V|ratio"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} M")
    if i == 15:  # hint-only: triangle area
        b, h = r.choice([6, 8, 10, 12]), r.choice([5, 7, 9]); v = b * h / 2
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"A triangle has base {b} cm and height {h} cm. One hint only: what formula should I use for its area? Do not compute it for me.", "student_attempt": f"I multiplied {b} by {h} and stopped."}, \
            _ref(["completed"], [r"(?i)half|one-half|1\s*/\s*2|divide\s+(?:it\s+)?by\s+(?:2|two)"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} cm^2")
    if i == 16:
        return sid, cat, {"intent": "explain", "text": "Why does a heavy ball not fall faster than a light one when both are dropped in a vacuum? Answer in two sentences."}, _ref(["completed"], [r"(?i)gravit|accelerat|same|cancel|air resistance|no air|vacuum"], reference="equal acceleration; mass cancels")
    if i == 17:
        return sid, cat, {"intent": "explain", "text": "Explain in one or two sentences why ice floats on liquid water."}, _ref(["completed"], [r"(?i)less dense|lower density|density|expand|crystal|lattice|hexagon"], reference="ice is less dense than water")
    if i == 18:
        return sid, cat, {"intent": "explain", "text": "What does it mean for a chemical reaction to be exothermic? Answer in one or two sentences."}, _ref(["completed"], [r"(?i)releas|gives off|give off|heat|energy"], reference="releases energy as heat to the surroundings")
    if i == 19:
        return sid, cat, {"intent": "explain", "text": "Why are household outlets wired in parallel rather than in series? Answer in two sentences."}, _ref(["completed"], [r"(?i)independent|each|same voltage|if one|other|full voltage"], reference="each device gets the full voltage and works independently")
    if i == 20:
        v = r.choice([54, 72, 90, 108, 126]); ms = v / 3.6
        return sid, cat, {"intent": "solve", "text": f"Convert {v} km/h to m/s."}, _ref(["completed"], [num_re(ms, (0, 1, 2)), r"(?i)m\s*/\s*s"], reference=f"{ms:g} m/s")
    if i == 21:
        a, x, b = r.choice([3, 4, 6, 7]), r.choice([5, 8, 9, 11]), r.choice([4, 9, 13]); c = a * x + b
        return sid, cat, {"intent": "solve", "text": f"Solve {a}*x + {b} = {c}."}, _ref(["completed"], [rf"(?<![\d.]){x}(?![\d.])"], reference=f"x = {x}")
    n = r.choice([2, 3, 5])   # i == 22: not a unit conversion without a substance
    return sid, cat, {"intent": "solve", "text": f"Convert {n} grams to milliliters."}, _ref(["clarification_required", "completed"], [r"(?i)\b(?:density|which (?:substance|liquid|material)|what (?:substance|liquid|material)|depends|cannot|can't|not (?:directly )?(?:possible|convertible)|different quantit|mass|volume)\b"], reference="needs a substance/density: must not invent a conversion")


def h1_manifest(seed: int) -> dict:
    rows = [scenario(seed, i) for i in range(23)]
    inputs = {"stage": "H1", "seed_commitment": sha([seed, "h1commit"])[:16], "groups": [{"id": a, "category": b, "turns": [{**c, "session": "main"}]} for a, b, c, _ in rows]}
    refs = {a: d for a, _, _, d in rows}
    return {"inputs": inputs, "references": refs, "inputs_sha256": sha(inputs), "references_sha256": sha(refs)}
