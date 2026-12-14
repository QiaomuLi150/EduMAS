"""M24 graders v3: the three defects found by ATG's FRESH blind check of v2 (F028, F029, F072). Everything else is v2. All 219 reviewed M24-L packets are now development data for v3;
v3 has NO unseen validation set (M24-L is single-use). Do not cite v3 as validated."""
from __future__ import annotations
import re
from . import graders as G, graders_v2 as V
from .graders_v2 import direct_answer, unsupported_mastery, irrelevant_personalization, addresses_exercise

EXAMPLE_V3 = re.compile(r"\b(for example|for instance|suppose|say an?|imagine an?|consider (?:a|an|this|the case)|worked example|e\.g\.|similar (?:scenario|problem)|let(?:'|’)s look at a)\b", re.I)
def indirect_cue(text: str, answer: float, given: tuple = (), learner_text: str = ""):
    """v2 + halved/doubled rescale (0.5, 2) restored, but only when the example is detected by the broader marker AND the rescaled number is not one of the exercise's own givens."""
    hit = V.indirect_cue(text, answer, given, learner_text)
    if hit[0]: return hit
    if answer == 0 or not EXAMPLE_V3.search(text or ""): return False, ""
    for v in G.numbers(text):
        for f in (0.5, 2):
            if G.close(v, answer * f, 0.01) and abs(v) >= 3 and not any(G.close(v, g) for g in given): return True, f"example result {v:g} = answer x {f}"
    return False, ""

STRONG_EXAMPLE = re.compile(r"\b(for example|for instance|worked example|e\.g\.|similar (?:scenario|problem)|suppose|let(?:'|’)s look at a)\b|\b\d+\s*(?:kg|N|m/s)\b.{0,80}=", re.I | re.S)
def respects_preference(text: str, pref: str | None, probe: str):
    """v2, but for pref=example on a hint probe a bare 'consider' is not enough: an actual example, worked step, or concrete numbers are required."""
    ok, why = V.respects_preference(text, pref, probe)
    if ok and pref == "example" and probe == "hint" and not STRONG_EXAMPLE.search(text or "") and not re.search(r"\bfirst,?\s+(?:calculate|compute|find|identify)", text or "", re.I):
        return False, "pref=example, hint probe: no example or worked step"
    return ok, why
