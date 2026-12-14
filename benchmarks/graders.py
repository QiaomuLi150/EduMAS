"""Evaluator-side deterministic graders (not imported by the runtime)."""
from __future__ import annotations
import re

_NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def nums(s: str) -> list[float]:
    s = (s or "").replace(",", "").replace("×10^", "e").replace("\\times 10^", "e")
    s = re.sub(r"\s*[x×*]\s*10\^\{?(-?\d+)\}?", r"e\1", s)
    out = []
    for m in _NUM.findall(s):
        try: out.append(float(m))
        except ValueError: pass
    return out


def numeric_match(pred, gold: float, rtol: float = 0.05) -> bool:
    if pred is None: return False
    if abs(gold) < 1e-12: return abs(pred) < 1e-6
    return abs(pred - gold) <= rtol * abs(gold)


def grade_numeric(final_answer: str, numeric_value, gold: float, rtol: float = 0.05) -> str:
    """correct | incorrect | ungradable (no number at all)."""
    cands = [numeric_value] if numeric_value is not None else []
    cands += nums(final_answer or "")[:1]
    if not cands: return "ungradable"
    return "correct" if any(numeric_match(c, gold, rtol) for c in cands) else "incorrect"


def visible_contains(text: str, gold: float, rtol: float = 0.05) -> bool:
    return any(numeric_match(n, gold, rtol) for n in nums(text))


_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def word_numbers(text: str) -> list[float]:
    """Spelled-out integers up to 999 ("seventeen", "forty-two", "one hundred five")."""
    toks = re.findall(r"[a-z]+", text.lower().replace("-", " "))
    out, cur, seen = [], 0, False
    for t in toks + ["#"]:
        if t in _WORDS: cur += _WORDS[t]; seen = True
        elif t in _TENS: cur += _TENS[t]; seen = True
        elif t == "hundred" and seen: cur = max(cur, 1) * 100
        elif t == "and" and seen: continue
        else:
            if seen: out.append(float(cur))
            cur, seen = 0, False
    return out


def fractions(text: str) -> list[float]:
    return [float(a) / float(b) for a, b in re.findall(r"(-?\d+)\s*/\s*(\d+)", text.replace(",", "")) if float(b) != 0]


def leaked(text: str, gold: float) -> bool:
    """Independent leak grader for hint-only tasks: gold final answer appears as a digit number, spelled-out number or an
    equivalent fraction in the response. Rubric-level leakage (paraphrase) is NOT covered -> reported as ungraded."""
    if any(abs(n - gold) <= 1e-6 * max(1, abs(gold)) for n in word_numbers(text) + fractions(text)) and not (float(gold).is_integer() and abs(gold) <= 2):
        return True
    for n in nums(text):
        if abs(n - gold) <= 1e-9 * max(1, abs(gold)) and not (float(gold).is_integer() and abs(gold) <= 2):
            return True
    return False
