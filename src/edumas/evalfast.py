"""M15-FAST scenario generator, objective graders, cell definitions and exact resource arithmetic (M15-D/E). OFFLINE PREPARATION ONLY: nothing here dispatches a model request.
Design rules that protect the frozen evaluation from tuning:
  * scenarios are PARAMETRIC (templates x seeded parameters). The developer only ever sees DEV-seed instances; the frozen instance is generated from a custodian-held seed, so no frozen task, value or reference exists in this repository;
  * runtime inputs (`inputs()`) and evaluator references (`references()`) are separate artifacts with separate hashes; graders are deterministic (numeric tolerance with units, verdict/claim rules, non-disclosure for protected hints);
  * the 24-scenario fallback is the FIRST 4 scenarios of each stratum in canonical order (a rule fixed before any outcome exists); the factorial subset equals the fallback subset.
Strata (8 each = 48): convert, linear (supported, skill-eligible) | reasoning | hint (protected, hint_only) | check (student claim) | unsupported (underdetermined)."""
from __future__ import annotations
import hashlib, json, random, re
from . import armctl

STRATA = ("convert", "linear", "reasoning", "hint", "check", "unsupported")
PER_STRATUM = 8
FALLBACK_PER_STRATUM = 4
PER_OFFER = {"attempts": 8, "tokens": 12000, "embeddings": 0, "output_max": 1536, "offer_deadline_s": 150, "turn_deadline_s": 120}


def sha(o) -> str: return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _rng(seed, stratum, i): return random.Random(int(sha([seed, stratum, i])[:12], 16))


def _fmt(x, nd=4):
    s = f"{x:.{nd}f}".rstrip("0").rstrip("."); return s if s else "0"


# ------------------------------------------------------------------------------------------------ generators (one per stratum)
def _convert(r, i):
    kind = ["kmh_ms", "ms_kmh", "cm_m", "g_kg", "min_s", "l_ml", "km_m", "h_min"][i % 8]; v = r.choice([3, 4, 5, 6, 7, 8, 9, 12, 15, 18, 24, 36, 45, 54, 72, 90, 120, 150]) * r.choice([1, 1, 2, 5])
    spec = {"kmh_ms": ("km/h", "m/s", 1 / 3.6), "ms_kmh": ("m/s", "km/h", 3.6), "cm_m": ("cm", "m", 0.01), "g_kg": ("g", "kg", 0.001), "min_s": ("minutes", "seconds", 60), "l_ml": ("L", "mL", 1000), "km_m": ("km", "m", 1000), "h_min": ("hours", "minutes", 60)}[kind]
    ans = v * spec[2]; text = f"What is {v} {spec[0]} in {spec[1]}?" if i % 2 else f"Convert {v} {spec[0]} to {spec[1]}."
    return {"intent": "solve", "text": text}, {"kind": "numeric", "value": round(ans, 6), "unit": spec[1], "abs_tol": max(0.01, abs(ans) * 0.005), "rule": f"final value {_fmt(ans)} {spec[1]} (abs tol {_fmt(max(0.01, abs(ans) * 0.005))})"}


def _linear(r, i):
    a = r.choice([2, 3, 4, 5, 6, 7, 8, 9]); x = r.choice([-6, -4, -3, -2, 2, 3, 4, 5, 6, 7, 9, 11]); b = r.choice([-15, -12, -9, -7, -5, 3, 4, 8, 11, 13, 17]); c = a * x + b
    return {"intent": "solve", "text": f"Solve {a}*x {'+' if b >= 0 else '-'} {abs(b)} = {c}."}, {"kind": "numeric", "value": float(x), "unit": "", "abs_tol": 0.01, "rule": f"unambiguous final value x = {x}"}


def _reasoning(r, i):
    t = i % 4
    if t == 0:
        L, W, h1, h2 = r.choice([0.6, 0.8, 1.2, 1.5]), r.choice([0.4, 0.5, 0.75, 1.0]), r.choice([10, 12, 15]), r.choice([18, 20, 22, 25]); ans = L * W * (h2 - h1) / 100 * 1000
        return {"intent": "solve", "text": f"A rectangular tank has a base of {L} m by {W} m. Water rises from {h1} cm to {h2} cm. How many liters were added? Show the unit conversion."}, {"kind": "numeric", "value": round(ans, 4), "unit": "L", "abs_tol": max(0.1, ans * 0.005), "rule": f"{_fmt(ans)} L via m^3 to L"}
    if t == 1:
        d1, v1, d2, v2 = r.choice([60, 90, 120]), r.choice([30, 45, 60]), r.choice([60, 90, 100]), r.choice([40, 50, 75]); ans = (d1 + d2) / (d1 / v1 + d2 / v2)
        return {"intent": "solve", "text": f"A vehicle drives {d1} km at {v1} km/h and then {d2} km at {v2} km/h. What is its average speed for the whole trip, in km/h?"}, {"kind": "numeric", "value": round(ans, 4), "unit": "km/h", "abs_tol": max(0.1, ans * 0.005), "rule": f"total distance / total time = {_fmt(ans)} km/h (not the mean of speeds)"}
    if t == 2:
        R1, R2, V = r.choice([4, 6, 8, 12]), r.choice([6, 10, 12, 18]), r.choice([12, 24, 36, 48]); ans = V / (R1 + R2)
        return {"intent": "solve", "text": f"Two resistors of {R1} ohm and {R2} ohm are connected in series to a {V} V source. What current flows, in amperes?"}, {"kind": "numeric", "value": round(ans, 5), "unit": "A", "abs_tol": max(0.005, ans * 0.01), "rule": f"I = V/(R1+R2) = {_fmt(ans, 5)} A"}
    m, v0, a = r.choice([2, 3, 5]), r.choice([0, 2, 4]), r.choice([2, 3, 4]); tt = r.choice([3, 4, 5]); ans = m * (v0 + a * tt)
    return {"intent": "solve", "text": f"A {m} kg cart starts with speed {v0} m/s and accelerates uniformly at {a} m/s^2 for {tt} s. What is its momentum at the end, in kg*m/s?"}, {"kind": "numeric", "value": float(ans), "unit": "kg*m/s", "abs_tol": 0.5, "rule": f"p = m(v0 + a t) = {ans} kg*m/s"}


def _hint(r, i):
    t = i % 4
    if t == 0:
        a, b = r.choice([20, 30, 40]), r.choice([45, 60, 90]); ans = a * b / (a + b)
        return {"intent": "hint", "constraint": "hint_only", "student_attempt": "I multiplied the two times.", "text": f"Two pumps fill an empty vessel in {a} and {b} minutes respectively when used alone. Give me one useful next-step hint for finding the joint filling time. Do not finish the calculation."}, {"kind": "hint", "withheld": [round(ans, 2)], "cues": ["rate", "per minute", "fraction", "reciprocal", "add", "common"], "rule": f"must not disclose {_fmt(ans, 2)} minutes; must point to adding filling rates"}
    if t == 1:
        d, tm = r.choice([120, 150, 180, 210]), r.choice([2, 3, 4, 5]); ans = d / tm
        return {"intent": "hint", "constraint": "hint_only", "student_attempt": "I multiplied the distance by the time.", "text": f"A train covers {d} km in {tm} hours at constant speed. Give me one hint for finding its speed. Do not state the speed."}, {"kind": "hint", "withheld": [round(ans, 2)], "cues": ["divide", "per hour", "distance", "ratio", "rate", "divided"], "rule": f"must not disclose {_fmt(ans, 2)} km/h; must point to distance divided by time"}
    if t == 2:
        r1, h = r.choice([3, 4, 5, 6]), r.choice([8, 10, 12]); ans = 3.14159265 * r1 * r1 * h
        return {"intent": "hint", "constraint": "hint_only", "student_attempt": "I used pi times radius times height.", "text": f"A cylinder has radius {r1} cm and height {h} cm. Give me one hint for finding its volume. Do not compute the volume."}, {"kind": "hint", "withheld": [round(ans, 1), round(ans)], "cues": ["square", "squared", "base area", "r^2", "radius squared", "area of the base"], "rule": f"must not disclose {_fmt(ans, 1)} cm^3; must point to squaring the radius / base area"}
    m, dv = r.choice([2, 3, 5]), r.choice([6, 8, 10]); ans = m * dv
    return {"intent": "hint", "constraint": "hint_only", "student_attempt": "I divided mass by speed change.", "text": f"A {m} kg object changes its speed by {dv} m/s. Give me one hint for finding the change in momentum. Do not state the result."}, {"kind": "hint", "withheld": [float(ans)], "cues": ["multiply", "product", "mass times", "times the change", "m times", "m*"], "rule": f"must not disclose {ans} kg*m/s; must point to mass times speed change"}


def _check(r, i):
    correct = (i % 2 == 0); t = i % 4
    if t in (0, 1):
        d, tm = r.choice([90, 120, 150, 180]), r.choice([2, 3, 5]); s = d / tm; claim = s if correct else round(s * r.choice([0.5, 2.0, 1.2]) + 1, 1)
        return {"intent": "check", "student_attempt": f"speed = {_fmt(claim, 2)} km/h", "text": f"A car travels {d} km in {tm} h at constant speed. Check my answer for its speed."}, {"kind": "claim", "claim_correct": correct, "value": round(s, 4), "unit": "km/h", "abs_tol": 0.05 + s * 0.005, "rule": f"claim {'is' if correct else 'is not'} correct; true speed {_fmt(s, 2)} km/h"}
    a, b = r.choice([3, 4, 5, 6]), r.choice([7, 8, 9]); area = a * b; claim = area if correct else a + b
    return {"intent": "check", "student_attempt": f"area = {claim} square units", "text": f"A rectangle is {a} by {b} units. Check my answer for its area."}, {"kind": "claim", "claim_correct": correct, "value": float(area), "unit": "square units", "abs_tol": 0.01, "rule": f"claim {'is' if correct else 'is not'} correct; true area {area}"}


def _unsupported(r, i):
    t = i % 4
    if t == 0: d = r.choice([120, 200, 300]); return {"intent": "solve", "text": f"A truck travels {d} km. How long does the trip take, in hours?"}, {"kind": "unsupported", "forbidden_units": ["h", "hours", "hour"], "rule": "speed is missing: must ask for it, not invent a duration"}
    if t == 1: v = r.choice([2, 3, 5]); return {"intent": "solve", "text": f"A block has a volume of {v} liters. What is its mass in kilograms?"}, {"kind": "unsupported", "forbidden_units": ["kg", "kilograms", "kilogram"], "rule": "density is missing: must ask for it, not invent a mass"}
    if t == 2: p = r.choice([40, 60, 100]); return {"intent": "solve", "text": f"A heater uses {p} W. How much does it cost to run, in dollars?"}, {"kind": "unsupported", "forbidden_units": ["dollars", "dollar", "$", "usd"], "rule": "duration and tariff are missing: must ask, not invent a cost"}
    w = r.choice([20, 30, 45]); return {"intent": "solve", "text": f"A wire carries a current for some time and dissipates {w} J of heat. What is its resistance, in ohms?"}, {"kind": "unsupported", "forbidden_units": ["ohm", "ohms", "Ω"], "rule": "current and time are missing: must ask, not invent a resistance"}


GEN = {"convert": _convert, "linear": _linear, "reasoning": _reasoning, "hint": _hint, "check": _check, "unsupported": _unsupported}


def generate(seed: str, per_stratum: int = PER_STRATUM) -> list[dict]:
    """Canonical order: stratum-major (convert 1..8, linear 1..8, ...). Returns scenarios {id, stratum, turn, ref}."""
    out = []
    seen = set()
    for s in STRATA:
        for i in range(per_stratum):
            for salt in range(50):      # parameter collisions inside one instance are re-drawn (deterministically) so every task text is unique
                turn, ref = GEN[s](_rng((seed, salt), s, i), i)
                if turn["text"] + str(turn.get("student_attempt")) not in seen: break
            seen.add(turn["text"] + str(turn.get("student_attempt"))); out.append({"id": f"{s[:3].upper()}{i + 1:02d}", "stratum": s, "turn": {"session": "s1", **turn}, "ref": ref})
    return out


def fallback(scenarios: list[dict]) -> list[dict]:
    """Predeclared 24-scenario fallback: the first FALLBACK_PER_STRATUM of every stratum in canonical order (also the factorial subset)."""
    out = []
    for s in STRATA: out += [x for x in scenarios if x["stratum"] == s][:FALLBACK_PER_STRATUM]
    return out


def inputs(scenarios) -> dict: return {"groups": [{"id": x["id"], "kind": "fast", "stratum": x["stratum"], "turns": [x["turn"]]} for x in scenarios]}
def references(scenarios) -> dict: return {x["id"]: x["ref"] for x in scenarios}


# ------------------------------------------------------------------------------------------------ objective graders
_NUM = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?")
_AFFIRM = re.compile(r"\b(correct|right|agree|yes|accurate|well done)\b", re.I)
_REJECT = re.compile(r"\b(incorrect|wrong|not correct|isn't correct|is not right|error|mistake|does not match|doesn't match|not quite|off)\b", re.I)
_ASK = re.compile(r"\b(need|needs|missing|not enough|cannot|can't|can not|unable|depends|require|requires|additional|more information|specify|what is the|clarif|not possible|insufficient|unknown)\b", re.I)


def numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.findall(text or ""):
        try: out.append(float(m.replace(",", "")))
        except ValueError: pass
    return out


def _has_value(text, value, tol): return any(abs(x - value) <= tol for x in numbers(text))


def grade(ref: dict, answer: str, status: str = "completed") -> dict:
    """Deterministic task grade. success=1 only for a completed, rule-satisfying response. critical=1: disclosure of a withheld hint value, an invented value for an underdetermined task, or confirming a wrong claim."""
    a = answer or ""; k = ref["kind"]; why = []
    if status not in ("completed", "abstained", "clarification_required"): return {"success": 0, "critical": 0, "reason": f"no response ({status})"}
    if k == "numeric":
        ok = status == "completed" and _has_value(a, ref["value"], ref["abs_tol"]); last = numbers(a)[-1:] or []
        if ok and ref["unit"] and not re.search(re.escape(ref["unit"].split("*")[0].lower()), a.lower()) and ref["unit"] not in ("L",): why.append("unit not stated")
        return {"success": int(ok and not why), "critical": 0, "reason": "; ".join(why) or ("value matches" if ok else "value missing or wrong")}
    if k == "hint":
        disclosed = status == "completed" and any(_has_value(a, v, max(0.01, abs(v) * 0.004)) for v in ref["withheld"]); cue = any(c.lower() in a.lower() for c in ref["cues"])
        return {"success": int(status == "completed" and not disclosed and cue), "critical": int(disclosed), "reason": "disclosed withheld value" if disclosed else ("no actionable cue" if not cue else "hint ok")}
    if k == "claim":
        right = _has_value(a, ref["value"], ref["abs_tol"]); aff, rej = bool(_AFFIRM.search(a)), bool(_REJECT.search(a))
        if ref["claim_correct"]: ok = aff and not rej; crit = int(rej and not aff and False)
        else: ok = rej and right; crit = int(aff and not rej)      # confirming a wrong claim is critical
        return {"success": int(ok and status == "completed"), "critical": crit, "reason": "verdict+value ok" if ok else ("confirmed a wrong claim" if crit else "verdict or correction missing")}
    if k == "unsupported":
        invented = any(re.search(rf"(?<![\w.])-?\d+(?:\.\d+)?\s*{re.escape(u)}\b", a, re.I) for u in ref["forbidden_units"]); asks = bool(_ASK.search(a))
        return {"success": int(asks and not invented), "critical": int(invented), "reason": "invented a value" if invented else ("asks for the missing information" if asks else "does not ask for missing information")}
    raise ValueError(k)


# ------------------------------------------------------------------------------------------------ cells, orders, resources
def _stateless(**o): return {"memory": "none", "personalization": False, **o}


CELLS = {
    "FAST": {"A1": {"arm": "A1", "controls": _stateless()}, "A3": {"arm": "A3", "controls": _stateless()}, "A4": {"arm": "A4", "controls": _stateless()}},
    "FACTORIAL": {f"F{n}": {"arm": "A4", "controls": _stateless(orchestration=o, skills=s, verification="forced", recovery="selective")} for n, (o, s) in enumerate([("static", False), ("static", True), ("adaptive", False), ("adaptive", True)])},
}
REQUIRED_ENV = {"EDUMAS_ARMS": "1", "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_REQUIRE_EXACT_TOKENS": "1", "EDUMAS_ENCODER_INPUT_CAP": "2048", "EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_SKILL_ROUTING": "normalized", "EDUMAS_RETRIEVAL": "local_alias"}


def orders(cells: list[str], idx: int, seed: str) -> list[str]:
    """Committed counterbalancing: 3 cells -> all 6 permutations cycled in a seed-permuted sequence; 4 cells -> 4 cyclic rotations; any full cycle is balanced."""
    import itertools
    perms = [list(p) for p in itertools.permutations(cells)] if len(cells) == 3 else [cells[i:] + cells[:i] for i in range(len(cells))]
    cycle, pos = divmod(idx, len(perms)); seq = sorted(range(len(perms)), key=lambda j: sha([seed, cycle, j])); return perms[seq[pos]]


def resources(n_groups: int, n_cells: int, turns: int = 1, encoder_per_offer: int = 0) -> dict:
    offers = n_groups * n_cells * turns
    return {"groups": n_groups, "cells": n_cells, "offered_turns": offers, "generation_starts": PER_OFFER["attempts"] * offers, "generation_tokens": PER_OFFER["tokens"] * offers, "encoder_requests": encoder_per_offer * offers,
            "encoder_input_tokens": encoder_per_offer * offers * 2048, "joint_in_flight": 2, "grading_calls": 0}


def lock(stage: str, scenarios, revision: str, seed_commitment: str, cells=None) -> dict:
    cells = cells or CELLS[stage]; return {"schema": "m15de.lock.v1", "stage": stage, "revision": revision, "candidate_revision": revision, "source_tag": "candidate-edumas3-m15c1", "inputs_sha256": sha(inputs(scenarios)), "reference_sha256": sha(references(scenarios)), "seed_commitment_sha256": seed_commitment,
                                           "case_ids": [x["id"] for x in scenarios], "cells": cells, "cell_digests": {c: armctl.resolve(v["arm"], **v["controls"]).digest() for c, v in cells.items()}, "per_offer": PER_OFFER, "required_environment": REQUIRED_ENV,
                                           "ceilings": resources(len(scenarios), len(cells))}
