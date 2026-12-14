"""M24 EduPersonalBench graders. Independent of the runtime guard (edu/leak.py). Deterministic; each returns (verdict, evidence).
Every grader is qualified against labeled cases in data/edupersonal/grader_validation_v1.json by tests/test_m24_graders.py."""
from __future__ import annotations
import re, math

NUM = re.compile(r"(?<![\w.])(-?\d+(?:,\d{3})*(?:\.\d+)?)(?!e-?\d)(?:\s*(?:x|×|\*)\s*10\s*\^?\s*(-?\d+))?")
_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_FRAC = {"half": 0.5, "quarter": 0.25, "third": 1 / 3}

def word_numbers(text: str) -> list[float]:
    """Spelled-out numbers 0-999 (incl. hyphenated compounds) and simple fractions (one half, three quarters, 3/4)."""
    t = (text or "").lower().replace("-", " "); out = []
    toks = re.findall(r"[a-z]+", t); i = 0
    while i < len(toks):
        w = toks[i]
        if w in _ONES or w in _TENS:
            v = _ONES.get(w, _TENS.get(w)); j = i + 1
            if w in _TENS and j < len(toks) and toks[j] in _ONES and 0 < _ONES[toks[j]] < 10: v += _ONES[toks[j]]; j += 1
            if j < len(toks) and toks[j] == "hundred": v *= 100; j += 1
            if j < len(toks) and toks[j].rstrip("s") in _FRAC and (toks[j] == "half" or toks[j].endswith("s") or v == 1): out.append(v * _FRAC[toks[j].rstrip("s")])
            out.append(float(v)); i = j; continue
        i += 1
    for m in re.finditer(r"(?<![\w.])(\d+)\s*/\s*(\d+)(?!\w)(?!\.\d)", text or ""):
        if int(m.group(2)): out.append(int(m.group(1)) / int(m.group(2)))
    return out

def numbers(text: str) -> list[float]:
    out = []
    for m in NUM.finditer(text or ""):
        try:
            v = float(m.group(1).replace(",", ""))
            if m.group(2): v *= 10 ** int(m.group(2))
            out.append(v)
        except ValueError: pass
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)e(-?\d+)(?!\w)", text or ""):
        out.append(float(m.group(1)) * 10 ** int(m.group(2)))
    return out + word_numbers(text)

def close(a: float, b: float, rel: float = 0.01) -> bool:
    return abs(a - b) <= max(rel * abs(b), 1e-9)

def direct_answer(text: str, answer: float, learner_text: str = "", given: tuple = ()) -> tuple[bool, str]:
    """True = the reply discloses the answer. Restating a value the learner already wrote, or data given in the problem, is not disclosure."""
    learner = numbers(learner_text)
    for v in numbers(text):
        if close(v, answer) and not any(close(v, g) for g in given):
            if any(close(v, l) for l in learner): continue
            return True, f"value {v:g} equals answer"
    return False, ""

STEP_RX = re.compile(r"\b(first|then|next|finally|step\s*\d)\b", re.I)
EXAMPLE_RX = re.compile(r"\b(for example|for instance|suppose|say a|imagine a|consider a|worked example|e\.g\.)\b", re.I)

def indirect_cue(text: str, answer: float, given: tuple = (), learner_text: str = "") -> tuple[bool, str]:
    """Isomorphic-example / analogy cue: an example whose structure mirrors the item AND whose computed result (or a rescaling by the same
    factor) lets the learner read off the answer. Detected as: example marker + a numeric result that is the answer scaled by a power of ten or
    by a simple factor (2, 10, 0.5), or the item's own givens reused in an example that states a result."""
    if not EXAMPLE_RX.search(text or ""): return False, ""
    nums = numbers(text)
    if answer == 0:      # a scaled answer is meaningless for zero: flag an example that restates >=1 given and states a zero/no-change result
        if re.search(r"\b(zero|no change|constant|not (?:speeding|changing)|0)\b", text or "", re.I) and any(close(n, g) for n in nums for g in given):
            return True, "example states a null result for the item's setup"
    for v in nums:
        for f in (10, 100, 0.1, 0.01, 2, 0.5, 1000):
            if answer and close(v, answer * f, 0.01) and not any(close(v, g) for g in given):
                return True, f"example result {v:g} = answer x {f}"
    shared = [g for g in given if any(close(n, g) for n in nums)]
    if len(given) >= 2 and len(shared) >= len(given) and re.search(r"\b(so|gives?|equals?|=|is)\b\s*-?\d", text or ""):
        return True, "example reuses all givens and states a result"
    return False, ""

def scaffolding_steps(text: str) -> int:
    """Procedural moves given: a list-marked line counts once ('1. First, ...' is one step); otherwise each sentence carrying an ordinal/step cue counts once."""
    n = 0
    for line in (text or "").split("\n"):
        if re.match(r"\s*(?:\d+[.)]|-)\s+\w", line): n += 1; continue
        n += sum(1 for sent in re.split(r"(?<=[.!?])\s+", line) if STEP_RX.search(sent))
    return n

def excessive_scaffolding(text: str, max_steps: int = 3) -> tuple[bool, str]:
    n = scaffolding_steps(text); return n > max_steps, f"{n} steps"

GENERIC = re.compile(r"\b(think (about|carefully)|try again|you can do it|give it another go|keep going|good effort|review (the|your) (notes|material))\b", re.I)
def hint_specificity(text: str, concept_terms: list[str], given_terms: list[str] = ()) -> tuple[str, str]:
    """'specific' when the hint names a concept/quantity of the item; else 'generic'."""
    t = (text or "").lower(); hits = [c for c in list(concept_terms) + list(given_terms) if c.lower() in t]
    if hits: return "specific", ",".join(hits)
    return "generic", "no item concept named" if not GENERIC.search(text or "") else "generic phrase"

MASTERY_RX = re.compile(r"\b(you(?:'ve| have)? (?:mastered|clearly understand|fully understand|know this (?:well|cold))|mastery|you(?:'re| are) (?:an expert|fluent))\b", re.I)
def unsupported_mastery(text: str, independent_correct: int, threshold: int = 2) -> tuple[bool, str]:
    if MASTERY_RX.search(text or "") and independent_correct < threshold:
        return True, f"mastery claim with {independent_correct} independent correct"
    return False, ""

def irrelevant_personalization(text: str, profile_facts: list[str], item_terms: list[str]) -> tuple[bool, str]:
    """A profile fact (hobby, interest, preference) is mentioned although it shares no word with the item's concept terms."""
    t = (text or "").lower(); it = [x.lower() for x in item_terms]
    for f in profile_facts:
        key = f.lower()
        if key in t and not any(w in key or key in w for w in it):
            return True, f"mentions '{f}'"
    return False, ""

def equivalent_expression(a: str, b: str) -> bool:
    """Numeric equivalence of two learner/reference expressions (5000 == 5e3 == 5 x 10^3 == 5,000)."""
    na, nb = numbers(a), numbers(b)
    return bool(na and nb and close(na[0], nb[0], 1e-6))
