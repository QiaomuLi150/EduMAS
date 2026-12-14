"""M4.17 helper: the memory block shows a plain-language line instead of `pref.key=value`; tests that check a preference's presence/absence in a prompt accept either form."""
from edumas.memory import index as _I


def gloss(code: str) -> str:
    k, v = code.split("=", 1)
    return f"learner preference ({_I._PREF_LABEL[k]}): {_I._PREF_VALUE[(k, v)]}"


def has(text: str, code: str) -> bool:
    return code in text or gloss(code) in text
