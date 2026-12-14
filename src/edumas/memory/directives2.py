"""M4.2 (EXPERIMENTAL): typed present-turn directives from a small deterministic grammar (replaces the M4.1 regex set for the m42 arm; M4.1 is unchanged).

  sentence -> scope class (shared guards: quoted / hypothetical / other person / injection excluded)
           -> MOOD: imperative | desire ("I want/need/'d like", "I don't want/need") | request ("could you ...?") | question | statement
           -> CLAUSES (split at , ; "but" "and"); in each clause every LEXICON hit gets a polarity from a negator EARLIER in the same clause
           -> SCOPE: persistent ("from now on", "going forward", "anymore", "no more", "always" ...) or turn
  Directive(key, value, polarity, scope, mood, span)

Validity (precedence level 2 = the learner's CURRENT instruction):
  negations count in imperative / desire / request moods and in statements that address the tutor (contain "please" / "you")
  affirmations count in imperative / desire moods; in a request question only with an explicit this-turn scope; never in a content question or a statement
The lexicon is DATA: each entry gives a context-anchored pattern (so "a short circuit" or "a transformer steps down" are not length/steps requests), the
preference value it affirms, and the values it implicitly excludes ("in prose" excludes numbered steps and diagrams)."""
from __future__ import annotations
import re
from dataclasses import dataclass

LEXICON = [  # (pattern, key, value, also_excludes)
    (r"step[- ]by[- ]step|numbered (?:steps?|lists?|points?)|numbering|bullet(?:s| points?)|(?:in|as|into|with|clear|simple|small|detailed|separate|the|\d+) steps?\b|steps please|a list\b|lists\b", "pref.steps", "step_by_step", []),
    (r"(?:single |one |flowing |short |quick |a |one )*paragraphs?|in prose|prose|in (?:plain )?words|words only|text only|plain text", "pref.steps", "summary", [("pref.steps", "step_by_step"), ("pref.style", "visual")]),
    (r"(?:only|just) (?:the |a )?(?:final |exact |numeric )?(?:number|value|result|numeric answer)\b|nothing else\b|nothing but (?:the )?(?:final )?(?:number|value|result|answer)\b" if __import__("os").environ.get("EDUMAS_M420", "1") != "0" else r"(?!x)x", "pref.steps", "summary",
     [("pref.steps", "step_by_step"), ("pref.style", "visual"), ("pref.style", "example"), ("pref.length", "detailed")]),      # M20: a number-only instruction overrides stored step-by-step / detailed / example preferences for this turn
    (r"diagrams?|sketch(?:es)?|pictures?|drawings?|draw(?:ing)?\b(?!\s+(?:on|from|upon|up|out|conclusions?|attention|near|level)\b)|visuals?|graphs?|figures?|illustrations?|images?", "pref.style", "visual", []),
    (r"analog(?:y|ies)|metaphors?|comparisons?|real[- ]world (?:comparisons?|examples?)|everyday (?:comparisons?|examples?|things)", "pref.style", "analogy", []),
    (r"(?<!for )(?:worked |concrete )?examples?", "pref.style", "example", []),
    (r"formal(?:ly)?|rigou?rous(?:ly)?|proofs?", "pref.style", "formal", []),
    (r"keep (?:it|this|things|them|the answer) (?:short|brief|concise)|(?:short|brief|concise|quick) (?:answer|explanation|response|version|reply|summary|one)s?|briefly|concisely|in (?:brief|short)|be (?:brief|concise)|(?:one|a) sentence or two|one[- ]liner", "pref.length", "short", [("pref.length", "detailed")]),
    (r"(?:detailed|thorough|in-depth|in depth|long|full|complete) (?:answer|explanation|response|version|steps|reasoning|walkthrough)s?|in (?:full )?detail|into (?:full )?detail|(?:fully|thoroughly)\b|full reasoning|whole reasoning|everything", "pref.length", "detailed", [("pref.length", "short")]),
    (r"(?:give|tell|show|reveal|state|just)\s+(?:me\s+)?(?:the|your|a)\s+(?:final |full |complete |whole )?(?:answer|solution)|just the (?:final )?(?:answer|solution)", "pref.answer_policy", "reveal", []),
    (r"hints? only|hints? (?:before|first)|only (?:a )?hints?|(?:give|just)\s+(?:me\s+)?(?:a\s+)?(?:small |little |first )?hints?", "pref.answer_policy", "withhold", []),
    (r"quiz me|ask me (?:guiding )?questions|guiding questions", "pref.guidance", "socratic", []),
    (r"decimals?", "pref.numeric", "decimal", []),
    (r"(?:exact )?fractions?", "pref.numeric", "exact_expression", []),
]
_LEX = [(re.compile(r"\b(?:" + p + r")", re.I), k, v, x) for p, k, v, x in LEXICON]
NEGATOR = re.compile(r"\b(?:no|not|without|skip(?:ping)?|don'?t|do not|never|avoid|leave out|drop|lose|stop|instead of|rather than|minus|forget|none of|no more|cut|less|nothing)\b|n't\b", re.I)
PERSIST = re.compile(r"\b(?:from now on|going forward|in (?:the )?future|any ?more|from here on|for good|permanently|always|never again|no more)\b", re.I)
THIS_TURN = re.compile(r"\b(?:this (?:time|once|one|question|problem|answer|round)|" + ("this (?:turn|step|part|message|exercise|task)|only for this|turn only|(?:for|in|on) this (?:item|exercise|task|one) alone|this (?:item|exercise|task) alone|" if __import__("os").environ.get("EDUMAS_M415", "1") != "0" else "") + r"just this|only this|for now|right now|for this|today|here)\b", re.I)
_VERBS = r"(?:give|show|tell|explain|answer|use|keep|make|skip|don'?t|do not|no|avoid|draw|write|walk|go|stop|leave|include|put|try|describe|lay|lose|drop|cut|forget|spare|list|number|break|summari[sz]e|be|help|solve|walk|check|teach|quiz|ask|only|just)"
IMPERATIVE = re.compile(r"^\s*(?:[^,.;]{0,40},\s*)?(?:(?:please|just|only|now|so|ok(?:ay)?|and|then)\s+)*" + _VERBS + r"\b", re.I)
DESIRE = re.compile(r"\bi(?:'d| would)? (?:really )?(?:want|need|like|prefer)\b|\bi (?:don'?t|do not) (?:want|need|like)\b|\bi'?d rather\b", re.I)
REQUESTQ = re.compile(r"^\s*(?:please\s+)?(?:could|can|would|will)\s+you\b", re.I)
BARE_NEG = re.compile(r"^\s*(?:please\s+)?(?:do not|don'?t|never|please don'?t|no)\s*[.!]?\s*$", re.I)
CLAUSE = re.compile(r"\s*(?:[,;:]|\bbut\b|\band\b|\bthen\b)\s*", re.I)


@dataclass(frozen=True)
class Directive:
    key: str
    value: str
    polarity: str      # affirm | negate
    scope: str         # turn | persistent
    mood: str
    span: str


def _mood(s: str, cls: str) -> str:
    if REQUESTQ.search(s): return "request"
    if cls == "question": return "question"
    if DESIRE.search(s): return "desire"
    if IMPERATIVE.search(s): return "imperative"
    return "statement"


def parse(text: str) -> list[Directive]:
    from .directives import _sentence_class      # shared scope class with the narrow quotation rule
    from .scope import sentences
    from .store import is_injection
    if is_injection(text or ""): return []
    out: list[Directive] = []
    for s in sentences(text or ""):
        cls = _sentence_class(s)
        if cls in ("quoted", "hypothetical", "other_person", "injection", "conditional"): continue
        mood = _mood(s, cls); scope = "persistent" if PERSIST.search(s) and not THIS_TURN.search(s) else "turn"
        addressed = bool(re.search(r"\b(?:please|you|your)\b", s, re.I))
        carry = False      # a bare negator clause ("Do not, even if ..., use diagrams") negates the next clause that names a dimension
        for clause in CLAUSE.split(s):
            if not clause.strip(): continue
            if BARE_NEG.match(clause): carry = True; continue
            hit = False
            for rx, k, v, excl in _LEX:
                for m in rx.finditer(clause):
                    hit = True
                    neg = carry or bool(NEGATOR.search(clause[:m.start()]))
                    pol = "negate" if neg else "affirm"
                    if pol == "negate" and not (mood in ("imperative", "desire", "request") or (addressed and mood != "question")): continue
                    if pol == "affirm":
                        if mood in ("question", "statement"): continue
                        if mood == "request" and not THIS_TURN.search(s): continue
                    out.append(Directive(k, v, pol, scope, mood, m.group(0)))
                    if pol == "affirm":
                        for xk, xv in excl: out.append(Directive(xk, xv, "negate", scope, mood, m.group(0)))
            if hit: carry = False
    neg = {(d.key, d.value) for d in out if d.polarity == "negate"}
    return [d for d in out if d.polarity == "negate" or (d.key, d.value) not in neg]


def overrides(text: str, constraint: str | None = None) -> dict:
    eff: dict[str, dict] = {}
    for d in parse(text):
        if constraint == "hint_only" and d.key == "pref.answer_policy" and d.value == "reveal" and d.polarity == "affirm": continue      # level 3 outranks level 2 for memory
        eff.setdefault(d.key, {"affirm": set(), "negate": set()})[d.polarity].add(d.value)
    return eff


def persistent_revocations(text: str) -> list[tuple[str, str]]:
    return sorted({(d.key, d.value) for d in parse(text) if d.scope == "persistent" and d.polarity == "negate"})


def turn_directive(sentence: str) -> bool:
    return any(d.scope == "turn" for d in parse(sentence))


def episode_dimensions(text: str) -> set[tuple[str, str]]:
    """HISTORY filtering is recall-oriented (withholding a historical statement on an overridden dimension is the safe direction): the broad M4.1 dimension
    vocabulary UNION the context-anchored lexicon. Present-turn DETECTION stays precision-oriented (parse())."""
    from .directives import episode_dimensions as broad
    return broad(text) | {(k, v) for rx, k, v, _ in _LEX if rx.search(text or "")}
