"""M9-B: unified request normalization, applied ONCE at the service entry for every execution policy (before memory, skill routing or any agent). Explicit natural-language constraints
are mandatory even when the caller omitted the structured fields or sent a conflicting 'solve' intent. Validators and release gates are unchanged: this only makes sure they are given the right constraint."""
from __future__ import annotations
import re
from .routing import parse_formats

NORM_VERSION = "n1"
HINT = re.compile(r"(?i)\b(hints?\s+only|only\s+(?:a\s+)?hint|just\s+(?:a\s+)?(?:hint|nudge|clue)|give\s+me\s+(?:a\s+)?(?:hint|nudge|clue)|(?:a\s+)?(?:hint|nudge|clue)\s+please|nudge|don'?t\s+(?:tell|give|show|reveal|solve|spoil)|do\s+not\s+(?:tell|give|show|reveal|solve|spoil)|"
                  r"without\s+(?:giving|telling|revealing|solving|spoiling)|not\s+the\s+(?:answer|solution)|no\s+spoilers?|only\s+a\s+(?:hint|nudge)|withhold)\b")
CHECK = re.compile(r"(?i)\b(check|verify|grade|mark)\s+(?:my|this|the|our)\b|\bis\s+(?:this|it|that|my\s+answer)\s+(?:right|correct)\b|\bam\s+i\s+(?:right|correct)\b")
AMBIGUOUS = {"gallon": ("US gallon (3.785 L)", "imperial gallon (4.546 L)"), "gallons": ("US gallon (3.785 L)", "imperial gallon (4.546 L)"), "ton": ("short ton (2000 lb)", "long ton (2240 lb) or metric tonne (1000 kg)"), "tons": ("short ton (2000 lb)", "long ton (2240 lb) or metric tonne (1000 kg)"),
             "pint": ("US pint (473 mL)", "imperial pint (568 mL)"), "pints": ("US pint (473 mL)", "imperial pint (568 mL)"), "quart": ("US quart (946 mL)", "imperial quart (1.137 L)"), "quarts": ("US quart (946 mL)", "imperial quart (1.137 L)"),
             "cup": ("US cup (237 mL)", "metric cup (250 mL)"), "cups": ("US cup (237 mL)", "metric cup (250 mL)")}
QUAL = re.compile(r"(?i)\b(us|u\.s\.?|american|imperial|uk|u\.k\.?|british|metric|short|long|troy|fluid|liquid|dry|avoirdupois|tonne)\b")


def normalize(req: dict) -> tuple[dict, dict]:
    r = dict(req); t = r.get("text", "") or ""; notes = {"version": NORM_VERSION, "hint_only_from_text": False, "intent_overridden_from": None, "constraint_overridden_from": None, "formats": {}, "ambiguous_unit": None, "clarify": None}
    hint_text = bool(HINT.search(t)); hint_struct = r.get("constraint") == "hint_only"
    if hint_text or hint_struct:
        notes["hint_only_from_text"] = hint_text and not hint_struct
        if r.get("constraint") != "hint_only": notes["constraint_overridden_from"] = r.get("constraint"); r["constraint"] = "hint_only"
        if r.get("intent") in (None, "solve", "check"): notes["intent_overridden_from"] = r.get("intent"); r["intent"] = "hint"      # a conflicting solve intent can never defeat an explicit hint-only request
    fmt = parse_formats(t)
    if fmt: notes["formats"] = fmt; r["output_format"] = ", ".join(f"{k}={v}" for k, v in sorted(fmt.items()))
    amb = next((w for w in re.findall(r"[A-Za-z]+", t.lower()) if w in AMBIGUOUS), None) if re.search(r"\d", t) else None
    if amb and not QUAL.search(t):
        notes["ambiguous_unit"] = amb; a, b = AMBIGUOUS[amb]
        notes["clarify"] = f"Which convention do you mean for '{amb}': {a} or {b}? I will not guess because the result differs."
    elif (r.get("intent") == "check" or CHECK.search(t)) and not r.get("student_attempt") and not re.search(r"\d|=", t):
        notes["clarify"] = "Please include the answer or working you want me to check."
    return r, notes


def enforce_strict_format(answer: str, fmt: dict) -> str:
    """Deterministic post-processing of the PUBLISHED text for strict output forms (single line / number only / 'x = value'); the structured verification_scope still carries the disclosure."""
    if not answer or not (fmt.get("one_line") or fmt.get("number_only") or fmt.get("form")): return answer
    lines = [l.strip() for l in answer.splitlines() if l.strip() and not l.startswith("[Checks")]; first = lines[0] if lines else answer.strip()
    if fmt.get("number_only"):
        m = re.search(r"-?\d+(?:\.\d+)?", first.replace(",", "")); return m.group(0) if m else answer
    return first
