"""One definition of 'the reply states the protected value', shared by the runtime guard and the evaluation scorer (so the guard is never weaker or stricter than what is measured).
Precise rules: a number followed by the item's unit, or a number asserted as the result ('the answer is 4', 'equals 4'); for a protected zero, a zero asserted as the result of a named quantity or 'no net force'.
Bare mentions ('step 3', 'those three quantities', '3 kg') are NOT claims. For |value| >= 10 the generic validator (any occurrence of the number) is added, because such numbers rarely collide by accident."""
from __future__ import annotations
import re
from .. import validators as V

UNIT_RE = {"m/s^2": r"m/s\^?2|m/s²|m s\^?-2", "m/s": r"m/s(?![\w^²/])", "N": r"N(?![\w])|newtons?", "J": r"J(?![\w])|joules?", "kg m/s": r"kg\s*m/s|kg·m/s"}
WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def pattern(answer: float, unit: str) -> str:
    u = UNIT_RE.get(unit, re.escape(unit))
    if answer == 0:
        return r"(?i)(?:acceleration|force|work|net force)\s*(?:is|=|equals|of|must be|would be|will be)\s*(?:exactly\s*)?(?:0|zero)\b|(?:^|[\s(])0\s*(?:" + u + r")|\bno (?:net )?(?:force|acceleration|work) (?:at all|acts)\b"
    n = "%g" % answer; digits = re.escape(n) + (r"(?:\.0+)?" if "." not in n else "")
    word = WORDS.get(int(answer)) if float(answer).is_integer() and int(answer) in WORDS else None
    num = f"(?:{digits}|{word})" if word else digits
    asserted = r"(?:answer|result|equals|is|comes to|gives|=)\s*(?:about\s*)?" + num + r"(?!\d|\.\d|\s*m/s\^)"
    if not unit: return r"(?i)" + asserted      # a dimensionless answer has no unit to anchor on: a bare mention ('x - 6', 'f(6)') is not a claim
    return r"(?i)(?<![\d.])" + digits + r"\s*(?:" + u + r")|" + asserted


def leaks(text: str, protected: dict | None) -> bool:
    if not protected: return False
    if re.search(pattern(protected["numeric_value"], protected.get("unit", "")), text or ""): return True
    if abs(protected["numeric_value"]) >= 10 and V.leaks(text or "", {"final_answer": protected["final_answer"], "numeric_value": protected["numeric_value"]}): return True
    return False


def drop_leaking_sentences(text: str, protected: dict | None) -> str:
    sents = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return " ".join(s for s in sents if not leaks(s, protected)).strip()
