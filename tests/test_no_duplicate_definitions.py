"""No function, method or class is defined twice in the same scope of the application or demo code: the second definition silently replaces the first
(service.py once carried four methods twice, and ruff's redefinition rule does not report class bodies)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def duplicates(path: Path) -> list[str]:
    out = []
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        seen: dict[str, int] = {}
        for n in body:
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if any(isinstance(d, ast.Attribute) or (isinstance(d, ast.Name) and d.id == "overload") for d in n.decorator_list):
                continue      # property setters, singledispatch registrations and overloads reuse a name on purpose
            if n.name in seen:
                out.append(f"{path.relative_to(ROOT)}:{n.lineno} redefines {n.name} (first at line {seen[n.name]})")
            seen[n.name] = n.lineno
    return out


def test_no_definition_is_silently_replaced():
    found = [d for base in ("src", "demo") for p in sorted((ROOT / base).rglob("*.py")) for d in duplicates(p)]
    assert not found, "\n".join(found)
