"""Shared, deterministic scope guards for ANY preference extractor (M8.1): a statement only becomes a persistent-preference candidate when its sentence is
not temporary, not a question/hypothetical, not about someone else, not injection-bearing; hedged statements are downgraded to 'inferred'."""
from __future__ import annotations
import re
from .store import is_injection

TEMP = re.compile(r"\b(this (?:time|once|problem|question|one|round|session|conversation|chat|lesson|quiz|homework|assignment)|" + ("this (?:turn|step|part|message|exercise|task)(?: only)?|(?:for|in|on) (?:this|the next) (?:turn|step|part|message|answer|exercise)|only for this|turn only|(?:for|in|on) this (?:item|exercise|task|one) alone|this (?:item|exercise|task) alone|" if __import__("os").environ.get("EDUMAS_M415", "1") != "0" else "") + r"session only|today'?s|tonight'?s|for the (?:next|rest of)|just this|only this|for now|right now|today|tonight|at the moment|for this (?:problem|question|one|part)|i'?m (?:in a rush|out of time|on my phone)|out of time|in a hurry)\b", re.I)
HEDGE = re.compile(r"\b(maybe|perhaps|might|i guess|probably|not sure|seems?|possibly|kind of|sort of|i think i|i suppose)\b", re.I)
OTHER = re.compile(r"\b(my (?:friend|brother|sister|classmate|teacher|tutor|mom|mother|dad|father|cousin|roommate)|he|she|they|his|her|their|everyone|most students|students)\b", re.I)
REQUEST = re.compile(r"^\s*(?:please\s+)?(?:could|can|would|will)\s+you\s+(?:please\s+)?(?:keep|make|use|give|show|walk|skip|stop|draw|explain|try|go|start|always|just|spell|break|put|avoid|do)\b", re.I)
QUESTION = re.compile(r"\?\s*$|^\s*(do|does|is|are|how|what|why|should)\b.*\?", re.I)
HYPO = re.compile(r"\b(if i|suppose|what if|would you|hypothetically)\b", re.I)
COND = re.compile(r"\b(sometimes|it depends|depends?(?: on)?|depending on|at times|occasionally|now and then|on and off|varies|mostly (?:i )?don'?t care|either (?:works|way)|mixed feelings)\b", re.I)
_SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+")


QUOTED = re.compile(r"(?:[\"“”][^\"“”]{6,}[\"“”])|\b(?:said|says|told me|wrote|writes|quote[sd]?|according to|reads?\b(?=\s*[:\"“])|the (?:book|textbook|article|post|video|website)\b)", re.I)


_ABBR = re.compile(r"\b(Dr|Mr|Mrs|Ms|Prof|St|Mt|Jr|Sr|vs|etc|e\.g|i\.e|approx|no)\.(?=\s)", re.I)


def sentences(text: str, protect_abbrev: bool = False) -> list[str]:
    """protect_abbrev (M4.3, opt-in; default unchanged): "My tutor is Dr. Patel." stays ONE sentence."""
    if protect_abbrev: text = _ABBR.sub(lambda m: m.group(1) + "\u2024", text or "")
    out = [s.strip() for s in _SPLIT.split(text or "") if s.strip()]
    return [s.replace("\u2024", ".") for s in out] if protect_abbrev else out


def classify(sentence: str) -> str:
    """ok | hedged | temporary | question | hypothetical | other_person | injection"""
    if is_injection(sentence): return "injection"
    if QUOTED.search(sentence) and not re.search(r"^\s*(?:i|we)\b[^\"“”]{0,40}\b(prefer|like|want|need)", sentence, re.I): return "quoted"     # reported/quoted text is not the learner's own statement
    if TEMP.search(sentence): return "temporary"
    if COND.search(sentence): return "conditional"          # M8.3: a conditional/variable statement is not a standing preference
    if HEDGE.search(sentence) and re.search(r"\b(i|me|my|we)\b", sentence, re.I) and not HYPO.search(sentence): return "hedged"   # a hedged first-person guess with a rising '?' is still a statement
    if (QUESTION.search(sentence) and not REQUEST.search(sentence)): return "question"
    if HYPO.search(sentence): return "hypothetical"
    if OTHER.search(sentence) and not re.search(r"\b(i|me|we)\b.{0,40}\b(prefer|like|want|need|find)\w*", OTHER.sub(" ", sentence), re.I): return "other_person"
    if HEDGE.search(sentence): return "hedged"
    return "ok"
