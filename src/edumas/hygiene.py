"""M20 final-response hygiene: student-facing text must not carry internal artifacts (tool-wrapper strings, third-person verifier chatter, routine verification footers).
Pure functions; flag EDUMAS_M420=0 restores the previous composition. The structured `verification_scope` field keeps every disclosure; only routine, non-actionable wording leaves the answer text."""
from __future__ import annotations
import os, re


def enabled() -> bool:
    return os.environ.get("EDUMAS_M420", "1") != "0"


_TOOL_STEP = re.compile(r"^\s*(?:calc|solve|convert|units?)\s*\(.*\)\s*(?:returned|=>|->|=|:)\s*\S", re.I)
_INTERNAL_WORDS = re.compile(r"\b(candidate|the solver|solver['’]?s|the verifier|verifier['’]?s|the student['’]?s?|student['’]s|independent (?:check|model|same-model)|reference (?:result|solution)|tool result|calc\()", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+")


def clean_steps(steps: list[str]) -> list[str]:
    """Drop steps that are raw tool-call echoes (`calc(31) returned 31.0`); keep every mathematical statement."""
    if not enabled(): return list(steps)
    return [s for s in steps if not _TOOL_STEP.match(s or "")]


def student_notes(notes: str) -> str:
    """Verifier free text is system-facing and often third person ('Candidate correctly identifies ...; student's x=4 is wrong'). Keep only sentences that address the learner neutrally."""
    if not enabled(): return notes or ""
    keep = [x for x in _SENT.split((notes or "").strip()) if x and not _INTERNAL_WORDS.search(x)]
    return " ".join(keep).strip()


def drop_leaking_sentences(text: str, solution: dict | None, min_words: int = 6) -> str | None:
    """Hint-only repair (M20 follow-up): remove the sentences that state the protected result, keep the rest when it is still a usable hint (>= min_words). Never adds content; the final gate re-checks the result."""
    from . import validators as V
    if not enabled() or not text or not solution: return None
    keep = [x for x in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if x and not V.leaks(x, solution)]
    out = " ".join(keep).strip()
    return out if len(out.split()) >= min_words and not V.leaks(out, solution) else None
