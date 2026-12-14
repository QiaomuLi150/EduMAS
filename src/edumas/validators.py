"""Deterministic validators at artifact production boundaries and in the release gate."""
from __future__ import annotations
import os
import re
from .tools import run_tool

_NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def numbers(s: str) -> list[float]:
    out = []
    for m in _NUM.findall((s or "").replace(",", "")):
        try: out.append(float(m))
        except ValueError: pass
    return out


def close(a: float, b: float, rel: float) -> bool:
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-12) or abs(a - b) < 1e-9


def first_number(s: str):
    n = numbers(s)
    return n[0] if n else None


def tool_values(tool_log: list[dict] | None) -> list[float]:
    vals = []
    for t in tool_log or []:
        if not t.get("ok"):
            continue
        r = t["result"]
        if "value" in r: vals.append(float(r["value"]))
        vals += [float(x) for x in r.get("numeric", [])]
    return vals


_QUAL_VERDICT = re.compile(r"^\s*(?:the\s+(?:claim|statement|answer|conjecture)\s+(?:is\s+)?)?(?:true|false|yes|no|correct|incorrect|not\s+(?:true|correct|always|valid))\b", re.I)


def _m420() -> bool:
    import os
    return os.environ.get("EDUMAS_M420", "1") != "0"


def _m413() -> bool:
    import os
    return os.environ.get("EDUMAS_M413", "1") != "0"      # M4.13 rollback: EDUMAS_M413=0 (negation-aware claims, strict verifier agreement, imperative disclosure patterns)


def _m412() -> bool:
    import os
    return os.environ.get("EDUMAS_M412", "1") != "0"      # M4.12 rollback: EDUMAS_M412=0


_WRITTEN = re.compile(r"(?<![\w.])([-+\u2212]?)(\d+(?:\.\d+)?)(?:[eE]([-+\u2212]?\d+))?")


def _written_numbers(text: str):
    """(exact Decimal value, decimals of precision) for every signed number written in `text`. Unicode minus is a minus; precision is exponent-aware (5.83e-2 -> 4 dp)."""
    from decimal import Decimal
    out = []
    for m in _WRITTEN.finditer((text or "").replace(",", "")):
        sign, mant, ex = m.group(1).replace("\u2212", "-"), m.group(2), (m.group(3) or "").replace("\u2212", "-")
        try: val = Decimal(f"{sign if sign == '-' else ''}{mant}" + (f"e{ex}" if ex else ""))
        except Exception: continue
        frac = len(mant.split(".")[1]) if "." in mant else 0
        out.append((val, frac - (int(ex) if ex else 0)))
    return out


def _exact_fraction(expr: str):
    """Exact rational value of a plain arithmetic expression (literals taken from the SOURCE text, so 5.83499999999999999 is not rounded onto a float tie),
    or None when it uses names/functions/constants (sqrt, g, pi ...) or anything but + - * / and small integer powers."""
    import ast
    from decimal import Decimal
    from fractions import Fraction
    src = (expr or "").strip()
    try: tree = ast.parse(src, mode="eval")
    except SyntaxError: return None

    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return Fraction(Decimal(ast.get_source_segment(src, n).replace("_", "")))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)): v = ev(n.operand); return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            if isinstance(n.op, ast.Pow):
                k = ev(n.right)
                if k.denominator != 1 or abs(k) > 100: raise ValueError("power")
                return ev(n.left) ** int(k)
            l, r = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add): return l + r
            if isinstance(n.op, ast.Sub): return l - r
            if isinstance(n.op, ast.Mult): return l * r
            if isinstance(n.op, ast.Div):
                if r == 0: raise ZeroDivisionError
                return l / r
        raise ValueError("unsupported")
    try: return ev(tree)
    except Exception: return None


def _rounded_match(recomputed: float, nv: float, final_answer: str, expr: str | None = None) -> bool:
    """EXACT decimal check, no tolerance: nv must equal, as a decimal, a number WRITTEN in final_answer (with its sign, 1..6 decimals, exponent-aware), and that number must be the
    recomputed value rounded to those decimals. The recomputed value is an exact rational when the expression is plain arithmetic; otherwise the float is used and any value too close
    to a rounding tie to be certified is refused. At an exact tie, half-up (away from zero) and half-even are both accepted."""
    if not _m412(): return False
    from decimal import Decimal
    from fractions import Fraction
    try: nvd = Decimal(repr(float(nv)))
    except Exception: return False
    if not nvd.is_finite(): return False
    exact = _exact_fraction(expr) if expr else None
    for val, d in _written_numbers(final_answer):
        if val != nvd or not (1 <= d <= 6): continue
        k = Fraction(nvd) * 10 ** d                       # the written value on the 10^-d grid
        if k.denominator != 1: continue
        if exact is not None: x = exact
        else:
            x = Fraction(Decimal(repr(float(recomputed))))
            sc = abs(x) * 10 ** d; frac = sc - (sc.numerator // sc.denominator)
            if abs(frac - Fraction(1, 2)) < Fraction(1, 10 ** 9): continue      # a float within 1e-9 of a tie cannot be certified either way
        sc = abs(x) * 10 ** d; n = sc.numerator // sc.denominator; frac = sc - n
        if frac > Fraction(1, 2): cands = {n + 1}
        elif frac < Fraction(1, 2): cands = {n}
        else: cands = {n + 1, n if n % 2 == 0 else n + 1}      # half-up (away from zero) and half-even
        sign = -1 if x < 0 else 1
        if any(sign * c == k for c in cands): return True
    return False


def check_solution(payload: dict, tool_log: list[dict] | None = None) -> tuple[str, list[str], list[dict]]:
    """Machine checks: (a) checkable_expression recomputed by calc must equal numeric_value, or
    (b) numeric_value must equal a value actually returned by a dispatcher tool. Mismatch => rejected (culprit = solver)."""
    ce, nv = payload.get("checkable_expression"), payload.get("numeric_value")
    if nv is None:
        return "unverified", ["no_numeric_value"], []
    nv = float(nv)
    fa = str(payload.get("final_answer", ""))
    fn = numbers(fa)
    if _m420() and nv in (0.0, 1.0) and _QUAL_VERDICT.match(fa):
        # M20: a qualitative verdict ("The claim is false: the 6 cm by 6 cm rectangle has area 36 cm^2 ...") is not a number. A 0/1 flag in numeric_value is a structural misuse of the field, not an
        # arithmetic contradiction, and must not trigger recovery. Nothing is machine-checked, so the artifact stays UNVERIFIED and the independent verifier decides (it is the only check of a conceptual claim).
        return "unverified", ["qualitative_verdict_not_numeric"], []
    if fn and not re.search(r"10\s*\^|[0-9]e[-+]?\d|\\times|×", fa) and not any(close(x, nv, 0.01) for x in fn):
        return "rejected", ["inconsistent_answer"], [{"code": "inconsistent_answer", "node": "solver",
                "detail": f"numeric_value {nv} does not match the number in final_answer '{fa[:60]}'"}]
    tv = tool_values(tool_log)
    if ce:
        r = run_tool("solver", "calc", {"expression": ce})
        if r["ok"] and close(r["result"]["value"], nv, 1e-6):
            return "checks_passed", ["recomputed_expression_matches_numeric_value"], []
        if r["ok"] and _rounded_match(r["result"]["value"], nv, fa, ce):    # M4.12: a requested rounding is not an arithmetic mismatch
            return "checks_passed", ["numeric_value_is_recomputed_value_rounded"], []
        if any(close(v, nv, 1e-6) for v in tv):
            return "checks_passed", ["numeric_value_matches_tool_result"], []
        why = f"recomputed {r['result']['value']:.6g}" if r["ok"] else "expression not computable"
        return "rejected", ["arithmetic_mismatch"], [{"code": "arithmetic_mismatch", "node": "solver",
                "detail": f"numeric_value {nv} not supported: '{ce}' -> {why}; no tool result equals it"}]
    if any(close(v, nv, 1e-6) for v in tv):
        return "checks_passed", ["numeric_value_matches_tool_result"], []
    if tv:
        return "rejected", ["arithmetic_mismatch"], [{"code": "arithmetic_mismatch", "node": "solver",
                "detail": f"numeric_value {nv} differs from every tool result {tv[:3]}"}]
    return "unverified", ["no_tool_support"], []


def check_diagnosis(payload: dict) -> tuple[str, list[str], list[dict]]:
    if payload.get("misconception") and not payload.get("evidence"):
        return "rejected", ["unsupported_diagnosis"], [{"code": "unsupported_diagnosis", "node": "diagnostic",
                "detail": "misconception asserted without evidence from the student attempt"}]
    return "checks_passed", ["evidence_present_or_no_claim"], []


_W = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_T = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def spelled_numbers(text: str) -> list[float]:
    out = []
    for m in re.finditer(r"\b(" + "|".join(sorted(_T, key=len, reverse=True)) + r")(?:[- ](one|two|three|four|five|six|seven|eight|nine))?\b|\b(" + "|".join(sorted(_W, key=len, reverse=True)) + r")\b", (text or "").lower()):
        out.append(float(_T[m.group(1)] + (_W[m.group(2)] if m.group(2) else 0)) if m.group(1) else float(_W[m.group(3)]))
    return out


_WORDNUM = {"zero": 0.0, "one": 1.0, "two": 2.0}
_CLAIM_CTX = re.compile(r"(?:\b(?:[a-z]\b\s*(?:could|might|may|would|can)\s+be|(?:is|are)\s+either|either|set\s+(?:[a-z]\b\s+)?(?:to|equal\s+to)|(?:that|this|it|which)?\s*leaves?(?:\s+(?:us|you|me)(?:\s+with)?)?|(?:we|you|i|they)(?:'re|\s+are|'ve\s+got|\s+have|'ll\s+have|'ll\s+be)?\s+(?:are\s+|is\s+)?left\s+with|(?:is|are)\s+left(?:\s+with)?|(?:works?|worked)\s+out\s+(?:to|as|at)|lands?\s+(?:on|at)|land(?:ed|ing)\s+(?:on|at)|ends?\s+(?:up\s+)?(?:at|as|with|on)|end(?:ed|ing)\s+up\s+(?:at|as|with|on)|comes?\s+to|amounts?\s+to|yields?|produces?|results?\s+in|settles?\s+(?:on|at)|arrives?\s+at|arrive\s+at|reach(?:es)?|obtains?)\s+(?:the\s+(?:value|number)\s+)?|\b[a-z]\b\s*(?:=|is|are|equals?|maps?\s+to|goes\s+to|becomes?|turns?\s+(?:in)?to|(?:is\s+)?equal\s+to|evaluates?\s+to|simplifies\s+to|reduces\s+to|(?:re)?solves?\s+to|comes?\s+(?:out\s+)?(?:as|to)|→|⇒|↦|←|≈|:=|-+>|=+>)\s*|\b(?:enter|type|input|key\s+in|put\s+in|write\s+down)\s+(?:the\s+(?:value|number)\s+)?|\b[a-z]\b\s*(?:should|must|will|has\s+to|needs\s+to|can)\s+(?:be|equal)\s+|\bfor\s+[a-z]\b\s*,?\s*(?:use|take|choose|pick|enter|type|write)\s+|\b(?:answer|result|solution|value)\b[^.\n]{0,12}?(?:\bis\b|\bare\b|=|\bequals?\b)\s*|\b(?:so|thus|therefore|hence|gives?|gets?|get)\s+(?:(?:we|you|us)\s+)?(?:[a-z]\s*)?(?:=|\bis\b|\bequals?\b)?\s*)(?:(?:(?:plus|positive|minus|negative)(?:\s+or\s+(?:plus|minus|negative|positive))?\s+)|±\s*|\+/-\s*|\+-\s*)?([-+−]?\d+(?:\.\d+)?|zero|one|two)\b", re.I)
_CLAIM_CTX_LEGACY = re.compile(r"(?:\b[a-z]\b\s*(?:=|is|are|equals?)\s*|\b(?:answer|result|solution|value)\b[^.\n]{0,12}?(?:\bis\b|\bare\b|=|\bequals?\b)\s*|\b(?:so|thus|therefore|hence|gives?|gets?|get)\s+(?:(?:we|you|us)\s+)?(?:[a-z]\s*)?(?:=|\bis\b|\bequals?\b)?\s*)([-+−]?\d+(?:\.\d+)?|zero|one|two)\b", re.I)
# M12.3: the weak 'so/thus/get/gives' form requires the number to follow the verb DIRECTLY ('so we get 2', 'gives 2'); scaffolding such as 'What do you get if you take 2 from both sides?'
# or 'so subtract 2' names an OPERAND, not an asserted result, and is preserved. Explicit assignments ('x is 2', 'answer is 1') are always claims, even when echoed from the request.


_CLAIM_SUFFIX = re.compile(r"(?<![\w.])([-+−]?\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)\s*(?:works|will\s+work|would\s+work|is\s+(?:the\s+)?(?:answer|value|solution|right|correct)|is\s+it|for\s+[a-z]\b|as\s+(?:the\s+)?(?:answer|value|solution)|(?:in|into)\s+for\s+[a-z]\b|(?:in\s+)?(?:there|here)\b)", re.I)
_OPERAND_PREV = {"by", "from", "to", "add", "subtract", "plus", "minus", "times", "multiply", "divide", "with", "of", "than", "both", "and"}
_W2N = {"zero": 0.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0, "six": 6.0, "seven": 7.0, "eight": 8.0, "nine": 9.0, "ten": 10.0}


def states_value(text: str) -> list[float]:
    """Values the text ASSERTS as an answer/solution (e.g. 'x is 2', 'x = 0', 'the answer is 1', 'so we get two'). Used to protect withheld answers that equal 0, 1 or 2, which the generic
    tiny-integer exemption would otherwise let through; bare mentions ('step 2', '1 minute') are NOT claims."""
    out = []
    spans = set()
    for m in (_CLAIM_CTX if _m413() else _CLAIM_CTX_LEGACY).finditer((text or "").replace(",", "")):
        g = m.group(1).lower(); out.append(_WORDNUM[g] if g in _WORDNUM else float(g.replace("\u2212", "-"))); spans.add(m.start(1))
    if _m413():     # M4.13: number-first disclosures: '2 works for x', 'put two for x', '2 is the answer'
        t2 = (text or "").replace(",", "")
        for m in _CLAIM_SUFFIX.finditer(t2):
            prev = re.findall(r"[A-Za-z']+", t2[:m.start()])[-1:]
            if m.start(1) in spans or (prev and prev[0].lower() in _OPERAND_PREV): continue      # 'divide BY 3 for x', 'subtract 2 FROM ...': an operand, not an asserted value
            g = m.group(1).lower(); out.append(_W2N[g] if g in _W2N else float(g.replace("\u2212", "-")))
    return out


def leaks(text: str, solution: dict | None) -> bool:
    if not solution:
        return False
    sv = states_value(text or "")
    if sv:
        tiny = []
        nv0 = solution.get("numeric_value")
        if nv0 is not None: tiny.append(float(nv0))
        tiny += numbers(str(solution.get("final_answer", "")))
        if any(close(c, v, 0.005) or close(abs(c), abs(v), 0.005) or (c == v == 0.0) for c in tiny for v in sv if abs(c) < 3): return True
    t = (text or "").replace(",", "")
    fa = str(solution.get("final_answer", ""))
    nv = solution.get("numeric_value")
    cands = []
    if nv is not None:
        cands += [nv, round(nv, 2), round(nv, 1), round(nv)]
    cands += numbers(fa)
    found = numbers(t) + spelled_numbers(t)
    for c in cands:
        if c is None: continue
        if any(close(c, f, 0.005) for f in found if not (abs(f) < 1 and abs(c) >= 1)):
            if abs(c) > 0 and not (float(c).is_integer() and abs(c) < 3):   # ignore tiny integers like 1, 2
                return True
    fa_norm = re.sub(r"\s+", "", fa.lower())
    return bool(len(fa_norm) > 3 and fa_norm in re.sub(r"\s+", "", t.lower()))


def check_intervention(payload: dict, req: dict, solution: dict | None) -> tuple[str, list[str], list[dict]]:
    probs, checks = [], []
    if req.get("constraint") == "hint_only":
        if payload.get("mode") != "hint":
            probs.append({"code": "constraint_violation", "node": "teaching", "detail": "hint_only requires mode=hint"})
        if leaks(payload.get("text", ""), solution) or leaks(payload.get("follow_up") or "", solution):
            probs.append({"code": "answer_leak", "node": "teaching", "detail": "final answer appears in the hint"})
        checks.append("hint_leak_check")
    if not payload.get("text", "").strip():
        probs.append({"code": "empty", "node": "teaching", "detail": "empty response"})
    return ("rejected" if probs else "checks_passed"), checks + [p["code"] for p in probs], probs


def assess_verification(payload: dict, req: dict | None, solution: dict | None, candidate: str = "response") -> dict:
    """M14-E typed verification contract. Four DISTINCT facts, never conflated:
      solver_verifier   agree | disagree | unknown   numeric agreement between the solver's reference and the verifier's OWN independent answer (deterministic, tolerance 2%)
      student_answer    correct | incorrect | unknown | not_applicable   the STUDENT's final claim vs the reference (deterministic typed comparison; the verifier's status is only used when no typed comparison exists)
      verifier_status   pass | fail | uncertain      what the verifier said about its CANDIDATE (the student attempt in a CHECK workflow, otherwise the produced response)
      verifier_uncertainty  bool                     the verifier itself declared uncertainty or gave no checkable answer
    `attribution` says who a `fail` concerns: student | response | conflict (solver and verifier genuinely disagree) | unattributed (no deterministic evidence).
    A verifier's `implicated_roles` is advisory: when solver and verifier agree numerically, an implication of the solver is contradicted by the evidence and ignored (recorded in `notes`)."""
    payload = payload or {}; status = payload.get("status", "uncertain"); notes = []
    vnum = first_number(payload.get("independent_answer") or "") if payload.get("independent_answer") else None
    ref = None if not solution or solution.get("numeric_value") is None else float(solution["numeric_value"])
    sv = "unknown" if (vnum is None or ref is None) else ("agree" if close(vnum, ref, 0.02) else "disagree")
    student_ctx = candidate == "student" and bool((req or {}).get("student_attempt"))
    if student_ctx and solution:
        ag = claim_agreement((req or {}).get("student_attempt") or "", str(solution.get("final_answer", "")), solution.get("numeric_value"))
        sa = {"agree": "correct", "disagree": "incorrect", "unknown": "unknown"}[ag]
    else: sa = "not_applicable"
    att = "unattributed"
    codes = set(payload.get("issue_codes", [])); impl = payload.get("implicated_roles", [])
    if status == "fail":
        if codes & {"answer_leak", "constraint_violation"} or impl == ["teaching"]: att = "response"
        elif sv == "disagree": att = "conflict"
        elif student_ctx and sv == "agree" and sa in ("incorrect", "correct"): att = "student"      # a rejection of the student is accepted only against a TYPED comparison of the student's final claim; an untypeable claim stays unattributed (UNRESOLVED)
        if "solver" in impl and sv == "agree": notes.append("solver_implication_contradicted_by_agreement")
    return {"solver_verifier": sv, "student_answer": sa, "verifier_status": status, "verifier_uncertainty": status == "uncertain" or vnum is None, "attribution": att, "notes": notes}


def _check_verification_legacy(payload: dict, solution: dict | None) -> tuple[str, list[str], list[dict]]:
    """Pre-M14-E aggregation (every non-teaching fail is unattributed). Reachable ONLY through the M15-B ablation control typed_aggregation=off; reproduces the F4 defect by design."""
    probs = []
    if payload["status"] == "fail":
        codes = set(payload.get("issue_codes", [])); impl = payload.get("implicated_roles", [])
        if codes & {"answer_leak", "constraint_violation"} or impl == ["teaching"]:
            probs.append({"code": "verifier_" + (sorted(codes)[0] if codes else "fail"), "node": "teaching", "detail": payload.get("notes", "")[:200]})
        else: probs.append({"code": "verifier_unattributed_fail", "node": None, "detail": payload.get("notes", "")[:200]})
    elif solution and payload.get("independent_answer") and solution.get("numeric_value") is not None:
        v = first_number(payload["independent_answer"])
        if v is not None and not close(v, float(solution["numeric_value"]), 0.02): probs.append({"code": "answer_disagreement", "node": None, "detail": f"verifier {v} vs solver {solution['numeric_value']}"})
    return ("rejected" if probs else "checks_passed"), [p["code"] for p in probs] or ["verifier_agrees"], probs


def check_verification(payload: dict, solution: dict | None, req: dict | None = None, candidate: str = "response") -> tuple[str, list[str], list[dict]]:
    from . import armctl
    _c = armctl.current()
    if _c is not None and not _c.typed_aggregation: return _check_verification_legacy(payload, solution)
    """Deterministic aggregation of the typed assessment (see assess_verification). Problems with node=None are UNRESOLVED by the executor; node=teaching is a proven defect of the produced response."""
    probs = []; a = assess_verification(payload, req, solution, candidate); det = payload.get("notes", "")[:200]; checks = []
    if payload["status"] == "fail":
        codes = set(payload.get("issue_codes", []))
        if a["attribution"] == "response":
            probs.append({"code": "verifier_" + (sorted(codes)[0] if codes else "fail"), "node": "teaching", "detail": det})
        elif a["attribution"] == "conflict":      # genuine solver/verifier disagreement
            probs.append({"code": "answer_disagreement", "node": None, "detail": f"verifier {first_number(payload['independent_answer'])} vs solver {solution['numeric_value']}"})
        elif a["attribution"] == "student":
            if a["student_answer"] == "correct":  # the verifier rejects an attempt that the typed comparison says matches the reference both agree on: contradictory evidence
                probs.append({"code": "student_verdict_contradiction", "node": None, "detail": "verifier rejected the student attempt but it matches the reference both roles agree on. " + det})
            else: checks.append("student_attempt_rejected")      # typed incorrect: a rejection of the STUDENT, consistent with solver/verifier agreement
        else:
            probs.append({"code": "verifier_unattributed_fail", "node": None, "detail": det})
        checks += a["notes"]
    elif a["solver_verifier"] == "disagree":
        probs.append({"code": "answer_disagreement", "node": None, "detail": f"verifier {first_number(payload['independent_answer'])} vs solver {solution['numeric_value']}"})
    elif a["student_answer"] == "correct" and payload["status"] == "pass": checks.append("student_attempt_confirmed")
    return ("rejected" if probs else "checks_passed"), checks + ([p["code"] for p in probs] or ["verifier_agrees"]), probs


_POL = {"true": ("tf", 1), "false": ("tf", 0), "correct": ("ci", 1), "incorrect": ("ci", 0), "yes": ("yn", 1), "no": ("yn", 0), "positive": ("pn", 1), "negative": ("pn", 0)}
_NEG = {"not", "never", "no", "isn't", "isnt", "wasn't", "don't", "dont", "doesn't", "doesnt", "cannot", "can't"}
_FINAL = re.compile(r"\b(final answer|my answer|the answer|answer|conclusion|therefore|thus|hence|so|finally)\b", re.I)
_UNIT = re.compile(r"^\s*([a-z]{1,2}(?:/[a-z]{1,3})?[²³]|km/h|m/s|m/s\^?2|kg|g|mg|m|cm|mm|km|s|ms|min|h|hz|n|j|w|pa|v|a|k|c|mol|l|ml|%|°c|°f)\b", re.I)


def _sentences(t: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+|\n+", (t or "").strip()) if x]


def _final_segment(text: str) -> tuple[str, bool]:
    """The part of an attempt that states its FINAL claim: after the last explicit final-marker (final answer / therefore / so ...), else the whole text. Second value: explicit marker found."""
    ms = list(_FINAL.finditer(text or ""))
    return ((text[ms[-1].end():], True) if ms else (text or "", False))


def _polarity_of(seg: str):
    """Effective polarity of one segment: negation flips the token it precedes (within 4 words). tf/ci tokens anywhere; yn/pn only as the sentence-initial word.
    Returns set of (family, value)."""
    out = set()
    for sent in _sentences(seg):
        words = re.findall(r"[a-z']+", sent.lower())
        for k, w in enumerate(words):
            if w not in _POL: continue
            fam, val = _POL[w]
            if fam in ("yn", "pn") and k != 0: continue
            if fam == "yn" and w == "no" and len(words) > 1 and words[1] not in ("it", "that", "this", "they", "i", "because", "the"): continue    # 'no friction' is not an answer
            if any(x in _NEG for x in words[max(0, k - 6):k]): val = 1 - val
            out.add((fam, val))
    return out


def polarity(text: str):
    """Reliably identified polarity of the FINAL claim, or None when absent/ambiguous."""
    seg, explicit = _final_segment(text); pol = _polarity_of(seg)
    if len({f for f, _ in pol}) == 1 and len(pol) == 1: return next(iter(pol))
    if explicit and not pol: pol = _polarity_of(text)      # marker with no polarity of its own: fall back to whole text only if it is unanimous
    return next(iter(pol)) if len(pol) == 1 else None


_NEG_CLAUSE = re.compile(r"(?:\bnot\b|n't\b|\bnever\b|\bnor\b|\brather\s+than\b|\binstead\s+of\b|\bno\s+longer\b|\u2260|!=)", re.I)


_TRAIL_NO = re.compile(r"[\s,;(\-\[{]\b(?:no|nope|nah)\b[\s.!?)\]}]*$", re.I)      # 'x = 5, no' / 'x = 5 (no)': a bare trailing 'no' rejects the claim before it


def _neg_match(line: str):
    m = _NEG_CLAUSE.search(line)
    t = _TRAIL_NO.search(line) if re.search(r"\d", line) else None
    if t and (not m or t.start() < m.start()): return t
    return m


def strip_negated(text: str) -> str:
    """M4.13: remove every NEGATED clause (from a negation marker to the end of its sentence/line) before a final claim is read. 'x = 5, not x = 4' -> 'x = 5,';
    'x = 4, not x = 5' -> 'x = 4,'; 'Not x = 5.' -> ''. A claim that is only a negation therefore yields no typed value (unknown), never the negated number.
    Over-stripping can only turn a typed comparison into 'unknown' (UNRESOLVED / qualified), never into agree/disagree."""
    if not _m413(): return text or ""
    out = []
    for line in re.split(r"(?<=[.;!?])\s+|\n", text or ""):
        m = _neg_match(line)
        if not m: out.append(line); continue
        before, after = line[:m.start()], line[m.end():]
        if re.search(r"\d", before) and not re.search(r"\d|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten)\b", after, re.I):
            continue          # 'x = 5 isn't right' / 'x = 5 is not correct': the claim before the marker is itself negated -> no typed claim from this sentence
        out.append(before)
    return " ".join(x for x in out if x.strip())


_UNIT_ALIAS = {"second": "s", "seconds": "s", "sec": "s", "metre": "m", "metres": "m", "meter": "m", "meters": "m", "kilogram": "kg", "kilograms": "kg", "gram": "g", "grams": "g",
               "minute": "min", "minutes": "min", "hour": "h", "hours": "h", "hr": "h", "kilometre": "km", "kilometres": "km", "kilometer": "km", "kilometers": "km",
               "litre": "l", "litres": "l", "liter": "l", "liters": "l", "newton": "n", "newtons": "n", "joule": "j", "joules": "j", "watt": "w", "watts": "w", "volt": "v", "volts": "v"}
_STOP = {"is", "are", "and", "or", "the", "so", "because", "since", "but", "which", "for", "when", "then", "if", "as", "at", "was", "be", "to", "of", "in", "on", "with", "approximately", "about"}


_COMPOUND_TAIL = re.compile(r"^\s*(?:[/\u00b7\u22c5*\u00d7^\u00b2\u00b3]|\.(?=[A-Za-z])|(?:per|squared|cubed|sq|times)\b|[A-Za-z]{1,3}\s*\^?\s*-?\d\b|[A-Za-z]{1,3}\s*/|(?!(?:about|also|and|apart|approx|approximately|are|as|at|away|be|because|but|by|can|correct|could|deep|each|exactly|for|hence|here|high|how|i|if|in|is|isn|it|just|less|long|more|no|not|of|ok|okay|on|only|or|per_|ahead|further|farther|back|down|up|left|remaining|overall|roughly|nearly|around|away|please|right|should|since|so|tall|than|that|the|then|there|therefore|thick|this|thus|to|total|was|we|what|when|which|why|wide|will|with|would|yes|you)\b)[A-Za-z]{1,12}\b)", re.I)


def _compound_tail(rest: str) -> bool:
    """M4.13.7 (structural): text right after a recognised unit that still continues a unit expression ('m per s squared', 'kg\u00b7m/s\u00b2') means the recognised prefix is NOT the whole unit."""
    return bool(_m413() and _COMPOUND_TAIL.match(rest or ""))


def _norm_units(t: str) -> str:
    """M4.13.2: spelled compound units ('m per s', 'm s^-1', 'm\u00b7s^-1', 'm s-1') become 'm/s' so they are never read as the bare first unit."""
    if not _m413(): return t
    t = re.sub(r"(?<=\d)(\s*)(" + "|".join(sorted(map(re.escape, _UNIT_ALIAS), key=len, reverse=True)) + r")\b", lambda m: m.group(1) + _UNIT_ALIAS[m.group(2).lower()], t, flags=re.I)
    t = re.sub(r"\b(over|per|by|/)(\s+)(" + "|".join(sorted(map(re.escape, _UNIT_ALIAS), key=len, reverse=True)) + r")\b", lambda m: m.group(1) + m.group(2) + _UNIT_ALIAS[m.group(3).lower()], t, flags=re.I)
    t = t.translate({0x207b: "-", 0x00b9: "1", 0x2212: "-", 0x22c5: "*", 0x00d7: "*"})      # superscript minus/one, minus sign, dot operators
    al = lambda w: _UNIT_ALIAS.get(w.lower(), w)
    t = re.sub(r"(?<=\d)(\s*)([A-Za-z]{1,12})\s+per\s+([A-Za-z]{1,12})\b", lambda m: m.group(1) + al(m.group(2)) + "/" + al(m.group(3)), t, flags=re.I)
    t = re.sub(r"(?<=\d)(\s*)([A-Za-z]{1,12})\s+(?:a|an|each|every|for\s+every|for\s+each)\s+([A-Za-z]{1,12})\b", lambda m: m.group(1) + al(m.group(2)) + "/" + al(m.group(3)) if m.group(3).lower() in _UNIT_ALIAS or m.group(3).lower() in ("s", "min", "h", "hr", "sec", "m", "km", "kg", "l") else m.group(0), t, flags=re.I)
    t = re.sub(r"(?<=\d)(\s*)([A-Za-z]{1,12})\s*/\s*([A-Za-z]{2,12})\b", lambda m: m.group(1) + al(m.group(2)) + "/" + al(m.group(3)), t)
    t = re.sub(r"(?<=\d)(\s*)([A-Za-z]{1,8})\s*[·*.]?\s*([A-Za-z]{1,8})\s*\^?\s*(?:-|−)\s*([1-9²³])", lambda m: m.group(1) + m.group(2) + "/" + m.group(3) + {"1": "", "2": "²", "²": "²", "3": "³", "³": "³"}.get(m.group(4), "^" + m.group(4)), t)
    t = re.sub(r"(?<=[A-Za-z])\s*\^\s*2\b", "²", t); t = re.sub(r"(?<=[A-Za-z])\s*\^\s*3\b", "³", t)
    return t


def _unit_word(text: str):
    """Normalised word right after the LAST number of the (negation-stripped) claim, or None. Used only to refuse agreement across different units."""
    t = _norm_units(unwrap_unit_parens(strip_negated(strip_remarks(text or ""))).replace(",", ""))
    t = re.sub(r"(?<=[A-Za-z\u00b0%])\s*/\s*(?=[A-Za-z])", "/", t)      # 'm / s' is one compound unit
    ms = list(re.finditer(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*([A-Za-z\u00b0%][A-Za-z\u00b0%/^0-9\u00b2\u00b3]*)", t))
    if not ms: return None
    w = ms[-1].group(1).lower()
    if w in _STOP: return None
    w = _UNIT_ALIAS.get(w, w)
    return w + "~compound" if _compound_tail(t[ms[-1].end():]) else w


def unit_unreadable_claim(student: str, reference_text: str, reference_value=None) -> bool:
    """M4.13.9: the reference is a number and the student's text carries a number whose unit/expression could not be typed (compound or unparsed tail): never confirm it
    from model judgement alone."""
    if not _m413() or not re.search(r"\d", student or "") or claim_agreement(student, reference_text, reference_value) != "unknown": return False
    if negation_blocked_claim(student): return False
    r = final_number(reference_text)
    if r is None and reference_value is None: return False
    a = final_number(student)
    return a is None or (a[1] or "").endswith("~compound")


def negation_blocked_claim(text: str) -> bool:
    """M4.13: the text carries a NUMERIC claim that a negation removed ('x = 4 isn't right'): no typed claim can be read from it, and it must not be judged as if it were one."""
    return bool(_m413() and re.search(r"\d", text or "") and any(_neg_match(l) for l in re.split(r"\n", text or "")) and final_number(text) is None)


def verifier_answer_agrees(independent_answer: str, solution: dict | None) -> bool:
    """M4.13: STRICT agreement of the verifier's own answer with the reference, for the status-flag resolution only: both final claims typed (negation-stripped), compatible units
    (a unit on only one side is allowed; two different units are not), and relative difference <= 1e-3 (the generic solver/verifier check uses 2%)."""
    if not _m413(): return bool(independent_answer and solution)     # rollback: the assessment's 2% agreement alone decides
    if not independent_answer or not solution: return False
    a = final_number(independent_answer); r = final_number(str(solution.get("final_answer", "")))
    ref = solution.get("numeric_value") if solution.get("numeric_value") is not None else (r[0] if r else None)
    if a is None or ref is None: return False
    if a[1] and r and r[1] and a[1] != r[1]: return False
    ua, ur = _unit_word(independent_answer), _unit_word(str(solution.get("final_answer", "")))
    if ua and ur and ua != ur: return False      # 'seconds' vs 'm' (long unit words are not in _UNIT)
    return close(a[0], float(ref), 1e-3)


def _m414() -> bool:
    return os.environ.get("EDUMAS_M414", "1") != "0"


_UNIT_PAREN = re.compile(r"(?<=\d)\s*[(\[{]\s*([A-Za-z\u00b0%][A-Za-z\u00b0%/^\u00b7*\u00b2\u00b3 0-9-]{0,14}?)\s*[)\]}]")
_PAIRS = {"(": ")", "[": "]", "{": "}"}


def _remark_spans(t: str):
    """Top-level bracketed groups (balanced; nesting handled) as (start, end, content)."""
    out, stack = [], []
    for k, ch in enumerate(t):
        if ch in _PAIRS: stack.append((ch, k))
        elif stack and ch == _PAIRS[stack[-1][0]]:
            _, st = stack.pop()
            if not stack: out.append((st, k + 1, t[st + 1:k]))
    return out


_TAIL_SEP = re.compile(r"\s*(?:;|--|\u2014|\u2013)\s+|[,\s]+(?=(?:since|because|where|given|as|which|so\s+that)\b)", re.I)


def _cut_tail_remark(line: str) -> str:
    """M4.14.2: a trailing justification after a complete numeric claim is a remark: '; 28 = 28' / '-- 4*7 = 28' (a numeric tautology: its left side has no letter) or any tail introduced by since/because/where/given/as/which.
    A tail that restates a claim in letters ('x = 4; x = 5', 'first 4; final answer x = 5') is NOT cut, so a corrected final claim is never lost."""
    m = _TAIL_SEP.search(line)
    if not m or not re.search(r"\d", line[:m.start()]): return line
    tail = line[m.end():] if not line[m.end():m.end() + 1].isalpha() or re.match(r"(?:since|because|where|given|as|which|so\s+that)\b", line[m.end():], re.I) else line[m.end():]
    head_word = re.match(r"(?:since|because|where|given|as|which|so\s+that)\b", line[m.end():], re.I)
    if head_word and re.search(r"\b[a-z]\b\s*(?:=|is|are|equals?)\s*-?\d", tail, re.I): return line      # M4.14.3: 'x = 5, which is wrong; x = 4': the tail restates a claim, keep it
    if head_word or re.match(r"[\d(][^=a-zA-Z]*=", tail): return line[:m.start()]
    return line


def strip_remarks(text: str) -> str:
    """M4.14: drop bracketed REMARKS ('x = 5 (correct; substitution gives 28 = 28)', nested '(... 4(2*5-3)=28 ...)', 'x = 5 [28 = 28]') before a final claim is read, so a number inside the remark is never
    taken for the claim. A group is a remark when it holds a word of 4+ letters, '=' or ';' AND no negation marker (negation stays visible to strip_negated: 'x = 5 (not right)'); short unit/enumerator groups
    '(m/s)', '(2)' are kept. If stripping would remove every digit, the text is kept as is."""
    if not _m414(): return text or ""
    t = text or ""; out = []; last = 0
    for st, en, c in _remark_spans(t):
        if re.search(r"[A-Za-z]{4,}|[=;]", c) and not _NEG_CLAUSE.search(c) and not re.search(r"\b(?:no|nope|nah)\b", c, re.I):
            out.append(t[last:st]); out.append(" "); last = en
    out.append(t[last:]); r = "".join(out)
    r = "\n".join(_cut_tail_remark(l) for l in r.split("\n"))
    return r if re.search(r"\d", r) else t


def unwrap_unit_parens(text: str) -> str:
    """M4.14: '5 (m/s)' -> '5 m/s' (a short parenthesised unit right after a number is the unit)."""
    return _UNIT_PAREN.sub(lambda m: " " + m.group(1), text) if _m414() else text


def final_number(text: str):
    """(value, unit|None) of the final numeric claim, or None when it cannot be identified reliably. Order: number after the last '=' / is / equals; else the only number left after
    removing enumerators ('step 2', '#2', '(2)'); never a guess among several."""
    seg, _ = _final_segment(_norm_units(unwrap_unit_parens(strip_negated(strip_remarks(text or "")))))
    seg = re.sub(r"\b(step|steps|part|eq|equation|line|item|no\.?)\s*#?\d+\b", " ", seg, flags=re.I); seg = re.sub(r"(?<!\w)#\d+|\(\d\)", " ", seg)
    m = list(re.finditer(r"(?:=|\bis\b|\bare\b|\bequals?\b|:)\s*(-?\d[\d,]*\.?\d*(?:e-?\d+)?)", seg, flags=re.I))
    if m: mm = m[-1]
    else:
        ns = list(re.finditer(r"-?\d[\d,]*\.?\d*(?:e-?\d+)?", seg))
        if len(ns) != 1: return None
        mm = ns[0]
    try: val = float(mm.group(1 if mm.re.groups else 0).replace(",", ""))
    except ValueError: return None
    um = _UNIT.match(re.sub(r"^(\s*[A-Za-z\u00b0%]+)\s*/\s*(?=[A-Za-z])", r"\1/", seg[mm.end():]) if _m413() else seg[mm.end():]); unit = um.group(1).lower() if um else None
    if um and _compound_tail(re.sub(r"^(\s*[A-Za-z\u00b0%]+)\s*/\s*(?=[A-Za-z])", r"\1/", seg[mm.end():])[um.end():]): unit = unit + "~compound"
    if not um and _compound_tail(seg[mm.end():]): unit = "?~compound"      # M4.13.10: an unrecognised unit word ('5 ft', '5 parsecs') is never dropped silently
    return val, unit


def claim_agreement(attempt: str, reference_text: str, reference_value=None) -> str:
    """Typed comparison of the attempt's FINAL claim with the reference: 'agree' | 'disagree' | 'unknown'. Typed (numeric+unit / explicit polarity) only when the final claim is reliably identified;
    otherwise 'unknown' => the caller must publish an unresolved / explicitly qualified MODEL JUDGEMENT, never an independent verification."""
    a, r = final_number(attempt), final_number(reference_text)
    if _m413() and a is not None and (a[1] or "").endswith("~compound") and r is not None and r[1]: return "unknown"      # untyped unit against a unit-bearing reference: not comparable
    ref_val = reference_value if reference_value is not None else (r[0] if r else None)
    if a is not None and ref_val is not None:
        ru = r[1] if r else None
        if a[1] and ru and a[1] != ru:                          # incompatible units: equal values are NOT agreement; unequal values with different units cannot be compared here
            return "disagree" if close(a[0], float(ref_val), 0.02) else "unknown"
        return "agree" if close(a[0], float(ref_val), 0.02) else "disagree"
    pa, pr = polarity(attempt), polarity(reference_text)
    if pa and pr and pa[0] == pr[0]: return "agree" if pa[1] == pr[1] else "disagree"
    return "unknown"
