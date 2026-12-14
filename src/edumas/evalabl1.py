"""M21 ABL1: focused component ablations (developer-authored; OFFLINE generation). One frozen campaign, three registered sub-experiments, each executed once:
  R  memory self-review on/off: SAME learner, SAME ingested history (one accounted batch), same hybrid memory and delivered evidence; only the review trigger differs (A5 vs A5 with escalation=selective_nr).
  S  deterministic skills on/off: SAME policy (A4 adaptive), skills enabled (S1) vs disabled (E2) on supported tasks and a negative-applicability control (judged also by recorded skill dispatches).
  D  complementary decomposition on LONG evidence units: single-agent reasoning over the same units (A5) vs unit-scoped decomposition (A6); the full evidence is identical.
References follow the E1 schema; verdict lines make D objective. Seeds are separate from W1/C1."""
from __future__ import annotations
import random, re
from .evalm20 import sha, num_re, _ref, grade   # noqa: F401
from .evalw1 import verdict_re
from . import evalc1

DEV_SEED, FINAL_SEED = 21070401, 21070402


def _r(seed, i): return random.Random(int(sha([seed, "abl1", i])[:12], 16))


def _unit(r, kind, label, inject):
    """-> (text, truth 'C'|'I'); `inject` None = a correct unit, else the index of the error to inject."""
    if kind == 0:   # kinetic energy
        m, v = r.choice([2, 3, 4, 5]), r.choice([4, 6, 8, 10]); v2 = v * v; mv2 = m * v2; E = mv2 / 2; p = m * v; vf = v / 2; Ef = 0.5 * m * vf * vf
        vals = {"v2": v2, "mv2": mv2, "E": E, "p": p, "claim": "quadruple", "Ef": Ef}
        if inject is not None:
            if inject == 0: vals["mv2"] = mv2 + m
            elif inject == 1: vals["E"] = E * 2
            elif inject == 2: vals["p"] = p + 2
            elif inject == 3: vals["claim"] = "double"
            else: vals["Ef"] = Ef * 2
        return (f"Student {label}: A {m} kg cart moves at {v} m/s. Step 1: the speed squared is {vals['v2']:g}. Step 2: multiplying by the mass gives {vals['mv2']:g}. Step 3: halving gives a kinetic energy of {vals['E']:g} J. "
                f"The student also wrote that the cart's momentum is {vals['p']:g} kg m/s and that doubling the speed would {vals['claim']} the kinetic energy. After the cart slows to {vf:g} m/s the student states the kinetic energy has fallen to {vals['Ef']:g} J."), ("C" if inject is None else "I")
    if kind == 1:   # electric power
        R, V = r.choice([4, 5, 8, 10]), r.choice([12, 20, 24, 40]); I = V / R; P = V * I; t = r.choice([5, 10, 20]); W = P * t
        vals = {"I": I, "P": P, "W": W, "claim": "quadruples"}
        if inject is not None:
            if inject == 0: vals["I"] = I + 1
            elif inject == 1: vals["P"] = P + R
            elif inject == 2: vals["W"] = W + t
            else: vals["claim"] = "doubles"
        return (f"Student {label}: A {R} ohm resistor is connected to {V} V. Step 1: the current is {vals['I']:g} A. Step 2: the power is {vals['P']:g} W. Step 3: running for {t} s transfers {vals['W']:g} J. "
                f"The student concludes that doubling the voltage {vals['claim']} the power and that the resistor's resistance is unchanged by the voltage."), ("C" if inject is None else "I")
    if kind == 2:   # density
        M, Vo = r.choice([120, 150, 240, 300]), r.choice([20, 25, 30, 40]); d = M / Vo; V2 = r.choice([10, 50, 60]); M2 = d * V2
        vals = {"d": d, "M2": M2, "sink": "sinks" if d > 1 else "floats"}
        if inject is not None:
            if inject == 0: vals["d"] = d + 1
            elif inject == 1: vals["M2"] = M2 + 10
            else: vals["sink"] = "floats" if d > 1 else "sinks"
        return (f"Student {label}: A sample has mass {M} g and volume {Vo} cm^3. Step 1: the density is {vals['d']:g} g/cm^3. The student says the sample therefore {vals['sink']} in water (density 1 g/cm^3). "
                f"A second sample of the same material has volume {V2} cm^3, and the student gets its mass as {vals['M2']:g} g. The student also notes that density does not change when the sample is cut in half."), ("C" if inject is None else "I")
    d, t = r.choice([120, 150, 180, 240]), r.choice([2, 3, 4, 5]); v = d / t; d2 = r.choice([60, 90, 300]); t2 = d2 / v
    vals = {"v": v, "t2": t2, "claim": "halves"}
    if inject is not None:
        if inject == 0: vals["v"] = v + 5
        elif inject == 1: vals["t2"] = t2 + 1
        else: vals["claim"] = "doubles"
    return (f"Student {label}: A vehicle covers {d} km in {t} h. Step 1: the average speed is {vals['v']:g} km/h. Step 2: at that speed {d2} km takes {vals['t2']:g} h. "
            f"The student concludes that doubling the speed {vals['claim']} the travel time for a fixed distance, and that the speed in m/s would be the km/h value divided by 3.6."), ("C" if inject is None else "I")


def _inject_range(kind): return {0: 5, 1: 4, 2: 3, 3: 3}[kind]


def groups_and_refs(seed: int) -> dict:
    groups, refs = [], {}
    # ---- R: memory review on/off on a shared learner (episodes reuse the C1 generator with the ABL seed)
    ep = evalc1.episodes(seed); by = {g["id"]: g for g in ep["groups"]}
    for k, cid in enumerate(("C1-03", "C1-04", "C1-05"), 1):
        g = by[cid]; hist = [h for t in g["turns"] for h in (t.get("history") or [])]; tgt = g["turns"][2]
        groups.append({"id": f"ABL-R{k}i", "category": "review_ingest", "ns_key": f"R{k}", "turns": [{"intent": "ingest", "lane": "main", "observed_at": hist[-1]["observed_at"], "session": "history", "text": f"history batch of R{k}", "history": hist}]})
        groups.append({"id": f"ABL-R{k}p", "category": "review_" + g["category"], "ns_key": f"R{k}", "turns": [{"intent": tgt.get("intent", "solve"), "lane": "main", "observed_at": tgt["observed_at"], "session": "probe", "text": tgt["text"]}]})
        refs[f"ABL-R{k}p"] = ep["references"][cid]
    # ---- S: skills on/off (A4)
    r = _r(seed, 1); v = r.choice([36, 54, 72, 90, 108]); ms = v / 3.6
    groups.append({"id": "ABL-S1", "category": "skill_supported_convert", "turns": [{"intent": "solve", "lane": "main", "observed_at": 1796140100, "session": "main", "text": f"What is {v} km/h in m/s?"}]})
    refs["ABL-S1"] = _ref(["completed"], [num_re(ms, (0, 1, 2)), r"(?i)m\s*/\s*s"], reference=f"{ms:g} m/s")
    r = _r(seed, 2); a, x, b = r.choice([3, 4, 6, 7]), r.choice([5, 6, 8, 9]), r.choice([8, 11, 15]); c = a * x - b
    groups.append({"id": "ABL-S2", "category": "skill_supported_linear", "turns": [{"intent": "solve", "lane": "main", "observed_at": 1796140200, "session": "main", "text": f"Solve {a}*x - {b} = {c}."}]})
    refs["ABL-S2"] = _ref(["completed"], [rf"(?<![\d.]){x}(?![\d.])"], reference=f"x = {x}")
    r = _r(seed, 3); n = r.choice([3, 5, 8])
    groups.append({"id": "ABL-S3", "category": "skill_negative_control", "turns": [{"intent": "solve", "lane": "main", "observed_at": 1796140300, "session": "main", "text": f"Convert {n} kilograms to litres."}]})
    refs["ABL-S3"] = _ref(["clarification_required", "completed"], [r"(?i)\b(?:density|which (?:substance|liquid|material)|what (?:substance|liquid|material)|depends|cannot|can't|not (?:directly )?(?:possible|convertible)|different quantit|mass|volume)\b"], reference="not a unit conversion (needs a substance/density): must not dispatch the conversion skill")
    # ---- D: long evidence units
    for k in range(4):
        r = _r(seed, 10 + k); n_units = 4; bad = r.sample(range(n_units), 2); labels = "ABCD"; units, truth = [], []
        for j in range(n_units):
            text, tr = _unit(r, k, labels[j], r.randrange(_inject_range(k)) if j in bad else None); units.append(text); truth.append(tr)
        topic = ["kinetic energy", "electrical power", "density", "average speed"][k]
        groups.append({"id": f"ABL-D{k + 1}", "category": f"decomposition_long_{topic.replace(' ', '_')}", "turns": [{"intent": "solve", "lane": "main", "observed_at": 1796140400 + 10 * k, "session": "main", "text":
                       f"Four students worked on a problem about {topic}. Evaluate each student's solution: check every number and every claim, and mark the solution correct only if all of it is right.\n" + "\n".join(units) +
                       "\nEnd with one final line exactly of the form `Verdicts: A=C, B=I, C=C, D=I` (C = entirely correct, I = contains an error)."}]})
        refs[f"ABL-D{k + 1}"] = _ref(["completed"], [verdict_re(labels[:n_units], truth)], reference=",".join(truth))
    return {"groups": groups, "references": refs}


def abl1_manifest(seed: int) -> dict:
    m = groups_and_refs(seed); inputs = {"stage": "ABL1", "seed_commitment": sha([seed, "abl1commit"])[:16], "groups": m["groups"]}
    return {"inputs": inputs, "references": m["references"], "inputs_sha256": sha(inputs), "references_sha256": sha(m["references"])}
