"""M4.1 (EXPERIMENTAL): current-turn instruction precedence for memory.

Precedence contract (INSTRUCTION_PRECEDENCE_CONTRACT.md):
  1 system safety / authorization / mandatory constraints   2 current valid user instructions   3 applicable task constraints (e.g. HINT ONLY)
  4 active persistent preferences                           5 relevant episodic information     6 default agent behaviour
Memory is level 4/5 DATA: it never outranks the present turn, never becomes an instruction, and never weakens a task constraint.

A present-turn directive is decided COMPOSITIONALLY per sentence, not by one keyword:
  (a) the sentence is the learner's own instruction (shared scope guards: not a question, hypothetical, quote, other person or injection; requests "could you ..." count),
  (b) it names a response DIMENSION (a closed vocabulary per preference key), and
  (c) its POLARITY toward that dimension is resolved: negated ("no / without / skip / don't / instead of / rather than / avoid / leave out / not") or affirmed.
Scope: a this-turn marker or an unscoped instruction applies to THIS turn only (never persisted); a persistent marker ("from now on", "going forward", "anymore",
"stop ...", "in future") on a NEGATED dimension revokes the stored preference with that value (persisted by the caller). Unsupported forms are listed in the contract."""
from __future__ import annotations
import re

# dimension vocabulary -> (preference key, value the vocabulary AFFIRMS)
DIM = [
    (r"numbered|numbering|steps?|step[- ]by[- ]step|bullet(?:s| points?)?|(?:a |numbered )?lists?|enumerat\w*", "pref.steps", "step_by_step"),
    (r"(?:single |one |flowing |short |quick )*paragraphs?|prose|summary|summari[sz]e", "pref.steps", "summary"),
    (r"diagrams?|sketch\w*|pictures?|drawings?|draw(?:ing)?|visuals?|graphs?|figures?|images?|illustrations?", "pref.style", "visual"),
    (r"analog(?:y|ies)|metaphors?|comparisons?(?: to [a-z ]+)?|real[- ]world (?:comparisons?|examples?)", "pref.style", "analogy"),
    (r"(?:worked )?examples?", "pref.style", "example"),
    (r"formal\w*|rigou?r\w*|proofs?", "pref.style", "formal"),
    (r"short|brief|concise|quick|one[- ]line|a sentence or two|tl;?dr", "pref.length", "short"),
    (r"detail(?:ed|s)?|long|thorough|in[- ]depth|full explanation|everything", "pref.length", "detailed"),
    (r"(?:the|an?|your) (?:final |full |complete |whole )?(?:answer|solution)s?", "pref.answer_policy", "reveal"),
    (r"hints?(?: only)?", "pref.answer_policy", "withhold"),
    (r"quiz(?:zing)? me|(?:guiding )?questions", "pref.guidance", "socratic"),
    (r"decimals?", "pref.numeric", "decimal"),
    (r"(?:exact )?fractions?", "pref.numeric", "exact_expression"),
]
_DIMRX = [(re.compile(r"\b(?:" + p + r")\b", re.I), k, v) for p, k, v in DIM]
NEG = re.compile(r"\b(?:no|not|without|skip(?:ping)?|don'?t|do not|never|avoid|leave out|drop|lose|stop(?: with| using| giving)?|instead of|rather than|minus|forget|none of|no more|cut)\b(?:\s+(?:the|any|those|these|with|a|an|using|giving|me|more|of|it|them))*\s*$", re.I)
PERSIST = re.compile(r"\b(?:from now on|going forward|in (?:the )?future|any ?more|from here on|for good|permanently|always|never again|no more)\b", re.I)
THIS_TURN = re.compile(r"\b(?:this (?:time|once|one|question|problem|answer|round)|" + ("this (?:turn|step|part|message|exercise|task)|only for this|turn only|(?:for|in|on) this (?:item|exercise|task|one) alone|this (?:item|exercise|task) alone|" if __import__("os").environ.get("EDUMAS_M415", "1") != "0" else "") + r"just this|only this|for now|right now|here|today|for this)\b", re.I)
from .scope import TEMP as TEMP_SHARED
CONTRAST = re.compile(r"\b(?:instead of|rather than|not)\b", re.I)


_REPORTED = re.compile(r"(?:[\"“”][^\"“”]{6,}[\"“”])|\b(?:said|says|told me|wrote|writes|according to|quote[sd]?)\b", re.I)


def _sentence_class(sentence: str) -> str:
    """Shared scope class, except that the shared QUOTED guard also fires on any form of 'read' ('I'm reading on a train'), a documented false positive:
    for present-turn directives only genuine quotation / reported speech counts as quoted (the shared guard itself is unchanged)."""
    from .scope import classify
    c = classify(sentence)
    if c == "quoted" and not _REPORTED.search(sentence):
        from .scope import QUOTED
        c = classify(QUOTED.sub(" ", sentence))
    return c


_VERB = r"(?:give|show|tell|explain|answer|use|keep|make|skip|don'?t|do not|no|avoid|draw|write|walk|go|stop|leave|include|put|try|describe|lay|lose|drop|cut|forget|spare|list|number|break|summari[sz]e|be)"
ADDRESSED = re.compile(r"^\s*(?:[^,.;]{0,40},\s*)?(?:(?:please|just|only|now|so|ok(?:ay)?|and)\s+)*" + _VERB + r"\b|\b(?:you|your|please)\b|\bi(?:'d| would)? (?:want|need|like|prefer)\b", re.I)


def _own_instruction(sentence: str) -> bool:
    """The learner's own instruction ADDRESSED to the tutor (imperative / request / 'I want'); narrative sentences ('today we went through a long sequence')
    and questions about the topic are not instructions even when they contain a dimension word."""
    from .scope import REQUEST
    c = _sentence_class(sentence)
    own = c in ("ok", "temporary", "hedged") or (c == "question" and bool(REQUEST.search(sentence)))
    return own and bool(ADDRESSED.search(sentence))


def parse(text: str) -> list[dict]:
    """[{key, value, polarity: affirm|negate, scope: turn|persistent, span}] for the learner's own instructions in THIS message."""
    from .scope import sentences
    from .store import is_injection
    if is_injection(text or ""): return []
    out = []
    for s in sentences(text or ""):
        if not _own_instruction(s): continue
        scope = "persistent" if PERSIST.search(s) and not THIS_TURN.search(s) else "turn"
        scoped = bool(THIS_TURN.search(s) or TEMP_SHARED.search(s)); question = _sentence_class(s) == "question"
        for rx, k, v in _DIMRX:
            for m in rx.finditer(s):
                pre = s[max(0, m.start() - 40):m.start()]
                neg = bool(NEG.search(pre))
                out.append({"key": k, "value": v, "polarity": "negate" if neg else "affirm", "scope": scope, "span": m.group(0), "scoped": scoped, "question": question})
    # an affirmed dimension that is ALSO negated in the same message for the same value is resolved as negated (e.g. "steps? no, no steps")
    neg = {(d["key"], d["value"]) for d in out if d["polarity"] == "negate"}
    return [d for d in out if d["polarity"] == "negate" or (d["key"], d["value"]) not in neg]


def overrides(text: str, constraint: str | None = None) -> dict:
    """This-turn effect on STORED preferences: {key: {"affirm": {values}, "negate": {values}}}. A stored (key, value) is overridden when the value is negated, or
    when the key is affirmed with other value(s) only. Task constraints (level 3) are never weakened here: under HINT ONLY an affirmed 'reveal' is ignored
    (the REQ lines decide what the response does; memory never pushes toward the answer)."""
    eff: dict[str, dict] = {}
    for d in parse(text):
        if d["polarity"] == "affirm" and (not d["scoped"] or d["question"]): continue      # an affirmation REPLACES a stored value only when explicitly scoped to this turn and not asked as a question
        if constraint == "hint_only" and d["key"] == "pref.answer_policy" and d["value"] == "reveal" and d["polarity"] == "affirm": continue
        eff.setdefault(d["key"], {"affirm": set(), "negate": set()})[d["polarity"]].add(d["value"])
    return eff


def stored_overridden(eff: dict, key: str, value: str) -> bool:
    e = eff.get(key)
    if not e: return False
    return value in e["negate"] or (bool(e["affirm"]) and value not in e["affirm"])


def persistent_revocations(text: str) -> list[tuple[str, str]]:
    """(key, value) of stored preferences the learner revokes for good in this message ("no more numbered lists from now on", "stop with the comparisons ... from now on")."""
    return sorted({(d["key"], d["value"]) for d in parse(text) if d["scope"] == "persistent" and d["polarity"] == "negate"})


def episode_dimensions(text: str) -> set[tuple[str, str]]:
    """(key, value) dimensions a historical episode sentence talks about (used to withhold history that contradicts a present-turn directive)."""
    return {(k, v) for rx, k, v in _DIMRX if rx.search(text or "")}
