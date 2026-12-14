"""Builds data/edu_calculus_v1.json (developer-authored; NOT educator-reviewed). Every item carries a sympy expression that tests evaluate independently of the stated answer."""
import json
from pathlib import Path

C = [("calc.limits", "Limits", "The value a function approaches as its input approaches a point, whether or not the function is defined there.",
      "A limit asks where the function is heading, not what it equals at the point. If direct substitution gives 0/0, simplify (often by factoring and cancelling) and then substitute.",
      "Limit of (x^2-1)/(x-1) as x->1: factor to (x-1)(x+1)/(x-1) = x+1, which approaches 2."),
     ("calc.derivative_meaning", "Derivative as a rate of change", "The instantaneous rate of change of a function: the limit of average rates over shrinking intervals; the slope of the tangent line.",
      "An average rate is change in output over change in input across an interval. The derivative is what that average approaches as the interval shrinks to zero. A function can have value zero and a nonzero derivative.",
      "For s(t)=t^2, the average rate from t=1 to 1+h is 2+h, so the rate at t=1 is 2."),
     ("calc.power_rule", "Power rule", "The derivative of x^n is n x^(n-1); sums and constant multiples are differentiated term by term.",
      "Bring the exponent down as a factor and reduce the exponent by one. Constants differentiate to zero; constant multipliers stay.",
      "d/dx of 5x^2 - 3x is 10x - 3, so at x=1 it is 7."),
     ("calc.product_rule", "Product rule", "The derivative of a product f g is f' g + f g'.",
      "Both factors change, so each contributes a term: differentiate one while holding the other, then swap, and add. The derivative of a product is not the product of the derivatives.",
      "d/dx of x (x+2) is 1(x+2) + x(1) = 2x+2."),
     ("calc.chain_rule", "Chain rule", "The derivative of a composition f(g(x)) is f'(g(x)) g'(x).",
      "Differentiate the outer function leaving the inside unchanged, then multiply by the derivative of the inside.",
      "d/dx of (x^2+1)^2 is 2(x^2+1)(2x)."),
     ("calc.integral", "Definite integral", "The accumulated signed area under a function over an interval, computed with an antiderivative F as F(b) - F(a).",
      "Find an antiderivative (reverse the power rule: raise the exponent by one and divide by it), then subtract its value at the lower limit from its value at the upper limit.",
      "The integral of 2x from 0 to 4 is x^2 from 0 to 4, which is 16.")]
EDGES = [["calc.derivative_meaning", "REQUIRES", "calc.limits"], ["calc.power_rule", "REQUIRES", "calc.derivative_meaning"], ["calc.product_rule", "REQUIRES", "calc.power_rule"],
         ["calc.chain_rule", "REQUIRES", "calc.power_rule"], ["calc.integral", "REQUIRES", "calc.power_rule"]]
M = [("mc.limit_is_value", "calc.limits", "limit confused with the value at the point", "Concludes there is no limit, or that it is 0, because substitution fails."),
     ("mc.avg_vs_instant", "calc.derivative_meaning", "value or average rate used as instantaneous rate", "Reports the function's value, or value divided by input, as the rate."),
     ("mc.power_no_decrement", "calc.power_rule", "exponent not reduced", "Multiplies by the exponent but leaves the power unchanged."),
     ("mc.product_of_derivatives", "calc.product_rule", "derivative of a product taken as product of derivatives", "Computes f' g' instead of f' g + f g'."),
     ("mc.chain_no_inner", "calc.chain_rule", "inner derivative omitted", "Differentiates the outer function only."),
     ("mc.integral_no_antiderivative", "calc.integral", "integrand evaluated instead of its antiderivative", "Substitutes the limits into the function itself.")]
H = {"calc.limits": ["Think about what the expression approaches, not what it equals at that point.", "Try factoring the numerator and see what cancels.", "After cancelling, substitute the point into what is left."],
     "calc.derivative_meaning": ["The question asks how fast the quantity is changing at one instant.", "Write the derivative of the function first.", "Then substitute the instant into the derivative, not into the original function."],
     "calc.power_rule": ["Differentiate one term at a time.", "For each power, bring the exponent down and lower the power.", "Write the whole derivative, then substitute the given x."],
     "calc.product_rule": ["Notice that two factors both depend on x.", "Use: derivative of the first times the second, plus the first times the derivative of the second.", "Find each factor's derivative separately before substituting."],
     "calc.chain_rule": ["There is a function inside another function.", "Differentiate the outside while keeping the inside, then multiply by the inside's derivative.", "Write both pieces symbolically before substituting."],
     "calc.integral": ["You need the accumulated area, so start with an antiderivative.", "Raise each exponent by one and divide by the new exponent.", "Evaluate the antiderivative at the upper limit and subtract its value at the lower limit."]}
# (id, concept, prompt, answer, sympy check, {wrong value: misconception})
I = [("C-L1", "calc.limits", "What is the limit of (x^2 - 9)/(x - 3) as x approaches 3?", 6, "limit((x**2-9)/(x-3), x, 3)", 0),
     ("C-L2", "calc.limits", "What is the limit of (x^2 - 16)/(x - 4) as x approaches 4?", 8, "limit((x**2-16)/(x-4), x, 4)", 0),
     ("C-L3", "calc.limits", "What is the limit of (x^2 + 5x)/x as x approaches 0?", 5, "limit((x**2+5*x)/x, x, 0)", 0),
     ("C-L4", "calc.limits", "What is the limit of (x^2 - 3x - 10)/(x - 5) as x approaches 5?", 7, "limit((x**2-3*x-10)/(x-5), x, 5)", 0),
     ("C-D1", "calc.derivative_meaning", "A particle's position is s(t) = t^2 + 3t meters. What is its instantaneous velocity at t = 4 seconds, in meters per second?", 11, "diff(x**2+3*x, x).subs(x, 4)", 28),
     ("C-D2", "calc.derivative_meaning", "The volume of water in a tank is V(t) = 5t^2 liters. How fast is the volume changing at t = 3 minutes, in liters per minute?", 30, "diff(5*x**2, x).subs(x, 3)", 45),
     ("C-D3", "calc.derivative_meaning", "A function is f(x) = x^2 - 4x. What is the slope of its tangent line at x = 7?", 10, "diff(x**2-4*x, x).subs(x, 7)", 21),
     ("C-D4", "calc.derivative_meaning", "A population is P(t) = 2t^2 + 100. At what rate is it growing at t = 6?", 24, "diff(2*x**2+100, x).subs(x, 6)", 172),
     ("C-P1", "calc.power_rule", "If f(x) = x^3, what is f'(4)?", 48, "diff(x**3, x).subs(x, 4)", 192),
     ("C-P2", "calc.power_rule", "If f(x) = 2x^4 - 5x, what is f'(2)?", 59, "diff(2*x**4-5*x, x).subs(x, 2)", 123),
     ("C-P3", "calc.power_rule", "If f(x) = 3x^3 + 4x^2, what is f'(1)?", 17, "diff(3*x**3+4*x**2, x).subs(x, 1)", 21),
     ("C-P4", "calc.power_rule", "If f(x) = x^5 - 7x^2 + 9, what is f'(2)?", 52, "diff(x**5-7*x**2+9, x).subs(x, 2)", 104),
     ("C-R1", "calc.product_rule", "If f(x) = x^2 (x + 5), what is f'(3)?", 57, "diff(x**2*(x+5), x).subs(x, 3)", 6),
     ("C-R2", "calc.product_rule", "If f(x) = (2x + 1)(x^2 + 4), what is f'(2)?", 36, "diff((2*x+1)*(x**2+4), x).subs(x, 2)", 8),
     ("C-R3", "calc.product_rule", "If f(x) = x^3 (x - 2), what is f'(3)?", 54, "diff(x**3*(x-2), x).subs(x, 3)", 27),
     ("C-R4", "calc.product_rule", "If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?", 8, "diff((x**2+1)*(3*x-2), x).subs(x, 1)", 6),
     ("C-C1", "calc.chain_rule", "If f(x) = (3x + 1)^2, what is f'(2)?", 42, "diff((3*x+1)**2, x).subs(x, 2)", 14),
     ("C-C2", "calc.chain_rule", "If f(x) = (x^2 + 1)^3, what is f'(1)?", 24, "diff((x**2+1)**3, x).subs(x, 1)", 12),
     ("C-C3", "calc.chain_rule", "If f(x) = (5x - 3)^3, what is f'(1)?", 60, "diff((5*x-3)**3, x).subs(x, 1)", 12),
     ("C-C4", "calc.chain_rule", "If f(x) = (x^2 - 2)^4, what is f'(2)?", 128, "diff((x**2-2)**4, x).subs(x, 2)", 32),
     ("C-I1", "calc.integral", "What is the definite integral of 3x^2 from 1 to 3?", 26, "integrate(3*x**2, (x, 1, 3))", 24),
     ("C-I2", "calc.integral", "What is the definite integral of 4x^3 from 0 to 3?", 81, "integrate(4*x**3, (x, 0, 3))", 108),
     ("C-I3", "calc.integral", "What is the definite integral of 2x + 3 from 0 to 5?", 40, "integrate(2*x+3, (x, 0, 5))", 10),
     ("C-I4", "calc.integral", "What is the definite integral of 6x from 2 to 4?", 36, "integrate(6*x, (x, 2, 4))", 12)]
mc_of = {c: m for m, c, _, _ in M}
items = []
for i, (iid, c, prompt, ans, check, wrong) in enumerate(I):
    same = [x[0] for x in I if x[1] == c]; k = same.index(iid)
    items.append({"split": "final", "id": iid, "concept": c, "prompt": prompt, "unit": "", "answer": ans, "tol": 0.01, "check": check,
                  "distractors": [{"value": wrong, "misconception": mc_of[c]}] if wrong != ans else [], "hints": H[c],
                  "probe_item": same[(k + 1) % len(same)], "transfer_item": same[(k + 2) % len(same)]})
doc = {"version": "edu-calculus-1", "license": "project-authored; not educator-reviewed", "scope": [c[0] for c in C],
       "concepts": [{"id": c, "name": n, "definition": d} for c, n, d, _, _ in C], "edges": EDGES, "explanations": {c[0]: c[3] for c in C}, "worked_examples": {c[0]: c[4] for c in C},
       "misconceptions": [{"id": m, "concept": c, "name": n, "source": "authored", "description": d} for m, c, n, d in M], "items": items}
Path(__file__).resolve().parents[2].joinpath("data/edu_calculus_v1.json").write_text(json.dumps(doc, indent=1) + "\n")
print(len(doc["scope"]), "concepts", len(items), "items")
