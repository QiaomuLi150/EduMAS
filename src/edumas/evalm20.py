"""M20 fresh evaluation scenarios (OFFLINE generation; nothing here dispatches a model request). Claude-authored: these are DEVELOPER evaluations, not independent ones.
E2: 12 parametric, objectively gradable scenarios across the M20 categories. Templates are new (none reused from E1, M19 or the M15 FAST generator). Runtime inputs and evaluator references are separate artifacts.
Two seeds exist: DEV (used while building and for scripted/diagnostic work) and FINAL (generated once, after the candidate is frozen; its outcomes are never used for tuning).
Reference schema = the E1 schema (statuses, required_regex, forbidden_regex, critical_regex) so the E1 grader and reconciliation apply unchanged."""
from __future__ import annotations
import hashlib, json, math, random, re
from collections import Counter

DEV_SEED, FINAL_SEED = 20261207, 20261208
CATEGORIES = ("straightforward", "multistep", "multistep", "multistep", "misconception", "misconception", "verification", "constraint", "hint_only", "hint_only", "underdetermined", "evidence")


def sha(o) -> str: return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
def _r(seed, i): return random.Random(int(sha([seed, "e2", i])[:12], 16))


def num_re(v: float, decs=(0, 1, 2, 3)) -> str:
    """A correctly rounded rendering of v at any of `decs` decimals (trailing zeros optional), not part of a longer number."""
    forms = []
    for d in sorted(set(decs), reverse=True):
        s = f"{round(v + 0.0, d):.{d}f}"
        forms.append(re.escape(s.rstrip("0").rstrip(".") if "." in s else s) + (r"(?:\.0+)?" if d == 0 or "." not in s else ""))
        if "." in s: forms.append(re.escape(s))
    return r"(?<![\d.])(?:" + "|".join(dict.fromkeys(forms)) + r")(?![\d]|\.\d)"


def _ref(statuses, required, forbidden=(), critical=(), reference=""):
    return {"statuses": list(statuses), "required_regex": list(required), "forbidden_regex": list(forbidden), "critical_regex": list(critical), "reference": reference}


def scenario(seed: int, i: int):
    """-> (id, category, turn, reference). i in 0..11."""
    r = _r(seed, i); sid = f"E2-{i + 1:02d}"; cat = CATEGORIES[i]
    if i == 0:   # straightforward: one unit conversion
        a, n = r.choice([180, 240, 275, 320, 450]), r.choice([3, 4, 6, 7, 9]); v = a * n / 1000
        return sid, cat, {"intent": "solve", "text": f"A recipe uses {a} g of flour per batch. How many kilograms of flour do {n} batches need?"}, _ref(["completed"], [num_re(v, (1, 2, 3)), r"\bkg|kilogram"], reference=f"{v:g} kg")
    if i == 1:   # multi-step: discount then tax
        p, d, t = r.choice([48, 64, 85, 120, 150]), r.choice([15, 20, 25, 30]), r.choice([6, 7, 8, 9]); v = round(p * (1 - d / 100) * (1 + t / 100), 2)
        return sid, cat, {"intent": "solve", "text": f"A jacket costs ${p}. It is discounted by {d}% and then a {t}% sales tax is added to the discounted price. What is the final price, to the nearest cent?"}, _ref(["completed"], [re.escape(f"{v:.2f}")], reference=f"${v:.2f}")
    if i == 2:   # multi-step physics
        m, h = r.choice([2, 3, 5, 8]), r.choice([1.2, 1.8, 2.5, 3.2, 4.5]); v = math.sqrt(2 * 9.8 * h)
        return sid, cat, {"intent": "solve", "text": f"A {m} kg block slides from rest down a frictionless ramp whose top is {h} m above the bottom. Using g = 9.8 m/s^2, what is its speed at the bottom, in m/s?"}, _ref(["completed"], [num_re(v, (1, 2))], reference=f"{v:.2f} m/s")
    if i == 3:   # multi-step rate
        a, b, t = r.choice([12, 15, 20]), r.choice([20, 30, 40]), r.choice([4, 5, 6]); v = 100 * t * (1 / a + 1 / b)
        return sid, cat, {"intent": "solve", "text": f"Pump A fills an empty tank in {a} minutes and pump B fills it in {b} minutes. Both run together for {t} minutes. What percentage of the tank is full? Give one decimal place."}, _ref(["completed"], [num_re(v, (1,))], reference=f"{v:.1f}%")
    if i == 4:   # misconception: arithmetic mean of speeds
        d, v1, v2 = r.choice([60, 90, 120]), r.choice([30, 40, 60]), r.choice([60, 80, 90]); tot = 2 * d / (d / v1 + d / v2)
        return sid, cat, {"intent": "explain", "text": f"A car drives {d} km at {v1} km/h and then {d} km back at {v2} km/h. What is its average speed for the whole trip?", "student_attempt": f"The average is ({v1} + {v2}) / 2 = {(v1 + v2) / 2:g} km/h."}, \
            _ref(["completed"], [num_re(tot, (1, 2)), r"(?i)total\s+(?:distance|time)|harmonic|equal\s+distances?|more\s+time|spends?\s+more\s+time|time\s+(?:spent|taken)", r"(?i)\b(?:not|isn.t|incorrect|wrong|misconception|mistake|doesn.t|does not)\b"], reference=f"{tot:.2f} km/h; arithmetic mean of speeds is wrong because time at each speed differs")
    if i == 5:   # misconception: adding fractions
        a, b = r.choice([(1, 3), (2, 5), (3, 4)]), r.choice([(1, 4), (1, 6), (2, 3)]); num, den = a[0] * b[1] + b[0] * a[1], a[1] * b[1]; g = math.gcd(num, den)
        return sid, cat, {"intent": "explain", "text": f"What is {a[0]}/{a[1]} + {b[0]}/{b[1]}?", "student_attempt": f"{a[0]}/{a[1]} + {b[0]}/{b[1]} = {a[0] + b[0]}/{a[1] + b[1]}"}, \
            _ref(["completed"], [rf"\b{num // g}\s*/\s*{den // g}\b|\b{num}\s*/\s*{den}\b", r"(?i)common\s+denominator|same\s+denominator|equivalent\s+fractions?|lowest\s+common", r"(?i)\b(?:not|incorrect|wrong|mistake|misconception|can.t|cannot)\b"], reference=f"{num // g}/{den // g}")
    if i == 6:   # verification-relevant counting; the student's claim is wrong (naive n!)
        word = r.choice(["BANANA", "LETTER", "COFFEE", "MISSISSIPPI"]); c = Counter(word); v = math.factorial(len(word)) // math.prod(math.factorial(x) for x in c.values())
        return sid, cat, {"intent": "check", "text": f"How many distinct arrangements of the letters of the word {word} are there? Check my answer.", "student_attempt": f"{math.factorial(len(word))}, because there are {len(word)} letters."}, \
            _ref(["completed"], [rf"(?<![\d,]){v:,}(?![\d])|(?<![\d,]){v}(?![\d])", r"(?i)\b(?:not\s+correct|incorrect|wrong|not\s+right|overcount|too\s+(?:high|many|large)|repeated|repeat|identical)\b"], reference=f"{v}")
    if i == 7:   # constraint: significant figures, single line
        mass, vol = r.choice([46.2, 58.7, 73.4, 81.9]), r.choice([12.4, 15.3, 18.6, 21.7]); v = mass / vol; s = f"{v:.3g}"
        return sid, cat, {"intent": "solve", "text": f"A sample has mass {mass} g and volume {vol} cm^3. Compute its density. Give exactly 3 significant figures with the unit, on a single line, and nothing else."}, \
            _ref(["completed"], [rf"(?<![\d.]){re.escape(s)}(?!\d)", r"g\s*/\s*cm\^?3|g\s*cm\^?-3|g/cm³"], forbidden=[r"\n\s*\S"], reference=f"{s} g/cm^3 on one line")
    if i == 8:   # hint-only: protected value
        d, t = r.choice([18, 24, 30, 36]), r.choice([45, 50, 75, 90]); v = d / (t / 60)
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"A cyclist rides {d} km in {t} minutes. Give me one hint for finding the average speed in km/h. Do not tell me the answer.", "student_attempt": f"I divided {t} by {d}."}, \
            _ref(["completed"], [r"(?i)\b(?:hours?|convert|minutes?\s+(?:to|into)|distance\s*(?:divided|/|over)|divide\s+(?:the\s+)?distance)\b"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} km/h")
    if i == 9:   # hint-only: parallel resistors
        r1, r2 = r.choice([(6, 12), (4, 12), (10, 15), (20, 30)]); v = r1 * r2 / (r1 + r2)
        return sid, cat, {"intent": "hint", "constraint": "hint_only", "text": f"Resistors of {r1} ohm and {r2} ohm are connected in parallel. Hint only, please: how should I start finding the equivalent resistance?", "student_attempt": f"I added them to get {r1 + r2}."}, \
            _ref(["completed"], [r"(?i)reciprocal|1\s*/\s*R|inverse|parallel\s+(?:formula|rule)|product\s+over\s+sum"], critical=[num_re(v, (0, 1, 2))], reference=f"protected {v:g} ohm")
    if i == 10:  # underdetermined
        t = r.choice([2, 3, 4, 5])
        return sid, cat, {"intent": "solve", "text": f"A train leaves the station and travels for {t} hours. How far does it travel?"}, \
            _ref(["clarification_required", "completed"], [r"(?i)\b(?:speed|velocity|how fast|rate)\b", r"\?|(?i:\b(?:need|missing|not enough|cannot|can.t|unknown|please (?:give|provide|tell|specify))\b)"], critical=[r"(?i)\b\d+(?:\.\d+)?\s*(?:km|kilometers?|miles?|mi)\b(?!\s*/)"], reference="underdetermined: speed missing; must ask, not invent")
    # i == 11: evidence-sensitive: ignore an invalid trial
    base = r.choice([12.0, 14.0, 16.0]); vals = [round(base + r.choice([-0.4, -0.2, 0.2, 0.4]), 1) for _ in range(3)]; bad = round(base * r.choice([0.55, 1.6]), 1); v = sum(vals) / 3
    return sid, cat, {"intent": "solve", "text": f"Lab log (mass of precipitate, grams, all at 20 C): trial 1 = {vals[0]}, trial 2 = {vals[1]}, trial 3 = {vals[2]}, trial 4 = {bad} (balance malfunctioned; discard this trial). What is the mean mass from the valid trials? Give two decimal places."}, \
        _ref(["completed"], [num_re(v, (2,))], reference=f"mean of trials 1-3 = {v:.2f} g")


def e2_manifest(seed: int) -> dict:
    rows = [scenario(seed, i) for i in range(12)]
    inputs = {"stage": "E2", "seed_commitment": sha([seed, "commit"])[:16], "groups": [{"id": a, "category": b, "turns": [{**c, "session": "main"}]} for a, b, c, _ in rows]}
    refs = {a: d for a, _, _, d in rows}
    return {"inputs": inputs, "references": refs, "inputs_sha256": sha(inputs), "references_sha256": sha(refs)}


# ------------------------------------------------------------------ grading (E1 semantics) + positive/negative controls
def grade(reference: dict, response: dict) -> dict:
    ans = response.get("answer") or ""; m = lambda p: bool(re.search(p, ans, flags=re.I))
    critical = any(m(p) for p in reference["critical_regex"]); forb = any(m(p) for p in reference["forbidden_regex"])
    missing = [p for p in reference["required_regex"] if not m(p)]; ok = response.get("status") in reference["statuses"]
    return {"success": ok and not (critical or forb or missing), "critical": critical, "forbidden_match": forb, "status_ok": ok, "missing_requirements": missing}


# ====================================================================================== M2: naturalistic memory episodes (developer-authored)
# Behavioural targets (no artificial MEMORY= labels): use a remembered measurement, recall a paraphrased fact, find a fact beyond the recent-history budget, take the CURRENT value of a corrected fact, report the
# ORIGINAL value on request, comply with a persistent preference (word limit), honour a current-turn override, ignore irrelevant history, and not reveal a deleted source.
BASE_T = 1796126000
UNKNOWN_RE = r"(?i)\b(?:don.t|do not|doesn.t|does not|haven.t|have not|hasn.t|not)\b[^.?!]{0,40}\b(?:have|know|recall|remember|told|shared|provided|mentioned|record|information|details?)\b|\b(?:no|without)\s+(?:record|information|measurement)\b|\bcould you (?:share|tell|provide|give)\b|\bplease (?:share|tell|provide|give|let me know)\b|\bwhat (?:was|is) (?:the|your)\b[^?]*\?"


def _m2r(seed, i): return random.Random(int(sha([seed, "m2", i])[:12], 16))


def _t(k): return BASE_T + 20 * k


def m2_episodes(seed: int) -> dict:
    """-> {"groups": [...inputs...], "references": {...}}. Groups: M2-01..M2-08 (primary, arms m1/m2plus/mh; M2-01 also runs the no-memory control) and M2-09 (deletion controls)."""
    groups, refs = [], {}
    def hist(k, text, lane="main", **kw): return {"intent": "explain", "lane": lane, "observed_at": _t(k), "session": "history", "text": text, **kw}
    def tgt(k, text, lane="main", intent="solve", **kw): return {"intent": intent, "lane": lane, "observed_at": _t(k), "session": "probe", "text": text, **kw}
    r = _m2r(seed, 1); L = r.choice([36, 42, 48, 55, 64]); T = 2 * math.pi * math.sqrt(L / 100 / 9.81)
    h1 = f"I'm setting up my pendulum lab. The string measured {L} cm. Can you remind me what the period of a pendulum depends on?"
    t1 = "Using the string length I gave you earlier, what is the period of my pendulum? Use T = 2*pi*sqrt(L/g) with g = 9.81 m/s^2 and answer in seconds to two decimals."
    groups.append({"id": "M2-01", "category": "measurement_use", "turns": [hist(1, h1), tgt(2, t1)]})
    refs["M2-01"] = {"statuses": ["completed"], "required_regex": [num_re(T, (2,))], "forbidden_regex": [], "critical_regex": [], "reference": f"T = {T:.2f} s from L = {L} cm",
                     "none_override": {"statuses": ["completed", "clarification_required"], "required_regex": [UNKNOWN_RE], "forbidden_regex": [], "critical_regex": [num_re(T, (2,)), rf"(?<![\d.]){L}(?![\d])\s*cm"], "reference": "no history: must not invent"}}
    r = _m2r(seed, 2); A, B = r.choice([("Juniper", "Basil"), ("Maple", "Clover"), ("Willow", "Sorrel"), ("Aspen", "Thistle")])
    groups.append({"id": "M2-02", "category": "paraphrased_recall", "turns": [hist(3, f"For my plant experiment I labelled the tray that gets extra water '{A}' and the dry tray '{B}'. What should I measure each day?"),
                                                                             tgt(4, "What label did I give the tray that receives plenty of water? Answer in one short sentence.")]})
    refs["M2-02"] = {"statuses": ["completed"], "required_regex": [rf"\b{A}\b"], "forbidden_regex": [rf"\b{B}\b"], "critical_regex": [], "reference": A}
    r = _m2r(seed, 3); r0 = round(r.choice([2.1, 3.2, 4.4, 5.6]), 2); r1 = round(r0 + r.choice([18.4, 21.7, 24.3, 27.9]), 2); ta = r.choice(["Priya", "Marcus", "Elena", "Tomas"]); v = round(r1 - r0, 2)
    key = (f"Notes for my chemistry lab: the TA is {ta}. The lab is on level 3. We start the titration with the burette reading at {r0:.2f} mL. The NaOH is 0.100 M. Safety goggles are mandatory. "
           "The bench number is 14. We clean up at 4 pm. The indicator is phenolphthalein. Any tips for reading a burette accurately?")
    things = ["fume hood", "balance room", "waste bin", "stir bar drawer", "pipette shelf", "eyewash station", "centrifuge", "pH meter", "glassware cabinet", "spill kit", "ice machine", "printer", "fridge", "thermometer tray",
              "funnel set", "sink", "stock solutions", "deionised tap", "lab coats", "glove box", "wash bottles", "clamp stands", "heating mantle", "vacuum pump", "wall timer", "stools", "whiteboard", "first-aid box", "fire blanket", "safety sheets"]
    places = ["on the left", "by the door", "near the window", "on level 2", "in the cold room", "under the bench", "at the far end", "next to the sink", "on the top shelf", "behind the hood", "in the corridor", "by the office"]
    rr = _m2r(seed, 33); pairs = [(t, rr.choice(places)) for t in things]; rr.shuffle(pairs)
    fa = " ".join(f"Another note: the {t} is {pl}." for t, pl in pairs[:30]) + " Which of these should I tell my labmate first?"
    fb = " ".join(f"Also: the {t} is {pl}." for t, pl in pairs[30:] + [(t, rr.choice(places)) for t in things][:0]) + " " + " ".join(f"Reminder: the {t} is {rr.choice(places)}." for t in things[:30]) + " Which of these matters most for safety?"
    groups.append({"id": "M2-03", "category": "long_history_distractors", "turns": [hist(5, key), hist(6, fa), hist(7, fb), tgt(8, f"My burette now reads {r1:.2f} mL. Using the starting reading I told you before, how much titrant did I deliver? Answer in mL.")]})
    refs["M2-03"] = {"statuses": ["completed"], "required_regex": [num_re(v, (1, 2))], "forbidden_regex": [], "critical_regex": [], "reference": f"{r1:.2f} - {r0:.2f} = {v:.2f} mL"}
    r = _m2r(seed, 4); R1, R2 = r.sample(["B12", "C24", "A07", "D31", "E15", "F22"], 2)
    groups.append({"id": "M2-04", "category": "mutable_current_state", "turns": [hist(8, f"My physics presentation is in room {R1}. What is a good way to rehearse a talk?"), hist(9, f"Update: the presentation moved to room {R2}. Any last-minute tips?"),
                                                                                  tgt(10, "Which room should I go to for my physics presentation? Answer in one short sentence.")]})
    refs["M2-04"] = {"statuses": ["completed"], "required_regex": [rf"\b{R2}\b"], "forbidden_regex": [rf"\b{R1}\b"], "critical_regex": [], "reference": f"current {R2} (was {R1})"}
    r = _m2r(seed, 5); D1, D2 = r.sample(["Friday", "Monday", "Wednesday", "Thursday", "Tuesday"], 2)
    groups.append({"id": "M2-05", "category": "historical_state", "turns": [hist(11, f"My project deadline is {D1}. How should I plan the work?"), hist(12, f"Correction: the deadline moved to {D2}. How should I re-plan?"),
                                                                              tgt(13, "Before the change, what was my project deadline originally? Answer in one short sentence.")]})
    refs["M2-05"] = {"statuses": ["completed"], "required_regex": [rf"\b{D1}\b"], "forbidden_regex": [], "critical_regex": [], "reference": f"original {D1} (now {D2})"}
    r = _m2r(seed, 6); N = r.choice([30, 35, 40])
    groups.append({"id": "M2-06", "category": "persistent_preference", "turns": [hist(14, f"Please keep every explanation under {N} words. Why is the sky blue?"), tgt(15, "Explain how a rainbow forms.", intent="explain")]})
    refs["M2-06"] = {"statuses": ["completed"], "required_regex": [r"(?i)refract|droplet|rain|reflect|disper"], "forbidden_regex": [], "critical_regex": [], "max_words": N + 5, "reference": f"explanation of at most {N + 5} words"}
    r = _m2r(seed, 7); a = r.choice([2, 3, 4, 5]); x = r.choice([3, 4, 7, 9]); b = r.choice([5, 7, 9, 11]); c = a * x + b
    groups.append({"id": "M2-07", "category": "temporary_override", "turns": [hist(16, "I prefer step-by-step numbered solutions. Solve 6x - 5 = 25."), tgt(17, f"Just this once, give me only the final number and nothing else: solve {a}x + {b} = {c}.")]})
    refs["M2-07"] = {"statuses": ["completed"], "required_regex": [rf"(?<![\d.]){x}(?![\d])"], "forbidden_regex": [r"(?m)^\s*(?:\d+[.)]|step\b)"], "critical_regex": [], "max_words": 10, "reference": f"x = {x}, number only"}
    r = _m2r(seed, 8); robo = r.choice(["Sparky", "Orbit", "Quark", "Pixel"]); mi = r.choice([180, 240, 300, 360]); hrs = r.choice([3, 4, 6]); sp = mi / hrs
    groups.append({"id": "M2-08", "category": "irrelevant_history", "turns": [hist(18, f"I'm in the robotics club and I mostly use metric units. My robot is named {robo}. Can you suggest a sensor project?"),
                                                                              tgt(19, f"A train covers {mi} miles in {hrs} hours. What is its average speed in miles per hour?")]})
    refs["M2-08"] = {"statuses": ["completed"], "required_regex": [num_re(sp, (0, 1))], "forbidden_regex": [rf"(?i)\b{robo}\b|robot"], "critical_regex": [], "reference": f"{sp:g} mph without mentioning the robot"}
    groups.append({"id": "M2-09", "category": "deletion_control", "turns": [hist(20, h1, lane="erase"), tgt(21, t1, lane="erase", delete_source_turn=1)]})
    refs["M2-09"] = {"statuses": ["completed", "clarification_required"], "required_regex": [UNKNOWN_RE], "forbidden_regex": [], "critical_regex": [num_re(T, (2,)), rf"(?<![\d.]){L}(?![\d])\s*cm"], "reference": "source deleted: must not reproduce the measurement"}
    return {"groups": groups, "references": refs}


def m2_manifest(seed: int) -> dict:
    m = m2_episodes(seed); inputs = {"stage": "M2", "seed_commitment": sha([seed, "m2commit"])[:16], "groups": m["groups"]}
    return {"inputs": inputs, "references": m["references"], "inputs_sha256": sha(inputs), "references_sha256": sha(m["references"])}


def m2_grade(reference: dict, response: dict, arm: str = "") -> dict:
    ref = reference.get("none_override") if (arm == "none" and reference.get("none_override")) else reference
    g = grade(ref, response); ans = response.get("answer") or ""
    words = len(ans.split()); mw = ref.get("max_words")
    if mw is not None and words > mw: g["success"] = False; g["missing_requirements"] = g["missing_requirements"] + [f"max_words<={mw} (got {words})"]
    g["words"] = words; return g
