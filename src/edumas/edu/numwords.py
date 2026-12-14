"""Spoken-number normalisation (M25). Deterministic, no dependencies. `values(text)` returns every numeric value written in digits or English words, including simple fractions
("three eighths", "four over three", "3/4") and decimals ("zero point five", "sixty-eight point one"). Used to bind a proposed value to the learner's own words."""
from __future__ import annotations
import re

UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
DENOM = {"half": 2, "halves": 2, "third": 3, "thirds": 3, "quarter": 4, "quarters": 4, "fourth": 4, "fourths": 4, "fifth": 5, "fifths": 5, "sixth": 6, "sixths": 6, "seventh": 7, "sevenths": 7,
         "eighth": 8, "eighths": 8, "ninth": 9, "ninths": 9, "tenth": 10, "tenths": 10}
TOKEN = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?|\.\d+|[a-z]+|/")
WORD = set(UNITS) | set(TENS) | set(SCALES)


def _read_words(t: list[str], i: int) -> tuple[float | None, int]:
    """Read one cardinal starting at t[i]; returns (value, next index). 'two hundred and eighty nine' -> 289; 'five thirty four' stops after five."""
    total = cur = 0; j = i; last = None      # last token class: unit / teen / ten / scale
    while j < len(t):
        w = t[j]
        if w in UNITS:
            v = UNITS[w]
            if last in ("unit", "teen") or (last == "ten" and v >= 10): break
            cur += v; last = "teen" if v >= 10 else "unit"
        elif w in TENS:
            if last in ("unit", "teen", "ten"): break
            cur += TENS[w]; last = "ten"
        elif w in SCALES and last is not None:
            if w == "hundred": cur *= 100
            else: total += cur * SCALES[w]; cur = 0
            last = "scale"
        elif w == "hundred" and last is None: cur = 100; last = "scale"
        elif w == "and" and last == "scale" and j + 1 < len(t) and (t[j + 1] in UNITS or t[j + 1] in TENS): j += 1; continue
        else: break
        j += 1
    return (float(total + cur), j) if j > i else (None, i)


def _read_number(t: list[str], i: int) -> tuple[float | None, int]:
    w = t[i]
    if re.fullmatch(r"-?\d+(?:,\d{3})*(?:\.\d+)?|\.\d+", w):
        v, j = float(w.replace(",", "")), i + 1
        if j < len(t) and t[j] in ("hundred", "thousand", "million"): v *= SCALES[t[j]]; j += 1
    else:
        v, j = _read_words(t, i)
        if v is None: return None, i
    if j + 1 < len(t) and t[j] == "point":      # decimal tail: digits or digit words, read positionally
        digits, k = "", j + 1
        while k < len(t):
            if t[k].isdigit(): digits += t[k]; k += 1
            else:
                x, k2 = _read_words(t, k)
                if x is None: break
                digits += str(int(x)); k = k2
        if digits: v, j = float(f"{int(v)}.{digits}"), k
    return v, j


def values(text: str) -> list[float]:
    t = TOKEN.findall(re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text.lower()))
    out: list[float] = []; i = 0; neg = False
    while i < len(t):
        if t[i] in ("negative",) or (t[i] == "minus" and (i == 0 or _read_number(t, i - 1)[0] is None) and i + 1 < len(t) and _read_number(t, i + 1)[0] is not None): neg = True; i += 1; continue
        if t[i] == "point" and i + 1 < len(t) and (t[i + 1] in UNITS or t[i + 1].isdigit()):
            v, j = _read_number(["zero"] + t[i:], 0); j += i - 1
        else:
            v, j = _read_number(t, i)
        if v is None:
            if t[i] in ("half", "quarter"): out.append(1 / DENOM[t[i]])
            i += 1; neg = False; continue
        if j < len(t) and t[j] in DENOM and v == int(v):      # "three eighths", "one half"
            out.append(v / DENOM[t[j]]); j += 1
        elif j + 1 < len(t) and t[j] in ("over", "/"):
            d, j2 = _read_number(t, j + 1)
            if d: out.append(v / d); out.extend([v, d]); j = j2
            else: out.append(v)
        else:
            out.append(-v if neg else v)
        i = j; neg = False
    return out


def contains(text: str, value: float, tol: float = 1e-3) -> bool:
    return any(abs(v - value) <= tol * max(1.0, abs(value)) for v in values(text))
