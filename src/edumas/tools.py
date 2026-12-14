"""Restricted typed tools. No eval/exec of untrusted text: AST whitelist + isolated process with timeout."""
from __future__ import annotations
import ast, math, multiprocessing as mp
from typing import Any

MAX_LEN = 300
MAX_NODES = 120
FUNCS = {"sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log", "ln", "abs", "radians", "degrees", "factorial", "comb", "perm"}
CONSTS = {"pi": math.pi, "e": math.e, "g": 9.81}
TOOL_VERSION = "t1"


class ToolError(Exception):
    pass


def _validate(expr: str, allowed_names: set[str]) -> ast.AST:
    if not isinstance(expr, str) or len(expr) > MAX_LEN:
        raise ToolError("expression missing or too long")
    expr = expr.replace("^", "**")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ToolError(f"syntax error: {e.msg}")
    n = 0
    for node in ast.walk(tree):
        n += 1
        if n > MAX_NODES:
            raise ToolError("expression too complex")
        if isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
                             ast.Pow, ast.USub, ast.UAdd, ast.Load, ast.Mod, ast.FloorDiv)):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            continue
        if isinstance(node, ast.Name):
            if node.id not in allowed_names and node.id not in FUNCS and node.id not in CONSTS:
                raise ToolError(f"name not allowed: {node.id}")
            continue
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS or node.keywords:
                raise ToolError("call not allowed")
            continue
        raise ToolError(f"syntax element not allowed: {type(node).__name__}")
    # exponent guard
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            if isinstance(node.right, ast.Constant) and abs(node.right.value) > 100:
                raise ToolError("exponent too large")
    return tree


def _int(x, hi=170):
    if float(x) != int(x) or not 0 <= int(x) <= hi: raise ToolError("argument must be an integer between 0 and %d" % hi)
    return int(x)


def _norm_factorial(expr: str) -> str:
    """M21: models write combinatorics as 6!/(3!*2!). `n!` and `(...)!` become factorial(n) / factorial(...) (live E2-07: both solver and verifier burned calls on this syntax error)."""
    if "!" not in expr or "!=" in expr: return expr
    out = expr
    for _ in range(20):
        i = out.find("!")
        if i < 0: break
        j = i - 1
        if j >= 0 and out[j] == ")":
            depth = 0
            while j >= 0:
                depth += (out[j] == ")") - (out[j] == "("); 
                if depth == 0: break
                j -= 1
            if j < 0: break
            out = out[:j] + "factorial" + out[j:i] + out[i + 1:]
        else:
            while j >= 0 and (out[j].isdigit() or out[j] == "."): j -= 1
            if j == i - 1: break
            out = out[:j + 1] + "factorial(" + out[j + 1:i] + ")" + out[i + 1:]
    return out


def _calc(expression: str, variables: dict | None = None) -> dict:
    expression = _norm_factorial(expression)
    vars_ = {k: float(v) for k, v in (variables or {}).items() if isinstance(k, str) and k.isidentifier()}
    tree = _validate(expression, set(vars_))
    env: dict[str, Any] = {"__builtins__": {}}
    env.update({"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin,
                "acos": math.acos, "atan": math.atan, "exp": math.exp, "log": math.log, "ln": math.log,
                "abs": abs, "radians": math.radians, "degrees": math.degrees,
                "factorial": lambda n: float(math.factorial(_int(n))), "comb": lambda n, k: float(math.comb(_int(n, 200), _int(k, 200))), "perm": lambda n, k: float(math.perm(_int(n, 200), _int(k, 200)))})
    env.update(CONSTS); env.update(vars_)
    val = eval(compile(tree, "<calc>", "eval"), env)  # AST is whitelisted above
    return {"value": float(val)}


def _sympy_parse(s: str, names: set[str]):
    import sympy as sp
    _validate(s, names)
    loc = {n: sp.Symbol(n) for n in names}
    loc.update({"sqrt": sp.sqrt, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "exp": sp.exp, "log": sp.log,
                "ln": sp.log, "pi": sp.pi, "e": sp.E, "abs": sp.Abs, "asin": sp.asin, "acos": sp.acos, "atan": sp.atan})
    return sp.sympify(s.replace("^", "**"), locals=loc, evaluate=True)


def _solve(equation: str, variable: str) -> dict:
    import sympy as sp
    if not variable.isidentifier():
        raise ToolError("bad variable")
    names = {variable} | {c for c in "xyztabcdmnkv" if c in equation} | set()
    if "=" in equation:
        l, r = equation.split("=", 1)
        expr = _sympy_parse(l, names) - _sympy_parse(r, names)
    else:
        expr = _sympy_parse(equation, names)
    sols = sp.solve(expr, sp.Symbol(variable))
    return {"solutions": [str(s) for s in sols][:6], "numeric": [float(sp.N(s)) for s in sols if sp.N(s).is_real][:6]}


def _equal(a: str, b: str) -> dict:
    import sympy as sp
    names = {c for c in "xyztabcdmnkv"}
    d = sp.simplify(_sympy_parse(a, names) - _sympy_parse(b, names))
    return {"equal": bool(d == 0)}


def _convert(value: float, from_unit: str, to_unit: str) -> dict:
    import pint
    if len(from_unit) > 40 or len(to_unit) > 40:
        raise ToolError("unit string too long")
    ureg = pint.UnitRegistry()
    q = ureg.Quantity(float(value), from_unit).to(to_unit)
    return {"value": float(q.magnitude), "unit": str(q.units)}


TOOLS = {"calc": _calc, "solve": _solve, "check_equal": _equal, "convert": _convert}
ARGS = {"calc": {"expression", "variables"}, "solve": {"equation", "variable"},
        "check_equal": {"a", "b"}, "convert": {"value", "from_unit", "to_unit"}}
PERMISSIONS = {
    "solver": {"calc", "solve", "check_equal", "convert"},
    "diagnostic": {"calc"},
    "teaching": {"concept_lookup"},
    "verifier": {"calc", "solve", "check_equal", "convert"},
    "single": {"calc", "solve", "check_equal", "convert", "concept_lookup"},
}
TOOL_DOC = {
    "calc": 'calc: {"action":"tool_call","tool":"calc","arguments":{"expression":"sqrt(2*45/9.81)"}}  -> {value}. Functions sqrt sin cos tan exp log abs factorial comb perm (also n!); constants pi e g(=9.81); optional "variables":{"m":2.0}',
    "solve": 'solve: {"action":"tool_call","tool":"solve","arguments":{"equation":"2*x+3=11","variable":"x"}}  -> {solutions, numeric}',
    "check_equal": 'check_equal: {"action":"tool_call","tool":"check_equal","arguments":{"a":"(x+1)^2","b":"x^2+2*x+1"}}  -> {equal}',
    "convert": 'convert: {"action":"tool_call","tool":"convert","arguments":{"value":5,"from_unit":"km/h","to_unit":"m/s"}}  -> {value, unit}',
    "concept_lookup": 'concept_lookup(query:str) -> concept id, prerequisites, short definition',
}


def _worker(q, name, kwargs):
    try:
        q.put(("ok", TOOLS[name](**kwargs)))
    except ToolError as e:
        q.put(("err", f"ToolError: {e}"))
    except Exception as e:  # noqa
        q.put(("err", f"{type(e).__name__}: {str(e)[:200]}"))


def run_tool(role: str, name: str, arguments: dict, timeout: float = 6.0) -> dict:
    """Execute allowlisted tool in an isolated process with hard timeout. Returns {ok, result|error}."""
    if name not in PERMISSIONS.get(role, set()):
        return {"ok": False, "error": f"tool '{name}' not permitted for role {role}"}
    if name not in TOOLS:
        return {"ok": False, "error": f"unknown tool {name}"}
    if not isinstance(arguments, dict) or not set(arguments) <= ARGS[name]:
        return {"ok": False, "error": f"invalid arguments for {name}; allowed {sorted(ARGS[name])}"}
    ctx = mp.get_context("fork")
    q = ctx.Queue()
    p = ctx.Process(target=_worker, args=(q, name, arguments), daemon=True)
    p.start()
    try:
        status, val = q.get(timeout=timeout)
    except Exception:
        p.kill(); p.join()
        return {"ok": False, "error": "tool timeout"}
    p.join(1)
    return {"ok": True, "result": val} if status == "ok" else {"ok": False, "error": val}
