"""Deterministic memory-candidate extraction. Explicit statements come from the learner's own words; observations from machine-checked artifacts;
model inferences (diagnostic misconception) are only ever 'inferred' and need repeated support before they are used as facts."""
from __future__ import annotations
import hashlib, re
from .store import Candidate, clean, is_injection

_P = [
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want|need)\s+(?:very\s+)?(?:short|brief|concise|quick)\b|\bkeep (?:it|hints|answers|explanations) (?:short|brief)\b", "pref.length", "short"),
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want|need)\s+(?:very\s+)?(?:detailed|long|thorough|step[- ]by[- ]step)\b|\bexplain (?:in )?(?:more )?detail\b", "pref.length", "detailed"),
 (r"\b(?:i|we)\s+(?:do not|don't|dont|no longer)\s+(?:like|want|need|use)\s+(?:the\s+)?analog(?:y|ies)\b|\bno analogies\b|\b(?:do not|don't|dont|never|stop)\s+(?:use|using)\s+(?:any\s+|the\s+)?analog(?:y|ies)\b", "pref.style", "no_analogy"),      # M15-MEM: imperative negation (a correction)
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want|love)\s+(?:the\s+)?(?:real[- ]world\s+)?analog(?:y|ies)\b|(?<!not )(?<!n't )(?<!dont )(?<!never )(?<!stop )\buse analogies\b", "pref.style", "analogy"),      # M15-MEM: "don't use analogies" is not a request for analogies
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want)\s+(?:visual|diagrams?|pictures?)\b", "pref.style", "visual"),
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want)\s+(?:formal|rigorous|proof[- ]based)\b", "pref.style", "formal"),
 (r"\b(?:i|we)(?:['’]d|\s+would)?\s+(?:prefer|like|want)\s+(?:worked )?examples?\b", "pref.style", "example"),
 (r"\b(?:do not|don't|dont|never)\s+(?:give|tell|show|reveal)\s+(?:me\s+)?(?:the\s+)?(?:final\s+)?(?:answer|solution)|\bhints? only\b", "pref.answer_policy", "withhold"),
 (r"(?<!not )(?<!n't )(?<!dont )(?<!never )\b(?:just\s+)?(?:give|tell|show)\s+me\s+(?:the\s+)?(?:final\s+|full\s+|complete\s+)?(?:answer|solution)\b", "pref.answer_policy", "reveal"),
 (r"\b(?:i'?d|i would) rather (?:have|get) (?:full|detailed|thorough|complete)\b|\b(?:full|thorough|complete) explanations?\b|\bin (?:more )?detail\b|\b(?:give|show) me (?:a |the )?(?:detailed|thorough|full|complete) (?:explanation|walkthrough)\b", "pref.length", "detailed"),
 (r"\bkeep (?:it|things|them|every answer|answers|hints|explanations) (?:short|brief|concise|tight)\b|\bmake (?:your|the) (?:explanations|answers|hints) (?:a lot |much )?shorter\b|\btighten (?:it|things) up\b|\btoo wordy\b|\bbrevity\b|\bshort hints\b.*\bgo back\b|\bgo back to short\b", "pref.length", "short"),
 (r"\b(?:numbered|every|each) steps?\b|\bspell(?:ed)? out every step\b", "pref.steps", "step_by_step"),
 (r"\bsummary is enough\b|\bjust (?:a )?(?:quick )?summary\b|\bquick summary\b", "pref.steps", "summary"),
 (r"\b(?:quiz|question) me\b|\bguid(?:e|ing) me with questions\b|\bguiding questions\b|\bask me (?:guiding )?questions\b", "pref.guidance", "socratic"),
 (r"\b(?:tell|show) me (?:things )?(?:directly|plainly)\b|\bjust tell me directly\b|\bbe straightforward\b|\bstate things plainly\b|\bdon'?t enjoy being quizzed\b", "pref.guidance", "direct"),
 (r"\bconcepts? (?:first|before)\b|\bbig idea first\b|\bidea before\b|\bexplain the (?:idea|concept) first\b|\bintuition first\b", "pref.order", "concept_first"),
 (r"\bcalculations? first\b|\bnumbers? first\b|\barithmetic first\b", "pref.order", "calculation_first"),
 (r"\bexact (?:fractions?|values?|expressions?|answers?)\b|\bnot decimals\b|\bfractions? rather than decimals\b|\bas an exact fraction\b", "pref.numeric", "exact_expression"),
 (r"\bdecimals? (?:are|is) (?:easier|better|fine)\b|\bdecimals? (?:please|instead)\b", "pref.numeric", "decimal"),
 (r"\banalog(?:y|ies) (?:don'?t|do not|doesn'?t) work\b|\bskip the analogies\b|\bno more (?:of them|analogies)\b|\bover analogies\b|\bfewer metaphors\b|\blose the metaphors\b", "pref.style", "no_analogy"),
 (r"\breal[- ](?:life|world) comparisons?\b|\bcomparisons? (?:really )?(?:click|help|make)\b", "pref.style", "analogy"),
 (r"\b(?:be )?formal and precise\b|\breason formally\b", "pref.style", "formal"),
]
if __import__("os").environ.get("EDUMAS_M415", "1") != "0":      # M4.15: durable hint-first preference (import-time flag; EDUMAS_M415=0 restores m4143)
    _P.insert(0, (r"\b(?:i|we)(?:['\u2019]d|\s+would)?\s+(?:prefer|like|want|need)\s+(?:a\s+)?hints?\s+(?:before|first|over|rather than|instead of)\b|\bhints?\s+(?:before|first)\s+(?:the\s+|a\s+)?(?:full|final|complete)?\s*(?:solutions?|answers?)\b|\b(?:my\s+)?(?:usual|default|standing|normal)\s+(?:preference|way)\s+is\s+(?:to\s+)?(?:start|begin)\s+with\s+(?:a\s+)?hints?\b|\bstart\s+with\s+(?:a\s+)?hints?\b", "pref.answer_policy", "withhold"))
_PC = [(re.compile(p, re.I), k, v) for p, k, v in _P]
_STOP = set("a an the of to is are and or in on for with that this it its be as by at".split())


def explicit_preferences_ex(text: str) -> list[tuple[str, str, str]]:
    """(key, value, basis) the learner states in THIS message, judged sentence by sentence (M8.1 scope guards: injection => whole message ignored; temporary /
    question / hypothetical / other-person sentences ignored; hedged sentences become 'inferred' hypotheses). Later sentence wins per key."""
    from .scope import classify, sentences
    if is_injection(text): return []
    found: dict[str, tuple[int, str, str]] = {}
    pos = 0
    for sent in sentences(text):
        c = classify(sent)
        if c in ("ok", "hedged"):
            for rx, k, v in _PC:
                for m in rx.finditer(sent):
                    if k not in found or pos + m.start() >= found[k][0]: found[k] = (pos + m.start(), v, "explicit" if c == "ok" else "inferred")
        pos += len(sent) + 1
    return [(k, v, b) for k, (_, v, b) in found.items()]


def current_preferences(text: str) -> dict[str, str]:
    """M15-MEM: preferences the learner states for THIS turn, which override stored preferences for this turn only. Unlike explicit_preferences_ex (persistence
    candidates), a TEMPORARY sentence ("just this time, give me a detailed explanation") counts here; it is still never persisted, so the stored preference resumes
    on the next turn (override -> reversion). Injection-bearing messages, questions, hypotheticals, quotes and other people's preferences never override."""
    from .scope import classify, sentences
    if is_injection(text): return {}
    found: dict[str, tuple[int, str]] = {}; pos = 0
    for sent in sentences(text):
        if classify(sent) in ("ok", "temporary"):
            for rx, k, v in _PC:
                for m in rx.finditer(sent):
                    if k not in found or pos + m.start() >= found[k][0]: found[k] = (pos + m.start(), v)
        pos += len(sent) + 1
    return {k: v for k, (_, v) in found.items()}


def explicit_preferences(text: str) -> list[tuple[str, str]]:
    """(key, value) pairs of statements that are stated (explicit OR hedged) in this message; callers needing the basis use explicit_preferences_ex."""
    return [(k, v) for k, v, _ in explicit_preferences_ex(text)]


def label_key(label: str) -> str:
    toks = sorted({t for t in re.findall(r"[a-z]+", (label or "").lower()) if t not in _STOP and len(t) > 2})[:6]
    return hashlib.sha1(" ".join(toks).encode()).hexdigest()[:8]


def problem_hash(text: str) -> str:
    return hashlib.sha1(re.sub(r"\s+", " ", (text or "").lower()).strip().encode()).hexdigest()[:10]


def _nums(s):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", (s or "").replace(",", ""))]


_MARK = re.compile(r"(?:final answer|the answer(?: is)?|answer\s*[:=]|therefore|thus|so|hence|which gives|gives|=>|=)\s*", re.I)
_UNIT = re.compile(r"-?\d+(?:\.\d+)?\s*([A-Za-z°µ%/]+(?:\s*/\s*[A-Za-z]+)?)")
_HEDGE_A = re.compile(r"\b(or|maybe|not sure|i guess|perhaps|either)\b", re.I)


def classify_attempt(attempt: str, gold: float, gold_units: str | None = None, rtol: float = 0.02) -> tuple[str, str]:
    """Student FINAL answer vs the machine-verified value. A correct number appearing only in intermediate work does not count: the final number is the one after the last
    answer marker, else the last number. Returns (correct|incorrect|unknown, reason); ambiguous / hedged / unit-mismatched finals are 'unknown', never 'correct'."""
    a = (attempt or "").strip()
    if not _nums(a): return "unknown", "no_number"
    marks = list(_MARK.finditer(a)); tail = a[marks[-1].end():] if marks else a
    tn = _nums(tail)
    if not tn: return "unknown", "no_number_after_final_marker"
    if _HEDGE_A.search(tail) and len(tn) > 1: return "unknown", "ambiguous_final_alternatives"
    ms = list(re.finditer(r"-?\d+(?:\.\d+)?(?:\s*([A-Za-z°µ%]+(?:\s*/\s*[A-Za-z]+)?))?", tail.replace(",", "")))
    m = ms[0] if marks else ms[-1]; final = float(re.match(r"-?\d+(?:\.\d+)?", m.group(0)).group(0))
    su = (m.group(1) or "").lower().replace(" ", "")
    gu = (gold_units or "").lower().replace(" ", "")
    if su and gu and su.isalpha() | ("/" in su) and not (su == gu or gu.startswith(su) or su.startswith(gu)): return "unknown", "unit_mismatch"
    ok = abs(final - gold) <= rtol * max(abs(gold), 1e-9)
    if not marks and len(_nums(a)) > 1 and not ok: return "unknown", "ambiguous_no_final_marker"
    return ("correct" if ok else "incorrect"), "final_number_matches" if ok else ("correct_value_only_in_intermediate_work" if any(abs(n - gold) <= rtol * max(abs(gold), 1e-9) for n in _nums(a)) else "final_number_differs")


def candidates_from_run(req: dict, internal: dict, status: str, event_id: str, run_id: str, now: float) -> list[Candidate]:
    out: list[Candidate] = []
    for k, v, b in explicit_preferences_ex(req.get("text", "")):
        out.append(Candidate(kind="preference", key=k, value={"value": v}, basis=b, event_id=event_id, run_id=run_id, observed_at=now))
    sol = (internal.get("solver") or {}); sp = sol.get("payload") or {}
    verified = sol.get("status") == "checks_passed" and sp.get("numeric_value") is not None
    cur = (internal.get("curriculum") or {}).get("payload") or {}
    cids = [c["id"] for c in cur.get("concepts", [])][:3]
    diag = (internal.get("diagnostic") or {}).get("payload") or {}
    if req.get("student_attempt") and verified and cids:
        outcome, _why = classify_attempt(req["student_attempt"], float(sp["numeric_value"]), sp.get("units"))
        if outcome != "unknown":
            for cid in cids[:1]:
                out.append(Candidate(kind="concept_outcome", key=f"concept.{cid}", value={"outcome": outcome}, basis="observed", event_id=event_id, run_id=run_id,
                                     concept_ids=[cid], observed_at=now))
    mis = clean(diag.get("misconception") or "", 100)
    if mis and cids and not is_injection(mis):
        out.append(Candidate(kind="misconception", key=f"misc.{cids[0]}.{label_key(mis)}", value={"label": mis}, basis="inferred", event_id=event_id, run_id=run_id,
                             concept_ids=cids[:1], observed_at=now))
    if status == "completed" and verified:
        out.append(Candidate(kind="resolved_question", key=f"resolved.{problem_hash(req.get('text', ''))}",
                             value={"problem_hash": problem_hash(req.get("text", "")), "final_answer": clean(str(sp.get("final_answer", "")), 40)},
                             basis="observed", event_id=event_id, run_id=run_id, artifact_id=sol.get("artifact_id"), observed_at=now))
    return out
