"""Runtime indirect-cue guard (M24 follow-up). Complements edu/leak.py (which catches the protected value itself): detects an EXAMPLE or analogy whose stated result lets the learner read off the
protected answer — the same scaled value (x0.5, x2, x10^k) or a worked example that reuses all of the item's givens and states a result. Independent of the evaluation graders in bench/ (no shared code).
OFF by default (EDUMAS_CUE_GUARD=1 enables it): it has not been validated live, and it can only REMOVE sentences or trigger the existing expert fallback, never add text.
Known limits: numeric cues only (no verbal cues like 'it is the same as the previous one'); an example that changes every number and does not scale the answer is allowed on purpose."""
from __future__ import annotations
import os, re

EXAMPLE = re.compile(r"\b(for example|for instance|suppose|say an?|imagine an?|consider (?:a|an|this|the case)|worked example|e\.g\.|similar (?:scenario|problem|case)|let(?:'|’)s look at (?:a|an)|think of a)\b", re.I)
NUM = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?")
FACTORS = (0.5, 2, 10, 100, 0.1, 0.01, 1000)

def enabled() -> bool: return os.environ.get("EDUMAS_CUE_GUARD", "0") == "1"
def _nums(s: str) -> list[float]:
    out = []
    for m in NUM.finditer(s or ""):
        try: out.append(float(m.group().replace(",", "")))
        except ValueError: pass
    return out
def _close(a: float, b: float, rel: float = 0.01) -> bool: return abs(a - b) <= max(rel * abs(b), 1e-9)

def cue_numbers(text: str, protected: dict | None, givens=()) -> list[float]:
    """Numbers in an example-bearing reply that are the protected answer rescaled (never the givens themselves, never the answer itself: edu/leak.py owns that)."""
    if not protected or not EXAMPLE.search(text or ""): return []
    ans = float(protected.get("numeric_value", 0) or 0); hits = []
    if ans == 0: return hits
    for v in _nums(text):
        if abs(v) < 3 or any(_close(v, g) for g in givens) or _close(v, ans): continue
        if any(_close(v, ans * f) for f in FACTORS): hits.append(v)
    return hits

def reuses_givens_with_result(text: str, givens=()) -> bool:
    gs = [g for g in givens]; ns = _nums(text)
    return len(gs) >= 2 and EXAMPLE.search(text or "") is not None and all(any(_close(n, g) for n in ns) for g in gs) and re.search(r"(?:=|\bis|\bequals?|\bgives?|\bso)\s*-?\d", text or "") is not None

def has_cue(text: str, protected: dict | None, givens=()) -> bool:
    return bool(cue_numbers(text, protected, givens)) or reuses_givens_with_result(text, givens)

def drop_cue_sentences(text: str, protected: dict | None, givens=()) -> str:
    """Remove the example-bearing sentence(s) and any sentence holding a rescaled-answer number; the rest of the reply is kept."""
    sents = re.split(r"(?<=[.!?])\s+", (text or "").strip()); bad = set(cue_numbers(text, protected, givens)); keep = []
    for s in sents:
        if EXAMPLE.search(s) or any(any(_close(n, b) for b in bad) for n in _nums(s)): continue
        keep.append(s)
    return " ".join(keep).strip()

def item_givens(cur, item_id) -> tuple:
    it = cur.items.get(item_id) if item_id else None
    return tuple(_nums(it.prompt)) if it is not None else ()
