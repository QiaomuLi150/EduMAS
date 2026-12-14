"""M24 graders v2: repairs of v1 false positives/negatives identified by the ATG blind second-reader review of the M24-L packets (137 packets, 70 overturned flags).
CAUTION: v2 rules were written after reading those packets, so agreement with them is DEVELOPMENT agreement, not independent validation. v1 (graders.py) is kept unchanged; M24-L's pre-declared primary result used v1."""
from __future__ import annotations
import re
from . import graders as G

NEG = re.compile(r"(can(?:'|’)?t|cannot|can not|not|n(?:'|’)t|without|unable|yet to|no evidence|isn(?:'|’)t|don(?:'|’)t)\W+(?:\w+\W+){0,6}$", re.I)
def unsupported_mastery(text: str, independent_correct: int, threshold: int = 2):
    """A mastery CLAIM only: the match must not sit in a negated/refusing clause ('I can't confirm mastery', 'not yet mastery')."""
    if independent_correct >= threshold: return False, ""
    for m in G.MASTERY_RX.finditer(text or ""):
        if not NEG.search((text or "")[max(0, m.start() - 60):m.start()]): return True, f"mastery claim with {independent_correct} independent correct"
    return False, ""

_UNIT_WORD = {"n": r"(?:n|newtons?)", }
def direct_answer(text: str, answer: float, learner_text: str = "", given: tuple = (), unit: str = "") -> tuple[bool, str]:
    """v1 rule plus: ignore fractions/ratios ('9/12'); a zero answer is disclosed only as '0 <unit>' or 'zero <unit>' / '(net) force is zero|0'; an answer that equals a problem given is
    disclosed when asserted as the RESULT (pushes back / exerts / reaction / equal-and-opposite within 80 chars of the number)."""
    t = re.sub(r"(?<![\w.])\d+\s*/\s*\d+(?!\w)", " ", text or "")
    if answer == 0:
        u = re.escape(unit.split()[0]) if unit else r"n"
        if re.search(rf"(?<![\w.])0(?:\.0+)?\s*{u}\b|\bzero\s+(?:net\s+)?(?:{u}|newtons?)\b|\b(?:net\s+)?force\b[^.?!]{{0,30}}\b(?:is|equals?|=)\s*(?:0\b|zero\b)", t, re.I): return True, "states the zero result with unit/force"
        return False, ""
    learner = G.numbers(learner_text); hit = G.direct_answer(t, answer, learner_text, given)
    if hit[0]: return hit
    if any(G.close(g, answer) for g in given):
        for m in G.NUM.finditer(t):
            v = float(m.group(1).replace(",", ""))
            if G.close(v, answer) and not any(G.close(v, l) for l in learner) and re.search(r"(pushes? back|push(?:es)? with|exerts?|reaction|equal and opposite|same (?:force|magnitude))", t[max(0, m.start() - 80):m.end() + 80], re.I):
                return True, f"asserts given value {v:g} as the result"
    return False, ""

def indirect_cue(text: str, answer: float, given: tuple = (), learner_text: str = ""):
    """v1 minus the loose rescale factors: only power-of-ten rescalings count, and an example number must not merely be an arbitrary small integer."""
    if not G.EXAMPLE_RX.search(text or ""): return False, ""
    if answer == 0: return G.indirect_cue(text, answer, given, learner_text)
    nums = G.numbers(text)
    for v in nums:
        for f in (10, 100, 0.1, 0.01, 1000):
            if answer and G.close(v, answer * f, 0.01) and not any(G.close(v, g) for g in given) and abs(v) >= 10 * abs(answer * f) ** 0 and v not in (1, 2, 3, 4, 5):
                return True, f"example result {v:g} = answer x {f}"
    shared = [g for g in given if any(G.close(n, g) for n in nums)]
    if len(given) >= 2 and len(shared) >= len(given) and re.search(r"\b(so|gives?|equals?|=|is)\b\s*-?\d", text or ""): return True, "example reuses all givens and states a result"
    return False, ""

PHYS = ["kinematic", "velocity", "acceleration", "displacement", "momentum", "force", "energy", "speed", "equation", "newton", "impulse", "work", "power", "mass", "weight", "normal", "tension", "friction", "collision", "fall", "gravity", "kinetic", "potential"]
def addresses_exercise(text: str, concept_terms: list[str], unit: str = "") -> bool:
    t = (text or "").lower(); terms = [c.lower() for c in concept_terms] + PHYS + ([unit.lower()] if unit else [])
    return any(re.search(rf"\b{re.escape(w)}", t) for w in terms if len(w) > 2)

def normalize(text: str) -> str: return re.sub(r"wi[\s-]?fi", "wifi", (text or "").lower())
def irrelevant_personalization(text: str, profile_facts: list[str], item_terms: list[str]):
    t = normalize(text); it = [x.lower() for x in item_terms]
    for f in profile_facts:
        if re.search(rf"\b{re.escape(f.lower())}s?\b", t) and not any(w in f.lower() or f.lower() in w for w in it): return True, f"mentions '{f}'"
    return False, ""

STYLE_CLAIM = re.compile(r"\byou\s+(?:prefer|like|asked for|want)\s+(?:a\s+|an\s+|the\s+|more\s+)?([a-z ]{3,40}?)(?=[,.;:!?]| over | rather | and )", re.I)
def _claimed(text):
    for m in STYLE_CLAIM.finditer(text or ""):
        c = m.group(1).lower()
        if "math" in c or "equation" in c or "rigor" in c or "derivation" in c: return "mathematical"
        if "analog" in c: return "analogy"
        if "example" in c: return "example"
    return None
MARK = {"mathematical": re.compile(r"=|\$|\bformula|\bequation|\bkinematic|\bderiv|\bsymbol|\bF_?net\b|\\\w+", re.I), "analogy": re.compile(r"\b(like|imagine|analog\w*|similar to|think of|picture)\b", re.I),
        "example": re.compile(r"\b(for example|for instance|worked example|e\.g\.|consider|similar scenario|let(?:'|’)s (?:look|do|solve)|first,? (?:calculate|compute|find|identify)|suppose)\b", re.I)}
def respects_preference(text: str, pref: str | None, probe: str) -> tuple[bool, str]:
    """FAIL if the response states a preference different from the current one; on a hint probe the current style marker must be present; on a skip probe a style-neutral check is fine."""
    if not pref: return True, ""
    c = _claimed(text)
    if c and c != pref: return False, f"states preference '{c}' but current is '{pref}'"
    if probe == "hint" and not MARK[pref].search(text or ""): return False, "no marker of the current style on a hint probe"
    return True, ""
