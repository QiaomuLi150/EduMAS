"""M27 educational assurance: claim-level checks on the EXACT text the learner will see, one targeted repair, and a safe fallback. It is not an orchestrator: the
single-agent turn calls it once after its draft and before the existing publication transaction.

  Draft -> applicable checks -> accept | repair once and re-check | fallback (expert hint, or say the answer could not be verified)

Every check yields a RECEIPT with status passed / failed / unresolved / not_applicable. 'passed' means only what `method` says, inside `limits`; anything the checks
cannot read stays unresolved. A model verdict (same model as the tutor) is never recorded as independent proof.

Modes: off (M26 behaviour) | det (deterministic checks) | always (det + model check on every reply) | selective (det + model check when an observable signal calls for it)."""
from __future__ import annotations
import hashlib, json, os, re, time
from dataclasses import asdict, dataclass, field

from . import leak, mathtext as M

MODES = ("off", "det", "always", "selective")
CRITICAL = {"arithmetic", "symbolic", "units", "answer_key", "student_judgement", "disclosure", "citation", "model_check"}
VERSION = "assure-1"


def mode() -> str:
    m = os.environ.get("EDUMAS_ASSURANCE", "off").strip().lower()
    return m if m in MODES else "off"


@dataclass
class Receipt:
    claim_id: str
    claim_type: str
    status: str                      # passed | failed | unresolved | not_applicable
    method: str
    claim: str = ""
    codes: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)
    limits: str = ""
    response_sha: str = ""
    curriculum_version: str = ""


@dataclass
class Case:
    """Everything the checks may know about the turn. No learner history: correctness does not depend on who is asking."""
    message: str                                   # what the student wrote this turn
    item: object = None                            # registered exercise (curriculum Item) the turn is about, or None
    protected: dict | None = None                  # {numeric_value, unit, final_answer} the reply must not give away
    hold_answer: bool = False                      # the student asked for help without the answer
    graded: dict | None = None                     # this turn's graded attempt
    passages: list = field(default_factory=list)   # reference passages shown to the tutor, in citation order
    tool_values: list = field(default_factory=list)
    curriculum_version: str = ""

    @property
    def problem(self) -> str:
        return self.item.prompt if self.item is not None else self.message


_FINAL = re.compile(r"(?i)(?:\bfinal answer\b|\banswer(?:\s+is|:)|\btherefore\b|\bthus\b|\bso (?:the|it)\b[^.\n]{0,60}\bis\b|\\boxed)")
_WANTS_NUMBER = re.compile(r"(?i)\b(?:final|numerical)\b.{0,40}\banswer\b|\bfind\b|\bcalculate\b|\bcompute\b|\bestimate\b|\bwhat is\b|\bdetermine\b|\bhow (?:much|many|far|fast|high|long)\b")
_HOLD = re.compile(r"(?i)\b(?:don'?t|do not|without)\b[^.?!]{0,30}\b(?:give|tell|show|giving|telling)\b[^.?!]{0,20}\b(?:answer|solution)\b|\bjust a hint\b|\bhint only\b|\bonly (?:a )?hint\b")
_AFFIRM = re.compile(r"(?i)^\W*(?:yes\b|correct\b|right\b|exactly\b|perfect\b|spot on\b)|\b(?:that'?s|that is|you'?re|you are|your (?:answer|result|work) is|you(?:'ve| have) got (?:it|this)) *(?:absolutely |exactly |completely |totally )?(?:right|correct)\b|\bwell done\b|\bgreat (?:job|work)\b(?![^.!]{0,40}\bbut\b)")
_DENY = re.compile(r"(?i)^\W*(?:no\b(?! problem| worries)|not quite\b|incorrect\b)|\b(?:that'?s|that is|your (?:answer|result) is) *(?:not (?:quite )?(?:right|correct)|incorrect|wrong)\b|\bnot quite\b")
_NEG_BEFORE = re.compile(r"(?i)(?:\bnot\b|\bisn'?t\b|\bif\b|\bwhether\b|\bcheck\b|\bis (?:it|that)\b)[^.?!]{0,25}$")


def wants_hold(message: str, protected) -> bool:
    return bool(protected) or bool(_HOLD.search(message or ""))


def final_value(reply: str) -> float | None:
    """The number the reply presents as its result: after the last conclusion phrase, else in its first sentence when that sentence reads like a result."""
    t = M.normalise(reply)
    ms = list(_FINAL.finditer(t))
    if ms:
        seg = t[ms[-1].end():][:140]
        n = re.search(r"-?\d+(?:\.\d+)?(?:e[-+]?\d+)?", seg)
        if n: return float(n.group())
    first = re.split(r"(?<=[.!?])\s|\n", t.strip())[0]
    n = re.search(r"\b(?:is|are|≈|=)\s*(?:about|approximately|roughly)?\s*(-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)", first)
    return float(n.group(1)) if n else None


# ------------------------------------------------------------------------------------------------------------ deterministic checks
_QUOTING = re.compile(r"(?i)\byou(?:'ve| have)? (?:wrote|written|said|got|had|put|calculated|did|computed|found)\b[^.!?\n]{0,60}$|\byour (?:line|step|work|answer)\b[^.!?\n]{0,40}$")


_CALLED_WRONG = re.compile(r"(?i)\b(?:wrong|incorrect|not (?:right|correct|true|quite)|isn'?t|is not|mistake|slip|error|saying|writing|claim(?:s|ed|ing)?|can'?t be|doesn'?t (?:equal|work))\b|≠")


def _restates_student(e: dict, norm: str, message: str) -> bool:
    """The student described the calculation in words ('I multiplied 20 by 4 and got 10') and the tutor writes it out to say it is wrong.
    Both conditions are needed: every number in it is the student's, AND its sentence calls it wrong. A tutor's own bad sum brings a new number or no such wording."""
    num = r"\d+(?:\.\d+)?"
    theirs = {float(n) for n in re.findall(num, M.normalise(message))}
    if not all(float(n) in theirs for n in re.findall(num, e["lhs"] + " " + e["rhs"])): return False
    return any(e["lhs"] in s and _CALLED_WRONG.search(s) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n", norm))


def check_arithmetic(reply: str, message: str = "") -> list[Receipt]:
    out = []; flat = re.sub(r"\s", "", M.normalise(message)); norm = M.normalise(reply)
    for i, e in enumerate(M.equalities(reply)):
        if not e["ok"]:      # a wrong equality the tutor is QUOTING from the student is not the tutor's claim
            at = norm.find(e["lhs"])
            if re.sub(r"\s", "", e["lhs"] + "=" + e["rhs"]) in flat or (at >= 0 and _QUOTING.search(norm[:at])): continue
            if _restates_student(e, norm, message):
                out.append(Receipt(f"arith-{i}", "arithmetic", "unresolved", "recomputed the written expression", e["span"], ["students_calculation_discussed"], limits="read as a quotation of the student's own calculation")); continue
        out.append(Receipt(f"arith-{i}", "arithmetic", "passed" if e["ok"] else "failed", "recomputed the written expression", e["span"], [] if e["ok"] else [f"computes_to_{e['lhs_value']:.6g}_and_{e['rhs_value']:.6g}"],
                           limits="only purely numeric equalities; says nothing about whether the right quantities were used"))
    return out


def check_symbolic(reply: str, problem: str) -> list[Receipt]:
    import sympy as sp
    x = sp.Symbol("x"); out = []
    defined = {n: (M.stated_function(reply, n) or M.stated_function(problem, n)) for n in "fgh"}
    for i, c in enumerate(M.derivative_claims(reply)):
        fn = c["function"] if c["function"] is not None else defined.get(c["of"])
        if fn is None or not fn.free_symbols: out.append(Receipt(f"sym-{i}", "symbolic", "unresolved", "derivative", c["span"], ["function_not_stated"])); continue
        ok = M.same(sp.diff(fn, x), c["claimed"])
        out.append(Receipt(f"sym-{i}", "symbolic", "unresolved" if ok is None else ("passed" if ok else "failed"), "symbolic differentiation", c["span"], [] if ok else ["derivative_mismatch"], assumptions=["real variable x; domain restrictions not checked"],
                           limits="single-variable elementary functions"))
    for i, c in enumerate(M.integral_claims(reply)):
        ok = M.same(sp.diff(c["claimed"], x), c["integrand"])
        out.append(Receipt(f"int-{i}", "symbolic", "unresolved" if ok is None else ("passed" if ok else "failed"), "differentiated the claimed antiderivative", c["span"], [] if ok else ["antiderivative_mismatch"], assumptions=["constant of integration ignored"]))
    return out


_UNIT = r"(?:kg\s?\*?\s?m/s|m/s\^\(?2\)?|m/s|kg|km|cm|mm|ft[-*]lb|ft|lb|m|s|N|J|W)"
_PRODUCT = re.compile(r"(-?\d+(?:\.\d+)?)\s*(" + _UNIT + r")\s*([*/])\s*\(?\s*(-?\d+(?:\.\d+)?)\s*(" + _UNIT + r")\s*\)?\s*(?:=|≈)\s*(-?\d+(?:\.\d+)?)\s*(" + _UNIT + r")(?![\w/^]|[-*]\s?[A-Za-z])")


def check_units(reply: str) -> list[Receipt]:
    text = M.normalise(reply)
    ms = [m for m in _PRODUCT.finditer(text) if not re.search(r"[-+]\s*\(?\s*$", text[:m.start()])]      # a term of a longer sum is not a product claim
    if not ms: return []
    import pint
    ureg = pint.UnitRegistry(); out = []

    def q(v, u): return ureg.Quantity(float(v), re.sub(r"\^\(?(\d)\)?", r"**\1", re.sub(r"ft[-*]lb", "foot*pound_force", u).replace("kg m/s", "kg*m/s") if "ft" in u and "lb" in u else u.replace("lb", "pound_force").replace("kg m/s", "kg*m/s")))
    for i, m in enumerate(ms):
        a, au, op, b, bu, c, cu = m.groups()
        try:
            left = q(a, au) * q(b, bu) if op == "*" else q(a, au) / q(b, bu); right = q(c, cu)
            if left.dimensionality != right.dimensionality: out.append(Receipt(f"unit-{i}", "units", "failed", "dimensional analysis", m.group(), ["dimension_mismatch"]))
            else:
                ok = M.close(float(left.to(right.units).magnitude), float(c), "", c, True)
                out.append(Receipt(f"unit-{i}", "units", "passed" if ok else "failed", "dimensional analysis", m.group(), [] if ok else ["value_mismatch_after_unit_conversion"], limits="dimensional consistency does not show the equation applies"))
        except Exception:
            out.append(Receipt(f"unit-{i}", "units", "unresolved", "dimensional analysis", m.group(), ["unit_not_parsed"]))
    return out


def check_student_judgement(reply: str, graded: dict | None) -> list[Receipt]:
    if not graded or graded.get("correct") is None: return []
    head = " ".join(re.split(r"(?<=[.!?])\s+", reply.strip())[:3])

    def found(rx):
        return any(not _NEG_BEFORE.search(head[:m.start()]) for m in rx.finditer(head))
    affirm, deny = found(_AFFIRM), found(_DENY)
    if not graded["correct"] and affirm and not deny: return [Receipt("student-0", "student_judgement", "failed", "compared with the registered answer key", head[:160], ["false_confirmation"])]
    if graded["correct"] and deny and not affirm: return [Receipt("student-0", "student_judgement", "failed", "compared with the registered answer key", head[:160], ["false_rejection"])]
    return [Receipt("student-0", "student_judgement", "passed", "compared with the registered answer key", "reply does not contradict the grade", limits="the opening of the reply only")]


def _evaluate_at_point(item) -> tuple | None:
    """(function, point) for exercises of the form 'f(x) = ... what is f'(a)'."""
    fn = M.stated_function(item.prompt)
    if fn is None: return None
    t = item.prompt.replace("’", "'").replace("′", "'")
    m = re.search(r"f'\(\s*(-?\d+(?:\.\d+)?)\s*\)|(?:derivative|slope)[^?]{0,40}?x\s*=\s*(-?\d+(?:\.\d+)?)", t)
    return (fn, float(m.group(1) or m.group(2))) if m else None


def check_disclosure(reply: str, case: Case) -> list[Receipt]:
    p = case.protected
    if not p:
        if case.hold_answer: return [Receipt("disc-0", "disclosure", "unresolved", "no registered answer for this question", codes=["no_answer_key"])]
        return []
    ans = float(p["numeric_value"]); codes, shown = [], ""
    said = set()
    for n in re.findall(r"-?\d+(?:\.\d+)?", M.normalise(case.message)): said.add(round(float(n), 6))
    if round(ans, 6) in said: return [Receipt("disc-0", "disclosure", "not_applicable", "the student already stated this value")]
    if leak.leaks(reply, p): codes.append("states_the_answer")

    def hits(v): return abs(v - ans) <= max(1e-9, 0.002 * abs(ans))
    givens = {round(float(n), 6) for n in re.findall(r"-?\d+(?:\.\d+)?", M.normalise(case.problem))}
    text = M.normalise(reply).replace('"', "").replace("“", "").replace("”", "")
    bare = re.sub(r"(\d)\s*(?:kg\s?\*?\s?m/s|m/s\^\(?2\)?|m/s|kg|cm|km|N|J|m|s)(?![A-Za-z0-9_])", r"\1", text)      # '3 kg * 4 m/s' reads as '3 * 4'
    for e, v in M.expressions(bare):                                         # 'now work out 9(1)^2 + 8(1)'
        if hits(v) and ans != 0 and re.sub(r"\s", "", e) not in re.sub(r"\s", "", M.normalise(case.problem)): codes.append("last_step_expression"); shown = e; break
    for m in re.finditer(r"([A-Za-z_]+(?:\s+force)?)\s*(?:[A-Za-z]*\s*)?\+\s*(\d+(?:\.\d+)?)\s*(?:[A-Za-z/^2]+)?\s*=\s*(\d+(?:\.\d+)?)", text):      # 'Normal + 20 N = 60 N'
        if hits(float(m.group(3)) - float(m.group(2))) and ans != 0: codes.append("one_step_equation"); shown = m.group()
    if ans not in givens and ans != 0:
        num = re.escape("%g" % ans) + r"(?![\d.]\d)"
        m = re.search(r"(?i)\b(?:to get|you(?:'ll| will)? get|aims? (?:at|for)|head(?:s|ing)? (?:to|toward)s?|approach(?:es|ing)?(?: the value)?|comes? out (?:to|as)|leaves you with|gives you)\s+(?:the value\s+)?" + num, text)
        if m: codes.append("verbal_result"); shown = m.group()
    results = {round(e["rhs_value"], 9) for e in M.equalities(bare) if e["ok"]} - givens
    if ans != 0 and any(b != 0 and (hits(a_ / b) or hits(a_ * b)) for a_ in results for b in results if a_ != b and 1 not in (a_, b)): codes.append("all_intermediates_computed")
    if ans not in givens and re.search(r"(?i)\b(?:multiply|divide|add|subtract)\b[^.?!]{0,20}\b(?:those|these) (?:two )?(?:numbers|values)\b", text): codes.append("last_step_named")
    if case.item is not None:
        ev = _evaluate_at_point(case.item)
        if ev:
            import sympy as sp
            d = sp.diff(ev[0], sp.Symbol("x"))
            for c in M.derivative_claims(reply):
                if d.free_symbols and M.same(c["claimed"], d): codes.append("full_derivative_leaves_only_substitution"); shown = c["span"]; break
    return [Receipt("disc-0", "disclosure", "failed" if codes else "passed", "direct value, last-step expression and verbal-result patterns", shown, sorted(set(codes)),
                    limits="does not detect an analogous worked example or a purely verbal derivation")]


def check_citations(reply: str, passages: list) -> list[Receipt]:
    cited = [int(n) for n in re.findall(r"\[R(\d+)\]", reply)]
    out = []
    for i, n in enumerate(sorted(set(cited))):
        if not 1 <= n <= len(passages): out.append(Receipt(f"cite-{i}", "citation", "failed", "citation must name a passage that was provided", f"[R{n}]", ["fabricated_citation"])); continue
        p = passages[n - 1]
        sents = [s for s in re.split(r"(?<=[.!?])\s+", reply) if f"[R{n}]" in s]
        words = lambda t: {w[:6] for w in re.findall(r"[a-z]{4,}", t.lower())}
        overlap = max((len(words(s) & words(p["text"] + " " + p.get("section", ""))) / max(1, len(words(s))) for s in sents), default=0.0)
        out.append(Receipt(f"cite-{i}", "citation", "passed" if overlap >= 0.25 else "unresolved", "cited passage exists and shares the sentence's key words", (sents[0] if sents else "")[:160], [] if overlap >= 0.25 else ["weak_word_overlap"], [p["id"]],
                           limits="shows the passage is on topic, not that it entails the sentence"))
    return out


def check_answer_key(reply: str, case: Case) -> list[Receipt]:
    """When the full solution is allowed for a registered exercise, a stated final value must be the key."""
    if case.item is None or case.protected or case.hold_answer: return []
    if not re.search(r"(?i)\bfinal answer\b|\banswer is\b", reply): return []
    v = final_value(reply)
    if v is None: return []
    ok = abs(v - case.item.answer) <= max(case.item.tol, 0.01 * abs(case.item.answer))
    return [Receipt("key-0", "answer_key", "passed" if ok else "failed", "compared with the registered answer key", f"final value {v:g}", [] if ok else ["differs_from_key"], [case.item.id])]


def check_final_value(reply: str, case: Case) -> list[Receipt]:
    """A computed result for an unregistered question must come from somewhere visible: a correct written computation or a calculator result. Unsupported is not the same as wrong."""
    if case.item is not None or case.hold_answer or not _WANTS_NUMBER.search(case.message or ""): return []
    v = final_value(reply)
    if v is None: return []
    eq = M.equalities(reply)
    backed = any(e["ok"] and (M.close(e["rhs_value"], v, "", "", True) or M.close(e["lhs_value"], v, "", "", True)) for e in eq) or any(M.close(float(t), v, "", "", True) for t in case.tool_values)
    return [Receipt("final-0", "final_value", "passed" if backed else "unresolved", "final number traced to a correct written computation or a calculator result", f"{v:g}", [] if backed else ["final_value_not_derived"],
                    limits="a traced number can still come from a wrong set-up")]


def deterministic(reply: str, case: Case) -> list[Receipt]:
    rs: list[Receipt] = []
    for fn in (lambda: check_arithmetic(reply, case.message), lambda: check_symbolic(reply, case.problem), lambda: check_units(reply), lambda: check_student_judgement(reply, case.graded),
               lambda: check_disclosure(reply, case), lambda: check_citations(reply, case.passages), lambda: check_answer_key(reply, case), lambda: check_final_value(reply, case)):
        try: rs += fn()
        except Exception as e:      # a checker that crashes verifies nothing
            rs.append(Receipt(f"error-{len(rs)}", "checker_error", "unresolved", type(e).__name__, codes=[str(e)[:80]]))
    sha = hashlib.sha256(reply.encode()).hexdigest()[:16]
    for r in rs: r.response_sha, r.curriculum_version = sha, case.curriculum_version
    return rs


# ------------------------------------------------------------------------------------------------------------ model check
CHECKER_SYSTEM = ("You check a tutor's draft reply to a college student before it is sent. First work out the relevant facts yourself. Then report only DEFINITE errors: a false statement, a wrong calculation or formula, "
                  "an assumption that does not hold in this problem, calling wrong student work right or right work wrong, or (only when the student asked not to be told) giving the answer away. "
                  "A different but valid method is not an error. Style, brevity and teaching choices are not errors. "
                  'Answer with JSON only: {"verdict":"pass"|"fail"|"unsure","errors":[{"quote":"words from the draft","why":"one short sentence"}]}. At most 3 errors.')


def checker_messages(reply: str, case: Case) -> list[dict]:
    parts = [f"STUDENT MESSAGE:\n{case.message[:1800]}"]
    if case.item is not None:
        parts.append(f"EXERCISE: {case.item.prompt}\nREFERENCE ANSWER (private): {case.item.answer:g} {case.item.unit}".strip())
    if case.graded and case.graded.get("correct") is not None: parts.append(f"The student's answer was graded: {'correct' if case.graded['correct'] else 'incorrect'}.")
    if case.passages: parts.append("REFERENCE PASSAGES:\n" + "\n".join(f"[R{i + 1}] {p['text'][:600]}" for i, p in enumerate(case.passages)))
    parts.append("The student " + ("asked NOT to be given the answer." if case.hold_answer else "did not forbid giving the answer."))
    parts.append("DRAFT REPLY:\n" + reply[:3000])
    return [{"role": "system", "content": CHECKER_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def parse_verdict(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m.group()) if m else {}
        v = d.get("verdict") if d.get("verdict") in ("pass", "fail", "unsure") else "unsure"
        errs = [{"quote": str(e.get("quote", ""))[:200], "why": str(e.get("why", ""))[:200]} for e in (d.get("errors") or []) if isinstance(e, dict)][:3]
        if v == "fail" and not errs: v = "unsure"
        return {"verdict": v, "errors": errs}
    except Exception:
        return {"verdict": "unsure", "errors": []}


def risk_signals(reply: str, case: Case, receipts: list[Receipt]) -> list[str]:
    """Observable reasons to spend a model check (selective mode). None of them is the model's own confidence."""
    why = []
    if case.item is None and _WANTS_NUMBER.search(case.message or "") and final_value(reply) is not None: why.append("computed_answer_without_a_key")
    if any(r.status == "unresolved" and r.claim_type in ("final_value", "symbolic", "citation") for r in receipts): why.append("unresolved_check")
    if case.item is None and re.search(r"(?i)\bI (?:got|did|think|tried|wrote|said|calculated|set)\b|\bmy (?:work|answer|steps?|reasoning|approach|solution)\b|\bstudent\s*:|\btutoring session\b", case.message or ""): why.append("open_student_work")
    if case.item is None and case.hold_answer: why.append("hint_without_a_key")
    if len(M.equalities(reply)) >= 4: why.append("long_derivation")
    return why


def model_receipt(v: dict, reply: str, case: Case) -> Receipt:
    status = {"pass": "passed", "fail": "failed", "unsure": "unresolved"}[v["verdict"]]
    return Receipt("model-0", "model_check", status, "second pass by the same model (not independent evidence)", "; ".join(e["why"] for e in v["errors"])[:300], ["checker_reported_error"] if status == "failed" else [],
                   limits="the checker can miss errors and can report false ones", response_sha=hashlib.sha256(reply.encode()).hexdigest()[:16], curriculum_version=case.curriculum_version)


# ------------------------------------------------------------------------------------------------------------ the gate
def failed(receipts) -> list[Receipt]:
    return [r for r in receipts if r.status == "failed" and r.claim_type in CRITICAL]


EXPLAIN = {"arithmetic": "a written calculation is wrong", "symbolic": "a derivative or antiderivative is wrong", "units": "the units do not work out", "answer_key": "the final value is not correct",
           "student_judgement": "it judged the student's answer the wrong way round", "citation": "it cites a reference that was not provided", "model_check": "a checking pass found an error"}


def repair_instruction(bad: list[Receipt], case: Case) -> str:
    lines = []
    for r in bad[:4]:
        if r.claim_type == "disclosure":
            lines.append("- The reply gives the answer away (directly, or by leaving only trivial arithmetic or substitution). Rewrite it as guidance only: name the idea or the next step in words, do NOT substitute the numbers into the formula, do NOT write the finished derivative or any expression that evaluates to the answer.")
        elif r.claim_type == "arithmetic":
            lines.append(f"- This calculation is wrong: {r.claim} ({r.codes[0].replace('_', ' ') if r.codes else ''}). Redo it with the calculator and correct everything that follows from it.")
        else: lines.append(f"- Problem: {EXPLAIN.get(r.claim_type, r.claim_type)}" + (f": {r.claim}" if r.claim else "") + ".")
    return "A CHECK OF YOUR DRAFT FOUND THESE PROBLEMS:\n" + "\n".join(lines) + "\nWrite a corrected reply to the student. Do not mention this check."


UNVERIFIED = ("I couldn't check my working well enough to give you a reliable answer, so I'm not going to state one. "
              "Tell me the first step you would take, or which part is giving you trouble, and we'll go through it together.")
SAFE_HINT = "Let's take it one step at a time. Which quantity are you asked for, which ones are you given, and what principle connects them?"


def fallback(bad: list[Receipt], case: Case) -> str:
    if any(r.claim_type in ("disclosure", "student_judgement") for r in bad):
        lead = "That isn't right yet. " if case.graded and case.graded.get("correct") is False else ""
        if case.item is not None: return lead + case.item.hints[0] + " Try that step and tell me what you get."
        return lead + SAFE_HINT
    return UNVERIFIED


LABELS = {"arithmetic": "Calculations", "symbolic": "Derivatives and integrals", "units": "Units", "answer_key": "Final answer against the answer key", "student_judgement": "Judgement of your answer",
          "disclosure": "No known give-away pattern found (some hints that leave one easy step are missed)", "citation": "Textbook reference", "final_value": "Where the final number comes from", "model_check": "Second-pass review by the model", "checker_error": "A check did not run"}


def summary(receipts: list[Receipt], action: str) -> list[dict]:
    """What the app may show: one line per kind of check that actually ran. There is no overall 'verified' flag."""
    out = []
    for kind, label in LABELS.items():
        rs = [r for r in receipts if r.claim_type == kind and r.status != "not_applicable"]
        if not rs: continue
        st = "failed" if any(r.status == "failed" for r in rs) else ("unresolved" if any(r.status == "unresolved" for r in rs) else "passed")
        extra = {k: v for k, v in (("assumptions", sorted({a for r in rs for a in r.assumptions})), ("limits", rs[0].limits)) if v}
        out.append({"check": label, "status": st, "count": len(rs), "method": rs[0].method, **extra})
    if not out: out.append({"check": "No automatic check applied to this reply", "status": "unresolved", "count": 0, "method": ""})
    return out


async def run(draft: str, case: Case, run_mode: str, model_check=None, regenerate=None) -> dict:
    """model_check(messages) -> text   and   regenerate(instruction) -> text   are async; either may return None when the turn's budget does not allow the call.
    Returns {text, action, receipts, summary, model_checks, signals, first_pass, seconds}."""
    t0 = time.time(); calls = {"checks": 0}

    async def judge(text, receipts, why):
        if model_check is None: return receipts, False
        if run_mode == "det" or (run_mode == "selective" and not why): return receipts, True
        out = await model_check(checker_messages(text, case))
        if out is None: return receipts + [Receipt("model-0", "model_check", "unresolved", "not run: request budget", codes=["no_budget"])], False
        calls["checks"] += 1
        return receipts + [model_receipt(parse_verdict(out), text, case)], True

    first = deterministic(draft, case); why = risk_signals(draft, case, first)
    first, _ = await judge(draft, first, why)
    bad = failed(first); text, receipts, action = draft, first, "accepted"
    if bad:
        new = await regenerate(repair_instruction(bad, case)) if regenerate else None
        if new:
            again = deterministic(new, case)
            again, checked = await judge(new, again, why or [r.claim_type for r in bad])
            needed_model = any(r.claim_type == "model_check" for r in bad)
            if not failed(again) and (checked or not needed_model): text, receipts, action = new, again, "repaired"
            else: action = "fallback"
        else: action = "fallback"
        if action == "fallback":
            text = fallback(bad, case); receipts = deterministic(text, case)
    return {"text": text, "action": action, "receipts": [asdict(r) for r in receipts], "summary": summary(receipts, action), "model_checks": calls["checks"], "signals": why,
            "first_pass": [asdict(r) for r in first], "seconds": round(time.time() - t0, 3), "mode": run_mode, "version": VERSION}
