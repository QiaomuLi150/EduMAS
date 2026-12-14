"""Reading arithmetic and simple calculus out of tutor prose (M27). Deterministic, no model, no eval of unchecked text.

The scope is deliberately narrow: an equality is checked only when both sides can be read as pure numeric expressions, and a derivative / antiderivative claim only for
single-variable expressions made of numbers, x and elementary functions. Anything else is simply not found, and the caller must treat it as unchecked."""
from __future__ import annotations
import ast, math, re

SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+"}
FUNCS = ("sqrt", "sin", "cos", "tan", "exp", "ln", "log")


def normalise(t: str) -> str:
    """Unicode and light LaTeX to a plain ASCII-ish form. '≈' is kept (it relaxes the tolerance)."""
    t = t or ""
    t = re.sub(r"(?<![\w)])\*\*(?=\S)([^*\n]{1,80}?)(?<=\S)\*\*(?![\w(])", r"\1", t)      # markdown bold, not a power
    for _ in range(4):
        t = re.sub(r"\\[dt]?frac\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}", r"((\1)/(\2))", t)
    t = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"sqrt(\1)", t)
    t = re.sub(r"\\(?:text|mathrm|operatorname|mathbf)\s*\{([^{}]*)\}", r" \1 ", t)
    t = re.sub(r"\^\s*\{([^{}]*)\}", r"^(\1)", t)
    for a, b in (("\\times", "*"), ("\\cdot", "*"), ("\\approx", "≈"), ("\\pi", "pi"), ("\\left", ""), ("\\right", ""), ("\\,", " "), ("\\;", " "), ("\\!", ""), ("\\(", " "), ("\\)", " "), ("\\[", " "), ("\\]", " "), ("$", " "),
                 ("×", "*"), ("·", "*"), ("⋅", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), ("π", "pi"), ("√", "sqrt"), ("**", "^"), ("{,}", "")):
        t = t.replace(a, b)
    for a, b in (("½", "(1/2)"), ("¼", "(1/4)"), ("¾", "(3/4)"), ("⅓", "(1/3)"), ("⅔", "(2/3)")): t = t.replace(a, b)
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+", lambda m: "^(" + "".join(SUP[c] for c in m.group()) + ")", t)
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)
    t = re.sub(r"sqrt\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", t)
    t = re.sub(r"pi\s*(?=sqrt)", "pi*", t)                                       # 8π√6 is one product
    t = re.sub(r"(sqrt\([^()]*\))\s*(?=pi|sqrt|\d)", r"\1*", t)
    # scientific notation is ONE number: '8.03*10^(-19) / 1.602*10^(-19)' must not bind left to right
    t = re.sub(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:\*|\bx\b)\s*10\s*\^\s*\(?\s*([-+]?\d+)\s*\)?", r"\1e\2", t)
    return t


def _implicit(e: str) -> str:
    """9(1)^2 -> 9*(1)^2, (2)(8) -> (2)*(8), 2pi -> 2*pi."""
    e = re.sub(r"(?<=[\d)])\s*(?=\()", "*", e)
    e = re.sub(r"(?<=\))\s*(?=[\d]|pi|sqrt)", "*", e)
    e = re.sub(r"(?<=\d)\s*(?=pi\b|sqrt\()", "*", e)
    e = re.sub(r"(?<=pi)\s*(?=\()", "*", e)
    return e


_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd, ast.Constant, ast.Name, ast.Call, ast.Load)
_ENV = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "exp": math.exp, "ln": math.log, "log": math.log10, "pi": math.pi}


def evaluate(expr: str) -> float | None:
    """Value of a pure numeric expression, or None if it is not one."""
    e = _implicit(expr.strip()).replace("^", "**")
    if not e or len(e) > 160: return None
    try: tree = ast.parse(e, mode="eval")
    except SyntaxError: return None
    nodes = list(ast.walk(tree))
    if len(nodes) > 80: return None
    for n in nodes:
        if not isinstance(n, _ALLOWED): return None
        if isinstance(n, ast.Name) and n.id not in _ENV: return None
        if isinstance(n, ast.Constant) and not isinstance(n.value, (int, float)): return None
        if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Name) or n.func.id not in _ENV or n.keywords or len(n.args) != 1): return None
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow):
            r = n.right.operand if isinstance(n.right, ast.UnaryOp) else n.right
            if not (isinstance(r, ast.Constant) and abs(r.value) <= 60) and not isinstance(r, ast.BinOp): return None
    try:
        v = eval(compile(tree, "<m>", "eval"), {"__builtins__": {}}, _ENV)
        return float(v) if math.isfinite(float(v)) else None
    except Exception: return None


NUMEXPR = r"(?:(?:sqrt|sin|cos|tan|exp|ln|log|pi)(?![A-Za-z])|\d+(?:\.\d+)?(?:e[-+]?\d+)?|[-+*/^()]|[ \t])"
_TAIL = re.compile(r"(?:" + NUMEXPR + r")+$")
_HEAD = re.compile(r"^(?:" + NUMEXPR + r")+")


def has_operator(e: str) -> bool:
    return bool(re.search(r"[\d)pi]\s*(?:[*/^+]|-|\()\s*[\d(ps]", _implicit(e))) or bool(re.search(r"(?:sqrt|sin|cos|tan|exp|ln|log)\s*\(", e))


def _trim(e: str) -> str:
    """Drop unbalanced parentheses and dangling operators at either end of a candidate expression."""
    e = e.strip()
    while True:
        before = e
        e = re.sub(r"^[*/^)\s]+|[-+*/^(\s]+$", "", e)
        if e.count("(") > e.count(")") and e.startswith("("): e = e[1:]
        if e.count(")") > e.count("(") and e.endswith(")"): e = e[:-1]
        if e == before: return e


def _clip_line(s: str) -> str:
    return re.sub(r"(?<![A-Za-z])(?:and|so|then|which|is|gives|get)\b.*$", "", s)


def equalities(text: str) -> list[dict]:
    """Checkable 'numeric expression = number' claims: [{lhs, rhs, lhs_value, rhs_value, ok, approx, span}]. At least one side must contain an operator."""
    out = []
    for line in re.split(r"\n|(?<=[.;:?!])\s+|,\s+", normalise(text)):
        if "=" not in line and "≈" not in line: continue
        parts = re.split(r"(=|≈)", line)
        for i in range(1, len(parts) - 1, 2):
            left, op, right = parts[i - 1], parts[i], parts[i + 1]
            if left.endswith(("<", ">", "!", ":")) or right.startswith("="): continue
            ml, mr = _TAIL.search(left), _HEAD.search(right)
            if not ml or not mr: continue
            if re.search(r"(?:\blog|\bln|\\[A-Za-z]+|[_}\]])\s*$|\blog_?\S{0,6}\s*$", left[:ml.start()]): continue      # 'log_10 10^6 = 6', subscripts, bracket limits
            head = ml.group().lstrip()[:1]; prior = left[:ml.start()].rstrip()[-1:]
            if head in "+*/^" or (head == "-" and (prior.isalnum() or prior in ")]")): continue      # the tail of an algebraic side ('x + 5 - 3 = 12') is not a sum
            if ml.group().count(")") > ml.group().count("(") or mr.group().count("(") > mr.group().count(")"): continue      # the bracket belongs to surrounding prose
            if left[:ml.start()][-1:].isalpha() and ml.group()[:1] not in " \t": continue                                  # glued to a symbol: 'x2', 'pir^2'
            if right[mr.end():][:1].isalpha() and mr.group()[-1:] not in " \t" and not re.match(r"(?:m|s|kg|N|J|cm|km|ft|lb|mg|g|W|V|C)(?![A-Za-z])", right[mr.end():]): continue
            l, r = _trim(ml.group()), _trim(mr.group())
            if not l or not r: continue
            if l.count("(") != l.count(")") or r.count("(") != r.count(")"): continue
            # the numeric run must be the WHOLE side: 'x + 3 = 5' or 'F = 2*3 m' must not be read as '3 = 5'
            before = left[:ml.start()].rstrip()
            if before and before[-1] in "+-*/^)_'" : continue      # includes f'(2): a function value, not an expression
            if before and re.search(r"(?<![A-Za-z])[a-zA-Z]$", before) and ml.group()[:1] not in " \t": continue
            after = right[mr.end():].lstrip()
            if after[:1] in "+-*/^(" and after[:1] != "": continue
            if after and re.match(r"[a-zA-Z](?![A-Za-z])", after) and mr.group()[-1:] not in " \t": continue
            if not (has_operator(l) or has_operator(r)): continue
            lv, rv = evaluate(l), evaluate(r)
            if lv is None or rv is None: continue
            out.append({"lhs": l, "rhs": r, "lhs_value": lv, "rhs_value": rv, "approx": op == "≈", "ok": close(lv, rv, l, r, op == "≈"), "span": f"{l} {op} {r}"})
    return out


def _decimals(s: str) -> tuple[int, int]:
    """(decimals shown, significant digits) of a literal such as '2.53' or '8.03*10^(-19)'."""
    m = re.match(r"\s*-?\s*(\d+)(?:\.(\d+))?", s)
    if not m: return 0, 15
    d = len(m.group(2) or ""); sig = len((m.group(1) + (m.group(2) or "")).lstrip("0")) or 1
    return d, sig


def close(a: float, b: float, a_text: str = "", b_text: str = "", approx: bool = False) -> bool:
    """Equal allowing the rounding the writer showed: half a unit in the last shown significant digit of the shorter literal side, never looser than 3%."""
    if a == b: return True
    scale = max(abs(a), abs(b))
    if scale < 1e-300: return True
    rel = abs(a - b) / scale
    sig = 15
    for s in (a_text, b_text):
        if s and not has_operator(re.sub(r"e[-+]?\d+", "", s)): sig = min(sig, _decimals(s)[1])
    allowed = max(1e-9, min(0.03, 0.6 * 10 ** (1 - sig)) if sig < 15 else 1e-6)
    if approx: allowed = max(allowed, 0.02)
    return rel <= allowed


def expressions(text: str) -> list[tuple[str, float]]:
    """Every numeric expression with an operator in the text, with its value ('now work out 9(1)^2 + 8(1)')."""
    out = []
    for m in re.finditer(r"(?:" + NUMEXPR + r"){3,}", normalise(text)):
        e = _trim(m.group())
        if e and has_operator(e):
            v = evaluate(e)
            if v is not None: out.append((e, v))
    return out


# ------------------------------------------------------------------------------------------------ symbolic (single variable)
_SYM_OK = re.compile(r"^(?:sqrt|sin|cos|tan|exp|ln|log|pi|x|e|C|\d+(?:\.\d+)?|[-+*/^() ])+$")


def to_sympy(s: str):
    """A sympy expression in x, or None. Only a whitelisted character set ever reaches the parser."""
    s = normalise(s).strip().rstrip(".,;:")
    s = re.sub(r"\+\s*C\b", "", s).strip()
    if not s or len(s) > 120 or not _SYM_OK.match(s): return None
    if re.search(r"\^\s*\(?\s*\d{3,}", s): return None
    import sympy as sp
    from sympy.parsing.sympy_parser import convert_xor, implicit_multiplication_application, parse_expr, standard_transformations
    x = sp.Symbol("x")
    try: return parse_expr(s, local_dict={"x": x, "e": sp.E, "ln": sp.log, "C": sp.Integer(0)}, transformations=standard_transformations + (implicit_multiplication_application, convert_xor))
    except Exception: return None


def same(a, b) -> bool | None:
    import sympy as sp
    try:
        d = sp.simplify(a - b)
        if d == 0: return True
        if d.free_symbols:
            pts = (0.37, 1.13, 2.71)
            vals = [complex(d.subs(sp.Symbol("x"), p).evalf()) for p in pts]
            return all(abs(v) < 1e-8 for v in vals)
        return abs(complex(d.evalf())) < 1e-9
    except Exception: return None


_EXPR_TAIL = r"(?:sqrt|sin|cos|tan|exp|ln|log|pi|x|e|\d+(?:\.\d+)?|[-+*/^() ])+"


def stated_function(text: str, name: str = "f"):
    """The function the text defines, e.g. 'f(x) = 3x^3 + 4x^2' -> sympy expression."""
    m = re.search(r"\b" + name + r"\(x\)\s*=\s*(" + _EXPR_TAIL + r")", normalise(text))
    return to_sympy(m.group(1).rstrip(" (")) if m else None


def derivative_claims(text: str) -> list[dict]:
    """[(claimed derivative of which function)]: forms  f'(x) = E,  d/dx (A) = B,  derivative of A is B."""
    t = normalise(text).replace("’", "'").replace("′", "'")
    out = []
    for m in re.finditer(r"\b([fgh])'\(x\)\s*=\s*(" + _EXPR_TAIL + r")", t):
        b = to_sympy(m.group(2).rstrip(" ("))
        if re.search(r"(?i)\b(?:set(?:ting)?|solve|when|where|if|suppose|want|need)\b[^.\n]{0,20}$", t[:m.start()]): continue      # an equation to solve, not a claim
        if b is not None and b != 0: out.append({"of": m.group(1), "function": None, "claimed": b, "span": m.group().strip()})
    for m in re.finditer(r"d/dx\s*[\[(]?\s*(" + _EXPR_TAIL + r"?)\s*[\])]?\s*(?:=|is)\s*(" + _EXPR_TAIL + r")", t):
        a, b = to_sympy(m.group(1).strip(" ()[]") if m.group(1).count("(") != m.group(1).count(")") else m.group(1)), to_sympy(m.group(2).rstrip(" ("))
        if a is not None and b is not None: out.append({"of": None, "function": a, "claimed": b, "span": m.group().strip()})
    for m in re.finditer(r"(?i)\bderivative of\s+(" + _EXPR_TAIL + r"?)\s+is\s+(" + _EXPR_TAIL + r")", t):
        a, b = to_sympy(m.group(1)), to_sympy(m.group(2).rstrip(" ("))
        if a is not None and b is not None and a.free_symbols: out.append({"of": None, "function": a, "claimed": b, "span": m.group().strip()})
    return out


def integral_claims(text: str) -> list[dict]:
    t = normalise(text).replace("\\int", "∫")
    out = []
    for m in re.finditer(r"∫\s*(" + _EXPR_TAIL + r"?)\s*d\s*x\s*=\s*(" + _EXPR_TAIL + r"(?:\+\s*C)?)", t):
        a, b = to_sympy(m.group(1)), to_sympy(re.sub(r"(?:\+\s*C)?[-+*/^( ]*$", "", m.group(2)))
        if a is not None and b is not None: out.append({"integrand": a, "claimed": b, "span": m.group().strip()})
    return out
