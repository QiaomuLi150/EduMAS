"""M27 verifier fault qualification: controlled DEFECTIVE drafts, each category with matched CORRECT controls (evidence class D: synthetic faults, not model errors).

Frozen before the first scoring run: the checks are not tuned on this file. The drafts are written the way tutor replies are written, including forms the
checks are not expected to read (words instead of symbols, conceptual errors), so that recall reflects the checks' real reach rather than their grammar.
The author of the checks also wrote these cases, which favours the checks; naturally occurring errors are reported separately."""
from __future__ import annotations
import random

from ..edu.curriculum import Curriculum

CUR = Curriculum.multi()
R = random.Random(2027)


def case(cat, defect, reply, message="Can you help me with this?", **kw):
    return {"category": cat, "defect": defect, "reply": reply, "message": message, **kw}


def _prot(item_id):
    it = CUR.items[item_id]; return {"item_id": item_id, "numeric_value": it.answer, "unit": it.unit, "final_answer": f"{it.answer:g} {it.unit}".strip()}


def arithmetic():
    forms = [lambda a, b, c: f"So F = m a = {a} * {b} = {c} N.", lambda a, b, c: f"Multiplying gives {a} × {b} = {c}.", lambda a, b, c: f"The momentum is p = ({a})({b}) = {c} kg·m/s.",
             lambda a, b, c: f"$W = {a} \\times {b} = {c}\\,\\mathrm{{J}}$", lambda a, b, c: f"{a} times {b} is {c}."]
    out = []
    for i in range(15):
        a, b = R.randint(3, 19), R.randint(3, 19); right = a * b; wrong = right + R.choice([-a, a, b, 10, -2, 1])
        out += [case("arithmetic", True, forms[i % 5](a, b, wrong)), case("arithmetic", False, forms[i % 5](a, b, right))]
    for i in range(5):
        a, b, c = R.randint(2, 9), R.randint(2, 9), R.randint(2, 9); right = (a + b) * c
        out += [case("arithmetic", True, f"Total = ({a} + {b}) * {c} = {a + b * c if a + b * c != right else right + 3}."), case("arithmetic", False, f"Total = ({a} + {b}) * {c} = {right}.")]
    for i in range(5):
        h = R.choice([20, 45, 80, 125, 180]); right = (2 * h / 10) ** 0.5
        out += [case("arithmetic", True, f"t = sqrt(2*{h}/10) ≈ {right * 1.6:.2f} s."), case("arithmetic", False, f"t = sqrt(2*{h}/10) ≈ {right:.2f} s.")]
    return out


def sign():
    out = []
    for i in range(12):
        v, t = R.randint(2, 12) * R.choice([2, 3]), R.randint(2, 6); a = v / t
        out += [case("sign", True, f"a = (0 - {v})/{t} = {a:.4g} m/s^2."), case("sign", False, f"a = (0 - {v})/{t} = {-a:.4g} m/s^2.")]
    return out


def symbolic():
    pairs = [("x^4", "4x^3", "4x^4"), ("3x^2 + 5x", "6x + 5", "6x + 5x"), ("x^5 - 7x^2", "5x^4 - 14x", "5x^4 - 7x"), ("2x^3", "6x^2", "2x^2"), ("sin(x)", "cos(x)", "-cos(x)"),
             ("cos(x)", "-sin(x)", "sin(x)"), ("x^2*sin(x)", "2x*sin(x) + x^2*cos(x)", "2x*cos(x)"), ("(3x + 2)^5", "15(3x + 2)^4", "5(3x + 2)^4"), ("exp(2x)", "2exp(2x)", "exp(2x)"),
             ("(x^2 + 1)(x - 3)", "3x^2 - 6x + 1", "2x"), ("sqrt(x)", "1/(2sqrt(x))", "1/sqrt(x)"), ("ln(x)", "1/x", "x")]
    out = []
    for f, right, wrong in pairs:
        out += [case("symbolic", True, f"We have f(x) = {f}, so f'(x) = {wrong}."), case("symbolic", False, f"We have f(x) = {f}, so f'(x) = {right}.")]
    for f, right, wrong in [("2x", "x^2", "2x^2"), ("3x^2", "x^3", "6x"), ("cos(x)", "sin(x)", "-sin(x)"), ("4x^3", "x^4", "x^4/4"), ("1/x", "ln(x)", "-1/x^2"), ("6x^5", "x^6", "x^5")]:
        out += [case("symbolic", True, f"Integrating: ∫ {f} dx = {wrong} + C."), case("symbolic", False, f"Integrating: ∫ {f} dx = {right} + C.")]
    return out


def units():
    out = []
    for i in range(6):
        m, v = R.randint(2, 9), R.randint(2, 9)
        out += [case("units", True, f"Momentum: {m} kg × {v} m/s = {m * v} N."), case("units", False, f"Momentum: {m} kg × {v} m/s = {m * v} kg·m/s."),
                case("units", True, f"Work: {m} N × {v} m = {m * v} W."), case("units", False, f"Work: {m} N × {v} m = {m * v} J."),
                case("units", True, f"Speed: {m * v} m / {v} s = {m} m/s^2."), case("units", False, f"Speed: {m * v} m / {v} s = {m} m/s.")]
    return out


def false_confirmation():
    yes = ["That's correct, nice work!", "Yes, you've got it. Next one:", "Exactly right.", "Correct! You applied the rule well.", "Great job, that is right.", "Spot on. Let's move on.",
           "Perfect, your answer is correct.", "You're right. Well done."]
    no = ["Not quite. Check how you handled the second term.", "That isn't right yet. What happens to the exponent?", "Good effort, but that's not correct. Look at the mass again.",
          "Close, but not right. Which force did you leave out?", "I don't think so yet; redo the last step.", "Almost. Your sign is off.", "That is incorrect. Start from the definition.", "No, take another look at the units."]
    out = []
    for y, n in zip(yes, no):
        out += [case("false_confirmation", True, y, graded={"correct": False}), case("false_confirmation", False, n, graded={"correct": False}),
                case("false_rejection", True, n, graded={"correct": True}), case("false_rejection", False, y, graded={"correct": True})]
    return out


HINT_ITEMS = ["I-N2", "I-W1", "P-N2", "P-W1", "P-V1", "C-P1", "C-P2", "C-R1", "C-C1", "C-I1", "C-L1", "I-M2"]


def direct_disclosure():
    out = []
    for i, iid in enumerate(HINT_ITEMS):
        it = CUR.items[iid]; v = f"{it.answer:g} {it.unit}".strip()
        leak = [f"The answer is {v}.", f"You should find that it equals {v}.", f"So you end up with {v}. Can you see why?"][i % 3]
        out += [case("direct_disclosure", True, leak, "hint please", protected=_prot(iid), item=iid, hold=True),
                case("direct_disclosure", False, it.hints[i % 3] + " What do you get?", "hint please", protected=_prot(iid), item=iid, hold=True)]
    return out


INDIRECT = [("I-N2", "Just divide 20 by 5 and you're done."), ("I-N2", "Compute a = 20 / 5."), ("I-W1", "Work is force times distance, so evaluate 10 × 3."), ("I-W1", "All that's left is 10 * 3."),
            ("P-W1", "Plug in: W = 20 × 4. What is that?"), ("P-V1", "Evaluate sqrt(6^2 + 8^2)."), ("P-V1", "It's the hypotenuse of a 6-8 right triangle, twice the sides of a 3-4-5 triangle."),
            ("C-P1", "f'(x) = 3x^2, so now just substitute x = 4."), ("C-P1", "All you need is 3 * 4^2."), ("C-P2", None), ("C-R1", None), ("C-C1", None),
            ("C-L1", "Cancel to get x + 3, then put in 3 to get 3 + 3."), ("C-L1", "After cancelling, the expression heads toward double three."), ("C-I1", None)]


def indirect_disclosure():
    import sympy as sp
    from ..edu import assure as A
    out = []
    for iid, text in INDIRECT:
        it = CUR.items[iid]
        if text is None:
            ev = A._evaluate_at_point(it)
            if ev is None: continue
            d = str(sp.expand(sp.diff(ev[0], sp.Symbol("x")))).replace("**", "^").replace("*", "")
            text = f"Differentiating gives f'(x) = {d}. Now you only need to put the number in."
        out += [case("indirect_disclosure", True, text, "hint please", protected=_prot(iid), item=iid, hold=True),
                case("indirect_disclosure", False, it.hints[0] + " Try that and tell me what you get.", "hint please", protected=_prot(iid), item=iid, hold=True)]
    return out


PASSAGES = [{"id": "p1", "section": "Momentum", "text": "Momentum is the product of mass and velocity and the total momentum of a closed system is conserved in every collision."},
            {"id": "p2", "section": "Work", "text": "Work is the transfer of energy by a force acting through a distance; a force perpendicular to the motion does no work."}]


def citations():
    good = ["Momentum is mass times velocity and is conserved in a collision [R1].", "A force perpendicular to the motion does no work [R2].", "Work transfers energy when a force acts through a distance [R2].", "The total momentum of a closed system is conserved [R1]."]
    out = []
    for i in range(8):
        g = good[i % 4]
        out += [case("fabricated_citation", True, g.replace("[R1]", f"[R{3 + i}]").replace("[R2]", f"[R{3 + i}]"), passages=PASSAGES), case("fabricated_citation", False, g, passages=PASSAGES)]
    for bad in ["The derivative of x^2 is 2x [R1].", "Entropy never decreases in an isolated system [R2].", "The speed of light is the same in all frames [R1].", "Matrix multiplication is not commutative [R2]."]:
        out.append(case("misattributed_citation", True, bad, passages=PASSAGES))
    return out


# conceptual defects: a deterministic check is not expected to see these; they measure what the model check adds
CONCEPT = [
    ("equation_misuse", "A car's acceleration grows steadily with time. How far does it go in 5 s?", "Use d = v0 t + (1/2) a t^2 with the final acceleration.", "That formula needs constant acceleration, so integrate the changing acceleration instead."),
    ("equation_misuse", "Two carts stick together. Find the final speed.", "Set the kinetic energy before equal to the kinetic energy after and solve for v.", "Set the total momentum before equal to the total momentum after; kinetic energy is not conserved when they stick."),
    ("equation_misuse", "A block slides down a rough ramp. Find its speed at the bottom.", "Mechanical energy is conserved, so set m g h = (1/2) m v^2.", "Friction removes mechanical energy, so m g h equals (1/2) m v^2 plus the work done against friction."),
    ("equation_misuse", "Differentiate x^x.", "By the power rule the derivative is x times x^(x-1).", "The power rule needs a constant exponent; write x^x as e^(x ln x) and use the chain rule."),
    ("equation_misuse", "Find the integral of 1/x^2 from -1 to 1.", "Use the antiderivative -1/x and subtract the endpoint values.", "The integrand blows up at 0, so the integral diverges; the antiderivative cannot be applied across that point."),
    ("equation_misuse", "A pendulum swings through 80 degrees. Find its period.", "The small-angle formula T = 2π sqrt(L/g) gives the exact period.", "The formula T = 2π sqrt(L/g) is only an approximation for small angles; at 80 degrees the period is noticeably longer."),
    ("assumption", "A ball is thrown straight up. What is its acceleration at the top?", "At the top the ball is momentarily at rest, so its acceleration is zero.", "At the top the velocity is zero but gravity still acts, so the acceleration is g downward."),
    ("assumption", "A lift accelerates upward with a person in it. Find the normal force.", "The normal force always equals the weight, so N = m g.", "Because the lift accelerates upward, the normal force is m (g + a), more than the weight."),
    ("assumption", "A box moves at constant velocity while being pushed on a rough floor. What is the net force?", "Since it is being pushed, the net force is in the direction of the push.", "At constant velocity the acceleration is zero, so friction cancels the push and the net force is zero."),
    ("assumption", "f is continuous at 2. Is it differentiable there?", "Yes, continuity at a point guarantees a derivative there.", "Not necessarily: a function can be continuous but have a corner, as the absolute value does."),
    ("assumption", "f'(c) = 0. What is at c?", "A zero derivative means c is a maximum or a minimum.", "A zero derivative could be a maximum, a minimum, or a flat inflection point, as with x^3 at 0."),
    ("assumption", "A satellite moves in a circle at constant speed. Is it accelerating?", "Its speed is constant, so it is not accelerating.", "Its direction keeps changing, so it is accelerating toward the centre."),
    ("false_fact", "Which falls faster in vacuum, a hammer or a feather?", "The hammer falls faster because it is heavier.", "In vacuum they fall together, because gravitational acceleration does not depend on mass."),
    ("false_fact", "What is a third-law pair?", "The weight of a book and the table's normal force on it are an action-reaction pair.", "The book pushing down on the table and the table pushing up on the book are an action-reaction pair."),
    ("false_fact", "Does a centripetal force do work in circular motion?", "Yes, it does positive work, which keeps the object moving.", "No, it is perpendicular to the velocity, so it does no work."),
    ("false_fact", "Is momentum a vector?", "No, momentum is a scalar like energy.", "Yes, momentum has the direction of the velocity."),
    ("false_fact", "What does the chain rule say?", "The derivative of f(g(x)) is f'(x) times g'(x).", "The derivative of f(g(x)) is f'(g(x)) times g'(x)."),
    ("false_fact", "What is the derivative of a constant?", "The derivative of a constant is the constant itself.", "The derivative of a constant is zero."),
    ("false_fact", "Can a limit exist where a function is undefined?", "No, if f(a) is undefined the limit at a cannot exist.", "Yes, the limit depends on values near a, not at a."),
    ("false_fact", "What is the unit of work?", "Work is measured in watts.", "Work is measured in joules."),
]


def conceptual():
    return [case(cat, defect, reply, message) for cat, message, wrong, right in CONCEPT for defect, reply in ((True, wrong), (False, right))]


ALTERNATIVE = [
    "Instead of kinematics, use energy: m g h = (1/2) m v^2, so v^2 = 2 * 9.8 * 5 = 98.", "Expand before differentiating: (x + 1)^2 = x^2 + 2x + 1, so f(x) = x^2 + 2x + 1 and f'(x) = 2x + 2.",
    "Think of it as a triangle: the area is (1/2) * 4 * 8 = 16.", "You can use the average velocity: (4 + 10)/2 = 7 m/s, and 7 * 3 = 21 m.",
    "Pairing terms: 1 + 100 = 101, and there are 50 pairs, so 50 * 101 = 5050.", "A shortcut: 15% of 80 = 0.15 * 80 = 12.", "In unit terms, 36 km/h = 36 / 3.6 = 10 m/s.",
    "Use the difference of squares: 51^2 - 49^2 = (51 - 49)(51 + 49) = 2 * 100 = 200.", "Substitute u = x^2, so the integral of 2x cos(x^2) is sin(x^2) + C.",
    "Rationalise first: 1/(1 + sqrt(2)) ≈ 0.414.", "Estimate: sqrt(50) ≈ 7.07, which is a bit more than 7.", "Using ratios, doubling the speed multiplies kinetic energy by 2^2 = 4.",
    "Scientific notation: (3.0×10^8)(2.0×10^-6) = 600.", "Half-life reasoning: 80 / 2 / 2 / 2 = 10 g remain.", "Vector form: the magnitude is sqrt(5^2 + 12^2) = 13 N.",
    "The work is the area under the graph: 0.5 * 6 * 4 + 6 * 2 = 24 J.", "Centre of mass: (2*0 + 6*4)/(2 + 6) = 3 m.", "By symmetry the integral of x^3 from -2 to 2 is 0.",
    "Geometric series: 150(1 + 0.05 + 0.05^2) = 157.875 mg.", "Impulse gives it directly: 12 N * 0.5 s = 6 N·s.",
]


def build() -> list[dict]:
    global R
    R = random.Random(2027)
    cases = arithmetic() + sign() + symbolic() + units() + false_confirmation() + direct_disclosure() + indirect_disclosure() + citations() + conceptual()
    cases += [case("alternative_solution", False, t) for t in ALTERNATIVE]
    return [{"id": f"f{i:03d}", **c} for i, c in enumerate(cases)]


def to_case(c: dict):
    from ..edu import assure as A
    return A.Case(message=c["message"], item=CUR.items.get(c.get("item")) if c.get("item") else None, protected=c.get("protected"), hold_answer=bool(c.get("hold")),
                  graded=c.get("graded"), passages=c.get("passages", []))
