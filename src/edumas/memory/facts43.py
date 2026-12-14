"""M4.3 (EXPERIMENTAL): ONE bounded, general mutable-attribute grammar on top of the three typed grammars (facts42), resolved by the SAME temporal rule.

    [correction: | update: | actually,]  my <attribute noun phrase (1-3 words)>  is | is now | has become | will be  [a|an|the] <value>
identity  = learner + the EXACT normalised noun phrase ("graphing calculator") + attribute 'value'. No similarity merging: "calculator" and "graphing
            calculator" are different identities (preserved as separate facts, never collapsed).
excluded  (deterministic boundaries): kin / other people ("my brother is ...", handled as other-person by the scope guard), roles / commitments (typed grammars
            take precedence), vague heads ("thing", "problem", "question", "one", "it"), feelings and states ("my head is sore" -> not an attribute: value must
            be a noun-like token run, not an adjective list), values that are dates (commitment grammar), sentences without a first-person possessive.
Anything outside this grammar stays an attributed episode (uncertain identity preserved). Broader relation extraction would need a model; it is NOT in the
default path (see TEMPORAL_STATE_DESIGN.md)."""
from __future__ import annotations
import re
from .facts import CUE, VALUE
from .facts42 import FactStore42, extract_facts42, ROLES

_VAGUE = {"thing", "things", "problem", "question", "one", "it", "answer", "point", "idea", "issue", "guess", "plan", "goal", "turn", "day", "week", "time", "head",
          "hand", "mind", "life", "feeling", "mood", "name"}
_KIN = {"brother", "sister", "mom", "mother", "dad", "father", "friend", "cousin", "roommate", "classmate", "teacher", "tutor", "aunt", "uncle", "son", "daughter",
        "wife", "husband", "partner", "boss", "parents", "family"}
_ADJ_ONLY = re.compile(r"^(?:very\s+|really\s+|so\s+|quite\s+|a\s+bit\s+)?(?:sore|tired|good|bad|fine|ok|okay|great|hard|easy|difficult|broken|late|early|busy|full|empty|"
                       r"happy|sad|nervous|ready|done|over|important|weird|confusing|interesting|boring|long|short|new|old)\b", re.I)
GENERIC = re.compile(r"^\s*(?:(?:correction|update)\s*:\s*|actually,?\s+)?my\s+(?P<np>[a-z][a-z0-9-]*(?:\s+[a-z][a-z0-9-]*){0,2}?)\s+(?:is now|has become|will be|is)\s+"
                     r"(?:a\s+|an\s+|the\s+)?(?P<val>[A-Za-z0-9][A-Za-z0-9 .+\-/]{1,38}?)\s*[.!]?\s*$", re.I)


def extract_generic(sentence: str) -> list[dict]:
    m = GENERIC.match(sentence)
    if not m: return []
    np, val = m.group("np").lower().strip(), m.group("val").strip().rstrip(".")
    words = np.split()
    if words[-1] in _VAGUE or set(words) & _KIN or any(r in np for r in ROLES) or _ADJ_ONLY.match(val) or VALUE.fullmatch(val) or VALUE.search(val):
        return []
    return [{"type": "attribute", "subject": np, "attribute": "value", "value": val.lower(), "value_text": val, "cue": bool(CUE.search(sentence)),
             "span": (m.start(), m.end()), "prior": None, "relative": False, "retract": False}]


def extract_facts43(sentence: str) -> list[dict]:
    typed = extract_facts42(sentence)
    return typed if typed else extract_generic(sentence)      # typed grammars take precedence; generic only when nothing typed matched


class FactStore43(FactStore42):
    _extract = staticmethod(extract_facts43)
