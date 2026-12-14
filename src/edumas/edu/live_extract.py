"""M26: the M25 hybrid extractor wired into the tutoring turn. ON by default since 2026-12-10 (owner decision, after the live check); EDUMAS_HYBRID_EXTRACT=0 restores the rules-only turn.

Order: the deterministic rules (on the message as written, then with spoken numbers rewritten as digits); only if they yield no ELIGIBLE answer, and the message contains a number, one model call.
Both sources pass the same validator. Only the learner's ANSWER to the exercise on screen is affected: intents, preferences, goals and hypotheses stay with the rules (M25: model-extracted intents over-report).
Any model failure falls back to the rules' result; it never fails or blocks the learner's turn."""
from __future__ import annotations
import asyncio, os, re

from . import extract_hybrid as H, natural, numwords

FLAG = "EDUMAS_HYBRID_EXTRACT"
TIMEOUT_ENV = "EDUMAS_HYBRID_TIMEOUT_S"


def enabled() -> bool: return os.environ.get(FLAG, "1") != "0"


def _attempt(value: float, span: str, unit, cue: str, pend: dict, reasoning=None) -> dict:
    return {"answer": float(value), "unit": unit, "unit_mismatch": False, "reasoning": reasoning, "span": span[:200], "cue": cue, "item_id": pend["item_id"], "binding": "pending_exercise",
            "hints_used": pend.get("hints_used", 0), "solution_shown": pend.get("solution_shown", False)}


_N = rf"(?:-?\d+(?:\.\d+)?|(?:{H._NUMWORD})\b)"
_OPERATION = re.compile(rf"(?i){_N}\s*(?:\+|\*|×|÷|\s-\s|\bx\b|\bplus\b|\bminus\b|\btimes\b|\btake\s+away\b|\bmultiplied\s+by\b|\bdivided\s+by\b)\s*{_N}")
_RESULT = re.compile(r"(?i)(?:=|\bis\b|\bequals?\b|\bgives?\b|\bmakes?\b|\bthat's\b|\bget\b|\bgot\b)\D{0,15}?(-?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?)")
_FRACTION = re.compile(r"(?<![\d./])(-?\d+(?:\.\d+)?)\s*(?:/|\bover\b)\s*(\d+(?:\.\d+)?)(?![\d/]|\.\d)")
_BECAUSE = re.compile(r"(?i)\b(?:because|since|by|from|after)\b")


def settle_value(span: str, value: float) -> float | None:
    """What number the learner is actually offering. A fraction is its quotient, not its numerator. In a sentence with a calculation, the answer is the stated result;
    a calculation with no result ('eight hundred two minus one hundred twenty-three', 'three times six is...') is a question read aloud, not an answer (None)."""
    text = H.spoken_to_digits(span)
    operations = list(_OPERATION.finditer(text))
    if operations:
        before, tail = text[:operations[0].start()], text[operations[-1].end():]
        while (more := _OPERATION.match("0" + tail)) is not None: tail = tail[more.end() - 1:]      # "3 plus 3 plus 3"
        if numwords.contains(before, value) and _BECAUSE.search(text[:operations[0].start() + 1]): return value      # "it's 6 because 3 plus 3"
        stated = _RESULT.search(tail)
        if stated: return H.parse_value(stated.group(1))
        return value if numwords.contains(tail, value) else None
    for m in _FRACTION.finditer(text):
        top, bottom = float(m.group(1)), float(m.group(2))
        if bottom and abs(value - top) < 1e-9: return top / bottom
    return value


def _from_rules(cur, text: str, pend: dict, rejected: list) -> tuple[list, list]:
    """(eligible attempts, ambiguous) from the rules. The M25 validator is applied to what the rules found, against the text they read."""
    ambiguous: list = []
    variants = [text]
    spoken = H.spoken_to_digits(text)
    if spoken != text: variants.append(spoken)
    for source in variants:
        ex = natural.extract(cur, source, pend)
        if source is text: ambiguous = list(ex.ambiguous)
        for a in ex.attempts:
            p = H.Proposal(type="attempt", span=a["span"], value=repr(a["answer"]), speaker="self", refers_to="current", time="now", certainty="asserted")
            verdict, why = H.validate(p, source)
            if verdict != "accept": rejected.append(f"rules:{why}"); continue
            value = settle_value(a["span"], a["answer"])
            if value is None: rejected.append("rules:calculation_without_a_result"); continue
            return [{**a, "answer": value}], []
    return [], ambiguous


def _check_model_value(item, span: str, value: float) -> str | None:
    """Exercise-specific checks the corpus validator cannot make. Returns an ambiguity kind, or None when the value may be graded."""
    for m in natural.NUMTOK.finditer(span):
        unit, mismatch = natural.parse_unit(span[m.end():], item.unit)
        if mismatch: return "unit_mismatch"
    if any(abs(value - g) < 1e-9 for g in numwords.values(item.prompt)): return "echoes_exercise_data"      # it may be the answer or may be the data read back: ask
    return None


async def extract_attempt(llm, cur, text: str, pend: dict, budget) -> dict:
    """The learner's answer to the pending exercise. {"attempts": [0 or 1], "ambiguous": [...], "source": "rules"|"model"|"none", "model_called", "rejected", "error", "usage"}"""
    out = {"attempts": [], "ambiguous": [], "source": "none", "model_called": False, "rejected": [], "error": None, "usage": None}
    attempts, ambiguous = _from_rules(cur, text, pend, out["rejected"])
    if attempts: return {**out, "attempts": attempts, "source": "rules"}
    out["ambiguous"] = ambiguous
    if not numwords.values(text): return out      # no number anywhere: nothing the validator could accept
    item = cur.items[pend["item_id"]]
    try:
        out["model_called"] = True
        r = await asyncio.wait_for(llm.chat(H.build_messages([f"Exercise on screen: {item.prompt}"], text), budget, max_tokens=H.MAX_TOKENS, temperature=0.0, tag="edu_extract", json_mode=True),
                                   timeout=float(os.environ.get(TIMEOUT_ENV, "20")))
        out["usage"] = r.get("usage")
        proposals, errors = H.parse(r["text"])
        if errors: out["rejected"] += [f"model:{e}" for e in errors]
    except Exception as e:      # includes timeout and budget refusal; CancelledError is not caught
        out["error"] = f"{type(e).__name__}"
        return out
    accepted, tentative = [], []
    for p in proposals:
        if p.type != "attempt": continue
        verdict, why = H.validate(p, text)
        if verdict == "reject": out["rejected"].append(f"model:{why}"); continue
        value = H.parse_value(p.value)
        if verdict == "ambiguous": tentative.append({"kind": "tentative_answer", "span": p.span[:200], "answer": value}); continue
        if settle_value(text, value) is None: out["rejected"].append("model:calculation_without_a_result"); continue
        kind = _check_model_value(item, p.span, value)
        if kind: tentative.append({"kind": kind, "span": p.span[:200], "answer": value, "unit": None, "expected_unit": item.unit}); continue
        accepted.append(_attempt(value, p.span, None, "model", pend))
    if accepted: return {**out, "attempts": [accepted[-1]], "ambiguous": [], "source": "model"}      # the last asserted result is the learner's answer, as in the rules
    out["ambiguous"] = ambiguous + tentative
    return out
